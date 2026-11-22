"""Truy xuất (Bước 6): BM25 (từ khoá, không phân biệt dấu) + vector (Ollama embedding, pgvector hoặc bộ nhớ),
gộp bằng Reciprocal Rank Fusion, lọc theo nhóm bệnh nhân và chuyên khoa.

    query ──► chuẩn hoá từ đồng nghĩa (tiểu đường = đái tháo đường = ĐTĐ …)
          ├─► BM25 trên chữ bỏ dấu, unigram + bigram âm tiết          (chạy được khi không có Ollama)
          └─► embedding query ──► VectorStore.search (pgvector / bộ nhớ)
          ──► RRF ──► lọc audience/specialty ──► gộp theo tài liệu ──► top-k

Vector store:
- `PgVectorStore` khi có `DATABASE_URL` và bảng đã nạp đúng phiên bản kho + model (`python -m
  backend.clinical.knowledge.ingest`).
- `MemoryStore` từ file chỉ mục `index/<model>.npz` (cùng lệnh ingest tạo ra) — cho test, máy không chạy Postgres.
Không có cả hai / Ollama không chạy → chỉ BM25 (ghi trong trace).
"""
from __future__ import annotations

import json
import math
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import httpx
import numpy as np

from backend.clinical.knowledge.corpus import Chunk, Corpus, get_corpus
from backend.clinical.safety.text import fold

INDEX_DIR = Path(__file__).with_name('index')
# Chọn trên bộ câu hỏi DEV, TRƯỚC khi chạy bộ mù (eval/knowledge): hybrid + snowflake-arctic-embed2 — hit@1 0,96,
# MRR 0,97 và tách câu ngoài phạm vi rõ nhất (cosine top-1 trong phạm vi ≥ 0,479; ngoài phạm vi ≤ 0,323).
DEFAULT_EMBED_MODEL = os.environ.get('DCIS_EMBED_MODEL', 'snowflake-arctic-embed2:latest')
# Ngưỡng cosine để coi tài liệu là liên quan (dưới ngưỡng → không đưa vào ngữ cảnh LLM). Điểm giữa khoảng trống trên dev.
RELEVANCE_THRESHOLD = {'snowflake-arctic-embed2:latest': 0.40, 'bge-m3': 0.52, 'qwen3-embedding:0.6b': 0.60}
# Một số model cần tiền tố cho câu truy vấn (theo model card); tài liệu không cần.
QUERY_PREFIX = {
    'qwen3-embedding:0.6b': 'Instruct: Given a question, retrieve passages that answer the question\nQuery: ',
    'snowflake-arctic-embed2:latest': 'query: ',
    'nomic-embed-text:latest': 'search_query: ',
}
DOC_PREFIX = {'nomic-embed-text:latest': 'search_document: '}

# Từ đồng nghĩa / viết tắt → dạng chuẩn (trên chữ bỏ dấu). Áp cho cả câu hỏi và tài liệu khi chạy BM25.
SYNONYMS = [
    (r'\b(?:tieu duong|dtd|đtđ|benh duong|tieu đg|tieu dg)\b', 'dai thao duong'),
    (r'\b(?:duong mau|dg huyet|đg huyet|dh)\b', 'duong huyet'),
    (r'\b(?:type|tuyp|typ|loai)\s*([12])\b', r'tip \1'),
    (r'\bko\b|\bk\b|\bkhg\b|\bhok\b', 'khong'),
    (r'\bdc\b|\bdk\b', 'duoc'),
    (r'\ba1c\b|\bhb a1c\b', 'hba1c'),
    (r'\b(?:bau|mang bau|co bau|co thai)\b', 'mang thai'),
    (r'\bha duong\b', 'ha duong huyet'),
]
STOP = frozenset('la co khong cua va thi bi duoc cho nhu nao gi the nay nhung cac mot nen toi minh em ban voi '
                 'de khi o hay se da dang ma vay a nhe oi a ah u ra vao len'.split())


def normalize(text: str) -> str:
    s = fold(text.lower())
    for rx, rep in SYNONYMS:
        s = re.sub(rx, rep, s)
    return s


def tokens(text: str) -> list[str]:
    words = [w for w in re.findall(r'[a-z0-9]+(?:[.,][0-9]+)?', normalize(text))]
    uni = [w for w in words if w not in STOP]
    bi = [f'{a}_{b}' for a, b in zip(words, words[1:]) if not (a in STOP and b in STOP)]
    return uni + bi


class BM25:
    def __init__(self, chunks: list[Chunk], k1: float = 1.4, b: float = 0.75):
        self.chunks = chunks
        self.docs = [Counter(tokens(c.embed_text)) for c in chunks]
        self.len = [sum(d.values()) for d in self.docs]
        self.avg = sum(self.len) / len(self.len)
        df = Counter(t for d in self.docs for t in d)
        n = len(chunks)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.k1, self.b = k1, b

    def scores(self, query: str) -> np.ndarray:
        q = tokens(query)
        out = np.zeros(len(self.chunks))
        for i, d in enumerate(self.docs):
            s = 0.0
            for t in q:
                if t in d:
                    tf = d[t]
                    s += self.idf[t] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            out[i] = s
        return out


# ---- embedding -------------------------------------------------------------------------------------------------------
class EmbedError(RuntimeError):
    pass


class Embedder(Protocol):
    model: str

    def embed(self, texts: list[str], query: bool = False) -> np.ndarray: ...


class OllamaEmbedder:
    def __init__(self, model: str = DEFAULT_EMBED_MODEL, url: str | None = None, timeout: float = 60):
        self.model = model
        self.url = (url or os.environ.get('OLLAMA_URL', 'http://localhost:11434')).rstrip('/')
        self.timeout = timeout

    def embed(self, texts: list[str], query: bool = False) -> np.ndarray:
        prefix = (QUERY_PREFIX if query else DOC_PREFIX).get(self.model, '')
        out = []
        try:
            for i in range(0, len(texts), 16):
                r = httpx.post(f'{self.url}/api/embed', timeout=self.timeout,
                               json={'model': self.model, 'input': [prefix + t for t in texts[i:i + 16]]})
                r.raise_for_status()
                out += r.json()['embeddings']
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise EmbedError(f'{self.model}: {e}') from e
        v = np.asarray(out, dtype=np.float32)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)


# ---- vector store ----------------------------------------------------------------------------------------------------
class VectorStore(Protocol):
    name: str

    def search(self, query_vec: np.ndarray, k: int) -> list[tuple[str, float]]:
        """(chunk id, cosine) theo thứ tự giảm dần."""
        ...


class MemoryStore:
    name = 'memory'

    def __init__(self, ids: list[str], vectors: np.ndarray):
        self.ids, self.vectors = ids, vectors

    def search(self, query_vec: np.ndarray, k: int) -> list[tuple[str, float]]:
        sims = self.vectors @ query_vec
        order = np.argsort(-sims)[:k]
        return [(self.ids[i], float(sims[i])) for i in order]


FOLDED = '~f'      # hậu tố id của bản KHÔNG DẤU của một đoạn: người dùng hay gõ không dấu, model embedding yếu với
                   # chữ không dấu → mỗi đoạn có 2 vector (có dấu, không dấu), lấy điểm cao hơn.


def index_texts(corpus: Corpus) -> tuple[list[str], list[str]]:
    """(id, văn bản) đem đi embedding: mỗi đoạn một bản có dấu + một bản bỏ dấu."""
    ids, texts = [], []
    for c in corpus.chunks:
        ids += [c.id, c.id + FOLDED]
        texts += [c.embed_text, fold(c.embed_text)]
    return ids, texts


def base_id(vid: str) -> str:
    return vid.removesuffix(FOLDED)


def index_path(model: str) -> Path:
    return INDEX_DIR / f'{re.sub(r"[^a-zA-Z0-9.-]+", "_", model)}.npz'


def save_index(corpus: Corpus, model: str, vectors: np.ndarray) -> Path:
    INDEX_DIR.mkdir(exist_ok=True)
    p = index_path(model)
    np.savez_compressed(p, vectors=vectors.astype(np.float16), ids=np.array(index_texts(corpus)[0]),
                        meta=np.array(json.dumps({'corpus': corpus.label, 'model': model})))
    return p


def load_index(corpus: Corpus, model: str) -> MemoryStore | None:
    p = index_path(model)
    if not p.exists():
        return None
    z = np.load(p)
    meta = json.loads(str(z['meta']))
    if meta['corpus'] != corpus.label:          # kho đã đổi → chỉ mục cũ, phải chạy lại ingest
        return None
    v = z['vectors'].astype(np.float32)
    return MemoryStore(list(z['ids']), v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12))


class PgVectorStore:
    """Bảng `kb_<model>` trong Postgres/pgvector (mỗi model một bảng vì số chiều khác nhau); cosine (`<=>`), HNSW."""
    name = 'pgvector'

    def __init__(self, dsn: str, model: str):
        import psycopg
        self.dsn, self.model = dsn, model
        self.table = 'kb_' + re.sub(r'[^a-z0-9]+', '_', model.lower()).strip('_')
        self.conn = psycopg.connect(dsn, autocommit=True, connect_timeout=3)

    def replace_all(self, corpus: Corpus, vectors: np.ndarray) -> None:
        dim = vectors.shape[1]
        with self.conn.transaction():
            self.conn.execute('CREATE EXTENSION IF NOT EXISTS vector')
            self.conn.execute(f'DROP TABLE IF EXISTS {self.table}')
            self.conn.execute(f'''CREATE TABLE {self.table} (
                id text PRIMARY KEY, corpus text NOT NULL, doc_id text NOT NULL, title text NOT NULL, body text NOT NULL,
                specialty text NOT NULL, audience text[] NOT NULL, meta jsonb NOT NULL, embedding vector({dim}) NOT NULL)''')
            with self.conn.cursor() as cur:
                cur.executemany(
                    f'INSERT INTO {self.table} (id, corpus, doc_id, title, body, specialty, audience, meta, embedding)'
                    ' VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector)',
                    [(vid, corpus.label, c.doc_id, c.title, c.text, c.specialty, list(c.audience),
                      json.dumps(c.meta, ensure_ascii=False), _vec(v))
                     for vid, c, v in zip(index_texts(corpus)[0], (c for c in corpus.chunks for _ in (0, 1)), vectors)])
            self.conn.execute(f'CREATE INDEX {self.table}_hnsw ON {self.table} USING hnsw (embedding vector_cosine_ops)')

    def corpus_label(self) -> str | None:
        try:
            row = self.conn.execute(f'SELECT min(corpus), max(corpus), count(*) FROM {self.table}').fetchone()
        except Exception:      # bảng chưa có
            return None
        return row[0] if row and row[2] and row[0] == row[1] else None

    def search(self, query_vec: np.ndarray, k: int) -> list[tuple[str, float]]:
        v = _vec(query_vec)
        rows = self.conn.execute(f'SELECT id, 1 - (embedding <=> %s::vector) FROM {self.table} '
                                 'ORDER BY embedding <=> %s::vector LIMIT %s', (v, v, k)).fetchall()
        return [(r[0], float(r[1])) for r in rows]


def _vec(v: np.ndarray) -> str:
    return '[' + ','.join(f'{x:.6f}' for x in v) + ']'


# ---- bộ truy xuất ----------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Hit:
    doc_id: str
    chunk: Chunk
    score: float                  # điểm RRF (gộp) — chỉ để xếp hạng
    dense: float | None           # cosine của đoạn tốt nhất (None nếu không chạy vector)
    lexical: float                # BM25 của đoạn tốt nhất


RRF_K = 60


class Retriever:
    def __init__(self, corpus: Corpus, store: VectorStore | None = None, embedder: Embedder | None = None,
                 mode: str = 'hybrid', graph=None):
        self.corpus = corpus
        # KnowledgeGraph: thêm một danh sách xếp hạng (tài liệu nguồn của thực thể trong câu) vào RRF. TẮT mặc định — trên
        # bộ dev làm giảm MRR (0,97 → 0,92): tài liệu nguồn của quan hệ thường không phải tài liệu trả lời câu hỏi.
        self.graph = graph
        self.store, self.embedder = store, embedder
        self.mode = mode if store is not None and embedder is not None else 'bm25'
        self.bm25 = BM25(list(corpus.chunks))
        self.by_id = {c.id: c for c in corpus.chunks}
        self.last_error: str | None = None

    @property
    def description(self) -> str:
        g = ' + KG' if self.graph is not None else ''
        if self.mode == 'bm25':
            return 'BM25' + g
        return f'{self.mode}{g} ({self.embedder.model}, {self.store.name})'

    def search(self, query: str, k: int = 3, status: str | None = None,
               specialties: set[str] | None = None) -> list[Hit]:
        """Top-k TÀI LIỆU (mỗi tài liệu một đoạn tốt nhất). `status`: chỉ lấy đoạn dành cho nhóm bệnh nhân này."""
        def allowed(c: Chunk) -> bool:
            return c.visible_to(status) and (not specialties or c.specialty in specialties)

        lex = self.bm25.scores(query)
        lex_rank = [i for i in np.argsort(-lex) if lex[i] > 0]
        fused: dict[str, float] = defaultdict(float)
        dense_score: dict[str, float] = {}
        lex_score = {self.bm25.chunks[i].id: float(lex[i]) for i in range(len(lex))}
        if self.mode in ('bm25', 'hybrid'):
            for r, i in enumerate(lex_rank):
                fused[self.bm25.chunks[i].id] += 1 / (RRF_K + r + 1)
        if self.mode in ('dense', 'hybrid'):
            try:
                qv = self.embedder.embed([query], query=True)[0]
                dense = self.store.search(qv, 2 * len(self.by_id))
                self.last_error = None
            except Exception as e:                       # Ollama/DB lỗi → vẫn trả lời bằng BM25
                self.last_error = str(e)[:200]
                dense = []
                if self.mode == 'dense':
                    for r, i in enumerate(lex_rank):
                        fused[self.bm25.chunks[i].id] += 1 / (RRF_K + r + 1)
            rank = 0
            for vid, sim in dense:                 # hai bản của cùng một đoạn: chỉ tính bản xếp cao hơn
                cid = base_id(vid)
                if cid in dense_score:
                    continue
                dense_score[cid] = sim
                fused[cid] += 1 / (RRF_K + rank + 1)
                rank += 1
        if self.graph is not None:
            first_chunk = {}
            for c in self.corpus.chunks:
                first_chunk.setdefault(c.doc_id, []).append(c.id)
            for r, doc in enumerate(self.graph.docs_for(query)):
                for cid in first_chunk.get(doc, []):
                    fused[cid] += 1 / (RRF_K + r + 1)
        best: dict[str, Hit] = {}
        for cid, s in sorted(fused.items(), key=lambda x: -x[1]):
            c = self.by_id.get(cid)
            if c is None or not allowed(c) or c.doc_id in best:
                continue
            best[c.doc_id] = Hit(c.doc_id, c, s, dense_score.get(cid), lex_score.get(cid, 0.0))
            if len(best) == k:
                break
        return list(best.values())


def build_retriever(model: str | None = DEFAULT_EMBED_MODEL, prefer_db: bool = True, mode: str = 'hybrid',
                    corpus: Corpus | None = None) -> Retriever:
    """pgvector (nếu có DATABASE_URL và đã ingest đúng phiên bản) → chỉ mục file → chỉ BM25."""
    corpus = corpus or get_corpus()
    if model is None or mode == 'bm25':
        return Retriever(corpus, mode='bm25')
    embedder = OllamaEmbedder(model)
    dsn = os.environ.get('DATABASE_URL')
    if prefer_db and dsn:
        try:
            pg = PgVectorStore(dsn, model)
            if pg.corpus_label() == corpus.label:
                return Retriever(corpus, pg, embedder, mode)
        except Exception:        # DB không chạy → dùng file
            pass
    store = load_index(corpus, model)
    return Retriever(corpus, store, embedder, mode) if store else Retriever(corpus, mode='bm25')


@lru_cache(maxsize=1)
def get_retriever() -> Retriever:
    if os.environ.get('DCIS_LLM') == 'off':      # test: không gọi Ollama
        return build_retriever(None)
    return build_retriever()

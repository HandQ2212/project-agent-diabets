"""Kho tri thức đã kiểm soát (Bước 6): nạp `corpus.yaml`, kiểm tra metadata, chia đoạn (chunk).

Mỗi tài liệu có `specialty` (chuyên khoa), `audience` (nhóm bệnh nhân theo `diabetes_status`, 'all' = mọi người),
`version`, `valid_from`, `reviewer`, `source` (publisher, url, license). Nguồn chỉ lưu nội bộ để audit — Composer
KHÔNG hiển thị trích dẫn cho người dùng (REBUILD Bước 6).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

CORPUS_PATH = Path(__file__).with_name('corpus.yaml')     # file chính: phiên bản kho + tài liệu
# Các file bổ sung `corpus_*.yaml` (vd. corpus_medications.yaml — Bước 7) cùng định dạng, nạp sau file chính.
EXTRA_GLOB = 'corpus_*.yaml'
SPECIALTIES = frozenset({
    'general', 'classification', 'symptoms', 'screening_diagnosis', 'risk_prevention', 'lab_interpretation',
    'glycemic_targets', 'monitoring', 'hypoglycemia', 'acute_complications', 'complications', 'nutrition',
    'physical_activity', 'lifestyle', 'pregnancy', 'mental_health', 'medications'})
AUDIENCES = frozenset({'all', 'unknown', 'no_diabetes', 'prediabetes', 'type1', 'type2', 'gestational', 'other'})
REQUIRED = ('id', 'title', 'specialty', 'audience', 'version', 'valid_from', 'reviewer', 'source', 'text')
MAX_CHARS = 550          # tài liệu 250–1150 ký tự → 1–3 đoạn
SENTENCE = re.compile(r'(?<=[.!?;])\s+(?=[A-ZÀ-Ỹ0-9(])')


class CorpusError(ValueError):
    pass


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    specialty: str
    audience: tuple[str, ...]
    version: str
    valid_from: str
    reviewer: str
    source: dict
    text: str


@dataclass(frozen=True)
class Chunk:
    id: str                       # "<doc_id>#<thứ tự>"
    doc_id: str
    title: str
    text: str
    specialty: str
    audience: tuple[str, ...]
    meta: dict = field(default_factory=dict, compare=False, hash=False)

    @property
    def embed_text(self) -> str:
        """Văn bản đem đi embedding: tiêu đề giúp đoạn thứ 2–3 vẫn mang chủ đề của tài liệu."""
        return f'{self.title}. {self.text}'

    def visible_to(self, status: str | None) -> bool:
        return status is None or 'all' in self.audience or status in self.audience


@dataclass(frozen=True)
class Corpus:
    version: str
    digest: str                   # sha256 của file → biết chỉ mục embedding có cũ không
    documents: tuple[Document, ...]
    chunks: tuple[Chunk, ...]

    @property
    def label(self) -> str:
        return f'kb-{self.version}+{self.digest[:8]}'

    def doc(self, doc_id: str) -> Document:
        return next(d for d in self.documents if d.id == doc_id)


def split_text(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    """Ghép câu đến khi gần `max_chars`; đoạn sau lặp lại câu cuối của đoạn trước (giữ ngữ cảnh)."""
    sentences = [s.strip() for s in SENTENCE.split(text) if s.strip()]
    chunks: list[str] = []
    cur: list[str] = []
    for s in sentences:
        if cur and len(' '.join(cur + [s])) > max_chars:
            chunks.append(' '.join(cur))
            cur = [cur[-1]] if len(cur[-1]) < max_chars // 2 else []
        cur.append(s)
    if cur:
        chunks.append(' '.join(cur))
    return chunks


def _validate(raw: dict, seen: set[str]) -> Document:
    missing = [k for k in REQUIRED if not raw.get(k)]
    if missing:
        raise CorpusError(f'{raw.get("id", "?")}: thiếu {", ".join(missing)}')
    if raw['id'] in seen:
        raise CorpusError(f'Trùng id: {raw["id"]}')
    if raw['specialty'] not in SPECIALTIES:
        raise CorpusError(f'{raw["id"]}: chuyên khoa lạ {raw["specialty"]!r}')
    bad = set(raw['audience']) - AUDIENCES
    if bad:
        raise CorpusError(f'{raw["id"]}: nhóm bệnh nhân lạ {sorted(bad)}')
    if not raw['source'].get('publisher'):
        raise CorpusError(f'{raw["id"]}: nguồn thiếu publisher')
    return Document(raw['id'], raw['title'], raw['specialty'], tuple(raw['audience']), str(raw['version']),
                    str(raw['valid_from']), raw['reviewer'], dict(raw['source']), ' '.join(raw['text'].split()))


def load_corpus(path: Path = CORPUS_PATH, extras: bool | None = None) -> Corpus:
    """File chính + các file `corpus_*.yaml` cùng thư mục (mặc định chỉ khi nạp file chính mặc định)."""
    files = [path] + (sorted(path.parent.glob(EXTRA_GLOB)) if (extras if extras is not None else path == CORPUS_PATH)
                      else [])
    data = b''.join(f.read_bytes() for f in files)
    raw = yaml.safe_load(files[0].read_bytes())
    seen: set[str] = set()
    docs = []
    for f in files:
        for r in (raw if f == files[0] else yaml.safe_load(f.read_bytes()))['documents']:
            d = _validate(r, seen)
            seen.add(d.id)
            docs.append(d)
    chunks = [Chunk(f'{d.id}#{i}', d.id, d.title, t, d.specialty, d.audience,
                    {'version': d.version, 'valid_from': d.valid_from, 'reviewer': d.reviewer,
                     'publisher': d.source.get('publisher'), 'url': d.source.get('url')})
              for d in docs for i, t in enumerate(split_text(d.text))]
    return Corpus(str(raw['version']), hashlib.sha256(data).hexdigest(), tuple(docs), tuple(chunks))


@lru_cache(maxsize=1)
def get_corpus() -> Corpus:
    return load_corpus()

"""Knowledge Engine (Bước 6): kho tri thức, chia đoạn, BM25, vector store (bộ nhớ + pgvector), RAG trong Composer."""
import os
import zlib

import numpy as np
import pytest
import yaml

from backend.clinical.extract.parser import parse_conversation
from backend.clinical.knowledge.corpus import (CORPUS_PATH, SENTENCE, CorpusError, get_corpus, load_corpus,
                                              split_text)
from backend.clinical.knowledge.search import (DEFAULT_EMBED_MODEL, FOLDED, MemoryStore, PgVectorStore, base_id,
                                               Retriever, index_texts, load_index, tokens)
from backend.clinical.llm import ScriptedLLM
from backend.clinical.orchestrator import plan
from backend.clinical.understand import Understanding
from eval.knowledge.run import evaluate, load


class HashEmbedder:
    """Embedding giả tất định: túi từ (bỏ dấu, chuẩn hoá đồng nghĩa) băm vào 256 chiều."""
    model = 'hash-test'

    def embed(self, texts, query=False):
        out = np.zeros((len(texts), 256), dtype=np.float32)
        for i, t in enumerate(texts):
            for tok in tokens(t):
                out[i, zlib.crc32(tok.encode()) % 256] += 1
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


def hash_retriever(corpus=None):
    corpus = corpus or get_corpus()
    ids, texts = index_texts(corpus)
    return Retriever(corpus, MemoryStore(ids, HashEmbedder().embed(texts)), HashEmbedder(), 'hybrid')


# ---- kho & chia đoạn -----------------------------------------------------------------------------------------------
def test_corpus_metadata_complete():
    c = get_corpus()
    assert len(c.documents) == 66 and c.label.startswith('kb-1.1.0+')
    for d in c.documents:
        assert d.source['publisher'] and d.reviewer and d.valid_from and d.audience
    assert not any(d.source['publisher'] in ('Vinmec', 'Long Châu') for d in c.documents)   # nguồn thương mại đã bỏ


def test_chunks_cover_text_with_overlap_and_size_limit():
    text = ' '.join(f'Câu số {i} nói về đường huyết và insulin trong ngày.' for i in range(30))
    parts = split_text(text, 200)
    assert all(len(p) <= 200 for p in parts) and len(parts) > 3
    assert parts[0].split('. ')[-1].rstrip('.') in parts[1]                 # lặp lại câu cuối của đoạn trước
    for d in get_corpus().documents:                                         # không mất câu nào
        parts = [c.text for c in get_corpus().chunks if c.doc_id == d.id]
        assert all(any(u in p for p in parts) for u in SENTENCE.split(d.text) if u.strip()), d.id


@pytest.mark.parametrize('field,value,msg', [('specialty', 'astrology', 'chuyên khoa lạ'),
                                             ('audience', ['aliens'], 'nhóm bệnh nhân lạ'), ('reviewer', '', 'thiếu')])
def test_corpus_validation(tmp_path, field, value, msg):
    raw = yaml.safe_load(CORPUS_PATH.read_text(encoding='utf-8'))
    raw['documents'][0][field] = value
    p = tmp_path / 'c.yaml'
    p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding='utf-8')
    with pytest.raises(CorpusError, match=msg):
        load_corpus(p)


def test_committed_index_matches_corpus():
    """Sửa corpus.yaml mà quên chạy ingest → test này đỏ (chỉ mục cũ bị bỏ qua lúc chạy)."""
    store = load_index(get_corpus(), DEFAULT_EMBED_MODEL)
    assert store is not None and len(store.ids) == 2 * len(get_corpus().chunks)
    assert sum(i.endswith(FOLDED) for i in store.ids) == len(get_corpus().chunks)


# ---- truy xuất ------------------------------------------------------------------------------------------------------
def test_bm25_is_accent_and_abbreviation_insensitive():
    r = Retriever(get_corpus(), mode='bm25')
    for q in ['Người tiểu đường uống rượu bia được không?', 'nguoi tieu duong uong ruou bia dc ko']:
        assert {h.doc_id for h in r.search(q, 3)} & {'kb2-ruou-bia', 'kb2-ruou-bia-bytvn'}, q


def test_audience_and_specialty_filters():
    r = hash_retriever()
    for h in r.search('mục tiêu HbA1c và đường huyết', 5, status='no_diabetes'):
        assert h.chunk.visible_to('no_diabetes')
    assert not {h.doc_id for h in r.search('mục tiêu HbA1c', 10, status='no_diabetes')} & {'kb2-muc-tieu-kiem-soat'}
    assert {h.chunk.specialty for h in r.search('ăn uống', 5, specialties={'nutrition'})} == {'nutrition'}


def test_hybrid_survives_embedding_failure():
    class Broken(HashEmbedder):
        def embed(self, texts, query=False):
            raise RuntimeError('ollama down')
    c = get_corpus()
    ids, texts = index_texts(c)
    r = Retriever(c, MemoryStore(ids, HashEmbedder().embed(texts)), Broken(), 'hybrid')
    hits = r.search('hạ đường huyết xử trí', 3)
    assert hits and r.last_error and all(h.dense is None for h in hits)


def test_bm25_dev_regression():
    m = evaluate(Retriever(get_corpus(), mode='bm25'), load(['dev']))
    assert m['hit@3'] >= 0.9 and m['recall@5'] >= 0.75


def _dsn():
    from backend.clinical.knowledge.ingest import LOCAL_DSN
    return os.environ.get('DATABASE_URL', LOCAL_DSN)


def test_pgvector_store_roundtrip():
    try:
        store = PgVectorStore(_dsn(), 'pytest-hash')
    except Exception:
        pytest.skip('Postgres/pgvector không chạy (docker compose up db)')
    c = get_corpus()
    ids, texts = index_texts(c)
    vecs = HashEmbedder().embed(texts)
    try:
        store.replace_all(c, vecs)
        assert store.corpus_label() == c.label
        mem = MemoryStore(ids, vecs)
        q = HashEmbedder().embed(['uống rượu bia'], query=True)[0]
        def top(hits):                                      # theo đoạn gốc (gộp bản có dấu / bỏ dấu)
            return list(dict.fromkeys(base_id(i) for i, _ in hits))[:3]
        assert top(store.search(q, 10)) == top(mem.search(q, 10))         # HNSW ≈ quét đủ
    finally:
        store.conn.execute(f'DROP TABLE IF EXISTS {store.table}')


# ---- RAG trong câu trả lời -------------------------------------------------------------------------------------------
def test_knowledge_answer_uses_retrieved_numbers_and_records_evidence():
    from backend.clinical.composer import knowledge
    llm = ScriptedLLM({}, text='Nữ tối đa 1 đơn vị mỗi ngày, nam 2 đơn vị. Có thể uống 37 lon mỗi tuần.')
    facts, _ = parse_conversation(['Người tiểu đường uống rượu được không?'])
    trace, evidence = [], []
    out = ''.join(knowledge(llm, 'Người tiểu đường uống rượu được không?', [], facts, trace,
                            Retriever(get_corpus(), mode='bm25'), evidence))
    assert '1 đơn vị' in out and '37 lon' not in out                # 37 không có trong tài liệu → bị bỏ
    assert any(e.split(':')[1].startswith('kb2-ruou-bia') for e in evidence)
    assert any(t.startswith('Tri thức kb-') for t in trace)
    prompt = next(c[1] for c in reversed(llm.calls) if c[0] == 'stream')
    assert 'TÀI LIỆU THAM KHẢO' in prompt and 'http' not in prompt    # nguồn/URL không vào ngữ cảnh


def test_reading_less_or_impersonal_questions_go_to_knowledge():
    def P(intent, q):
        f, _ = parse_conversation([q])
        return plan(Understanding(intent, True, 'llm'), f, None, q)
    assert P('glucose_reading', 'Mình bị type 2, HbA1c nên giữ dưới bao nhiêu?').kind == 'knowledge'
    assert P('diagnosis_question', 'Tiền tiểu đường có chữa khỏi được không?').kind == 'knowledge'
    assert P('glucose_reading', 'Tôi muốn hỏi về chỉ số đường huyết của tôi').missing == ['glucose_value']
    assert P('risk_assessment', 'Tôi có nguy cơ bị tiểu đường không?').next_action == 'ask_clarification'


def test_graph_links_entities_and_relations_have_sources():
    from backend.clinical.knowledge.graph import get_graph
    g = get_graph()                                       # mọi quan hệ trỏ tới tài liệu có trong kho (kiểm khi nạp)
    assert {'tieu-nhieu', 'sut-can'} <= set(g.link('an nhieu uong nhieu tieu nhieu sut can la bi gi'))
    assert 'tim-mach' not in g.link('tôi đi tìm thuốc')    # "tìm" ≠ "tim"
    assert ('HAS_SYMPTOM', 'tieu-nhieu') in g.neighbors('dtd', 'HAS_SYMPTOM')

"""Test ml.ingest_pdf: hàm thuần (không cần pypdf, Neo4j hay Ollama) và đối chiếu PDF với knowledge_graph.cypher."""
import json
import re
from pathlib import Path

import pytest

from ml.ingest_pdf import (MIN_CHUNK_CHARS, PdfSource, build_records, chunk_page, clean_page_text,
                           join_split_syllables, known_words, load_config, page_heading)

VOCAB = known_words(['xét nghiệm được chẩn đoán hoặc thai kỳ giữa tháng cuối ho ăn'])

SOURCE = PdfSource(id='bytvn-test', url='https://example.org/a.pdf', title='QĐ test', publisher='Bộ Y tế',
                   topic='Chủ đề test', license='L', date='2020-12-30')


def test_join_split_syllables_fixes_pypdf_splits():
    assert join_split_syllables('xét nghi ệm', VOCAB) == 'xét nghiệm'
    assert join_split_syllables('ĐTĐ đư ợc ch ẩn đoán', VOCAB) == 'ĐTĐ được chẩn đoán'
    assert join_split_syllables('thai k ỳ', VOCAB) == 'thai kỳ'


def test_join_keeps_real_word_pairs_and_case():
    assert join_split_syllables('tháng cuối', VOCAB) == 'tháng cuối'
    # "ho ăn" là hai từ đã biết, ghép "hoăn" không có trong từ vựng -> giữ nguyên
    assert join_split_syllables('ho ăn', VOCAB) == 'ho ăn'
    assert join_split_syllables('Ho ặc', VOCAB) == 'Hoặc'


def test_join_ignores_numbers_and_symbols():
    assert join_split_syllables('11, 1 mmol/L', VOCAB) == '11, 1 mmol/L'
    assert join_split_syllables('nghi ệm', frozenset()) == 'nghi ệm'


def test_clean_page_text_drops_page_number_and_normalizes():
    raw = '19 \n \nBảng 4:  Mục tiêu điều trị\nxét nghi ệm\n'
    assert clean_page_text(raw, VOCAB) == 'Bảng 4: Mục tiêu điều trị\nxét nghiệm'


def test_clean_page_text_is_nfc():
    decomposed = 'nghiệm'  # NFD của "nghiệm"
    assert clean_page_text(decomposed) == 'nghiệm'


def test_chunk_page_respects_limit_and_lines():
    lines = [f'dòng {i} ' + 'x' * 90 for i in range(30)]
    chunks = chunk_page('\n'.join(lines), limit=400)
    assert all(len(c) <= 400 for c in chunks)
    assert '\n'.join(chunks).split('\n') == lines


def test_chunk_page_splits_overlong_line_on_space():
    line = ' '.join(['từ'] * 400)
    chunks = chunk_page(line, limit=300)
    assert all(len(c) <= 300 for c in chunks)
    assert ' '.join(chunks).split() == line.split()


def test_chunk_page_merges_tiny_tail():
    text = 'a' * 380 + '\n' + 'b' * 10
    chunks = chunk_page(text, limit=385)
    assert len(chunks) == 1 and chunks[0].endswith('b' * 10)


def test_chunk_page_rejects_tiny_limit():
    with pytest.raises(ValueError):
        chunk_page('abc', limit=MIN_CHUNK_CHARS - 1)


def test_page_heading_truncates_on_word():
    assert page_heading('PHẦN 2: CHẨN ĐOÁN\nnội dung') == 'PHẦN 2: CHẨN ĐOÁN'
    assert page_heading('từ ' * 50, max_len=20).endswith('…')


def test_build_records_ids_urls_and_skips_empty_pages():
    pages = ['1\n' + 'nội dung trang một ' * 20, '2\n \n', '3\n' + 'xét nghi ệm ' * 30]
    records = build_records(SOURCE, pages, 'abc', VOCAB)
    assert [r['page'] for r in records] == [1, 3]
    assert records[0]['id'] == 'pdf:bytvn-test:p001:1'
    assert records[1]['url'] == 'https://example.org/a.pdf#page=3'
    assert 'nghiệm' in records[1]['text'] and 'nghi ệm' not in records[1]['text']
    assert all(r['publisher'] == 'Bộ Y tế' and r['pdf_sha256'] == 'abc' for r in records)
    assert records[0]['title'].startswith('QĐ test, trang 1: ')
    assert build_records(SOURCE, pages, 'abc', VOCAB) == records  # tất định


def test_build_records_page_range():
    pages = ['trang ' * 40] * 5
    src = PdfSource(**{**SOURCE.__dict__, 'pages': (2, 3)})
    assert sorted({r['page'] for r in build_records(src, pages, 'x', VOCAB)}) == [2, 3]


def test_load_config_validates(tmp_path):
    good = {'id': 'a-b', 'url': 'https://x/a.pdf', 'title': 't', 'publisher': 'p', 'topic': 'tp',
            'license': 'l', 'date': '2020-01-01'}
    path = tmp_path / 'c.json'
    path.write_text(json.dumps([good]), encoding='utf-8')
    assert load_config(path)[0].id == 'a-b'
    for bad in ({**good, 'url': 'http://x/a.pdf'}, {**good, 'id': 'A B'}, {**good, 'pages': [3, 1]},
                {k: v for k, v in good.items() if k != 'publisher'}):
        path.write_text(json.dumps([bad]), encoding='utf-8')
        with pytest.raises(ValueError):
            load_config(path)
    path.write_text(json.dumps([good, good]), encoding='utf-8')
    with pytest.raises(ValueError):
        load_config(path)


def test_repo_config_is_valid():
    sources = load_config('knowledge/pdf_sources.json')
    assert sources and all(s.sha256 and len(s.sha256) == 64 for s in sources)


SNAPSHOT = 'knowledge/knowledge_graph.cypher'
SNAPSHOT_DOC = re.compile(r'^MERGE \(n:`Document` \{`id`: "(pdf:[^"]+)"\}\) SET n \+= \{(.*)\};$')


def snapshot_pdf_documents(path: str = SNAPSHOT) -> dict[str, dict]:
    """Đọc id, text, page, pdf_sha256 của các Document PDF trong file Cypher xuất bởi ml/export_graph.py."""
    docs = {}
    decoder = json.JSONDecoder()
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        m = SNAPSHOT_DOC.match(line)
        if not m:
            continue
        body = m.group(2)
        text_at = body.index('`text`: ') + len('`text`: ')
        sha_at = body.index('`pdf_sha256`: ') + len('`pdf_sha256`: ')
        docs[m.group(1)] = {
            'text': decoder.raw_decode(body[text_at:])[0],
            'pdf_sha256': decoder.raw_decode(body[sha_at:])[0],
            'page': int(re.search(r'`page`: (\d+)', body).group(1)),
        }
    return docs


def test_cypher_snapshot_pdf_chunks_are_reproducible_from_pdf():
    """Đoạn PDF trong knowledge_graph.cypher phải dựng lại đúng từng ký tự từ PDF gốc bằng ml.ingest_pdf.

    Cần file PDF (data/raw là gitignore) và pypdf trong khoảng ghim ở requirements.txt; pypdf 6.6+ tách chữ khác.
    """
    pytest.importorskip('pypdf')
    from ml.ingest_pdf import extract_pages, sha256_of, trusted_texts
    snapshot = snapshot_pdf_documents()
    assert snapshot, 'file Cypher không có Document PDF nào'
    for source in load_config('knowledge/pdf_sources.json'):
        path = Path('data/raw/pdf') / f'{source.id}.pdf'
        if not path.exists():
            pytest.skip(f'{path} chưa có; tải bằng python -m ml.ingest_pdf --download --dry-run')
        records = build_records(source, extract_pages(path), sha256_of(path), known_words(trusted_texts()))
        expected = {r['id']: r for r in records}
        in_snapshot = {k: v for k, v in snapshot.items() if k.startswith(f'pdf:{source.id}:')}
        assert set(in_snapshot) == set(expected)
        for doc_id, doc in in_snapshot.items():
            assert doc['text'] == expected[doc_id]['text'], doc_id
            assert doc['page'] == expected[doc_id]['page'], doc_id
            assert doc['pdf_sha256'] == source.sha256, doc_id

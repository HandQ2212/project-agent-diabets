"""Test ml.ingest_pdf: hàm thuần (không cần pypdf, Neo4j hay Ollama) và đối chiếu PDF với knowledge_graph.cypher."""
import json
import re
from pathlib import Path

import pytest

from ml.ingest_pdf import (MIN_CHUNK_CHARS, PdfSource, build_records, chunk_page, clean_page_text,
                           join_split_syllables, known_words, load_config, page_heading, repair_glyphs)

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


def layout(*lines):
    return '\n'.join(lines)


TOC = layout('PHẦN 9: HƯỚNG DẪN SỬ DỤNG INSULIN ........ 52', '1. Đại cương ........ 52', '2. Điều trị ........ 53',
             '2.1. Chế độ ăn ........ 53', 'PHẦN 10: THEO DÕI ........ 56')
PAGE_54 = layout(
    '        PHẦN 9: HƯỚNG DẪN SỬ DỤNG INSULIN', '     TRONG THỜI KỲ MANG THAI', '1. Đại cương',
    'Mục đích của điều trị là phòng tránh các tác động bất lợi cho mẹ và con trong thai kỳ.',
    '              Bảng 9: Các mục tiêu đường huyết trong thai kỳ', ' Chỉ số                         Mục tiêu',
    ' - Đường huyết sau ăn 01 giờ     < 140 mg/dL (7,8 mmol/L)', 'a) Đường huyết là chỉ số quan trọng.',
    '1. Cần theo dõi thường xuyên hơn khi đổi liều, đây là một ý đánh số chứ không phải tiêu đề.')


def test_table_chunk_keeps_its_caption_section_and_audience():
    """Lỗi 22/12/2026: bảng mục tiêu thai kỳ mất tiêu đề nên bị áp cho người 55 tuổi."""
    records = build_records(SOURCE, [TOC, PAGE_54], 'x', VOCAB)
    table = next(r for r in records if '< 140 mg/dL' in r['text'])
    assert table['text'].startswith('Mục: PHẦN 9: HƯỚNG DẪN SỬ DỤNG INSULIN TRONG THỜI KỲ MANG THAI > 1. Đại cương > Bảng 9')
    assert 'Đối tượng áp dụng: CHỈ phụ nữ mang thai' in table['text']
    assert '- Đường huyết sau ăn 01 giờ | < 140 mg/dL' in table['text']
    assert table['audience'] == 'pregnancy' and table['title'].endswith('Bảng 9: Các mục tiêu đường huyết trong thai kỳ')


def test_toc_page_is_skipped_and_numbered_items_are_not_headings():
    records = build_records(SOURCE, [TOC, PAGE_54], 'x', VOCAB)
    assert {r['page'] for r in records} == {2}
    assert 'Cần theo dõi thường xuyên hơn' in records[-1]['text'].split('\n', 2)[2]


def test_section_path_carries_over_to_the_next_page():
    records = build_records(SOURCE, [TOC, PAGE_54, 'Nội dung tiếp theo của trang sau, vẫn trong mục cũ. ' * 4], 'x', VOCAB)
    assert records[-1]['page'] == 3 and records[-1]['audience'] == 'pregnancy' and '> 1. Đại cương' in records[-1]['section']


def test_repair_glyphs_only_touches_known_fragments():
    assert repair_glyphs('trên ngư ng chẩn đoán, dinh dư ng, b ng thuốc') == 'trên ngưỡng chẩn đoán, dinh dưỡng, bằng thuốc'
    assert repair_glyphs('mô m dưới da; cao 1,6 m và nặng') == 'mô mỡ dưới da; cao 1,6 m và nặng'
    assert repair_glyphs('tình trạng') == 'tình trạng'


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


def test_repo_snapshot_labels_the_pregnancy_table():
    table = [d for d in snapshot_pdf_documents().values() if d['page'] == 54 and '< 140 mg/dL' in d['text']]
    assert table and all('trong thai kỳ' in d['text'] and 'CHỈ phụ nữ mang thai' in d['text'] for d in table)

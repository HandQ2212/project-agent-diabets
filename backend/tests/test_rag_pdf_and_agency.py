"""REQ-DA-05: ngưỡng riêng cho đoạn PDF nguyên văn và bảo đảm đủ cơ quan khi câu hỏi so sánh ADA với Bộ Y tế."""
from backend.app import rag

ADA = 'https://pmc.ncbi.nlm.nih.gov/articles/PMC12690183/'
BYT = 'https://benhviendakhoabaria.vn/sites/default/files/files/tin-tuc/5481_dai_thao_duong_type_2.pdf'
T = rag.DEFAULT_THRESHOLD


def row(id, url, score, **extra):
    return {'id': id, 'url': url, 'score': score, 'title': id, 'topic': 't', 'text': 'x', **extra}


def test_pdf_chunk_needs_pdf_threshold():
    rows = [row('pdf:a:p022:2', BYT + '#page=22', 0.562, source_type='pdf')]
    assert rag.select_results('Bóng đá Việt Nam và bệnh tim mạch', rows, 3, T) == []


def test_pdf_chunk_on_topic_passes():
    rows = [row('pdf:a:p021:1', BYT + '#page=21', 0.647, source_type='pdf')]
    assert [r['id'] for r in rag.select_results('Mục tiêu huyết áp', rows, 3, T)] == ['pdf:a:p021:1']


def test_curated_rows_keep_normal_threshold():
    rows = [row('kb', 'https://www.cdc.gov/x', 0.55)]
    assert len(rag.select_results('hỏi', rows, 3, T)) == 1


def test_mentioned_agencies_with_and_without_accents():
    assert rag.mentioned_agencies('So sánh ADA và Bộ Y tế về tuổi sàng lọc') == {'ADA', 'BYT'}
    assert rag.mentioned_agencies('so sanh ada va bo y te') == {'ADA', 'BYT'}
    assert rag.mentioned_agencies('Bóng đá Việt Nam và bệnh tim mạch') == {'BYT'}
    assert rag.mentioned_agencies('Hướng dẫn chung là gì?') == set()
    assert rag.mentioned_agencies('Thời gian đi lại khác nhau') == set()  # "ada" phải là từ riêng


def test_comparison_adds_missing_agency_from_near_miss():
    rows = [row('kb2-ai-nen-sang-loc', ADA, 0.630), row('kb2-ai-nen-sang-loc-bytvn', BYT + '#page=12', 0.502)]
    got = rag.select_results('So sánh ADA và Bộ Y tế về tuổi bắt đầu sàng lọc', rows, 3, T)
    assert [r['id'] for r in got] == ['kb2-ai-nen-sang-loc', 'kb2-ai-nen-sang-loc-bytvn']


def test_comparison_respects_floor():
    rows = [row('ada', ADA, 0.63), row('byt-low', BYT + '#page=12', T - rag.AGENCY_MARGIN - 0.01)]
    assert [r['id'] for r in rag.select_results('ADA và Bộ Y tế khác gì?', rows, 3, T)] == ['ada']


def test_comparison_replaces_last_non_agency_row_when_full():
    rows = [row('ada', ADA, 0.70), row('cdc', 'https://www.cdc.gov/a', 0.66), row('niddk', 'https://www.niddk.nih.gov/b', 0.60),
            row('byt', BYT + '#page=12', 0.50)]
    got = [r['id'] for r in rag.select_results('So sánh ADA với Bộ Y tế', rows, 3, T)]
    assert got == ['ada', 'cdc', 'byt']


def test_comparison_never_uses_unreviewed_web_near_miss():
    rows = [row('ada', ADA, 0.63), row('web', BYT + '#page=3', 0.50, review_status='unreviewed_web')]
    assert [r['id'] for r in rag.select_results('ADA và Bộ Y tế', rows, 3, T)] == ['ada']


def test_single_agency_question_unchanged():
    rows = [row('ada', ADA, 0.63), row('byt', BYT + '#page=12', 0.50)]
    assert [r['id'] for r in rag.select_results('Theo ADA, tuổi sàng lọc?', rows, 3, T)] == ['ada']

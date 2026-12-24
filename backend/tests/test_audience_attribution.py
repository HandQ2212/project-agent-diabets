"""Hai lỗi thật ngày 22/12/2026: mục tiêu thai kỳ áp cho người 55 tuổi; ngưỡng NIDDK ghi thành của Bộ Y tế."""
import pytest

from backend.app import knowledge_graph, rag
from backend.app.attribution import AttributionFixer, fix_text
from backend.app.audience import ELDERLY, INPATIENT, PREGNANCY, applies, audience_of, audience_of_text, split_by_audience

BYT = 'https://benhviendakhoabaria.vn/5481.pdf'
NIDDK = 'https://www.niddk.nih.gov/tests'
PREGNANCY_TABLE = {'id': 'p54', 'title': 'QĐ 5481, trang 54: Bảng 9', 'url': BYT + '#page=54', 'audience': PREGNANCY,
                   'source_type': 'pdf', 'score': 0.80, 'text': 'sau ăn 01 giờ | < 140 mg/dL'}
ADULT = {'id': 'p21', 'title': 'Bảng 4: người trưởng thành, không có thai', 'url': BYT + '#page=21', 'audience': '',
         'source_type': 'pdf', 'score': 0.70, 'text': 'sau ăn 1-2 giờ | <180 mg/dL'}
Q55 = 'Tôi 55 tuổi, BMI 31, đường huyết lúc đói 135 mg/dL, HbA1c 6,9% thì sao?'


@pytest.mark.parametrize('title,expected', [
    ('Bảng 9: Các mục tiêu đường huyết trong thai kỳ', PREGNANCY),
    ('Bảng 4: Mục tiêu điều trị cho BN ĐTĐ ở người trưởng thành, không có thai', None),
    ('Bảng 5: Mục tiêu điều trị đái tháo đường ở người cao tuổi', ELDERLY),
    ('PHẦN 5: QUẢN LÝ TĂNG GLUCOSE MÁU Ở BỆNH NHÂN NỘI TRÚ', INPATIENT),
    ('Tests & Diagnosis: Gestational diabetes', PREGNANCY),
    ('Giá trị đường huyết bình thường', None),
])
def test_audience_is_read_from_titles(title, expected):
    assert audience_of_text(title) == expected
    assert audience_of({'title': title}) == expected


@pytest.mark.parametrize('audience,question,age,ok', [
    (PREGNANCY, Q55, None, False),
    (PREGNANCY, 'Mục tiêu đường huyết khi mang thai?', None, True),
    (PREGNANCY, 'duong huyet khi mang thai bao nhieu', None, True),
    (PREGNANCY, 'Tôi không mang thai, đường huyết sau ăn bao nhiêu?', None, False),
    (ELDERLY, Q55, None, False),
    (ELDERLY, 'Mẹ tôi 72 tuổi, HbA1c bao nhiêu?', None, True),
    (ELDERLY, 'HbA1c mục tiêu là bao nhiêu?', None, True),
    (ELDERLY, 'HbA1c mục tiêu là bao nhiêu?', 40, False),
    (INPATIENT, 'Mục tiêu đường huyết là bao nhiêu?', None, False),
    (INPATIENT, 'Nhiễm toan ceton là gì?', None, True),
    (None, Q55, None, True),
])
def test_applies(audience, question, age, ok):
    assert applies(audience, question, age) is ok


def test_split_keeps_order():
    usable, other = split_by_audience([PREGNANCY_TABLE, ADULT], Q55)
    assert [s['id'] for s in usable] == ['p21'] and [s['id'] for s in other] == ['p54']


@pytest.fixture
def fake_db(monkeypatch):
    rows = [dict(PREGNANCY_TABLE), dict(ADULT)]

    class DB:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def execute_query(self, query, **k): return type('R', (), {'records': rows})()
    monkeypatch.setattr(rag, 'driver', DB)
    monkeypatch.setattr(rag, 'embed', lambda text: [1.0])
    monkeypatch.setattr(rag, 'english_search_query', lambda text: text)
    monkeypatch.setattr(rag.DIACRITIC_RESTORER, 'restore', lambda text, db: text)
    return rows


def test_pregnancy_targets_never_reach_a_55_year_old(fake_db):
    assert [r['id'] for r in rag.retrieve(Q55)] == ['p21']


def test_pregnancy_targets_are_used_when_asked_now_or_earlier(fake_db):
    assert rag.retrieve('Mục tiêu sau ăn khi mang thai?')[0]['id'] == 'p54'
    assert rag.retrieve('Còn sau ăn thì sao?', context='Tôi đang mang thai 26 tuần')[0]['id'] == 'p54'


def test_only_restricted_source_left_is_returned_with_its_label(fake_db):
    fake_db.pop()
    [row] = rag.retrieve('Mục tiêu sau ăn?')
    assert row['id'] == 'p54' and 'CHỈ phụ nữ mang thai' in rag.audience_note(row)


SOURCES = [{'title': 'Bảng 4', 'url': BYT}, {'title': 'Bảng của NIDDK, dẫn nguồn ADA', 'url': NIDDK},
           {'title': 'Đồ thị tri thức', 'url': BYT, 'review_status': 'curated_graph'}]


def test_header_agency_that_contradicts_the_citation_is_corrected():
    text = ('- Theo Bộ Y tế Việt Nam (QĐ 5481):  \n  - Lúc đói bình thường là 99 mg/dL hoặc thấp hơn [2].  \n'
            '  - Mục tiêu HbA1c < 7% [1].')
    fixed, n = fix_text(text, SOURCES)
    assert n == 1
    assert '99 mg/dL hoặc thấp hơn [2] (nguồn: NIDDK).' in fixed and fixed.endswith('HbA1c < 7% [1].')


def test_inline_agency_is_replaced():
    assert fix_text('Theo Bộ Y tế Việt Nam (QĐ 5481): bình thường là 99 mg/dL [2].', SOURCES) == \
        ('Theo NIDDK: bình thường là 99 mg/dL [2].', 1)


@pytest.mark.parametrize('text', [
    'Theo Bộ Y tế: HbA1c < 7% [1].', 'Theo ADA: 99 mg/dL [2].', 'Theo Bộ Y tế: ngưỡng 6,5% [3].',
    'Theo Bộ Y tế: ngưỡng 6,5%.', 'Lúc đói 99 mg/dL [2].',
])
def test_correct_or_undecidable_sentences_are_untouched(text):
    assert fix_text(text, SOURCES) == (text, 0)


def test_scope_ends_at_the_next_header():
    fixer = AttributionFixer(SOURCES)
    fixer.fix('Theo Bộ Y tế:\n')
    fixer.fix('Theo NIDDK:\n')
    assert fixer.fix('- Bình thường 99 mg/dL [2].') == '- Bình thường 99 mg/dL [2].'


def test_graph_source_is_not_presented_as_one_agency():
    assert rag.source_issuer(SOURCES[2]) == rag.GRAPH_ISSUER
    fact = {'from_name': 'HbA1c', 'type': 'DIAGNOSES', 'to_name': 'Tiền đái tháo đường', 'threshold': '5,7–6,4%', 'source_url': NIDDK}
    assert 'nguồn NIDDK' in knowledge_graph.format_fact(fact)


def test_truncated_llm_output_says_so(monkeypatch):
    import contextlib, json

    class Response:
        def raise_for_status(self): pass
        def iter_lines(self): return [json.dumps({'response': 'Câu dở'}), json.dumps({'done': True, 'done_reason': 'length'})]
    monkeypatch.setattr(rag.httpx, 'stream', lambda *a, **k: contextlib.nullcontext(Response()))
    assert ''.join(rag.answer_parts('q', [SOURCES[0] | {'text': 't'}])).endswith(rag.LENGTH_NOTE)


# --- Trích dẫn hỏng (bản ghi 23/12/2026) ---

THREE = [{'url': 'https://www.cdc.gov/x', 'title': 'CDC'}, {'url': 'https://www.who.int/x', 'title': 'WHO'},
         {'url': 'https://www.niddk.nih.gov/x', 'title': 'NIDDK'}]


@pytest.mark.parametrize('raw, clean', [
    ('Không nên tự kết luận mắc bệnh [13].', 'Không nên tự kết luận mắc bệnh.'),
    ('Cần khám lại [3][13].', 'Cần khám lại [3].'),
    ('Cần khám lại [3].\n\n[1][3][2]', 'Cần khám lại [3].'),
    ('Cần khám lại. [2]\n- Đi bộ [1].', 'Cần khám lại. [2]\n- Đi bộ [1].'),
    ('Mức 100–125 mg/dL [3].', 'Mức 100–125 mg/dL [3].'),
    ('Cần khám lại [3].\n\n**Tài liệu tham khảo:**  \n[1] NIDDK  \n[2] Bộ Y tế Việt Nam (QĐ 5481)  \n[3] Nguồn khác', 'Cần khám lại [3].'),
    ('Cần khám lại [3].\n\n**Tài liệu tham khảo**: [1], [2], [3]', 'Cần khám lại [3].'),
    ('Khám lại [3].\n\nNguồn tham khảo:\n[1] CDC\n\nHãy hỏi bác sĩ.', 'Khám lại [3].\n\nHãy hỏi bác sĩ.'),
])
def test_broken_citations_are_removed(raw, clean):
    assert fix_text(raw, THREE) == (clean, 0)


@pytest.mark.parametrize('sentence, expected', [
    ('BMI 31 của bạn thuộc nhóm thừa cân (≥ 23) [1].', 'BMI 31 của bạn thuộc nhóm thừa cân hoặc béo phì (≥ 23) [1].'),
    ('BMI của bạn là 26,4 kg/m², được coi là thừa cân.', 'BMI của bạn là 26,4 kg/m², được coi là thừa cân hoặc béo phì.'),
    # Đã đúng, dưới mốc, hoặc nêu ngưỡng/khoảng của nguồn: giữ nguyên.
    ('BMI 31 là béo phì, không chỉ thừa cân.', None),
    ('BMI 21 chưa phải thừa cân.', None),
    ('Ngưỡng thừa cân là BMI từ 23 kg/m² (người châu Âu: từ 25).', None),
    ('Tăng 7–11,5 kg đối với người thừa cân (BMI 25–29,9 kg/m²).', None),
    ('Người thừa cân nên giảm 5–10% cân nặng.', None),
])
def test_bmi_group_keeps_the_wording_of_the_source(sentence, expected):
    from backend.app.attribution import fix_bmi_group
    assert fix_bmi_group(sentence) == (expected or sentence)


@pytest.mark.parametrize('question, expected', [('BMI 31 có phải thừa cân không?', True), ('HbA1c 6% là gì?', False)])
def test_bmi_rule_is_in_the_prompt_only_when_the_question_is_about_bmi(monkeypatch, question, expected):
    prompts = []

    def fake_stream(method, url, **kwargs):
        prompts.append(kwargs['json']['prompt'])
        raise RuntimeError('không gọi LLM trong test')

    monkeypatch.setattr(rag.httpx, 'stream', fake_stream)
    source = {'title': 'BMI', 'url': 'https://benhviendakhoabaria.vn', 'text': 'thừa cân hoặc béo phì: BMI từ 23 kg/m²', 'review_status': 'curated'}
    try:
        list(rag.answer_parts(question, [source]))
    except RuntimeError:
        pass
    assert ('không tự đặt mốc tách hai mức' in prompts[0]) is expected

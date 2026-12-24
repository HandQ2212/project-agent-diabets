"""Câu so sánh và câu nhờ kẻ bảng: bảng soạn sẵn, bảng do LLM viết, và nhờ kẻ bảng cho câu hỏi trước."""
import pytest

from backend.app import key_facts, main, rag
from backend.app.sentence_split import SentenceSplitter
from backend.app.voice import Voice

TIP = 'Đái tháo đường típ 1 và típ 2 khác nhau thế nào?'


@pytest.mark.parametrize('question, fact_id', [
    (TIP, 'bang-tip1-tip2'), ('so sanh tieu duong tuyp 1 va 2', 'bang-tip1-tip2'), ('Làm bảng so sánh típ 1 và típ 2', 'bang-tip1-tip2'),
    ('Tiền đái tháo đường khác gì đái tháo đường?', 'bang-cac-muc'), ('Kẻ bảng các mức chỉ số HbA1c và đường huyết', 'bang-cac-muc'),
    ('Phân biệt hạ đường huyết và tăng đường huyết', 'bang-ha-tang-duong-huyet'),
    ('Lập bảng biến chứng của tiểu đường và cách phòng', 'bang-bien-chung'), ('Tiểu đường có biến chứng gì?', None),
    ('Đái tháo đường típ 1 là gì?', None), ('Típ 1 và típ 2 khác nhau về cách ăn uống ra sao?', None),
    ('Tiền tiểu đường có chữa được không?', None), ('Hai lần đo của tôi khác nhau, có sao không?', None),
])
def test_prepared_tables(question, fact_id):
    fact = key_facts.find(question)
    found = fact.id if fact and fact.whole else None
    assert found == fact_id
    if fact_id:
        assert '\n\n| ' in fact.text and '\n| --- |' in fact.text


@pytest.mark.parametrize('question, wanted', [
    ('Làm bảng cho tôi', True), ('ke bang di', True), ('So sánh chuối với xoài', True), ('126 mg/dL bằng bao nhiêu mmol/L?', False),
    ('126 mg/dl bang bao nhieu mmol/l', False), ('Băng bàn chân thế nào?', False), ('Tiểu đường là gì?', False),
])
def test_who_wants_a_table(question, wanted):
    assert key_facts.wants_table(question) is wanted


def test_bare_request_for_a_table_uses_the_question_before():
    asked = ['HbA1c là gì?', TIP, 'Làm bảng so sánh được không?']
    assert key_facts.table_topic('Kẻ bảng đi', asked).startswith(TIP)
    assert key_facts.table_topic('Làm bảng so sánh chuối và xoài', asked) == 'Làm bảng so sánh chuối và xoài'
    state = {'question': 'Kẻ bảng giúp tôi', 'history': [{'role': 'user', 'content': TIP}, {'role': 'assistant', 'content': '...'}]}
    out = main.planner_node(state)
    assert out['complete'] and out['fact_sources'] == ['kb2-typ1-typ2-khac-nhau'] and '| Khởi phát |' in ' '.join(out['notices'])


def test_table_row_is_one_sentence_and_keeps_its_cells():
    text = 'So sánh như sau:\n| Tiêu chí | A | B |\n| --- | --- | --- |\n| Khởi phát | Nhanh. Rất rõ [1] | Chậm |\nBạn nên đi khám.'
    splitter = SentenceSplitter()
    parts = [p for ch in text for p in splitter.feed(ch)] + splitter.flush()
    assert ''.join(parts) == text
    assert '| Khởi phát | Nhanh. Rất rõ [1] | Chậm |\n' in parts
    assert Voice('So sánh A và B', 'Khởi phát nhanh rất rõ chậm').speak('| Khởi phát | Nhanh. Rất rõ [1] | Chậm |\n') == '| Khởi phát | Nhanh. Rất rõ | Chậm |\n'


def test_table_row_never_gives_a_dose():
    assert Voice('So sánh thuốc').speak('| Metformin | uống 500 mg | |\n') == ''


def test_prompt_asks_for_a_table_only_when_wanted(monkeypatch):
    prompts = []

    def stop(*args, **kwargs):
        prompts.append(kwargs['json']['prompt'])
        raise RuntimeError('đủ rồi')

    monkeypatch.setattr(rag.httpx, 'stream', stop)
    source = [{'title': 't', 'text': 'Chuối và xoài đều có đường.', 'url': 'https://example.org', 'review_status': 'reviewed'}]
    for q in ('So sánh chuối với xoài', 'Tôi ăn chuối được không?'):
        with pytest.raises(RuntimeError):
            list(rag.answer_parts(q, source))
    assert rag.TABLE_STYLE in prompts[0] and rag.PROSE_STYLE not in prompts[0]
    assert rag.PROSE_STYLE in prompts[1] and rag.TABLE_STYLE not in prompts[1]


@pytest.mark.parametrize('question, before, fact_id', [
    ('Làm bảng so sánh với típ 2 đi', 'Đái tháo đường típ 1 là gì?', 'bang-tip1-tip2'),
    ('So sánh chuối và xoài', TIP, None), ('Típ 2 có chữa được không?', 'Đái tháo đường típ 1 là gì?', None),
])
def test_follow_up_names_only_the_other_side(question, before, fact_id):
    fact = key_facts.find_followup_table(question, [before])
    assert (fact.id if fact else None) == fact_id


def test_a_row_with_an_unknown_number_is_dropped_not_the_whole_table(monkeypatch):
    table = 'Gạo lứt làm đường huyết tăng chậm hơn.\n\n| Tiêu chí | Gạo lứt | Gạo trắng |\n| --- | --- | --- |\n| Chất xơ | Nhiều | Ít |\n| Chỉ số | 37 | 91 |\n| Tăng đường huyết | Chậm | Nhanh |\n\nBạn nên ăn vừa phải.'
    monkeypatch.setattr(rag, 'answer_parts', lambda *a, **k: iter([table]))
    source = [{'title': 't', 'text': 'Gạo lứt nhiều chất xơ hơn gạo trắng.', 'url': 'https://example.org', 'review_status': 'reviewed'}]
    out = rag.guard_answer('So sánh gạo lứt và gạo trắng', source)
    assert '37' not in out and '| Chất xơ | Nhiều | Ít |' in out and '| Tăng đường huyết |' in out

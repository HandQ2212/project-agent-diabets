"""Bốn câu còn yếu ở lượt đo 24/12/2026 (TL-07, 25, 29, 39 trong knowledge/answer_holdout.json)."""
import pytest

from backend.app import key_facts, main, rag, tools
from backend.app.voice import speak_text

PREGNANT = 'Em bầu 26 tuần, đường huyết đói 98 có sao không?'
HIGH_BP = [{'id': 'kb', 'title': 'Mục tiêu huyết áp', 'url': 'https://x', 'text': 'Huyết áp mục tiêu dưới 140/90 mmHg. Uống thuốc hạ huyết áp đúng đơn.', 'review_status': None}]


@pytest.mark.parametrize('soft', [
    'Ở tuần 26 của thai kỳ, đường huyết đói 98 mg/dL thì hơi cao một chút.', 'Mức này chỉ cao nhẹ.',
    'Bạn không cần quá lo lắng.', 'Bạn đừng quá lo.', 'Tình trạng này chưa đáng lo.', 'Nhìn chung không quá nghiêm trọng.',
])
def test_warning_for_pregnant_woman_is_not_softened(soft):
    said = tools.read_levels(PREGNANT, tools.parse_measurements(PREGNANT)).text
    assert 'là cao khi đang mang thai' in said
    keep = 'Trong lúc chờ, bạn bớt nước ngọt và đi bộ nhẹ sau bữa ăn.'
    assert speak_text(PREGNANT, f'{soft} {keep}', said) == keep


def test_reassurance_is_kept_when_nothing_is_high():
    line = 'Bạn không cần quá lo lắng, cứ giữ cách sống như hiện nay.'
    assert speak_text('Có cần lo không?', line, 'Đường huyết lúc đói 88 mg/dL ở mức bình thường.') == line


@pytest.mark.parametrize('question, fact', [
    ('bi tieu duong tap ta duoc khong', 'tap-ta'), ('Người tiểu đường có nên tập tạ?', 'tap-ta'), ('Bị tiểu đường nâng tạ được không?', 'tap-ta'),
    ('Người tiểu đường có nên tập tại nhà không?', None), ('Bà bầu bị tiểu đường tập tạ được không?', None),
    ('Bao lâu thì nên xét nghiệm HbA1c một lần khi đang điều trị?', 'bao-lau-do-hba1c'), ('hba1c may thang do 1 lan', 'bao-lau-do-hba1c'),
    ('Xét nghiệm HbA1c bao lâu có kết quả?', None), ('Uống thuốc bao lâu thì HbA1c giảm?', None),
])
def test_prepared_answers_are_found_only_for_their_question(question, fact):
    found = key_facts.find(question)
    assert (found.id if found else None) == fact


def test_hba1c_schedule_says_both_cases():
    text = key_facts.find('Bao lâu xét nghiệm HbA1c một lần?').text
    assert '2 lần mỗi năm' in text and '3 tháng một lần' in text


@pytest.mark.parametrize('question, topic', [
    ('Huyết áp thấp có nguy hiểm không?', 'huyết áp thấp'), ('huyet ap cua toi hay bi thap co sao khong', 'huyết áp thấp'), ('Tụt huyết áp phải làm sao?', 'huyết áp thấp'),
    ('Huyết áp bao nhiêu là cao?', None), ('Làm sao để hạ huyết áp?', None), ('Đường huyết thấp có nguy hiểm không?', None),
])
def test_low_blood_pressure_needs_its_own_document(question, topic):
    assert rag.uncovered_topic(question, HIGH_BP) == topic
    assert rag.uncovered_topic(question, HIGH_BP + [{'text': 'Huyết áp thấp là dưới 90/60 mmHg.'}]) is None


INJECTION = [{'text': 'Insulin chỉ được tiêm dưới da, vị trí tiêm là ở bụng, phần trên cánh tay, đùi.'}]


@pytest.mark.parametrize('question, topic', [
    ('Đi máy bay thì mang insulin thế nào?', rag.CARRY), ('di du lich mang thuoc tieu duong the nao', rag.CARRY),
    ('Insulin bảo quản ở đâu?', rag.STORE), ('thuốc tiểu đường để ngoài tủ lạnh được không?', rag.STORE),
    ('Đi máy bay thì ăn gì?', None), ('Tiêm insulin ở đâu?', None), ('Hút thuốc lá khi đi du lịch có sao không?', None),
])
def test_carrying_and_storing_medicine_needs_its_own_document(question, topic):
    assert rag.uncovered_topic(question, INJECTION) == topic
    assert rag.uncovered_topic(question, INJECTION + [{'text': 'Đi máy bay thì để insulin trong hành lý xách tay. Bảo quản trong tủ lạnh.'}]) is None


def test_uncovered_question_never_reaches_the_model():
    state = main.finish_node({'question': 'Huyết áp thấp có nguy hiểm không?', 'sources': HIGH_BP, 'tool_sources': [], 'notices': []})
    assert state['complete'] and state['sources'] == [] and 'không nắm chắc' in state['notices'][0]
    assert main.ready_made(state) == 'Response Agent (No source)'

"""Thực đơn mẫu, lịch tập mẫu và "đường huyết thế này có nên tập không"."""
import re

import pytest

from backend.app import daily_plan, dosing, key_facts, tools
from backend.app.main import planner_node
from backend.app.number_guard import GuardContext, NumberGuard
from backend.app.voice import neutral


def ask(question, *asked):
    return daily_plan.find(question, list(asked), tools.parse_measurements(question))


def rows(fact):
    return [[c.strip() for c in line.strip('|').split('|')] for line in fact.text.split('\n') if line.startswith('|')][2:]


def test_sources_exist():
    assert daily_plan.source_ids() <= key_facts.documents().keys()


@pytest.mark.parametrize('question, days', [
    ('Lập thực đơn một ngày cho người tiểu đường típ 2', 1), ('thuc don 7 ngay cho nguoi tieu duong', 7), ('Cho tôi thực đơn 3 ngày', 3),
    ('Lên thực đơn cả tuần giúp mẹ tôi', 7), ('Thực đơn 30 ngày', 7),
])
def test_menu_has_the_asked_number_of_days(question, days):
    fact = ask(question)
    assert fact.id == 'thuc-don-mau' and fact.whole
    assert len(rows(fact)) == (3 if days == 1 else days)
    assert 'gợi ý chung' in fact.text


def test_seven_days_do_not_repeat_a_dish():
    for meal in zip(*[r[1:] for r in rows(ask('thực đơn 7 ngày'))]):
        assert len(set(meal)) == 7


@pytest.mark.parametrize('question, banned', [
    ('Tôi ăn chay, lập thực đơn 7 ngày', r'\b(thịt|gà|cá|tôm|bò)\b'), ('thuc don 7 ngay an chay', r'\b(thịt|gà|cá|tôm|bò)\b'),
    ('Thực đơn 7 ngày, tôi dị ứng hải sản', r'\b(cá|tôm)\b'), ('Thực đơn 7 ngày, tôi không ăn được trứng', r'\btrứng\b'),
    ('Thực đơn 7 ngày thuần chay, dị ứng đậu nành', r'\b(thịt|gà|cá|tôm|bò|trứng|sữa|đậu phụ|đậu nành)\b'),
    ('Thực đơn 7 ngày, tôi kiêng thịt', r'\b(thịt|gà|bò)\b'),
])
def test_menu_leaves_out_what_the_person_cannot_eat(question, banned):
    table = '\n'.join(' '.join(r) for r in rows(ask(question)))
    assert table and not re.search(banned, table)


def test_every_dish_names_its_animal_products():
    """Nhãn "co" quyết định món nào bị bỏ, nên phải khớp với tên món."""
    words = {'thit': r'\b(thịt|gà|bò)\b', 'ca': r'\bcá\b', 'haisan': r'\btôm\b', 'trung': r'\btrứng\b', 'sua': r'\bsữa\b(?! đậu)', 'daunanh': r'\bđậu (phụ|nành)\b'}
    for options in daily_plan.data()['thuc_don'].values():
        for d in options:
            assert {t for t, w in words.items() if re.search(w, d['mon'].lower().replace('gà bỏ da', 'gà'))} == set(d['co']), d


@pytest.mark.parametrize('question', ['Mẹ tôi bị tiểu đường và suy thận, lập thực đơn giúp', 'Tôi đang mang thai, cho tôi thực đơn', 'Con tôi 8 tuổi bị tiểu đường, lập thực đơn'])
def test_people_who_need_their_own_diet_get_no_table(question):
    fact = ask(question)
    assert fact.id == 'thuc-don-rieng' and '|' not in fact.text and 'bác sĩ' in fact.text


def test_condition_told_earlier_is_remembered():
    assert ask('Lập thực đơn giúp tôi', 'Tôi bị suy thận').id == 'thuc-don-rieng'
    assert not re.search(r'\b(thịt|gà|cá)\b', ' '.join(rows(ask('Lập thực đơn', 'Tôi ăn chay'))[0]))
    # Hỏi chung về một bệnh không có nghĩa là mắc bệnh đó.
    assert ask('Lập lịch tập 7 ngày', 'Tiểu đường có gây đột quỵ không?').id == 'lich-tap-mau'


def test_follow_up_changes_the_menu():
    first, again = ask('thực đơn 3 ngày'), ask('đổi món khác đi', 'thực đơn 3 ngày')
    assert len(rows(again)) == 3 and rows(first) != rows(again)
    assert 'món chay' in ask('tôi ăn chay', 'thực đơn 3 ngày').text


def test_week_reaches_the_recommended_amount():
    week = rows(ask('Lập lịch tập 7 ngày cho người tiểu đường'))
    assert len(week) == 7
    aerobic = [i for i, r in enumerate(week) if '30 phút' in r[2]]
    strength = [i for i, r in enumerate(week) if 'kháng lực' in r[1].lower()]
    assert 30 * len(aerobic) == 150
    assert len(strength) == 3 and all(b - a > 1 for a, b in zip(strength, strength[1:]))


@pytest.mark.parametrize('question, says, never', [
    ('Lập lịch tập 7 ngày, tôi 55 tuổi đau khớp gối', 'tránh chạy, nhảy, leo cầu thang', 'Đi bộ nhanh'),
    ('ke cho toi bang tap the duc trong tuan, toi bi te ban chan', 'xem bàn chân mỗi ngày', 'Đi bộ nhanh'),
    ('Mẹ tôi 72 tuổi, tiểu đường, tập gì cho phù hợp?', '10 phút sau mỗi bữa ăn', 'Đi bộ nhanh'),
    ('Lập lịch tập cho tôi, tôi đang tiêm insulin', 'đo đường huyết trước và sau khi tập', 'khớp gối'),
    ('Gợi ý lịch tập 7 ngày', 'Khoan tập khi đường huyết trên 14 mmol/L', 'khớp gối'),
])
def test_workout_fits_the_person(question, says, never):
    text = ask(question).text
    assert says in text and never not in text


@pytest.mark.parametrize('question', ['Tôi bị loét bàn chân, lập lịch tập 7 ngày', 'Lập lịch tập, tôi bị bệnh tim', 'Tôi có bầu, lập lịch tập', 'Con tôi 9 tuổi, lập lịch tập'])
def test_people_who_must_ask_first_get_no_schedule(question):
    fact = ask(question)
    assert fact.id == 'lich-tap-rieng' and '|' not in fact.text


@pytest.mark.parametrize('question, says', [
    ('Đường huyết 15 mmol/L có nên tập thể dục không?', 'khoan tập'), ('đường huyết 300 mg/dL đi bộ được không', 'khoan tập'),
    ('Đường huyết 5 mmol/L có nên tập không?', 'khoan tập ngay'), ('Đường huyết 3,2 mmol/L có nên tập không?', 'đang hạ'),
    ('Đường huyết 8 mmol/L có tập được không?', 'tập được'), ('duong huyet 15 mmol/l co nen tap the duc khong', 'khoan tập'),
])
def test_glucose_decides_whether_to_exercise(question, says):
    assert says in ask(question).text


@pytest.mark.parametrize('question', [
    'Vậy tôi nên ăn gì?', 'Tiểu đường kiêng ăn gì?', 'Đường huyết 15 mmol/L có nguy hiểm không?', 'Tập thể dục có tác dụng gì?', 'Triệu chứng của tiểu đường là gì?',
    'Metformin uống lúc nào trong ngày?',
])
def test_other_questions_are_left_alone(question):
    assert ask(question) is None


def test_numbers_come_from_the_documents_and_no_dose():
    docs = key_facts.documents()
    ctx = GuardContext.for_turn('', [{**docs[i], 'text': docs[i]['text'] + ' ' + neutral(docs[i]['text'])} for i in sorted(daily_plan.source_ids() | {'kb2-ha-duong-huyet-15-15'})], [])
    # Số mg/dL trong ngoặc là quy đổi từ mmol/L (× 18, làm tròn chục); tài liệu chỉ ghi mmol/L.
    assert round(14 * 18, -1) == 250 and round(5.5 * 18, -1) == 100
    for q in ['Lập lịch tập 7 ngày, tôi 70 tuổi tiêm insulin, tê chân, đau khớp gối', 'thực đơn 7 ngày', 'Bữa phụ nên ăn gì?', 'Mẹ tôi suy thận, cho thực đơn']:
        text = ask(q).text
        assert not dosing.states_dose(text), q
        for part in text.split('\n\n'):
            if '|' not in part and 'mẫu' not in part:
                assert NumberGuard().check(re.sub(r'ba lần 10 phút|bằng 10 phút|chia 30 phút|15 phút sau đo lại|\(khoảng (?:250|100) mg/dL\)', '', part), ctx).ok, part


def test_planner_uses_the_tool_and_shows_it():
    out = planner_node({'question': 'Lập thực đơn 3 ngày cho người tiểu đường', 'history': [], 'measurements': {}})
    assert any('Công cụ lập kế hoạch (thuc-don-mau)' in line for line in out['trace'])


def test_dinner_is_told_apart_from_the_word_for_me():
    """Bỏ dấu thì "tối ăn gì" và "tôi ăn gì" giống hệt nhau."""
    assert 'Bữa tối' in ask('Tối ăn gì cho nhẹ bụng?').text
    assert ask('Tôi ăn gì cho nhẹ bụng?') is None


def test_kidney_patients_asking_about_food_are_referred():
    assert ask('Bị suy thận độ 3 thì ăn uống thế nào').id == 'thuc-don-rieng'
    assert ask('Bị suy thận có triệu chứng gì?') is None


def test_long_history_of_general_questions_does_not_change_the_plan():
    assert ask('Lập thực đơn', 'Suy thận là gì?').id == 'thuc-don-mau'

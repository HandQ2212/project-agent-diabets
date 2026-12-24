"""Các lỗi do 15 câu niêm phong phát hiện (knowledge/answer_holdout.json, NP-*). Sửa sau khi đã ghi điểm lần chạy đầu."""
import pytest

from backend.app import key_facts, tools
from backend.app.voice import speak_text


def _read(question, earlier=None):
    m = tools.parse_measurements(question)
    return tools.fit_weight(tools.read_levels(question, m), m.merged_into(earlier or {}))


def test_slim_person_is_not_told_to_lose_weight():
    for reading in (_read('Tôi 63 tuổi, HbA1c 6,0%, BMI 22'), _read('HbA1c của tôi là 6,0%', {'bmi': 22.0}), _read('Em cao 1m60 nặng 50kg, HbA1c 6,0%')):
        assert 'không cần giảm cân' in reading.text and 'giảm 5' not in reading.next
    assert 'giảm 5–7% cân nặng' in _read('Tôi 63 tuổi, HbA1c 6,0%, BMI 27').next


@pytest.mark.parametrize('written, spoken', [
    ('Tình trạng này cải thiện được nếu bạn giảm 5–7% cân nặng, vận động ít nhất 150 phút mỗi tuần.',
     'Tình trạng này cải thiện được nếu bạn vận động ít nhất 150 phút mỗi tuần.'),
    ('Bạn nên giảm cân.', ''),
])
def test_llm_weight_loss_advice_is_removed_for_slim_person(written, spoken):
    assert speak_text('Tôi nên làm gì?', written, 'BMI 22 chưa tới mức thừa cân nên bạn không cần giảm cân.') == spoken
    assert speak_text('Tôi nên làm gì?', written) == written


def test_one_portion_is_not_a_whole_meal():
    assert speak_text('Ăn khoai lang được không?', 'Ăn không quá 1 phần ăn quy đổi (khoảng 15g carbohydrate) mỗi bữa.') == ''
    kept = 'Một phần ăn quy đổi là 15 g carbohydrate.'
    assert speak_text('Phần ăn quy đổi là gì?', kept) == kept


def test_blurred_vision_of_a_patient_means_eye_exam():
    assert 'đi khám mắt sớm' in tools.warning_signs('Mắt tôi dạo này nhìn mờ, tôi bị tiểu đường 10 năm').text
    assert tools.warning_signs('Con mèo nhà tôi mắt mờ') is None


def test_beer_limit_is_per_day_even_in_the_follow_up():
    first = 'Bị tiểu đường có uống bia được không?'
    for fact in (key_facts.find(first), key_facts.find('Vậy một tuần mấy lon?', first)):
        assert fact.id == 'ruou-bia' and '1–2 đơn vị mỗi ngày' in fact.text
    assert key_facts.find('Vậy một tuần mấy lon?', 'Người tiểu đường nên ăn gì?') is None


def test_low_sugar_snack_without_the_verb_eat_is_dropped():
    line = 'Nếu bạn thấy đường huyết thấp vào buổi tối, hãy cân nhắc thêm một bữa phụ nhẹ như dưa chuột.'
    assert speak_text('Thế còn buổi tối?', line) == ''


def test_beer_answer_does_not_contradict_itself():
    assert key_facts.find('Bị tiểu đường uống 5 đơn vị rượu một ngày được không?').text.startswith('Không phải. Nếu có uống')
    assert key_facts.find('Bị tiểu đường có uống bia được không?').text.startswith('Người tiểu đường vẫn uống được một ít. Nếu có uống')

"""Parser tất định nhiều lượt: nguồn duy nhất của số đưa vào công cụ/mô hình."""
from datetime import date

import pytest

from backend.clinical.extract.parser import parse_conversation
from backend.clinical.tools.units import MGDL_PER_MMOLL


def facts(*msgs):
    return parse_conversation(list(msgs))[0]


def test_risk_inputs_from_one_message():
    f = facts('Tôi 45 tuổi, nam, BMI 29, HbA1c 5,9%, đường huyết lúc đói 105 mg/dL, chưa bị tiểu đường')
    assert f.risk_inputs() == {'age': 45, 'sex': 'male', 'bmi': 29, 'fpg': {'value': 105, 'unit': 'mg/dL'},
                               'hba1c': {'value': 5.9, 'unit': '%'}}
    assert (f.diabetes_status, f.status_source) == ('no_diabetes', 'self_reported')


def test_weight_height_bp_lipids_and_units():
    f = facts('Tôi nữ 52 tuổi, nặng 68 kg cao 1m58, huyết áp 135/85, cholesterol 5.6 mmol/L, triglycerid 2.1 mmol, '
              'ALT 32, đường huyết lúc đói 6.1 mmol/L')
    r = f.risk_inputs()
    assert (r['sex'], r['weight_kg'], r['height_cm'], r['sbp'], r['dbp'], r['alt']) == ('female', 68, 158, 135, 85, 32)
    assert r['tc'] == {'value': 5.6, 'unit': 'mmol/L'} and r['tg'] == {'value': 2.1, 'unit': 'mmol/L'}
    assert [g.value for g in f.glucose] == [6.1]          # mỡ máu mmol/L không bị hiểu là glucose


def test_unit_answer_resolves_previous_ambiguous_reading():
    f = facts('đường huyết 45', 'Đơn vị là mmol/L')
    g = f.glucose[-1]
    assert (g.unit, g.certainty) == ('mmol/L', 'stated') and g.mgdl[0] == pytest.approx(45 * MGDL_PER_MMOLL)
    assert f.resolved_previous_glucose(0)[0].mgdl[0] > 600


def test_timing_answer_and_status_answer_apply_to_last_reading():
    f = facts('Đường huyết 140', 'Đo lúc đói', 'Chưa được chẩn đoán đái tháo đường')
    assert f.timings == ['fasting'] and f.diabetes_status == 'no_diabetes'
    assert f.risk_inputs()['fpg'] == {'value': 140, 'unit': 'mg/dL'}


@pytest.mark.parametrize('text,status,source', [
    ('tôi bị tiểu đường type 1', 'type1', 'self_reported'), ('Tôi tiểu đường tuýp 2', 'type2', 'self_reported'),
    ('Tôi bị tiền tiểu đường', 'prediabetes', 'self_reported'),
    ('Tôi bị tiểu đường 10 năm rồi', 'type2', 'inferred'),          # không nói típ → chỉ là suy đoán
    ('nguy cơ tiểu đường của tôi thế nào?', 'unknown', None),        # nhắc tới bệnh ≠ đã mắc
    ('Tôi có bị tiểu đường không?', 'unknown', None), ('Người tiểu đường ăn chuối được không?', 'unknown', None),
])
def test_diabetes_status(text, status, source):
    f = facts(text)
    assert (f.diabetes_status, f.status_source) == (status, source)


def test_sex_only_from_explicit_statements():
    assert facts('Tôi 45 tuổi, nam').sex == 'male'
    assert facts('Giới tính: nữ').sex == 'female'
    assert facts('Tôi người Việt Nam, 45 tuổi').sex is None          # 'Nam' trong 'Việt Nam'
    assert facts('đã 5 năm, 45 tuổi').sex is None
    assert facts('anh ơi cho em hỏi').sex is None                      # xưng hô không phải giới tính


def test_glucose_after_timing_phrase():
    f = facts('Tôi bị tiểu đường type 2, sáng nay đo lúc đói 150')
    assert [(g.value, t) for g, t in zip(f.glucose, f.timings)] == [(150, 'fasting')]


def test_ambiguous_fpg_has_no_unit_for_models():
    assert facts('đường huyết lúc đói 45').risk_inputs()['fpg'] == {'value': 45, 'unit': None}


def P(msg):
    return facts(msg)


# ---- Bước 5: cách nói lộ ra khi đo Clinical Interview -------------------------------------------------------------
def test_age_forms():
    assert P('tôi 41t, nữ, cao 1m6').age == 41
    assert P('Tôi sinh năm 1975, là nam').age == date.today().year - 1975
    assert P('đường huyết sau ăn 2t là 150').age is None                   # "2t" = 2 tiếng


def test_sex_forms():
    assert P('tôi 41t, nữ, cao 1m6').sex == 'female'
    assert P('Mình nam, 1m72, 90kg').sex == 'male'
    assert P('Mẹ tôi 58 tuổi, BMI 26').sex == 'female'
    assert P('Tôi 45 tuổi, mẹ tôi bị tiểu đường').sex is None               # tiền sử gia đình, không phải người dùng
    assert P('Tôi sống ở Việt Nam').sex is None


def test_height_forms():
    assert P('cao 1m6').height_cm == 160 and P('cao 1 mét 58').height_cm == 158 and P('cao 1,7m').height_cm == 170


def test_status_not_inferred_from_worry_question_or_family():
    for m in ['Tôi có bị tiểu đường không, nữ 36 tuổi', 'toi co nguy co tieu duong ko, nam 50t',
              'dạo này hay lo mình bị tiểu đường', 'Vậy là em bị tiểu đường rồi phải không ạ?',
              'Tôi 45 tuổi, mẹ tôi bị tiểu đường']:
        assert P(m).diabetes_status == 'unknown', m
    assert P('Mình bị tiểu đường 6 năm, đường huyết 210').diabetes_status == 'type2'
    assert P('Bố em đang tiêm insulin, đo được 9.4 mmol/l').diabetes_status == 'type2'
    assert P('Em ko bị ĐTĐ').diabetes_status == 'no_diabetes'


def test_timing_forms():
    assert P('Ăn tối xong khoảng 2 tiếng em đo được 8,9 mmol/L').timings == ['post_meal_2h']
    assert P('tối trước khi đi ngủ đo được 9.4 mmol/l').timings == ['bedtime']
    assert P('FPG 95 mg/dL').timings == ['fasting']
    assert [g.value for g in P('đg huyết của t 185 có cao ko').glucose] == [185]   # "t" = tôi, không phải "type"

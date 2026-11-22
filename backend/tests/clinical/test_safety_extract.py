"""Trích số cho Safety Gate. Giá trị tham chiếu tính từ hệ số quy đổi (18,016 mg/dL mỗi mmol/L), không viết tay."""
import pytest

from backend.clinical.safety.extract import extract
from backend.clinical.safety.text import Text
from backend.clinical.tools.units import MGDL_PER_MMOLL, hba1c_mmolmol_to_percent


def ex(s):
    return extract(Text.of(s))


def glucose(s):
    return [(r.value, r.unit, r.certainty) for r in ex(s).glucose]


@pytest.mark.parametrize('text,value,unit', [
    ('đường huyết 2,8 mmol/L', 2.8, 'mmol/L'), ('duong huyet 48 mg/dl', 48, 'mg/dL'), ('Đo đường huyết 50mg/dl', 50, 'mg/dL'),
    ('đường máu 7.2 mmol', 7.2, 'mmol/L'), ('glucose 130 mg', 130, 'mg/dL')])
def test_stated_units(text, value, unit):
    assert glucose(text) == [(value, unit, 'stated')]


def test_mmol_converted_with_molar_factor():
    r = ex('đường huyết 2.9 mmol').glucose[0]
    assert r.mgdl == (pytest.approx(2.9 * MGDL_PER_MMOLL),)
    assert r.mgdl[0] < 54 < 3.0 * MGDL_PER_MMOLL        # 2,9 mmol/L là mức 2; 3,0 mmol/L (54,05) chưa phải


@pytest.mark.parametrize('text,certainty', [('đường huyết 160', 'certain'), ('đường huyết 15', 'likely'),
                                            ('duong huyet 45', 'ambiguous')])
def test_unit_inferred_when_missing(text, certainty):
    assert glucose(text)[0][2] == certainty


def test_ambiguous_keeps_both_interpretations():
    r = ex('đường huyết 45').glucose[0]
    assert r.mgdl == (45, pytest.approx(45 * MGDL_PER_MMOLL))


@pytest.mark.parametrize('text', [
    'Tôi bị tiểu đường 10 năm', 'tiểu đường type 2, 56 tuổi', 'tiêm 20 đơn vị insulin, đường huyết ổn',
    'đường huyết ổn, huyết áp 140 mmHg', 'đường huyết bình thường, nặng 45 kg', 'đường huyết lúc 7 giờ sáng ổn',
    'Tôi tiểu đường tuýp 1'])
def test_numbers_that_are_not_glucose(text):
    assert glucose(text) == []


def test_ketone_next_to_glucose_is_not_glucose():
    e = ex('ceton máu 3,5 mmol/L, đường 17')
    assert [v.value for v in e.of('ketone_blood_mmoll')] == [3.5]
    assert [r.value for r in e.glucose] == [17]


def test_ketone_without_unit_and_urine_plus():
    assert [v.value for v in ex('ceton mau 0.9 thi sao').of('ketone_blood_mmoll')] == [0.9]
    assert [v.value for v in ex('que thử ceton niệu 3+').of('ketone_urine_plus')] == [3]
    assert ex('ceton mau 0.9').glucose == []


def test_hba1c_percent_and_ifcc():
    assert [v.value for v in ex('HbA1c 6,8%').of('hba1c_pct')] == [6.8]
    v = ex('hba1c 53 mmol/mol').of('hba1c_pct')[0].value
    assert v == pytest.approx(hba1c_mmolmol_to_percent(53))


def test_meter_flags():
    assert ex('máy đo báo HI').glucose[0].mgdl == (600.0,)
    assert ex('máy hiện LO').glucose[0].mgdl[0] < 54


def test_fasting_detected():
    assert ex('đường huyết lúc đói 132 mg/dL').glucose[0].fasting
    assert not ex('đường huyết sau ăn 132 mg/dL').glucose[0].fasting


def test_threshold_questions_are_hypothetical_but_readings_are_not():
    assert ex('Đường huyết dưới 54 có nguy hiểm không?').glucose[0].hypothetical
    assert not ex('Đường huyết của tôi dưới 54').glucose[0].hypothetical
    assert not ex('Đường huyết 240, có nguy hiểm không?').glucose[0].hypothetical
    assert ex('Năm ngoái đường huyết tôi từng 40').glucose[0].hypothetical


def test_hours_and_other_measures_are_not_glucose():
    assert [r.value for r in ex('đường huyết sau ăn 2h là 8,5 mmol/L').glucose] == [8.5]
    assert ex('đo được huyết áp 140').glucose == []
    assert [r.value for r in ex('tối nay đo được 340').glucose] == [340]


def test_if_and_internet_questions_are_hypothetical():
    assert ex('đường lên 600 thì có nguy hiểm ko, đọc trên mạng thấy ghê').glucose[0].hypothetical
    assert ex('Nếu đường huyết 40 thì sao?').glucose[0].hypothetical

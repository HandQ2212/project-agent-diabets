"""Con số nào sau chữ "đường huyết" mới là đường huyết. Đọc nhầm số giờ thành 2 mmol/L từng làm hệ thống báo hạ đường huyết."""
import pytest

from backend.app.tools import parse_measurements, read_levels


@pytest.mark.parametrize('question', [
    'Đường huyết sau ăn 2 giờ bình thường là bao nhiêu?',
    'Đường huyết sau 2 giờ bao nhiêu là cao?',
    'Đường huyết đo 3 lần một ngày có nhiều quá không?',
    'Đường huyết cao 3 tháng nay rồi',
    'Đường huyết người típ 2 nên là bao nhiêu?',
    'Kiểm soát đường huyết bằng 3 cách nào?',
    'duong huyet sau an 2h bn la binh thuong',
    'Đường huyết 1 ngày nên đo mấy lần?',
])
def test_counts_are_not_sugar(question):
    m = parse_measurements(question)
    assert m.low is None and m.after_meal is None and 'glucose' not in m.values
    assert read_levels(question, m) is None


@pytest.mark.parametrize('question, low, after_meal, fasting', [
    ('Đường huyết sau ăn 2 tiếng của tôi là 165 mg/dL', None, 165, None),
    ('Đường huyết sau 2 giờ là 165', None, 165, None),
    ('Đường huyết lúc đói 7.2', None, None, 129.6),
    ('Đường huyết của tôi 3,2', 57.6, None, None),
    ('Đường huyết 3 có sao không', 54, None, None),
    ('Đường huyết 3 mmol/L', 54, None, None),
    ('Đường huyết lúc đói 118', None, None, 118),
])
def test_real_values_are_still_read(question, low, after_meal, fasting):
    m = parse_measurements(question)
    assert (m.low, m.after_meal, m.values.get('glucose')) == (pytest.approx(low) if low else None, after_meal, pytest.approx(fasting) if fasting else None)

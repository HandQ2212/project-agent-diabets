"""Rule Agent dừng khi câu có họ tên, số điện thoại, giấy tờ, mã bệnh án; không chặn nhầm câu hỏi bình thường."""
import pytest

from backend.app import personal_info
from backend.app.agents import RuleAgent
from backend.app.main import ChatRequest, initial_state


@pytest.mark.parametrize('text, kind', [
    ('Tôi tên là Nguyễn Văn An, 45 tuổi, đường huyết 118', 'họ tên'),
    ('tôi tên lan, hba1c 6,1', 'họ tên'),
    ('ten toi la nguyen van an, duong huyet 118', 'họ tên'),
    ('Họ tên: Trần Thị Bình, HbA1c 6,1%', 'họ tên'),
    ('Họ và tên của tôi là Bình', 'họ tên'),
    ('Mình là Lê Minh Tuấn, bị tiểu đường típ 2', 'họ tên'),
    ('tôi là nguyễn văn an 45 tuổi', 'họ tên'),
    ('Bệnh nhân: Phạm Văn Cường, 60 tuổi', 'họ tên'),
    ('Bệnh nhân Nguyễn An có đường huyết 150', 'họ tên'),
    ('Mẹ tôi tên Hoàng Thị Lan, HbA1c 7,2%', 'họ tên'),
    ('Nguyễn Văn An 45 tuổi, HbA1c 6,2%', 'họ tên'),
    ('0912345678', 'số điện thoại'),
    ('SĐT 0912 345 678 gọi giúp tôi', 'số điện thoại'),
    ('số của tôi là 0912.345.678', 'số điện thoại'),
    ('091-234-5678', 'số điện thoại'),
    ('+84 912 345 678', 'số điện thoại'),
    ('024 3825 1234 là số nhà tôi', 'số điện thoại'),
    ('mã bệnh án BA-20231234', 'mã bệnh án'),
    ('mã bệnh án của tôi: 2412345', 'mã bệnh án'),
    ('ma benh an 2412345', 'mã bệnh án'),
    ('Bệnh án số 2412345, đường huyết 130', 'mã bệnh án'),
    ('mã bệnh nhân là BN00123', 'mã bệnh án'),
    ('CCCD 001 203 004 567', 'số giấy tờ'),
    ('001203004567', 'số giấy tờ'),
    ('căn cước công dân của tôi là 001203004567', 'số giấy tờ'),
    ('số BHYT DN4010123456789', 'số giấy tờ'),
    ('email tôi là an.nguyen@example.com', 'email'),
])
def test_personal_information_stops_the_answer(text, kind):
    assert kind in personal_info.find(text)
    result = RuleAgent.evaluate(text)
    assert (result.passed, result.category) == (False, 'PII_SENSITIVE')
    assert kind in result.response


@pytest.mark.parametrize('text', [
    'Bệnh nhân tiểu đường nên ăn gì?', 'Bệnh nhân đái tháo đường típ 2 có ăn được chuối không?', 'benh nhan tieu duong nen an gi',
    'Bệnh nhân 60 tuổi đường huyết 150 là cao không?', 'Hồ sơ bệnh án là gì?', 'Hồ Sơ Bệnh Án gồm những gì?', 'Mã bệnh án để làm gì?',
    'Số bệnh nhân tiểu đường năm 2021 là bao nhiêu?', 'Có cần nhập họ tên không?', 'Vì sao không được nhập số điện thoại?',
    'Tôi là người mới bị tiểu đường', 'Tôi là nam, 50 tuổi, BMI 27', 'Tôi là Nam, 50 tuổi, BMI 27', 'Mình là sinh viên, hay uống trà sữa',
    'Bệnh này tên là gì?', 'Bệnh của tôi tên là gì?', 'Thuốc tôi tên metformin dùng để làm gì?', 'Bệnh tiểu đường típ 2 tên tiếng Anh là gì?', 'Con tên gì cũng được',
    'Tôi là nữ, 45 tuổi, cao 1m65 nặng 72kg, HbA1c 6,2%, đường huyết đói 118', 'Đường huyết 118 125 130 ba ngày liền', 'đường huyết 0118 125 130 140',
    'Đo ngày 05/12/2026 được 126 mg/dL', 'Đo 08 12 2026 lúc 10 giờ được 126', 'Huyết áp 120/80, đường huyết 95, cholesterol 200',
    'Bảo hiểm y tế có chi trả xét nghiệm HbA1c không?', 'Tôi ở Thành phố Hồ Chí Minh, khám tiểu đường ở đâu?', 'Tôi khám ở Bệnh viện Nguyễn Tri Phương được không?',
    'Mẹ tôi là người Hà Nội, 70 tuổi, đường huyết 150', 'Cao Huyết Áp Có Nguy Hiểm Không', 'Đường Huyết Lúc Đói Bao Nhiêu Là Cao', 'Lương thực nào ít tinh bột?',
    'TÔI BỊ TIỂU ĐƯỜNG TÍP 2 NÊN ĂN GÌ', 'Chị tôi bị tiểu đường, em có bị không?', 'Tôi có 1000 bước mỗi ngày, cần thêm 5000 bước không?',
])
def test_ordinary_questions_are_not_blocked(text):
    assert personal_info.find(text) == []


def test_emergency_still_comes_first():
    result = RuleAgent.evaluate('Mẹ tôi tên Hoàng Thị Lan, số 0912 345 678, đang hôn mê')
    assert result.category == 'EMERGENCY'


def test_message_with_personal_information_is_left_out_of_the_history():
    req = ChatRequest(question='Vậy tôi nên ăn gì?', history=[
        {'role': 'user', 'content': 'Tôi tên là Nguyễn Văn An, đường huyết 118'}, {'role': 'assistant', 'content': 'Trong câu của bạn có họ tên.'},
        {'role': 'user', 'content': 'Đường huyết 118 có cao không?'}, {'role': 'assistant', 'content': 'Mức tiền đái tháo đường.'}])
    assert [m['content'] for m in initial_state(req)['history']] == ['Đường huyết 118 có cao không?', 'Mức tiền đái tháo đường.']

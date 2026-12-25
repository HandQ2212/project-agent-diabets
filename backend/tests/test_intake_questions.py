"""Người dùng nhờ hệ thống hỏi bệnh: đưa ra danh sách câu hỏi thay vì đi tìm tài liệu."""
import pytest

from backend.app.agents import INTAKE, RuleAgent, conversational_reply
from backend.app.voice import Voice


@pytest.mark.parametrize('question', [
    'hãy đưa ra câu hỏi để tìm hiểu về bệnh lý của tôi',
    'Đặt câu hỏi cho tôi để biết tình trạng của tôi',
    'Bạn hãy hỏi tôi để tìm hiểu bệnh của tôi',
    'hay hoi toi vai cau ve suc khoe cua toi',
    'Hỏi tôi vài câu đi',
    'Bạn cần biết những gì về tôi?',
    'Bạn cần thêm thông tin gì từ tôi?',
    'Tôi cần cung cấp thông tin gì?',
    'Bạn đưa ra một số câu hỏi về sức khỏe của tôi được không?',
])
def test_asks_the_user_back(question):
    assert RuleAgent.evaluate(question).passed
    assert conversational_reply(question) == INTAKE


@pytest.mark.parametrize('question', [
    'Tôi nên đặt câu hỏi gì cho bác sĩ khi đi khám?',
    'Bạn cho tôi hỏi tôi có nên ăn xoài không?',
    'Cho em hỏi em bị tiền tiểu đường thì ăn gì?',
    'Cho tôi hỏi bệnh của tôi có chữa được không?',
    'Bạn cho mình hỏi mẹ mình bị tiểu đường ăn cơm được không',
    'Tôi cần làm xét nghiệm nào?',
    'Tôi nên ăn gì để giảm đường huyết?',
    'Béo bụng có làm tăng nguy cơ tiểu đường típ 2 không?',
    'Tôi 52 tuổi, hãy đưa ra câu hỏi về bệnh của tôi',
    'Tôi muốn hỏi bạn về bệnh của tôi',
    'Người tiểu đường cần theo dõi những chỉ số nào?',
    'Bệnh của tôi cần kiêng những gì?',
])
def test_ordinary_questions_are_not_taken(question):
    assert conversational_reply(question) is None


def test_intake_is_safe_to_send():
    assert INTAKE.count('\n') >= 6
    assert RuleAgent.evaluate(INTAKE.split('“')[1].split('”')[0]).passed      # câu ví dụ gửi lại được


def test_clause_with_lost_type_number_is_cut():
    voice = Voice('bệnh lý của tôi')
    said = voice.speak('Người đái tháo đường típ 2 nên khám mắt khi được chẩn đoán, còn típ từng 5 năm kể từ khi khởi phát.')
    assert said == 'Người đái tháo đường típ 2 nên khám mắt khi được chẩn đoán.'
    assert voice.speak('Típ từ 5 năm sau chẩn đoán thì khám mắt.') == ''


@pytest.mark.parametrize('sentence', [
    'Người típ 2 khám ngay khi được chẩn đoán, còn típ 1 sau 5 năm.',
    'Có hai típ thường gặp.',
])
def test_complete_types_are_kept(sentence):
    assert Voice('khám mắt khi nào').speak(sentence) == sentence


@pytest.mark.parametrize('question, before, known', [
    ('Tôi 52 tuổi, cao 1m60, nặng 68 kg, đường huyết lúc đói 118 mg/dL, hay khát nước, mẹ tôi bị tiểu đường', '', False),
    ('52 tuổi, đường huyết lúc đói 118 mg/dL, mẹ bị tiểu đường', '', False),
    ('Mẹ tôi bị tiểu đường, tôi 40 tuổi, HbA1c 6,1% có sao không?', '', False),
    ('Bà ngoại tôi bị tiểu đường, HbA1c của tôi 6,1% có sao không?', '', False),
    ('Em trai tôi bị tiểu đường, tôi xét nghiệm đường huyết lúc đói 110 mg/dL', '', False),
    ('Bố em đang điều trị tiểu đường, em 30 tuổi đường huyết 105 mg/dL', '', False),
    ('Đường huyết lúc đói của tôi 118 mg/dL thì sao?', 'Mẹ tôi bị tiểu đường thì tôi có dễ bị không?', False),
    # người mắc bệnh đúng là người có số đo
    ('Mẹ tôi bị tiểu đường, đường huyết lúc đói 150 mg/dL có cao không?', '', True),
    ('Mẹ em 60 tuổi, mẹ bị tiểu đường 5 năm rồi, đường huyết lúc đói 150', '', True),
    ('Đường huyết lúc đói 150 mg/dL, mẹ tôi bị tiểu đường 5 năm rồi', '', True),
    ('Tôi 52 tuổi, bị tiểu đường 5 năm. Tôi bị tiểu đường, HbA1c 7,5%', '', True),
    ('Tôi 60 tuổi, tôi bị tiểu đường, mẹ tôi cũng bị tiểu đường, HbA1c 7,5%', '', True),
    ('Đường huyết lúc đói 150 mg/dL có cao không?', 'Mẹ tôi bị tiểu đường 5 năm rồi', True),
])
def test_relatives_disease_is_not_the_askers(question, before, known):
    from backend.app import tools
    assert (tools.known_patient(question, before) or tools.known_patient(before, question)) is known


def test_own_reading_uses_diagnostic_levels_when_mother_is_the_patient():
    from backend.app import tools
    q = 'Tôi 52 tuổi, đường huyết lúc đói 118 mg/dL, mẹ tôi bị tiểu đường'
    assert 'tiền đái tháo đường' in tools.read_levels(q, tools.parse_measurements(q)).text

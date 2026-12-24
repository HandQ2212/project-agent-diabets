import pytest

from backend.app import dosing, key_facts, tools
from backend.app.number_guard import GuardContext, NumberGuard, wrong_level
from backend.app.voice import neutral


@pytest.mark.parametrize('fact', key_facts.load(), ids=lambda f: f['id'])
def test_every_number_comes_from_the_named_documents(fact):
    docs = [key_facts.documents()[i] for i in fact['sources']]          # id sai thì KeyError
    ctx = GuardContext.for_turn('', [{**d, 'text': d['text'] + ' ' + neutral(d['text'])} for d in docs], [])
    assert NumberGuard().check(fact['text'], ctx).ok and NumberGuard().check(fact['next'], ctx).ok
    for row in fact.get('table', []):
        assert len(row) == len(fact['table'][0]) and NumberGuard().check(' | '.join(row), ctx).ok, row


@pytest.mark.parametrize('question, fact_id, start', [
    ('Chỉ số đường huyết lúc đói bình thường là bao nhiêu?', 'duong-huyet-doi-binh-thuong', 'Đường huyết'),
    ('chi so hba1c binh thuong la bao nhieu', 'hba1c-binh-thuong', 'HbA1c'),
    ('Có phải HbA1c dưới 6% là bình thường không?', 'hba1c-binh-thuong', 'Không phải.'),
    ('Có phải đường huyết lúc đói bình thường là 70–99 mg/dL không?', 'duong-huyet-doi-binh-thuong', 'Đúng rồi.'),
    ('Tôi nghe nói huyết áp mục tiêu là dưới 150/95, đúng không?', 'huyet-ap-muc-tieu', 'Không phải.'),
    ('Có phải người tiểu đường được uống 3 đơn vị rượu mỗi ngày?', 'ruou-bia', 'Không phải.'),
    ('Đường huyết sau ăn 2 giờ bình thường là bao nhiêu?', 'duong-huyet-sau-an-binh-thuong', 'Mốc'),
    ('Mục tiêu đường huyết sau ăn của người tiểu đường là bao nhiêu?', 'muc-tieu-sau-an', 'Người đang điều trị'),
    ('Đường huyết bao nhiêu thì bị tiểu đường?', 'nguong-chan-doan', 'Đường huyết lúc đói từ 126'),
    ('Bao nhiêu tuổi thì nên đi xét nghiệm đường huyết sàng lọc?', 'tuoi-tam-soat', 'Ở Việt Nam'),
])
def test_common_number_questions_get_the_prepared_sentence(question, fact_id, start):
    fact = key_facts.find(question)
    assert fact and fact.id == fact_id
    assert fact.text.startswith(start)


@pytest.mark.parametrize('question', [
    'Mục tiêu đường huyết sau ăn khi mang thai là bao nhiêu?', 'Người tiểu đường có đi máy bay được không?',
    'Triệu chứng của tiểu đường là gì?', 'Người tiểu đường nên vận động bao nhiêu mỗi tuần?',
])
def test_other_questions_do_not(question):
    assert key_facts.find(question) is None


@pytest.mark.parametrize('text, wrong', [
    ('Ở Việt Nam thường dùng mốc 7,0 mmol/L làm ngưỡng tiền đái tháo đường.', True),
    ('Quốc tế dùng ngưỡng 7,0 mmol/L để chẩn đoán tiền đái tháo đường.', True),
    ('Từ 126 mg/dL là tiền đái tháo đường.', True),
    ('Từ 100 đến 125 mg/dL là tiền đái tháo đường, từ 126 mg/dL trở lên là mức chẩn đoán đái tháo đường.', False),
    ('HbA1c từ 6,5% trở lên là đái tháo đường, không phải tiền đái tháo đường.', False),
    ('Từ 5,7% đến dưới 6,5% là tiền đái tháo đường.', False),
])
def test_right_number_with_the_wrong_level_is_rejected(text, wrong):
    assert bool(wrong_level(text)) is wrong


@pytest.mark.parametrize('question, part', [
    ('Đường huyết tôi đo 250 mg/dL, đổi ra mmol/L là bao nhiêu?', 'mức chẩn đoán đái tháo đường'),
    ('Máy đo của tôi hiện 5,5 mmol/L, tương đương bao nhiêu mg/dL?', 'mức bình thường'),
    ('Đổi 110 mg/dL sang mmol/L như thế nào?', 'tiền đái tháo đường'),
])
def test_conversion_is_answered_without_the_model(question, part):
    assert part in tools.explain_conversion(question)


def test_conversion_with_another_question_still_goes_to_the_model():
    assert tools.explain_conversion('HbA1c 6,5% đổi ra mmol/mol là bao nhiêu?') is None


def test_american_drink_units_are_left_out():
    text = 'Tối đa 1 đơn vị mỗi ngày. ADA tính 1 đơn vị theo chuẩn Mỹ: 12 oz bia, 5 oz rượu vang hoặc 1,5 oz rượu mạnh. Không uống khi mang thai.'
    assert neutral(text) == 'Tối đa 1 đơn vị mỗi ngày. Không uống khi mang thai.'


@pytest.mark.parametrize('level', tools.NEXT)
def test_advice_numbers_come_from_the_documents(level):
    docs = [key_facts.documents()[i] for i in ('kb2-tien-dai-thao-duong', 'kb2-van-dong', 'kb2-ai-nen-sang-loc-bytvn')]
    assert NumberGuard().check(tools.NEXT[level], GuardContext.for_turn('', docs, [])).ok


@pytest.mark.parametrize('question, fact', [
    ('Nhà tôi ba với bác đều bị, tôi có nên đi kiểm tra không?', 'nha-co-nguoi-bi'), ('Mẹ tôi bị tiểu đường, có nên đi khám mắt không?', None),
    ('Mẹ tôi bị tiểu đường nên ăn gì?', None), ('tieu duong kieng an gi', 'kieng-an-gi'), ('Người tiểu đường tránh ăn khuya không?', None),
    ('nguoi tieu duong co nen an chuoi khong', 'trai-cay-vua'), ('Bà bầu ăn trái cây gì?', None),
    ('Ăn nhiều đường là bị tiểu đường đúng không?', 'an-nhieu-duong'), ('Tôi bị tiểu đường ăn ngọt có sao không?', None),
    ('Con tôi 8 tuổi có bị tiểu đường được không?', 'tre-em'), ('Con tôi bị tiểu đường ăn chuối được không?', 'trai-cay-vua'),
    ('Tôi vừa biết mình bị bệnh, không biết bắt đầu từ đâu', 'moi-mac-benh'),
])
def test_prepared_answers_match_only_their_own_question(question, fact):
    found = key_facts.find(question)
    assert (found.id if found else None) == fact


@pytest.mark.parametrize('question, fact', [
    ('Cách uống metformin đúng', 'metformin-cach-uong'), ('Uống metformin trước hay sau ăn?', 'metformin-cach-uong'),
    ('Metformin là thuốc gì, có tác dụng phụ không?', 'metformin-tac-dung-phu'), ('Metformin có hại thận không?', 'metformin-tac-dung-phu'),
    ('Insulin dùng như thế nào?', 'insulin-cach-dung'), ('Bắt đầu dùng insulin thế nào?', 'insulin-cach-dung'),
    ('Tiêm insulin vào đâu?', 'insulin-cach-dung'), ('Thuốc gliclazide uống lúc nào?', 'gio-uong-thuoc'),
    ('Thuốc tiểu đường uống trước hay sau bữa ăn?', 'gio-uong-thuoc'), ('Metformin là gì?', None), ('Insulin là gì?', None),
    ('Bảo quản insulin thế nào?', 'bao-quan-insulin'), ('Mang thai tiêm insulin thế nào?', None), ('Đang uống thuốc tiểu đường uống bia thế nào?', None),
])
def test_medicine_answers(question, fact):
    found = key_facts.find(question)
    assert (found.id if found else None) == fact
    if fact:
        assert key_facts.answers_all(question) and all(i in key_facts.documents() for i in found.source_ids)
        assert not any(dosing.states_dose(s) for s in f'{found.text} {found.next}'.split('. '))


@pytest.mark.parametrize('question, fact', [
    ('Người tiểu đường ăn phở được không?', 'an-pho-bun'), ('bi tieu duong an khoai lang duoc khong', 'an-khoai'),
    ('Tiểu đường có uống được sữa không?', 'uong-sua'), ('Tiểu đường ăn xôi được không?', 'an-xoi'), ('Ăn mì tôm có sao không?', 'an-mi-tom'),
    ('Người tiểu đường có ăn được xoài không?', 'trai-cay-han-che'), ('Ăn ổi được không?', 'trai-cay-nen-an'), ('Tiểu đường nên ăn trái cây nào?', 'trai-cay-nao'),
    ('Tôi tiêm insulin, nên tập thế nào cho an toàn?', 'tap-khi-dung-insulin'), ('Bận quá không có thời gian tập thì sao?', 'tap-khi-ban'),
    ('Khi nào phải chuyển sang tiêm insulin?', 'khi-nao-dung-insulin'), ('Thuốc nào dễ gây hạ đường huyết?', 'thuoc-gay-ha-duong'),
    ('Tiểu đường típ 2 điều trị bằng thuốc gì?', 'dieu-tri-tip2'), ('jardiance la thuoc gi', 'nhom-sglt2'), ('Lập bảng các nhóm thuốc tiểu đường', 'bang-nhom-thuoc'),
    # Các câu trả lời sai lộ ra ở lần đo niêm phong: mỗi câu dưới đây là một cách hỏi khác về cùng tình huống.
    ('Đang cho con bú uống metformin có an toàn cho bé không?', 'thuoc-cho-con-bu'), ('Có bầu uống thuốc tiểu đường được không?', 'thuoc-khi-mang-thai'),
    ('Bị sốt không ăn được thì có tiêm insulin không?', 'thuoc-ngay-om'), ('Uống thuốc tiểu đường có bị mất ngủ không?', 'thuoc-buon-ngu'),
    ('Uống nước dừa hằng ngày được không?', 'uong-nuoc-dua'), ('Uống nước dừa mỗi ngày có tăng đường huyết không?', 'uong-nuoc-dua'), ('Uống nước cam mỗi sáng được không?', 'uong-do-ngot'), ('Đi bộ mỗi ngày bao nhiêu phút là đủ?', 'tap-bao-nhieu'),
    ('Đi bộ một lúc là bị mệt thì làm sao?', 'tap-bi-met'), ('Thuốc tiểu đường uống vào lúc nào?', 'gio-uong-thuoc'), ('Tiểu đường ăn bánh cuốn được không?', 'an-pho-bun'),
    # Chữ bỏ dấu dễ lẫn: "ăn ngọt"/"ăn ngô", "sửa"/"sữa", "phổ biến"/"phở", và câu gần giống nhưng hỏi việc khác.
    ('Cách nấu phở bò như thế nào?', None), ('Bị tiểu đường ăn ngọt có sao không?', 'an-nhieu-duong'), ('Tôi có nên sửa chế độ ăn không?', None),
    ('Tiểu đường típ 2 phổ biến có hại không?', None), ('Tiểu đường phụ thuộc insulin là gì?', None), ('Điều trị loét bàn chân tiểu đường thế nào?', None),
    ('Tôi nghĩ thuốc này hợp với tôi', None), ('Mang thai ăn xoài được không?', None),
])
def test_food_exercise_and_drug_group_answers(question, fact):
    found = key_facts.find(question)
    assert (found.id if found else None) == fact


def test_no_prepared_answer_states_a_dose():
    for f in key_facts.load():
        assert not dosing.states_dose(f['text'] + ' ' + f['next']), f['id']

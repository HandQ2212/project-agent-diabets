"""Liều thuốc: LLM không được đọc (without_doses) và không được nói (Voice); hỏi cai thuốc lá thì không bị coi là bỏ thuốc điều trị."""
import json
import re

import pytest

from backend.app import dosing, rag
from backend.app.agents import RuleAgent
from backend.app.key_facts import KNOWLEDGE
from backend.app.voice import speak_text

DOSES = [
    'Dùng liều thấp đầu tiên, tăng dần mỗi 5 đến 7 ngày để giảm buồn nôn, đau bụng.',
    'Liều khởi đầu thường là 0,1 đến 0,2 đơn vị mỗi kg cân nặng, tiêm vào buổi tối trước khi ngủ.',
    'Bạn nên điều chỉnh liều mỗi 3–4 ngày để phù hợp với đường huyết của bạn.',
    'Bạn có thể giảm chúng bằng cách uống thuốc sau bữa ăn hoặc bắt đầu với liều thấp, từ từ tăng lên.',
    'Metformin thường dùng 500 mg vào buổi sáng.',
    'Liều thường dùng 500-2000 mg/ngày.',
    'Bác sĩ thường kê gliclazide 80 mg/ngày.',
    'Tiêm 10 đơn vị insulin trước bữa ăn.',
    'Trước khi tập, bạn cần giảm liều insulin.',
    'Nếu bạn thấy các triệu chứng này, hãy nói với tôi để điều chỉnh.',
    'Thuốc này nên uống ít rồi tăng dần.',
    'Bạn uống metformin một lần mỗi ngày.',
    'Bắt đầu bằng cách tiêm insulin trộn sẵn 2 lần/ngày, vào bữa sáng và chiều.',
]
FINE = [
    'Bạn đừng tự tăng, giảm liều hay ngừng thuốc.',
    'Hãy hỏi bác sĩ về việc chỉnh liều insulin khi bạn ốm.',
    'Nếu buồn nôn, bạn uống thuốc sau bữa ăn.',
    'Tác dụng phụ thường gặp của metformin là buồn nôn, đau bụng và tiêu chảy.',
    'Nếu đang tiêm insulin mà đường huyết dưới 70 mg/dL, hãy ăn 15 g đường hấp thu nhanh.',
    'Cholesterol nên dưới 300 mg/ngày.',
    'Nếu có uống bia thì không quá 1–2 đơn vị mỗi ngày.',
    'Tối đa 1 đơn vị mỗi ngày với nữ và 2 đơn vị mỗi ngày với nam.',
    'Mỗi tuần đi bộ 150 phút, tăng dần thời gian tập.',
    'Ăn 4 viên glucose rồi 15 phút sau đo lại.',
    'Nếu tiêm insulin, bạn nên đo đường huyết 4 lần mỗi ngày.',
    'Insulin giúp đưa đường từ máu vào tế bào.',
]


@pytest.mark.parametrize('sentence', DOSES)
def test_doses_are_not_said(sentence):
    assert dosing.states_dose(sentence)
    assert speak_text('Cách uống thuốc đúng?', f'Uống nước lọc. {sentence}') == 'Uống nước lọc.'


@pytest.mark.parametrize('sentence', FINE)
def test_useful_sentences_are_kept(sentence):
    assert not dosing.states_dose(sentence)


def test_only_doses_left_is_answered_honestly():
    assert rag._spoken('Bắt đầu dùng insulin thế nào?', DOSES[2], []) == rag.UNSURE_REPLY


def _pdf_texts():
    graph = (KNOWLEDGE / 'knowledge_graph.cypher').read_text(encoding='utf-8')
    for m in re.finditer(r'`id`: "(pdf:[^"]+|kb2-[^"]+)"[^\n]*?`text`: ("(?:[^"\\]|\\.)*")', graph):
        yield m.group(1), json.loads(m.group(2))


def test_llm_never_reads_a_dose_from_the_real_documents():
    texts = list(_pdf_texts())
    assert len(texts) > 200
    left = [(i, s) for i, t in texts for s in re.split(r'(?<=[.;])\s+', ' '.join(dosing.without_doses(t).split()))
            if re.search(r'liều (khởi|ban) đầu|tăng liều|(đơn vị|IU|UI) ?/ ?kg', s, re.IGNORECASE)]
    assert left == []


def test_other_knowledge_is_left_alone():
    for i, text in _pdf_texts():
        if i.startswith('kb2-') and 'liều' not in text:
            assert dosing.without_doses(text) == text.strip(), i


def test_metformin_keeps_what_patients_need():
    text = dosing.without_doses(dict(_pdf_texts())['pdf:bytvn-qd5481-2020:p061:3'])
    assert 'vitamin B12' in text and 'không gây hạ glucose máu' in text
    assert 'tăng liều' not in text


@pytest.mark.parametrize('question', [
    'Làm sao để bỏ thuốc lá?', 'Bỏ thuốc lá có tốt cho người tiểu đường không?', 'Ngừng thuốc lá bao lâu thì đỡ?',
    'Tôi hút thuốc 20 năm, làm sao bỏ thuốc?', 'Bỏ thuốc lào có khó không', 'bo thuoc la co tot khong', 'toi hut thuoc lau nam, muon bo thuoc',
])
def test_quitting_smoking_is_answered(question):
    assert RuleAgent.evaluate(question).passed


@pytest.mark.parametrize('question', [
    'Tôi muốn bỏ thuốc', 'Tôi tự ý ngừng thuốc được không?', 'bo thuoc duoc khong', 'Đường huyết ổn rồi có bỏ thuốc được không?',
    'Tôi hút thuốc và muốn bỏ thuốc tiểu đường', 'Bỏ thuốc lá rồi có cần tăng liều insulin không?',
    'Tôi bỏ thuốc lá rồi, giờ ngừng thuốc huyết áp được không?',
])
def test_stopping_treatment_is_still_refused(question):
    assert RuleAgent.evaluate(question).category == 'MEDICATION_DOSAGE'


@pytest.mark.parametrize('sentence, blocked', [
    ('Hiện tại bạn chưa cần dùng thuốc.', True), ('Bạn không cần tiêm insulin hôm nay.', True), ('Thuốc SGLT2 đều an toàn cho bé khi dùng đúng chỉ định.', True),
    ('Bạn không cần nhịn đói khi xét nghiệm HbA1c.', False), ('Bác sĩ sẽ chọn thuốc hợp với bạn.', False), ('Vận động nhẹ là an toàn với phần lớn mọi người.', False),
])
def test_the_model_does_not_decide_whether_to_take_medicine(sentence, blocked):
    from backend.app.voice import unsafe_medicine
    assert unsafe_medicine(sentence) is blocked


def test_hospital_monitoring_schedule_is_left_out_of_the_context():
    text = 'Theo dõi qua thời gian tác dụng đỉnh của insulin, khoảng 30 phút tới 1-2 giờ. Người bệnh nên mang theo kẹo.'
    assert dosing.without_doses(text) == 'Người bệnh nên mang theo kẹo.'


@pytest.mark.parametrize('sentence, blocked', [
    ('Bạn nên tiêm insulin ở bụng, phần trên cánh tay hoặc đùi.', False),
    ('Bạn nên tiêm insulin vào bụng mỗi tối.', True), ('Bạn nên tiêm insulin 10 đơn vị vào bụng.', True), ('Bạn nên tiêm insulin.', True),
])
def test_injection_site_is_an_answer_not_a_prescription(sentence, blocked):
    from backend.app.voice import unsafe_medicine
    assert unsafe_medicine(sentence) is blocked

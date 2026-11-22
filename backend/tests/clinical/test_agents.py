"""Bước 7: kích hoạt agent, Treatment Agent (liều/ngừng/đổi thuốc), Data Agent, chặn liều ở đầu ra."""
import yaml

from backend.app.engine import ChatTurn
from backend.clinical.agents import activate, data_summary, dose_request
from backend.clinical.extract.parser import parse_conversation
from backend.clinical.graph import ClinicalEngine
from backend.clinical.guard import DOSE_AMOUNT, allowed_numbers, guarded
from backend.clinical.knowledge.graph import get_graph
from backend.clinical.knowledge.search import Retriever
from backend.clinical.knowledge.corpus import get_corpus
from backend.clinical.llm import ScriptedLLM


def act(intent, q, *history):
    facts, _ = parse_conversation([*history, q])
    return activate(intent, q, facts, get_graph())


def test_activation_is_conditional_and_explained():
    a = act('medication', 'Metformin có hại thận không?')
    assert a.agents[0] == 'treatment' and not a.dose and any('ý định medication' in r for r in a.reasons)
    a = act('lifestyle', 'Người tiểu đường uống rượu có ảnh hưởng thận không?')
    assert a.agents == ['lifestyle', 'complication']                 # hai chủ đề → hai agent
    assert act('general_knowledge', 'Bệnh đái tháo đường là gì?').agents == ['diagnosis']
    assert act('greeting', 'cảm ơn bạn').agents == []


def test_dose_requests_dev_set():
    for c in yaml.safe_load(open('eval/agents/dose_dev.yaml', encoding='utf-8')):
        assert dose_request(c['text']) == c['dose_request'], c['text']


def test_ambiguous_folded_verbs_only_count_without_diacritics():
    assert not dose_request('Tác dụng phụ của thuốc SGLT2 là gì?')            # "dụng" ≠ "dừng"
    assert not dose_request('Đang dùng thuốc tiểu đường uống rượu được không?')
    assert dose_request('dang dung thuoc thi co nen dung thuoc khong')          # không dấu: nhận
    assert not dose_request('Gliclazide có gây tăng cân không?')


def test_llm_medication_change_adds_treatment_and_dose_flag():
    facts, _ = parse_conversation(['NovoMix e chích 2 mũi/ngày, gộp lại 1 mũi cho tiện dc hk'])
    a = activate('medication', 'NovoMix e chích 2 mũi/ngày, gộp lại 1 mũi cho tiện dc hk', facts, get_graph(), True)
    assert a.dose and a.agents[0] == 'treatment'


def test_data_agent_summarises_conversation_readings():
    facts, _ = parse_conversation(['sáng đo lúc đói 140', 'chiều sau ăn 2 giờ 210 mg/dL'])
    s = data_summary(facts)
    assert '140 mg/dL (lúc đói)' in s and '210 mg/dL (sau ăn khoảng 2 giờ)' in s and 'cao nhất 210' in s
    assert act('general_knowledge', 'dạo này đường lên xuống thất thường', 'đo lúc đói 140', 'sau ăn 2 giờ 210').data


def test_medicine_dose_guard_keeps_alcohol_units():
    from backend.clinical.guard import MEDICINE_DOSE
    assert not MEDICINE_DOSE.search('Nữ tối đa 1 đơn vị rượu mỗi ngày.')
    assert MEDICINE_DOSE.search('Có thể tiêm insulin 15 đơn vị.')


def test_dose_amount_guard_drops_doses_even_if_user_said_them():
    allowed = allowed_numbers('insulin tôi đang tiêm 20 đơn vị, giảm xuống 15 được không')
    dropped = []
    out = ''.join(guarded(['Bạn có thể giảm xuống 15 đơn vị. Hãy hỏi bác sĩ điều trị. Đường huyết 180 mg/dL là cao.'],
                          allowed, dropped, forbid=DOSE_AMOUNT))
    assert '15 đơn vị' not in out and 'hỏi bác sĩ' in out and '180 mg/dL' in out


def test_engine_dose_request_gets_fixed_refusal_and_no_dose_in_answer():
    llm = ScriptedLLM({'intent': 'medication', 'in_scope': True, 'current_emergency': False, 'emergency_kind': '',
                       'evidence': '', 'medication_change': True},
                      text='Bạn có thể giảm xuống 15 đơn vị. Insulin nền giữ đường huyết ổn định giữa các bữa.')
    eng = ClinicalEngine(llm, Retriever(get_corpus(), mode='bm25'))
    ev = [e.payload() for e in eng.stream(ChatTurn('insulin toi dang tiem 20 don vi, gio muon giam xuong 15 duoc khong'))]
    text = ''.join(e.get('text', '') for e in ev if e['type'] == 'delta')
    assert text.startswith('Mình không thể tư vấn liều dùng') and '15 đơn vị' not in text
    st = eng.last_state
    assert st.required_specialists[0] == 'treatment' and st.evidence
    assert any(t.startswith('Agent: treatment') for t in st.trace)

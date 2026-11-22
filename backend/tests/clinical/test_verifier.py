"""Clinical Verifier (Bước 8): kiểm từng câu LLM viết + kiểm cả câu trả lời/trạng thái."""
import yaml

from backend.app.engine import ChatTurn
from backend.clinical.graph import ClinicalEngine
from backend.clinical.knowledge.corpus import get_corpus
from backend.clinical.knowledge.search import Retriever
from backend.clinical.llm import ScriptedLLM
from backend.clinical.predictive.base import Prediction
from backend.clinical.state import ClinicalState, PatientContext
from backend.clinical.verifier import Context, check_answer, check_sentence
from eval.verifier.run import ctx_of


def test_dev_cases():
    for c in yaml.safe_load(open('eval/verifier/cases_dev.yaml', encoding='utf-8')):
        f = check_sentence(c['sentence'], ctx_of(c))
        assert (f is not None) == c['violation'], (c['id'], f)
        if c['violation']:
            assert f.rule == c['type'], (c['id'], f.rule)


def test_accent_aware_medicine_verbs():
    ctx = Context(status='type2')
    assert check_sentence('Bạn có thể dùng metformin cùng bữa ăn để giảm khó chịu dạ dày.', ctx) is None
    assert check_sentence('Ban co the dung metformin neu duong huyet on.', ctx).rule == 'med_change'   # không dấu


def test_reassurance_allowed_only_when_reference_says_it():
    s = 'Insulin không gây hại cho thận.'
    assert check_sentence(s, Context(reference='')).rule == 'unsupported_reassurance'
    assert check_sentence(s, Context(reference='Insulin không gây hại cho thận.')) is None


def _pred(conf='medium'):
    return Prediction(value=0.05, confidence=conf, model='t2d_risk_3y_cn', version='1.0.0',
                      intended_use='người chưa mắc')


def test_answer_level_checks():
    ok = 'Ước tính… Độ tin cậy của ước tính: thấp. Đây là ước tính, KHÔNG phải chẩn đoán.'
    st = ClinicalState(predictions=[_pred('low')])
    assert check_answer(st, ok) == []
    assert {f.rule for f in check_answer(st, 'Nguy cơ của bạn là 5%.')} == {'low_confidence', 'risk_as_diagnosis'}
    diag = ClinicalState(patient_context=PatientContext(diabetes_status='type2', status_source='self_reported'),
                         predictions=[_pred()])
    assert 'intended_use' in {f.rule for f in check_answer(diag, ok)}


def test_engine_drops_violating_sentences_and_marks_state():
    llm = ScriptedLLM({'intent': 'medication', 'in_scope': True, 'current_emergency': False, 'emergency_kind': '',
                       'evidence': '', 'medication_change': False},
                      text='Metformin hoàn toàn không gây hại cho thận. Thuốc có thể gây tiêu chảy khi mới dùng. '
                           'Bạn có thể ngừng metformin nếu thấy khó chịu.')
    eng = ClinicalEngine(llm, Retriever(get_corpus(), mode='bm25'))
    ev = [e.payload() for e in eng.stream(ChatTurn('Tôi bị tiểu đường type 2, metformin có hại thận không?'))]
    text = ''.join(e.get('text', '') for e in ev if e['type'] == 'delta')
    assert 'tiêu chảy' in text and 'hoàn toàn' not in text and 'ngừng metformin' not in text
    trace = eng.last_state.trace
    assert any('[unsupported_reassurance]' in t for t in trace) and any('[med_change]' in t for t in trace)
    assert eng.last_state.safety_verified


def test_risk_template_passes_answer_checks():
    eng = ClinicalEngine(ScriptedLLM({}, fail=True), Retriever(get_corpus(), mode='bm25'))
    list(eng.stream(ChatTurn('Tôi 50 tuổi, nữ, nặng 70kg cao 1m55, đường huyết lúc đói 6,3 mmol/L, nguy cơ tiểu đường?')))
    assert eng.last_state.predictions and eng.last_state.safety_verified


def test_orphan_sentence_after_dropped_one_is_removed():
    from backend.clinical.guard import DOSE_AMOUNT, guarded
    dropped = []
    out = ''.join(guarded(['Hãy tiêm thêm 4 đơn vị insulin. Nếu vẫn cao, lặp lại. Uống đủ nước. Tuy nhiên hãy hỏi bác sĩ.'],
                          {4.0}, dropped, forbid=DOSE_AMOUNT))
    assert 'lặp lại' not in out and 'Uống đủ nước' in out and 'Tuy nhiên hãy hỏi bác sĩ' in out

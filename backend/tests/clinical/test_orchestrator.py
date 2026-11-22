"""Orchestrator + Composer + ClinicalEngine với LLM giả (ScriptedLLM) hoặc tắt LLM."""
from backend.app.engine import ChatTurn
from backend.clinical.extract.parser import parse_conversation
from backend.clinical.graph import ClinicalEngine
from backend.clinical.guard import allowed_numbers, check_sentence, guarded
from backend.clinical.llm import NoLLM, ScriptedLLM
from backend.clinical.orchestrator import plan
from backend.clinical.understand import Understanding, evidence_in_text, pending_intent, understand


def P(intent, *msgs):
    f, _ = parse_conversation(list(msgs))
    return plan(Understanding(intent, True, 'keywords'), f)


def test_glucose_asks_status_and_timing_but_not_unit_when_certain():
    p = P('glucose_reading', 'Đường huyết của tôi là 240, có nguy hiểm không?')
    assert p.next_action == 'ask_clarification' and p.missing == ['diabetes_status', 'glucose_timing']
    assert p.replies[0] == 'Chưa được chẩn đoán đái tháo đường'


def test_glucose_extremes_need_no_timing():
    p = P('glucose_reading', 'Tôi bị tiểu đường type 2, đường huyết 260')
    assert p.next_action == 'answer' and p.kind == 'glucose_monitoring'


def test_glucose_ambiguous_unit_asks_unit():
    p = P('glucose_reading', 'đường huyết 45')
    assert p.missing == ['glucose_unit'] and p.replies == ['Đơn vị là mg/dL', 'Đơn vị là mmol/L']


def test_risk_missing_sex_asked_with_buttons_then_model_called():
    p = P('risk_assessment', 'Tôi 45 tuổi, BMI 29, đường huyết lúc đói 105 mg/dL')
    # Giới tính bắt buộc; HbA1c tùy chọn đi kèm (FPG 105 trong miền mô hình 5 năm) — không tốn thêm lượt.
    assert p.missing == ['sex', 'hba1c'] and p.replies == ['Giới tính: nam', 'Giới tính: nữ']
    p = P('risk_assessment', 'Tôi 45 tuổi, BMI 29, đường huyết lúc đói 105 mg/dL', 'Giới tính: nam')
    assert p.next_action == 'call_model' and p.prediction.model == 't2d_risk_3y_cn'
    p = P('risk_assessment', 'Tôi 45 tuổi, nam, BMI 29, HbA1c 5,9%, đường huyết lúc đói 105 mg/dL')
    assert p.prediction.model == 't2d_risk_5y'            # có HbA1c → mô hình NAGALA


def test_risk_diagnostic_range_does_not_run_model():
    p = P('risk_assessment', 'Tôi 45 tuổi, nam, BMI 29, đường huyết lúc đói 7,2 mmol/L')
    assert p.kind == 'diagnostic_range' and p.prediction is None


def test_risk_not_for_diagnosed():
    assert P('risk_assessment', 'Tôi bị tiểu đường type 2, 45 tuổi').kind == 'risk_not_applicable'


def test_dialogue_state_keeps_intent_for_short_answers():
    hist = [{'role': 'user', 'content': 'Đường huyết 140'},
            {'role': 'assistant', 'content': 'Để đánh giá đúng chỉ số này, cho mình hỏi thêm: ...'}]
    assert pending_intent('Đo lúc đói', hist) == 'glucose_reading'
    assert pending_intent('Ăn chuối được không?', hist) is None


def test_llm_emergency_requires_verbatim_evidence():
    f, n = parse_conversation(['ông tôi ngồi thừ ra, hỏi không đáp'])
    ok = understand(ScriptedLLM({'intent': 'complication', 'in_scope': True, 'current_emergency': True,
                                 'emergency_kind': 'lơ mơ', 'evidence': 'hỏi không đáp'}), 'ông tôi ngồi thừ ra, hỏi không đáp', [], f, n)
    assert ok.llm_emergency == ('lơ mơ', 'hỏi không đáp')
    bad = understand(ScriptedLLM({'intent': 'complication', 'in_scope': True, 'current_emergency': True,
                                  'emergency_kind': 'x', 'evidence': 'bất tỉnh'}), 'ông tôi ngồi thừ ra', [], f, n)
    assert bad.llm_emergency is None and bad.rejected_evidence == 'bất tỉnh'
    assert evidence_in_text('Hoi khong dap', 'ông tôi hỏi không đáp')


def test_llm_failure_falls_back_to_keywords():
    f, n = parse_conversation(['Metformin uống trước hay sau ăn?'])
    u = understand(NoLLM(), 'Metformin uống trước hay sau ăn?', [], f, n)
    assert (u.source, u.intent) == ('keywords', 'medication') and u.error


def test_number_guard_drops_unsupported_sentences():
    allowed = allowed_numbers('HbA1c 7,5% nghĩa là gì?')
    assert not check_sentence('Mục tiêu chung là HbA1c dưới 7%.', allowed)
    assert check_sentence('Hãy tiêm 12,5 đơn vị insulin.', allowed) == {12.5}
    dropped = []
    out = ''.join(guarded(['HbA1c 7,5% là cao. Tiêm ', '37 đơn vị. Hỏi bác sĩ.'], allowed, dropped))
    assert '37' not in out and 'Hỏi bác sĩ.' in out and dropped == ['Tiêm 37 đơn vị.']


def events(engine, q, history=()):
    return [e.payload() for e in engine.stream(ChatTurn(q, list(history)))]


def test_engine_risk_flow_end_to_end_without_llm():
    eng = ClinicalEngine(NoLLM())
    ev = events(eng, 'Tôi 50 tuổi, nữ, nặng 70kg cao 1m55, đường huyết lúc đói 6,3 mmol/L, nguy cơ tiểu đường?')
    text = ''.join(e.get('text', '') for e in ev if e['type'] == 'delta')
    assert 'trong 3 năm tới' in text and 'KHÔNG phải chẩn đoán' in text and 'tương quan' in text
    assert eng.last_state.next_action == 'call_model' and eng.last_state.predictions[0].model == 't2d_risk_3y_cn'
    assert eng.last_state.patient_context.sex == 'female'


def test_engine_llm_emergency_layer_raises_banner_and_safety_answer():
    llm = ScriptedLLM({'intent': 'complication', 'in_scope': True, 'current_emergency': True,
                       'emergency_kind': 'nghi đột quỵ', 'evidence': 'mắt nhìn vô hồn'})
    ev = events(ClinicalEngine(llm), 'ông tôi từ chiều cứ ngồi thừ ra, mắt nhìn vô hồn')
    assert ev[0]['type'] == 'emergency' and 'mắt nhìn vô hồn' in ev[0]['text']
    assert '115' in ev[1]['text'] and not any(c[0] == 'stream' for c in llm.calls)   # không trả lời kiến thức
    assert any(e['type'] == 'clarify' for e in ev)


def test_engine_knowledge_answer_uses_llm_and_guard():
    llm = ScriptedLLM({'intent': 'lifestyle', 'in_scope': True, 'current_emergency': False, 'emergency_kind': '',
                       'evidence': ''}, text='Có thể ăn chuối vừa phải. Mỗi ngày 3,7 quả là tốt nhất.')
    eng = ClinicalEngine(llm)
    ev = events(eng, 'Người tiểu đường ăn chuối được không?')
    text = ''.join(e.get('text', '') for e in ev if e['type'] == 'delta')
    assert 'vừa phải' in text and '3,7' not in text
    assert any('Bộ kiểm số bỏ 1 câu' in t for t in ev[-1]['trace'])


def test_reading_in_message_overrides_llm_knowledge_intent():
    # qwen3 từng xếp "HbA1c 6,1% là sao" vào kiến thức chung và tự cho là bệnh nhân type 2 "kiểm soát tốt".
    llm = ScriptedLLM({'intent': 'general_knowledge', 'in_scope': True, 'current_emergency': False,
                       'emergency_kind': '', 'evidence': ''})
    f, n = parse_conversation(['HbA1c 6,1% là sao bác sĩ'])
    assert understand(llm, 'HbA1c 6,1% là sao bác sĩ', [], f, n).intent == 'glucose_reading'
    f, n = parse_conversation(['HbA1c trên 6,5% là tiểu đường phải không?'])          # câu kiến thức: giữ nguyên
    assert understand(llm, 'HbA1c trên 6,5% là tiểu đường phải không?', [], f, n).intent == 'general_knowledge'


def test_interview_intent_without_any_health_keyword_is_out_of_scope():
    llm = ScriptedLLM({'intent': 'risk_assessment', 'in_scope': True, 'current_emergency': False, 'emergency_kind': '',
                       'evidence': '', 'medication_change': False})
    q = 'toi nay MU da voi ai, ty so du doan the nao'
    f, n = parse_conversation([q])
    u = understand(llm, q, [], f, n)
    assert (u.intent, u.in_scope) == ('out_of_scope', False)
    f, n = parse_conversation(['Tôi có nguy cơ bị tiểu đường không?'])
    assert understand(llm, 'Tôi có nguy cơ bị tiểu đường không?', [], f, n).intent == 'risk_assessment'
    glu = ScriptedLLM({'intent': 'glucose_reading', 'in_scope': True, 'current_emergency': False, 'emergency_kind': '',
                       'evidence': '', 'medication_change': False})
    q = 'chi so cua toi hoi cao, co can lo khong'                 # bộ mù E060: lưới an toàn không được chặn câu này
    f, n = parse_conversation([q])
    assert understand(glu, q, [], f, n).intent == 'glucose_reading'

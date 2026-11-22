"""Orchestrator: từ ý định + dữ kiện + trí nhớ phỏng vấn → `next_action` ∈ {answer, ask_clarification, call_model,
out_of_scope}.

Chính sách TẤT ĐỊNH (không để LLM quyết định có gọi mô hình hay không). Chọn câu hỏi: `interview.py` (Bước 5).

| Ý định | Điều kiện | Hành động |
|---|---|---|
| glucose_reading | chưa có số / số 20–60 chưa rõ đơn vị | hỏi (chặn) |
| | trạng thái bệnh / thời điểm đo chưa biết **và câu trả lời có thể đổi kết luận** | hỏi (nhiều kết luận nhất trước) |
| | đủ, hoặc người dùng không biết | trả lời: theo dõi / sàng lọc / cả hai cách hiểu nếu không rõ trạng thái |
| | chỉ có HbA1c | hỏi trạng thái → so mục tiêu (đã mắc) hoặc ngưỡng chẩn đoán (chưa mắc) |
| risk / diagnosis | đã chẩn đoán | giải thích mô hình nguy cơ không áp dụng |
| | ở ngưỡng chẩn đoán | khuyên xét nghiệm xác nhận, KHÔNG chạy mô hình |
| | thiếu biến của mô hình sẽ gọi | hỏi đúng biến còn thiếu (FPG trước), kèm HbA1c tùy chọn |
| | người dùng không biết một biến bắt buộc | nói rõ không ước tính được và cần gì |
| | đủ | `call_model` (`pick_risk_tool`) |
| khác | | trả lời kiến thức (LLM, có kiểm số) |
"""
from __future__ import annotations

from dataclasses import dataclass, field

from backend.clinical.extract.parser import Facts
from backend.clinical.interview import SLOTS, Memory, Questions, _fpg_pending, choose, outcome_spread
from backend.clinical.predictive.base import Prediction, PredictionError
from backend.clinical.safety.text import PERSONAL_WORDS, Text
from backend.clinical.predictive.risk import get_risk_tool, pick_risk_tool
from backend.clinical.state import MONITORING_STATUSES
from backend.clinical.tools.glycemia import screening_category
from backend.clinical.tools.units import glucose_to_mgdl
from backend.clinical.understand import Understanding

# Nhãn tiếng Việt cho biến còn thiếu khi không ước tính được.
FEATURE_LABEL = {'age': 'tuổi', 'male': 'giới tính', 'bmi': 'cân nặng và chiều cao (hoặc BMI)',
                 'fpg_mgdl': 'đường huyết lúc đói (kèm đơn vị)', 'hba1c_pct': 'HbA1c'}


@dataclass
class Plan:
    next_action: str                         # answer | ask_clarification | call_model | out_of_scope
    kind: str                                # loại câu trả lời cho Composer
    questions: list[str] = field(default_factory=list)
    replies: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)       # slot đang hỏi (tên trong interview.SLOTS)
    prediction: Prediction | None = None
    data: dict = field(default_factory=dict)
    trace: list[str] = field(default_factory=list)


def _ask(kind: str, q: Questions, data: dict | None = None) -> Plan:
    return Plan('ask_clarification', kind, questions=q.texts, replies=q.replies, missing=q.slots, data=data or {},
                trace=q.trace)


# ---- chỉ số đường huyết / HbA1c ------------------------------------------------------------------------------------
def plan_hba1c(facts: Facts, mem: Memory) -> Plan:
    trace: list[str] = []
    q = choose([('diabetes_status', 2)], facts, mem, trace)
    if q.slots:
        return _ask('glucose', q)
    status = facts.diabetes_status
    kind = ('hba1c_unknown_status' if status == 'unknown' else
            'hba1c_monitoring' if status in MONITORING_STATUSES else 'hba1c_screening')
    return Plan('answer', kind, data={'hba1c': facts.hba1c_pct}, trace=trace)


# Câu hỏi về ngưỡng / mục tiêu chung, không về một kết quả đo ("HbA1c nên giữ dưới bao nhiêu?").
NORM_QUESTION = ['bao nhiêu', 'nên giữ', 'nên ở', 'mục tiêu', 'bình thường', 'ngưỡng', 'là gì', 'thế nào là', 'là sao',
                 'tốt nhất', 'chuẩn']


def plan_glucose(facts: Facts, mem: Memory, question: str = '') -> Plan:
    trace: list[str] = []
    if facts.last_reading == 'hba1c' or (facts.last_glucose is None and facts.hba1c_pct is not None):
        return plan_hba1c(facts, mem)
    last = facts.last_glucose
    if last is None:
        t = Text.of(question)
        if t.has(NORM_QUESTION) or not t.has(PERSONAL_WORDS):
            # Không có chỉ số nào và hỏi về ngưỡng/mục tiêu: câu hỏi kiến thức — trả lời bằng kho tri thức, mời gửi chỉ số.
            return Plan('answer', 'knowledge', data={'invite_reading': True},
                        trace=['Hỏi về ngưỡng/mục tiêu, hội thoại chưa có chỉ số → trả lời kiến thức'])
        q = choose([('glucose_value', 9)], facts, mem, trace)
        return _ask('glucose', q) if q.slots else Plan('answer', 'knowledge', data={'invite_reading': True},
                                                       trace=['Người dùng không có số đo'])
    g, timing = last
    if g.certainty == 'ambiguous':
        q = choose([('glucose_unit', 9)], facts, mem, trace)
        if q.slots:
            return _ask('glucose', q)
        return Plan('answer', 'glucose_unit_unknown', data={'value': g.value})
    mgdl = g.mgdl[0]
    status = None if facts.diabetes_status == 'unknown' else facts.diabetes_status
    spread = outcome_spread(mgdl, status, None if timing == 'unknown' else timing)
    for slot, n in spread.items():
        if n == 1:
            trace.append(f'Không hỏi {slot}: mọi câu trả lời cho cùng một kết luận với {mgdl:.0f} mg/dL')
    q = choose([(s, n) for s, n in spread.items() if n > 1], facts, mem, trace)
    if q.slots:
        q.trace.append('Giá trị thông tin (số kết luận có thể): '
                       + ', '.join(f'{s}={spread[s]}' for s in q.slots))
        return _ask('glucose', q, {'mgdl': mgdl})
    kind = ('glucose_unknown_status' if status is None else
            'glucose_monitoring' if status in MONITORING_STATUSES else 'glucose_screening')
    return Plan('answer', kind, data={'mgdl': mgdl, 'value': g.value, 'unit': g.unit, 'timing': timing}, trace=trace)


# ---- nguy cơ -------------------------------------------------------------------------------------------------------
def _feature_slot(feature: str, facts: Facts, mem: Memory) -> str | None:
    if feature in ('age', 'male') and facts.age is None and facts.sex is None and 'age_sex' not in mem.declined:
        return 'age_sex'
    if feature == 'age':
        return 'age'
    if feature == 'male':
        return 'sex'
    if feature == 'bmi':
        if facts.weight_kg is not None:
            return 'height'
        if facts.height_cm is not None:
            return 'weight'
        return 'bmi'
    if feature == 'fpg_mgdl':
        # Đã có một số đo chưa rõ thời điểm → chỉ hỏi có phải lúc đói không (không bắt nói lại số).
        return 'fpg_timing' if _fpg_pending(facts) and 'fpg_timing' not in mem.declined else 'fpg_value'
    if feature == 'hba1c_pct':
        return 'hba1c'
    return None


def plan_risk(facts: Facts, mem: Memory) -> Plan:
    ctx = facts.context()
    if facts.diabetes_status in MONITORING_STATUSES:
        return Plan('answer', 'risk_not_applicable')
    if 'diabetes_status' in facts.conflicts:
        # Mâu thuẫn ("chưa bị" nhưng "đang tiêm insulin"): mô hình chỉ đúng cho người CHƯA mắc → hỏi lại, không đoán.
        q = choose([('diabetes_status', 9)], facts, mem, [])
        if q.slots:
            q.texts = ['Bạn có nói chưa bị đái tháo đường nhưng cũng nói đang dùng thuốc điều trị đái tháo đường. '
                       + q.texts[0]]
            return _ask('risk', q)
        return Plan('answer', 'risk_refused', data={'errors': [
            'Thông tin về việc đã mắc đái tháo đường hay chưa đang mâu thuẫn, nên mình không ước tính nguy cơ.']})
    inputs = facts.risk_inputs()
    # Ở ngưỡng chẩn đoán: không phải câu hỏi "nguy cơ" nữa.
    diag = {}
    fpg = inputs.get('fpg')
    if fpg and fpg['unit']:
        fpg_mgdl = glucose_to_mgdl(fpg['value'], fpg['unit'])
        if screening_category('fpg', fpg_mgdl) == 'diabetes_range':
            diag['fpg_mgdl'] = fpg_mgdl
    if facts.hba1c_pct is not None and screening_category('hba1c', facts.hba1c_pct) == 'diabetes_range':
        diag['hba1c_pct'] = facts.hba1c_pct
    if diag:
        return Plan('answer', 'diagnostic_range', data=diag)
    trace: list[str] = []
    if fpg and not fpg['unit']:
        q = choose([('fpg_unit', 9)], facts, mem, trace)
        if q.slots:
            return _ask('risk', q)
        return Plan('answer', 'risk_incomplete', data={'missing': ['đơn vị của đường huyết lúc đói']})

    tool, errors = pick_risk_tool(inputs, ctx)
    if tool is not None:
        try:
            pred = tool.predict(inputs, ctx)
        except PredictionError as e:      # pragma: no cover - validate đã chạy
            return Plan('answer', 'risk_refused', data={'errors': e.errors})
        return Plan('call_model', 'risk_result', prediction=pred,
                    trace=[f'Mô hình {pred.model} {pred.version} ({pred.variant}): {pred.value:.4f}'])

    # Biến còn thiếu của mô hình SẼ gọi (cùng thứ tự ưu tiên với pick_risk_tool): có HbA1c → NAGALA 5 năm, không → TQ.
    target = get_risk_tool('t2d_risk_5y' if facts.hba1c_pct is not None else 't2d_risk_3y_cn')
    missing = target.missing_inputs(inputs)
    if not missing:
        return Plan('answer', 'risk_refused', data={'errors': [e for errs in errors.values() for e in errs]})
    trace.append(f'Thiếu biến cho mô hình {target.name}: {", ".join(missing)}')
    # FPG trước: có thể kết thúc phỏng vấn (ngưỡng chẩn đoán, hoặc người dùng chưa từng đo → không ước tính được).
    candidates = [(_feature_slot(f, facts, mem), 2 if f == 'fpg_mgdl' else 1) for f in missing]
    blocked = [f for f, (slot, _) in zip(missing, candidates) if slot in mem.declined]
    if blocked:
        return Plan('answer', 'risk_incomplete', data={'missing': [FEATURE_LABEL.get(f, f) for f in blocked]},
                    trace=[*trace, f'Người dùng không có: {", ".join(blocked)} → không ước tính'])
    # HbA1c tùy chọn: đổi sang mô hình 5 năm (HbA1c là yếu tố mạnh nhất) — chỉ khi FPG nằm trong miền của mô hình đó.
    nagala = get_risk_tool('t2d_risk_5y')
    fpg_max = next(f['domain']['max'] for f in nagala._features(nagala.preference[-1]) if f['name'] == 'fpg_mgdl')
    fpg_known = glucose_to_mgdl(fpg['value'], fpg['unit']) if fpg and fpg['unit'] else None
    if facts.hba1c_pct is None and (fpg_known is None or fpg_known <= fpg_max):
        candidates.append(('hba1c', 0))
    q = choose(candidates, facts, mem, trace)
    if not q.slots:
        return Plan('answer', 'risk_incomplete', data={'missing': [FEATURE_LABEL.get(f, f) for f in missing]},
                    trace=trace)
    return _ask('risk', q)


def _personal(question: str) -> bool:
    return Text.of(question).has(PERSONAL_WORDS)


def plan(understanding: Understanding, facts: Facts, memory: Memory | None = None, question: str | None = None) -> Plan:
    mem = memory or Memory()
    intent = understanding.intent
    if intent == 'greeting':
        return Plan('answer', 'greeting')
    if intent == 'out_of_scope' and not understanding.in_scope:
        return Plan('out_of_scope', 'out_of_scope')
    if intent in ('risk_assessment', 'diagnosis_question') and question is not None and not facts.risk_inputs() \
            and not _personal(question):
        # "Tiền tiểu đường có chữa khỏi được không?": không nói về ai, chưa có dữ kiện nào → kiến thức, không phỏng vấn.
        return Plan('answer', 'knowledge', trace=['Câu hỏi nguy cơ/chẩn đoán chung chung (không chủ thể) → kiến thức'])
    if intent in ('risk_assessment', 'diagnosis_question'):
        p = plan_risk(facts, mem)
    elif intent == 'glucose_reading':
        p = plan_glucose(facts, mem, question or '')
    else:
        return Plan('answer', 'knowledge')
    p.trace = [*mem.notes, *p.trace]
    return p


__all__ = ['Plan', 'plan', 'plan_glucose', 'plan_risk', 'plan_hba1c', 'SLOTS']

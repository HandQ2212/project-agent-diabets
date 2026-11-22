"""Orchestrator (Bước 4): từ ý định + dữ kiện → `next_action` ∈ {answer, ask_clarification, call_model, out_of_scope}.

Chính sách TẤT ĐỊNH (không để LLM quyết định có gọi mô hình hay không) — dễ kiểm thử và giải thích:

| Ý định | Điều kiện | Hành động |
|---|---|---|
| glucose_reading | chưa có số / chưa rõ đơn vị | hỏi |
| | chưa rõ người dùng đã chẩn đoán chưa (đổi cách diễn giải) | hỏi trạng thái |
| | chưa rõ thời điểm đo và số nằm giữa hai đầu (70–249 mg/dL) | hỏi thời điểm |
| | đủ | trả lời bằng `classify_reading` (đã mắc) hoặc `screening_category` (chưa mắc) |
| risk / diagnosis | đã chẩn đoán | giải thích mô hình nguy cơ không áp dụng |
| | ở ngưỡng chẩn đoán | khuyên xét nghiệm xác nhận, KHÔNG chạy mô hình |
| | thiếu biến cho mô hình | hỏi đúng biến còn thiếu |
| | đủ | `call_model` (`pick_risk_tool`) |
| khác | | trả lời kiến thức (LLM, có kiểm số) |

Tối đa 3 câu hỏi một lượt; nút trả lời nhanh chỉ cho câu hỏi đầu tiên (Clinical Interview — Bước 5 — sẽ tối ưu thứ tự).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from backend.clinical.extract.parser import Facts
from backend.clinical.predictive.base import Prediction, PredictionError
from backend.clinical.predictive.risk import get_risk_tool, pick_risk_tool
from backend.clinical.state import MONITORING_STATUSES
from backend.clinical.tools.glycemia import HIGH, HYPO_LEVEL1, screening_category
from backend.clinical.tools.units import glucose_to_mgdl
from backend.clinical.understand import Understanding

STATUS_REPLIES = ['Chưa được chẩn đoán đái tháo đường', 'Đã bị tiểu đường type 2', 'Đã bị tiểu đường type 1']
TIMING_REPLIES = ['Đo lúc đói', 'Đo sau ăn 2 giờ', 'Đo trước bữa ăn', 'Đo ngẫu nhiên']
UNIT_REPLIES = ['Đơn vị là mg/dL', 'Đơn vị là mmol/L']
SEX_REPLIES = ['Giới tính: nam', 'Giới tính: nữ']

FEATURE_QUESTIONS = {
    'age': 'Bạn bao nhiêu tuổi?',
    'male': 'Giới tính của bạn là nam hay nữ?',
    'bmi': 'Cân nặng và chiều cao của bạn (hoặc BMI)?',
    'fpg_mgdl': 'Đường huyết lúc đói gần nhất của bạn là bao nhiêu (kèm đơn vị)?',
    'hba1c_pct': 'HbA1c gần nhất là bao nhiêu %?',
}


@dataclass
class Plan:
    next_action: str                         # answer | ask_clarification | call_model | out_of_scope
    kind: str                                # loại câu trả lời cho Composer
    questions: list[str] = field(default_factory=list)
    replies: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    prediction: Prediction | None = None
    data: dict = field(default_factory=dict)
    trace: list[str] = field(default_factory=list)


def _ask(kind: str, items: list[tuple[str, str, list[str]]]) -> Plan:
    """items: (thông tin thiếu, câu hỏi, nút trả lời)."""
    items = items[:3]
    return Plan('ask_clarification', kind, questions=[q for _, q, _ in items], replies=items[0][2] if items else [],
                missing=[m for m, _, _ in items])


def plan_glucose(facts: Facts) -> Plan:
    last = facts.last_glucose
    if last is None:
        return _ask('glucose', [('glucose_value', 'Bạn đo được đường huyết bao nhiêu, đơn vị mg/dL hay mmol/L?', [])])
    g, timing = last
    if g.certainty == 'ambiguous':
        return _ask('glucose', [('glucose_unit', f'Chỉ số {g.value:g} là mg/dL hay mmol/L?', UNIT_REPLIES)])
    mgdl = g.mgdl[0]
    items = []
    if facts.diabetes_status == 'unknown':
        items.append(('diabetes_status', 'Bạn (hoặc người được đo) đã được bác sĩ chẩn đoán đái tháo đường chưa?',
                      STATUS_REPLIES))
    if timing == 'unknown' and HYPO_LEVEL1 <= mgdl < HIGH:
        items.append(('glucose_timing', 'Chỉ số này đo lúc nào: lúc đói, trước bữa ăn hay sau ăn 2 giờ?', TIMING_REPLIES))
    if items:
        p = _ask('glucose', items)
        p.data = {'mgdl': mgdl}
        return p
    return Plan('answer', 'glucose_monitoring' if facts.diabetes_status in MONITORING_STATUSES else 'glucose_screening',
                data={'mgdl': mgdl, 'value': g.value, 'unit': g.unit, 'timing': timing})


def plan_risk(facts: Facts) -> Plan:
    ctx = facts.context()
    if facts.diabetes_status in MONITORING_STATUSES:
        return Plan('answer', 'risk_not_applicable')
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
    if fpg and not fpg['unit']:
        return _ask('risk', [('fpg_unit', f'Đường huyết lúc đói {fpg["value"]:g} là mg/dL hay mmol/L?', UNIT_REPLIES)])

    tool, errors = pick_risk_tool(inputs, ctx)
    if tool is not None:
        try:
            pred = tool.predict(inputs, ctx)
        except PredictionError as e:      # pragma: no cover - validate đã chạy
            return Plan('answer', 'risk_refused', data={'errors': e.errors})
        return Plan('call_model', 'risk_result', prediction=pred,
                    trace=[f'Mô hình {pred.model} {pred.version} ({pred.variant}): {pred.value:.4f}'])
    # Thiếu biến: hỏi theo biến thể tối thiểu của mô hình mặc định (TQ: tuổi, giới, BMI, FPG). Có HbA1c → mô hình NAGALA
    # cũng cần FPG; cả hai đều cần FPG lúc đói.
    missing = get_risk_tool('t2d_risk_3y_cn').missing_inputs(inputs)
    if missing:
        items = []
        for name in missing:
            replies = SEX_REPLIES if name == 'male' else []
            items.append((name, FEATURE_QUESTIONS.get(name, name), replies))
        items.sort(key=lambda it: 0 if it[2] else 1)       # câu có nút trả lời lên trước
        p = _ask('risk', items)
        p.trace = [f'Thiếu biến cho mô hình nguy cơ: {", ".join(missing)}']
        return p
    return Plan('answer', 'risk_refused', data={'errors': [e for errs in errors.values() for e in errs]})


def plan(understanding: Understanding, facts: Facts) -> Plan:
    intent = understanding.intent
    if intent == 'greeting':
        return Plan('answer', 'greeting')
    if intent == 'out_of_scope' and not understanding.in_scope:
        return Plan('out_of_scope', 'out_of_scope')
    if intent in ('risk_assessment', 'diagnosis_question'):
        return plan_risk(facts)
    if intent == 'glucose_reading':
        return plan_glucose(facts)
    return Plan('answer', 'knowledge')

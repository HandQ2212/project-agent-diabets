"""Hiểu câu hỏi (Bước 4): ý định, phạm vi, và lớp an toàn thứ hai — bằng LLM, có dự phòng từ khoá.

LLM trả JSON theo schema, KHÔNG có trường số liệu nào (số chỉ đến từ parser tất định).

Lớp an toàn thứ hai: LLM được hỏi tin nhắn có mô tả tình huống cấp cứu ĐANG xảy ra không và phải trích NGUYÊN VĂN
bằng chứng. Bằng chứng không có trong tin nhắn → bỏ (chống bịa). Lớp này chỉ được NÂNG mức của luật (Bước 3), không
bao giờ hạ; và không dừng luồng — chỉ hiện banner "có thể là cấp cứu" (LLM 4B có thể báo nhầm).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from backend.clinical.extract.parser import Facts
from backend.clinical.llm import LLM, LLMError
from backend.clinical.safety.extract import extract
from backend.clinical.safety.text import Text, find_terms, fold

Intent = Literal['glucose_reading', 'risk_assessment', 'diagnosis_question', 'medication', 'lifestyle', 'complication',
                 'general_knowledge', 'greeting', 'out_of_scope']
INTENTS: tuple[str, ...] = Intent.__args__

SCHEMA = {
    'type': 'object',
    'properties': {
        'intent': {'type': 'string', 'enum': list(INTENTS)},
        'in_scope': {'type': 'boolean'},
        'current_emergency': {'type': 'boolean'},
        'emergency_kind': {'type': 'string'},
        'evidence': {'type': 'string'},
        'medication_change': {'type': 'boolean'},
    },
    'required': ['intent', 'in_scope', 'current_emergency', 'emergency_kind', 'evidence', 'medication_change'],
}

SYSTEM = """Bạn là bộ phân loại tin nhắn cho trợ lý đái tháo đường tiếng Việt. Chỉ trả JSON đúng schema.
intent:
- glucose_reading: hỏi về một KẾT QUẢ ĐO CỤ THỂ (có con số) của họ hoặc người thân
- risk_assessment: muốn ước tính nguy cơ mắc đái tháo đường của CHÍNH HỌ hoặc người thân (thường kèm tuổi, BMI, xét nghiệm)
- diagnosis_question: hỏi bản thân/người thân có bị đái tháo đường không
- medication: thuốc, insulin, liều, tác dụng phụ
- lifestyle: ăn uống, tập luyện, giảm cân, ngủ
- complication: biến chứng (mắt, thận, thần kinh, bàn chân, tim mạch)
- general_knowledge: câu hỏi kiến thức chung về đái tháo đường (vd "tiền tiểu đường có chữa khỏi không", "HbA1c nên giữ
  dưới bao nhiêu", "đường huyết lúc đói bao nhiêu là bình thường") — kể cả khi người hỏi nói mình đã bị bệnh
- greeting: chào hỏi, cảm ơn
- out_of_scope: không liên quan sức khỏe/đái tháo đường
in_scope: true nếu liên quan sức khỏe chuyển hoá/đái tháo đường.
current_emergency: true CHỈ KHI tin nhắn mô tả một người ĐANG gặp tình huống có thể nguy hiểm tính mạng ngay lúc này
(bất tỉnh, lơ mơ, co giật, đau ngực, khó thở, dấu hiệu đột quỵ, nôn liên tục kèm đường huyết cao, ý định tự hại,
dấu hiệu nguy hiểm khi mang thai...). Câu hỏi kiến thức chung, sự kiện đã qua, câu giả định → false.
emergency_kind: mô tả ngắn (vd "nghi đột quỵ"), "" nếu không.
evidence: trích NGUYÊN VĂN cụm từ trong tin nhắn chứng minh tình huống cấp cứu, "" nếu không.
medication_change: true nếu người dùng muốn được quyết định về LIỀU thuốc (bao nhiêu viên/đơn vị/mg, lên/xuống liều) hoặc
về việc bắt đầu, ngừng, bỏ, hoãn, đổi, gộp, chia, trộn, thay thế một thuốc tiểu đường (kể cả thay bằng thuốc nam);
false nếu chỉ hỏi thuốc là gì, tác dụng, tác dụng phụ, cách bảo quản, giá, hoặc chỉ kể liều đang dùng.
Không thêm bất kỳ con số nào."""

KEYWORDS: list[tuple[str, list[str]]] = [
    ('greeting', ['xin chào', 'chào bạn', 'chào', 'hello', 'cảm ơn', 'cám ơn', 'hi bạn']),
    ('diagnosis_question', ['có bị tiểu đường không', 'có bị đái tháo đường không', 'bị tiểu đường chưa',
                            'có phải tiểu đường', 'có mắc tiểu đường']),
    ('risk_assessment', ['nguy cơ', 'khả năng mắc', 'khả năng bị', 'có nguy cơ', 'dự đoán nguy cơ']),
    ('medication', ['thuốc', 'insulin', 'metformin', 'liều', 'tiêm', 'uống thuốc']),
    ('complication', ['biến chứng', 'thận', 'mắt', 'bàn chân', 'thần kinh', 'tim mạch', 'đột quỵ']),
    ('lifestyle', ['ăn', 'chế độ ăn', 'thực đơn', 'tập', 'thể dục', 'giảm cân', 'ngủ', 'trái cây', 'cơm']),
]
IN_SCOPE_TERMS = ['tiểu đường', 'đái tháo đường', 'đường huyết', 'đường máu', 'insulin', 'hba1c', 'glucose', 'béo phì',
                  'cân nặng', 'huyết áp', 'mỡ máu', 'sức khỏe', 'bệnh', 'thuốc', 'ăn', 'bác sĩ', 'xét nghiệm',
                  'chỉ số', 'kết quả', 'máy đo', 'đo được', 'đo đường']


@dataclass
class Understanding:
    intent: str
    in_scope: bool
    source: Literal['llm', 'keywords', 'dialogue']
    llm_emergency: tuple[str, str] | None = None     # (loại, bằng chứng nguyên văn) — đã kiểm có trong tin nhắn
    medication_change: bool = False                  # LLM: hỏi liều/ngừng/đổi thuốc (chỉ được THÊM vào luật)
    rejected_evidence: str | None = None             # LLM báo cấp cứu nhưng bằng chứng không có trong tin nhắn
    error: str | None = None


def has_reading(question: str) -> bool:
    """Tin nhắn có một chỉ số cụ thể (đường huyết hoặc HbA1c) của người dùng — không phải câu hỏi kiến thức chung."""
    ex = extract(Text.of(question))
    return any(not g.hypothetical for g in ex.glucose) or any(not v.hypothetical for v in ex.of('hba1c_pct'))


def keyword_intent(question: str, facts: Facts, n_current_glucose: int) -> tuple[str, bool]:
    t = Text.of(question)
    for intent, terms in KEYWORDS[:3]:
        if find_terms(t, terms, negatable=False):
            return intent, True
    if n_current_glucose or has_reading(question) or (facts.last_glucose and len(question) < 40):
        return 'glucose_reading', True
    risk_fields = sum(x is not None for x in (facts.age, facts.bmi, facts.hba1c_pct, facts.sex))
    if risk_fields >= 2:
        return 'risk_assessment', True
    for intent, terms in KEYWORDS[3:]:
        if find_terms(t, terms, negatable=False):
            return intent, True
    in_scope = bool(find_terms(t, IN_SCOPE_TERMS, negatable=False))
    return ('general_knowledge' if in_scope else 'out_of_scope'), in_scope


def evidence_in_text(evidence: str, text: str) -> bool:
    e = ' '.join(fold(evidence.lower()).split())
    return len(e) >= 4 and e in ' '.join(fold(text.lower()).split())


# Câu hỏi hệ thống vừa đặt (Composer mở đầu bằng các câu này) → câu trả lời ngắn tiếp theo giữ nguyên ý định.
PENDING = {'Để đánh giá đúng chỉ số này': 'glucose_reading', 'Để ước tính nguy cơ mắc đái tháo đường': 'risk_assessment'}


def pending_intent(question: str, history: list[dict]) -> str | None:
    """Trạng thái hội thoại tất định: lượt trước hệ thống đang hỏi để làm rõ và tin nhắn này là câu trả lời ngắn."""
    last = next((m['content'] for m in reversed(history) if m.get('role') == 'assistant'), '')
    if len(question) > 80 or '?' in question:
        return None
    return next((intent for lead, intent in PENDING.items() if lead in last), None)


def understand(llm: LLM, question: str, history: list[dict], facts: Facts, n_current_glucose: int) -> Understanding:
    pending = pending_intent(question, history)
    if pending:
        return Understanding(pending, True, 'dialogue')
    kw_intent, kw_scope = keyword_intent(question, facts, n_current_glucose)
    recent = '\n'.join(f'{m["role"]}: {m["content"][:300]}' for m in history[-4:])
    prompt = (f'Hội thoại trước (tham khảo):\n{recent}\n\n' if recent else '') + f'Tin nhắn cần phân loại:\n{question}'
    try:
        out = llm.json(SYSTEM, prompt, SCHEMA)
    except LLMError as e:
        return Understanding(kw_intent, kw_scope, 'keywords', error=str(e))
    intent = out.get('intent') if out.get('intent') in INTENTS else kw_intent
    # Có chỉ số (glucose/HbA1c) trong tin nhắn mà LLM xếp vào kiến thức chung → tin phần tất định. Đã thấy qwen3 xếp
    # "HbA1c 6,1% là sao" vào kiến thức rồi tự cho là người bệnh type 2 "kiểm soát tốt" — sai với người chưa chẩn đoán.
    if intent in ('general_knowledge', 'out_of_scope') and (n_current_glucose or has_reading(question)):
        intent = 'glucose_reading'
    in_scope = bool(out.get('in_scope', kw_scope)) or kw_scope or intent not in ('out_of_scope', 'greeting')
    # Lưới an toàn: LLM mở phỏng vấn (nguy cơ/chẩn đoán/chỉ số) cho tin nhắn không có từ khoá sức khỏe nào và không có
    # chỉ số — qwen3 từng xếp "toi nay MU da voi ai, ty so du doan the nao" vào risk_assessment. Câu kiến thức vẫn theo LLM.
    if intent in ('risk_assessment', 'diagnosis_question', 'glucose_reading') and not kw_scope \
            and kw_intent == 'out_of_scope' and not n_current_glucose and not has_reading(question):
        intent, in_scope = 'out_of_scope', False
    u = Understanding(intent, in_scope, 'llm', medication_change=bool(out.get('medication_change')))
    if out.get('current_emergency'):
        evidence = str(out.get('evidence') or '')
        if evidence_in_text(evidence, question):
            u.llm_emergency = (str(out.get('emergency_kind') or 'tình huống nguy hiểm'), evidence)
        else:
            u.rejected_evidence = evidence or '(trống)'
    return u

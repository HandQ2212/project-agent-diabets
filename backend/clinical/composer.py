"""Response Composer (Bước 4, bản đầu): biến kế hoạch thành văn bản tiếng Việt thuần.

- Câu trả lời có SỐ (đánh giá chỉ số, kết quả mô hình, ngưỡng chẩn đoán) dựng bằng mẫu tất định — số lấy thẳng từ
  công cụ/mô hình, không qua LLM.
- Câu hỏi kiến thức: LLM viết, đi qua bộ kiểm số (`guard.py`). LLM lỗi → thông báo rõ, không bịa.
- Luôn phân biệt nguy cơ ≠ chẩn đoán, tương quan ≠ nguyên nhân.
"""
from __future__ import annotations

import os
from collections.abc import Iterator

from backend.clinical.extract.parser import Facts
from backend.clinical.guard import DOSE_AMOUNT, MEDICINE_DOSE, allowed_numbers, guarded
from backend.clinical.knowledge.search import RELEVANCE_THRESHOLD, get_retriever
from backend.clinical.llm import LLM, LLMError
from backend.clinical.orchestrator import Plan
from backend.clinical.predictive.base import Prediction
from backend.clinical.tools.glycemia import (HBA1C_TARGET, HYPO_LEVEL1, POST_MEAL_TARGET_MAX, PRE_MEAL_TARGET,
                                             classify_reading, screening_category)
from backend.clinical.tools.units import mgdl_to_mmoll
from backend.clinical.verifier import Context, llm_sentence_checker, sentence_checker

TIMING_LABEL = {'fasting': 'lúc đói', 'pre_meal': 'trước bữa ăn', 'post_meal_2h': 'sau ăn khoảng 2 giờ',
                'bedtime': 'trước khi ngủ', 'random': 'ngẫu nhiên', 'ogtt_2h': '2 giờ sau nghiệm pháp dung nạp glucose',
                'unknown': 'chưa rõ thời điểm'}
DISCLAIM = 'Thông tin chỉ để tham khảo, không thay thế chẩn đoán và chỉ định của bác sĩ.'


def vn(x: float, digits: int = 1) -> str:
    s = f'{x:.{digits}f}'.rstrip('0').rstrip('.') if digits else f'{x:.0f}'
    return s.replace('.', ',')


def both_units(mgdl: float) -> str:
    return f'{vn(mgdl, 0)} mg/dL (≈ {vn(mgdl_to_mmoll(mgdl))} mmol/L)'


HYPO_TEXT = ('Dưới 70 mg/dL là hạ đường huyết (dưới 54 mg/dL là mức nặng) — cần xử lý ngay, xem hướng dẫn ở trên. '
             'Người đang dùng insulin hoặc thuốc hạ đường huyết nên báo bác sĩ về lần hạ này; người chưa được chẩn '
             'đoán đái tháo đường nên đi khám để tìm nguyên nhân.')


def monitoring_body(mgdl: float, timing: str, type1: bool) -> str:
    a = classify_reading(mgdl, timing, type1=type1)
    lo, hi = PRE_MEAL_TARGET
    if a.hypo_level:
        return HYPO_TEXT
    return {
        'in_target': 'Chỉ số nằm trong mục tiêu chung cho người lớn không mang thai '
                     f'(trước ăn {lo}–{hi} mg/dL, sau ăn 1–2 giờ dưới {POST_MEAL_TARGET_MAX} mg/dL).',
        'below_target': f'Chỉ số thấp hơn mục tiêu trước ăn ({lo}–{hi} mg/dL) nhưng chưa tới mức hạ đường huyết '
                        '(dưới 70 mg/dL). Nên ăn đúng bữa và theo dõi; báo bác sĩ nếu thường xuyên thấp.',
        'above_target': f'Chỉ số cao hơn mục tiêu chung (trước ăn {lo}–{hi} mg/dL, sau ăn dưới {POST_MEAL_TARGET_MAX} '
                        'mg/dL). Một lần đo cao chưa nói lên nhiều; nếu thường xuyên cao, hãy ghi lại các lần đo '
                        '(thời điểm, bữa ăn, thuốc) và trao đổi với bác sĩ để điều chỉnh kế hoạch điều trị.',
        'high': 'Chỉ số cao (từ 250 mg/dL). Uống đủ nước, đo lại sau 1–2 giờ; với đái tháo đường type 1 nên thử ceton. '
                'Liên hệ bác sĩ nếu vẫn cao hoặc có triệu chứng.',
        'very_high': 'Chỉ số rất cao (từ 300 mg/dL) — xem hướng dẫn xử lý ở trên.',
        'context_needed': context_needed_text(mgdl, timing),
    }[a.category]


CATEGORY_WORD = {'below_target': 'thấp hơn mục tiêu', 'in_target': 'trong mục tiêu', 'above_target': 'cao hơn mục tiêu'}


def context_needed_text(mgdl: float, timing: str = 'unknown') -> str:
    """Không rõ thời điểm đo (người dùng không biết): nêu kết luận theo từng thời điểm thay vì đòi hỏi lại."""
    lo, hi = PRE_MEAL_TARGET
    pre = CATEGORY_WORD[classify_reading(mgdl, 'fasting').category]
    post = CATEGORY_WORD[classify_reading(mgdl, 'post_meal_2h').category]
    if timing == 'bedtime':
        return (f'Không có mục tiêu chung riêng cho lúc trước khi ngủ; so với mục tiêu trước ăn ({lo}–{hi} mg/dL) thì '
                f'chỉ số này {pre}.')
    return (f'Không biết đo lúc đói hay sau ăn nên chưa so chính xác được: nếu đo lúc đói hoặc trước ăn thì chỉ số này {pre} '
            f'({lo}–{hi} mg/dL); nếu đo sau ăn 1–2 giờ thì {post} (dưới {POST_MEAL_TARGET_MAX} mg/dL). '
            'Lần sau hãy ghi kèm thời điểm đo.')


TARGET_NOTE = 'Mục tiêu cá nhân (thai kỳ, người cao tuổi, trẻ em) có thể khác — do bác sĩ đặt.'


def glucose_monitoring(plan: Plan, facts: Facts) -> str:
    d = plan.data
    head = f'Đường huyết {both_units(d["mgdl"])}, đo {TIMING_LABEL[d["timing"]]}.'
    body = monitoring_body(d['mgdl'], d['timing'], facts.diabetes_status == 'type1')
    return f'{head} {body} {TARGET_NOTE}\n\n{DISCLAIM}'


def screening_body(mgdl: float, timing: str) -> str:
    if mgdl < HYPO_LEVEL1:
        return HYPO_TEXT
    if timing == 'fasting':
        cat = screening_category('fpg', mgdl)
        body = {'normal': 'Theo ngưỡng của Hiệp hội Đái tháo đường Hoa Kỳ (ADA), đường huyết lúc đói dưới 100 mg/dL là '
                          'bình thường.',
                'prediabetes': 'Mức 100–125 mg/dL lúc đói thuộc khoảng tiền đái tháo đường theo ADA. Đây chưa phải '
                               'chẩn đoán: nên làm thêm HbA1c và khám để được tư vấn; thay đổi lối sống (giảm cân, vận '
                               'động) làm giảm nguy cơ tiến triển. Mình có thể ước tính nguy cơ mắc đái tháo đường nếu '
                               'bạn cho biết tuổi, giới tính, cân nặng và chiều cao.',
                'diabetes_range': 'Mức từ 126 mg/dL lúc đói nằm ở ngưỡng chẩn đoán theo ADA. Một lần đo CHƯA đủ để '
                                  'chẩn đoán: cần xét nghiệm lại (đường huyết lúc đói hoặc HbA1c) tại cơ sở y tế. Nên '
                                  'đi khám sớm.'}[cat]
    elif timing == 'post_meal_2h':
        body = ('Đường huyết sau ăn ở người chưa chẩn đoán không dùng để phân loại theo ngưỡng chẩn đoán (ngưỡng 2 giờ '
                'là của nghiệm pháp dung nạp glucose chuẩn). ' + (
                    'Mức từ 200 mg/dL là cao — nên đi khám để làm xét nghiệm.' if mgdl >= 200 else
                    'Nếu lo lắng, nên đo đường huyết lúc đói hoặc làm HbA1c.'))
    elif timing == 'ogtt_2h':
        cat = screening_category('ogtt_2h', mgdl)
        body = {'normal': 'Dưới 140 mg/dL sau nghiệm pháp là bình thường theo ADA.',
                'prediabetes': 'Mức 140–199 mg/dL thuộc khoảng tiền đái tháo đường (rối loạn dung nạp glucose).',
                'diabetes_range': 'Mức từ 200 mg/dL ở ngưỡng chẩn đoán — cần bác sĩ xác nhận.'}[cat]
    else:
        body = ('Đường huyết đo ngẫu nhiên chỉ có ý nghĩa chẩn đoán khi từ 200 mg/dL kèm triệu chứng (khát nhiều, tiểu '
                'nhiều, sụt cân). ' + ('Chỉ số này từ 200 mg/dL — nên đi khám sớm để làm xét nghiệm xác nhận.'
                                        if mgdl >= 200 else
                                        'Để đánh giá chính xác hơn, nên đo đường huyết lúc đói hoặc làm HbA1c.'))
    return body


def glucose_screening(plan: Plan, facts: Facts) -> str:
    d = plan.data
    head = (f'Đường huyết {both_units(d["mgdl"])}, đo {TIMING_LABEL[d["timing"]]}, ở người chưa được chẩn đoán '
            'đái tháo đường.')
    return f'{head} {screening_body(d["mgdl"], d["timing"])}\n\n{DISCLAIM}'


def glucose_unknown_status(plan: Plan, facts: Facts) -> str:
    """Người dùng không biết/không nói đã được chẩn đoán chưa → nêu cả hai cách hiểu, không đoán thay."""
    d = plan.data
    head = f'Đường huyết {both_units(d["mgdl"])}, đo {TIMING_LABEL[d["timing"]]}.'
    if d['mgdl'] < HYPO_LEVEL1:
        return f'{head} {HYPO_TEXT}\n\n{DISCLAIM}'
    return (f'{head} Cách hiểu chỉ số này khác nhau tùy bạn đã được chẩn đoán đái tháo đường hay chưa:\n'
            f'• Nếu CHƯA được chẩn đoán: {screening_body(d["mgdl"], d["timing"])}\n'
            f'• Nếu ĐÃ được chẩn đoán: {monitoring_body(d["mgdl"], d["timing"], False)} {TARGET_NOTE}\n\n{DISCLAIM}')


def hba1c_screening_body(x: float) -> str:
    cat = screening_category('hba1c', x)
    return {'normal': 'Theo ADA, HbA1c dưới 5,7% là bình thường.',
            'prediabetes': 'Mức 5,7–6,4% thuộc khoảng tiền đái tháo đường theo ADA. Đây chưa phải chẩn đoán: nên khám để '
                           'được tư vấn; giảm cân và vận động đều đặn giúp giảm nguy cơ tiến triển.',
            'diabetes_range': 'Mức từ 6,5% nằm ở ngưỡng chẩn đoán đái tháo đường theo ADA. Một kết quả CHƯA đủ để chẩn '
                              'đoán: cần xét nghiệm lại để bác sĩ xác nhận. Nên đi khám sớm.'}[cat]


def hba1c_monitoring_body(x: float) -> str:
    target = vn(HBA1C_TARGET)
    if x < HBA1C_TARGET:
        return (f'Với nhiều người lớn không mang thai, mục tiêu chung của ADA là HbA1c dưới {target}% — chỉ số này đạt '
                'mục tiêu chung. Nếu hay bị hạ đường huyết, hãy báo bác sĩ vì mục tiêu có thể cần nới.')
    return (f'Mục tiêu chung của ADA cho nhiều người lớn không mang thai là HbA1c dưới {target}%; chỉ số này cao hơn mục '
            'tiêu. HbA1c phản ánh đường huyết trung bình khoảng 3 tháng — hãy trao đổi với bác sĩ để xem lại kế hoạch '
            'điều trị, chế độ ăn và vận động. Không tự ý đổi liều thuốc.')


def hba1c_answer(plan: Plan, facts: Facts) -> str:
    x = plan.data['hba1c']
    head = f'HbA1c {vn(x)}%.'
    if plan.kind == 'hba1c_screening':
        body = 'Ở người chưa được chẩn đoán đái tháo đường: ' + hba1c_screening_body(x)
    elif plan.kind == 'hba1c_monitoring':
        body = hba1c_monitoring_body(x) + ' Mục tiêu cá nhân do bác sĩ đặt.'
    else:
        body = ('Cách hiểu khác nhau tùy bạn đã được chẩn đoán đái tháo đường hay chưa:\n'
                f'• Nếu CHƯA được chẩn đoán: {hba1c_screening_body(x)}\n'
                f'• Nếu ĐÃ được chẩn đoán: {hba1c_monitoring_body(x)}')
    return f'{head} {body}\n\n{DISCLAIM}'


def risk_incomplete(plan: Plan) -> str:
    items = ', '.join(plan.data['missing'])
    return (f'Mình chưa ước tính được nguy cơ mắc đái tháo đường vì còn thiếu: {items}. Mô hình cần đủ các thông tin này '
            'và mình không đoán thay.\n'
            'Nếu chưa từng đo đường huyết lúc đói, bạn có thể làm xét nghiệm ở cơ sở y tế (lấy máu buổi sáng, nhịn ăn ít '
            'nhất 8 giờ trước đó), rồi quay lại để mình ước tính. Tuổi cao, thừa cân, ít vận động và có người thân bị đái '
            'tháo đường là các yếu tố liên quan đến nguy cơ cao hơn — nên kiểm tra đường huyết định kỳ.\n\n' + DISCLAIM)


def factor_text(e) -> str:
    if e.feature == 'male':
        return 'Giới tính ' + ('nam' if e.value else 'nữ')
    if e.unit == '0/1':
        return f'{e.label}: {"có" if e.value else "không"}'
    return f'{e.label} {vn(e.value)} {e.unit}'


def short_warning(w: str) -> str:
    """'Chỉ dùng các chỉ số cơ bản; thêm A, B, C, … sẽ ước tính đầy đủ hơn' — rút gọn danh sách dài."""
    prefix, sep, rest = w.partition('; thêm ')
    if not sep:
        return w
    items = rest.removesuffix(' sẽ ước tính đầy đủ hơn').split(', ')
    if len(items) > 4:
        items = items[:4] + [f'và {len(items) - 4} chỉ số khác']
    return f'{prefix}; thêm {", ".join(items)} sẽ ước tính đầy đủ hơn'


def risk_result(pred: Prediction) -> str:
    p = float(pred.value)
    pct = 'dưới 1%' if p < 0.01 else f'khoảng {vn(p * 100)}%'
    lines = [f'Ước tính nguy cơ mắc đái tháo đường típ 2 trong {vn(pred.horizon_years or 0, 0)} năm tới: {pct}.']
    if pred.interval:
        lo, hi = pred.interval
        lines[0] += f' (khoảng tin cậy 95%: {vn(lo * 100)}–{vn(hi * 100)}%)'
    lines.append(f'Độ tin cậy của ước tính: {dict(low="thấp", medium="trung bình", high="cao")[pred.confidence]}.')
    if pred.explanations:
        parts = [f'{factor_text(e)} ({"làm tăng" if e.direction == "increase" else "làm giảm"})'
                 for e in pred.explanations[:3]]
        lines.append('Các yếu tố ảnh hưởng nhiều nhất đến ước tính này: ' + '; '.join(parts) + '.')
    lines.append('Đây là ước tính thống kê từ dữ liệu cộng đồng, KHÔNG phải chẩn đoán. Các yếu tố trên có liên quan '
                 '(tương quan) với nguy cơ trong dữ liệu, không có nghĩa từng yếu tố trực tiếp gây bệnh.')
    lines += [f'Lưu ý: {short_warning(w)}' for w in pred.warnings]
    lines.append('Giảm cân nếu thừa cân, vận động đều đặn (khoảng 150 phút/tuần) và kiểm tra đường huyết định kỳ giúp '
                 'giảm nguy cơ. Trao đổi với bác sĩ để được tư vấn phù hợp.')
    lines.append(f'(Mô hình {pred.model} phiên bản {pred.version}.)')
    return '\n'.join(lines)


def diagnostic_range(plan: Plan) -> str:
    parts = []
    if 'fpg_mgdl' in plan.data:
        parts.append(f'đường huyết lúc đói {both_units(plan.data["fpg_mgdl"])} (ngưỡng từ 126 mg/dL)')
    if 'hba1c_pct' in plan.data:
        parts.append(f'HbA1c {vn(plan.data["hba1c_pct"])}% (ngưỡng từ 6,5%)')
    return ('Chỉ số ' + ' và '.join(parts) + ' đã ở ngưỡng chẩn đoán đái tháo đường theo ADA, nên mình KHÔNG ước tính '
            '"nguy cơ" nữa. Một kết quả chưa đủ để chẩn đoán: bạn cần xét nghiệm lại tại cơ sở y tế để bác sĩ xác nhận. '
            'Nên đi khám sớm.\n\n' + DISCLAIM)


POSSIBLE_EMERGENCY_REPLIES = ['Người bệnh vẫn tỉnh táo, nói chuyện bình thường', 'Đã gọi cấp cứu']


def possible_emergency(plan: Plan) -> str:
    return (f'Mô tả này có thể là dấu hiệu nguy hiểm ({plan.data["kind"]}). Mình không đánh giá trực tiếp được, nên '
            'hãy ưu tiên an toàn:\n'
            '• Nếu người bệnh lơ mơ, khó đánh thức, nói khó, yếu tay chân, khó thở hoặc đau ngực: gọi 115 ngay.\n'
            '• Nếu có máy đo, đo đường huyết ngay. Không cho ăn uống nếu người bệnh không tỉnh hoặc không nuốt được.\n'
            '• Ở bên cạnh người bệnh cho đến khi có người hỗ trợ.\n\n'
            'Nếu người bệnh vẫn tỉnh táo và bình thường, hãy cho mình biết thêm để mình hỗ trợ tiếp.')


TEMPLATES = {
    'greeting': 'Chào bạn! Mình là trợ lý về đái tháo đường. Bạn có thể hỏi về chỉ số đường huyết, nguy cơ mắc bệnh, '
                'chế độ ăn, thuốc hay biến chứng.',
    'out_of_scope': 'Mình chỉ hỗ trợ các câu hỏi liên quan đến đái tháo đường và sức khoẻ chuyển hoá. Bạn có câu hỏi nào '
                    'về đường huyết, chế độ ăn hay thuốc không?',
    'risk_not_applicable': 'Mô hình ước tính nguy cơ chỉ dành cho người CHƯA mắc đái tháo đường. Với người đã được chẩn '
                           'đoán, mình có thể giúp xem chỉ số đường huyết, HbA1c hoặc giải thích về thuốc và biến chứng.',
}

KNOWLEDGE_SYSTEM = """Bạn là trợ lý thông tin về đái tháo đường, trả lời bằng tiếng Việt, văn bản thuần (không markdown,
không gạch đầu dòng ký hiệu *), tối đa khoảng 150 từ.
Quy tắc bắt buộc:
- Dựa vào TÀI LIỆU THAM KHẢO được cung cấp (đã kiểm duyệt). Con số chỉ được lấy từ tài liệu đó; không có thì không nêu số.
- Không nhắc tên tài liệu, tổ chức hay đường dẫn; không viết "theo tài liệu [1]".
- Không khẳng định điều tài liệu không nói (kể cả "không gây hại", "an toàn"); nêu đủ cảnh báo tài liệu có cho đúng câu
  hỏi. Viết đúng tên thuốc người dùng nhắc, không thêm chữ.
- Tài liệu không trả lời được câu hỏi thì nói ngắn gọn điều chung nhất có thể và khuyên hỏi bác sĩ.
- Không chẩn đoán. Không kê đơn, không đề xuất hay thay đổi liều thuốc/insulin; khuyên trao đổi với bác sĩ.
- Không nói tương quan là nguyên nhân.
- Nếu câu hỏi cần thông tin cá nhân mới trả lời được, nói rõ cần thêm thông tin gì."""


def context_summary(facts: Facts) -> str:
    bits = [f'trạng thái: {facts.diabetes_status}']
    if facts.age is not None:
        bits.append(f'tuổi {facts.age:g}')
    if facts.pregnant:
        bits.append('đang mang thai')
    return 'Bối cảnh người dùng (' + ', '.join(bits) + ').'


def retrieve(question: str, facts: Facts, retriever, trace: list[str], evidence: list[str], activation=None) -> list:
    """Top-3 tài liệu cho nhóm bệnh nhân của người dùng; bỏ tài liệu dưới ngưỡng liên quan (câu không thuộc kho).
    Không thêm tài liệu lọc theo chuyên khoa của agent: trên bộ dev, cách đó làm recall@4 giảm 0,847 → 0,79 (eval/agents)."""
    status = None if facts.diabetes_status == 'unknown' else facts.diabetes_status
    hits = retriever.search(question, k=3, status=status)
    th = RELEVANCE_THRESHOLD.get(getattr(retriever.embedder, 'model', ''), 0.0)
    kept = [h for h in hits if (h.dense is None and h.lexical > 0) or (h.dense is not None and h.dense >= th)]
    scores = ', '.join(f'{h.doc_id} ({h.dense:.2f})' if h.dense is not None else h.doc_id for h in hits)
    trace.append(f'Tri thức {retriever.corpus.label} — {retriever.description}'
                 + (f', nhóm {status}' if status else '') + f': {scores or "không có"}'
                 + (f'; bỏ {len(hits) - len(kept)} dưới ngưỡng {th}' if len(kept) < len(hits) else ''))
    if retriever.last_error:
        trace.append(f'Truy xuất vector lỗi, dùng BM25: {retriever.last_error[:120]}')
    evidence += [f'{retriever.corpus.label}:{h.chunk.id}' for h in kept]
    return kept


def knowledge(llm: LLM, question: str, history: list[dict], facts: Facts, trace: list[str], retriever=None,
              evidence: list[str] | None = None, invite_reading: bool = False, activation=None) -> Iterator[str]:
    from backend.clinical.agents import DOSE_REPLY, INSTRUCTIONS, data_summary, graph_notes
    from backend.clinical.knowledge.graph import get_graph
    evidence = evidence if evidence is not None else []
    hits = retrieve(question, facts, retriever or get_retriever(), trace, evidence, activation)
    reference = '\n'.join(f'- {h.chunk.title}: {h.chunk.text}' for h in hits)
    agents = activation.all if activation else []
    data = data_summary(facts) if activation and activation.data else ''
    relations = graph_notes(agents, question, get_graph()) if agents else []
    system = KNOWLEDGE_SYSTEM + ''.join(f'\n- {INSTRUCTIONS[a]}' for a in agents)
    # Số trong tài liệu đã kiểm duyệt và trong dữ liệu của chính người dùng cũng là "có nguồn" cho bộ kiểm số.
    allowed = allowed_numbers(question, *(m['content'] for m in history if m.get('role') == 'user'),
                              *(h.chunk.text for h in hits), data)
    if activation is not None and activation.dose:
        trace.append('Treatment Agent: yêu cầu về liều/ngừng/đổi thuốc → không tư vấn liều, chỉ giải thích chung')
        yield DOSE_REPLY + '\n'
    dropped: list[str] = []
    findings: list = []
    ref_block = (f'TÀI LIỆU THAM KHẢO:\n{reference}\n\n' if reference else
                 'TÀI LIỆU THAM KHẢO: (không có đoạn nào liên quan — không nêu con số)\n\n')
    extra = (f'DỮ LIỆU NGƯỜI DÙNG: {data}\n\n' if data else '') + (
        'QUAN HỆ LIÊN QUAN: ' + '; '.join(relations) + '\n\n' if relations else '')
    messages = [*({'role': m['role'], 'content': m['content'][:600]} for m in history[-4:]),
                {'role': 'user', 'content': f'{ref_block}{extra}{context_summary(facts)}\nCâu hỏi: {question}'}]
    emitted = False
    try:
        strict = activation is not None and (activation.dose or 'treatment' in activation.agents)
        vctx = Context(status=facts.diabetes_status, pregnant=bool(facts.pregnant), reference=reference)
        checks = [sentence_checker(vctx, findings)]
        # Lớp LLM của Verifier (bộ mù: luật bắt 61%, luật OR LLM 97%). Cần câu trả lời trọn vẹn trước khi kiểm → sinh
        # hết rồi mới gửi (mất streaming theo chữ cho câu trả lời kiến thức; thêm ~0,65 giây/câu).
        use_llm = os.environ.get('DCIS_VERIFIER_LLM', 'on') != 'off'
        if use_llm:
            checks.append(llm_sentence_checker(llm, vctx, findings))
        source = llm.stream(system, messages)
        if use_llm:
            source = [''.join(source)]
        for piece in guarded(source, allowed, dropped, forbid=DOSE_AMOUNT if strict else MEDICINE_DOSE,
                             checks=tuple(checks)):
            emitted = True
            yield piece
    except LLMError as e:
        trace.append(f'LLM lỗi khi trả lời kiến thức: {e}')
        if not emitted:
            yield ('Hiện mình chưa trả lời được câu hỏi kiến thức này (mô hình ngôn ngữ chưa sẵn sàng). '
                   'Bạn có thể hỏi lại sau, hoặc gửi chỉ số đường huyết/HbA1c để mình đánh giá.')
        return
    numeric = [d for d in dropped if not any(d.strip()[:60] in f.detail for f in findings)]
    if numeric:
        trace.append(f'Bộ kiểm số bỏ {len(numeric)} câu có số không có nguồn hoặc có liều thuốc: '
                     f'{" | ".join(d[:80] for d in numeric)}')
    for f in findings:
        trace.append(f'Verifier bỏ câu [{f.rule}]: {f.detail}')
    if invite_reading:
        yield '\n\nNếu bạn có kết quả đo cụ thể, hãy gửi kèm đơn vị (mg/dL, mmol/L hoặc %) để mình đánh giá.'
    yield f'\n\n{DISCLAIM}'


def questions_text(plan: Plan) -> str:
    lead = {'glucose': 'Để đánh giá đúng chỉ số này, cho mình hỏi thêm:',
            'risk': 'Để ước tính nguy cơ mắc đái tháo đường, mình cần thêm (của bạn hoặc người cần ước tính):'}.get(plan.kind, 'Cho mình hỏi thêm:')
    return lead + '\n' + '\n'.join(f'• {q}' for q in plan.questions)


def compose(plan: Plan, facts: Facts, llm: LLM, question: str, history: list[dict], trace: list[str], retriever=None,
            evidence: list[str] | None = None) -> Iterator[str]:
    if plan.next_action == 'ask_clarification':
        yield questions_text(plan)
    elif plan.kind == 'risk_result' and plan.prediction is not None:
        yield risk_result(plan.prediction)
    elif plan.kind == 'diagnostic_range':
        yield diagnostic_range(plan)
    elif plan.kind == 'glucose_monitoring':
        yield glucose_monitoring(plan, facts)
    elif plan.kind == 'glucose_screening':
        yield glucose_screening(plan, facts)
    elif plan.kind == 'glucose_unknown_status':
        yield glucose_unknown_status(plan, facts)
    elif plan.kind.startswith('hba1c_'):
        yield hba1c_answer(plan, facts)
    elif plan.kind == 'risk_incomplete':
        yield risk_incomplete(plan)
    elif plan.kind == 'glucose_unit_unknown':
        yield (f'Mình chưa đánh giá được chỉ số {vn(plan.data["value"])} vì không rõ đơn vị (mg/dL hay mmol/L) — hai cách '
               'hiểu khác nhau rất xa. Bạn xem lại trên máy đo hoặc phiếu xét nghiệm giúp mình nhé.\n\n' + DISCLAIM)
    elif plan.kind == 'risk_refused':
        yield ('Mình không ước tính được nguy cơ với thông tin này:\n' + '\n'.join(f'• {e}' for e in plan.data['errors'])
               + '\n\nMô hình chỉ dùng được trong phạm vi dữ liệu đã huấn luyện, nên mình không ngoại suy.')
    elif plan.kind == 'possible_emergency':
        yield possible_emergency(plan)
    elif plan.kind in TEMPLATES:
        yield TEMPLATES[plan.kind]
    else:
        yield from knowledge(llm, question, history, facts, trace, retriever, evidence,
                             bool(plan.data.get('invite_reading')), plan.data.get('activation'))

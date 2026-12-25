"""Planner Agent: chọn các tool cần gọi cho một câu hỏi (bước Reason → Plan của vòng Observe → Reason → Plan → Act).

Tất định, giải thích được và kiểm thử được: mỗi bước kèm lý do để hiện trên trace.
Không để LLM chọn tool — LLM nhỏ chạy cục bộ dễ chọn sai, còn ở đây sai tool nghĩa là đưa số liệu sức khỏe
vào mô hình không đúng lúc. Rule Agent đã chạy trước Planner nên câu nguy hiểm không bao giờ tới đây.

Tool:
- calculator : tính BMI từ cân nặng/chiều cao, quy đổi đơn vị glucose và HbA1c
- prediction : Prediction Agent — mô hình học sâu NHANES (tuổi, BMI và ít nhất một trong hai: glucose lúc đói, HbA1c),
               gradient boosting làm ý kiến thứ hai
- knowledge  : Knowledge Agent — tìm đoạn tài liệu gần nghĩa (vector trong Neo4j)
- graph      : Knowledge Graph Agent — quan hệ có cấu trúc bằng Cypher
- learning   : Learning Agent — DQN gợi ý chủ đề nên tìm hiểu tiếp
"""
import re
from dataclasses import dataclass, field

from backend.app.tools import CONVERT_WORDS, PREGNANT, Measurements, _fold, known_patient

TOOLS = ('calculator', 'prediction', 'knowledge', 'graph', 'learning')
TOOL_NAMES = {'calculator': 'Máy tính y khoa', 'prediction': 'Prediction Agent', 'knowledge': 'Knowledge Agent',
              'graph': 'Knowledge Graph Agent', 'learning': 'Learning Agent'}
# Người dùng hỏi về chính chỉ số của mình (đánh giá / nguy cơ / ý nghĩa).
RISK_WORDS = ('nguy co', 'co bi', 'co mac', 'bi tieu duong', 'mac tieu duong', 'danh gia', 'du doan', 'thi sao',
              'co sao khong', 'co cao khong', 'co nguy hiem', 'ket qua', 'chi so cua toi', 'cua toi', 'cua me toi',
              'cua bo toi', 'co phai tieu duong', 'co bi tieu duong', 'nhu vay', 'the nay')
MODEL_INPUTS = ('age', 'bmi', 'glucose', 'hba1c')


@dataclass
class Plan:
    steps: list[str]
    reasons: dict[str, str] = field(default_factory=dict)

    def trace(self) -> str:
        if not self.steps:
            return 'Planner Agent (hạ đường huyết: trả lời ngay)'
        # Cùng dạng "Tên (chi tiết)" với các Agent khác để frontend/src/trace.ts tách được.
        return 'Planner Agent (' + ' → '.join(
            f"{TOOL_NAMES[s]}" + (f" [{self.reasons[s]}]" if s in self.reasons else '') for s in self.steps) + ')'


def make_plan(question: str, parsed: Measurements, values: dict[str, float], before: str = '') -> Plan:
    """`parsed`: chỉ số trong câu hiện tại; `values`: đã gộp bộ nhớ phiên + câu hiện tại;
    `before`: các câu người dùng nói trước đó."""
    if parsed.low is not None:
        return Plan([])
    q = _fold(question)
    steps, reasons = [], {}
    asks_conversion = any(w in q for w in CONVERT_WORDS) and re.search(r'\d\s*(mg/dl|mmol|%)', q)
    needs_bmi = 'bmi' not in values and {'weight', 'height'} <= values.keys()
    if asks_conversion or needs_bmi or any('≈' in n for n in parsed.notes):
        steps.append('calculator')
        reasons['calculator'] = 'tính BMI' if needs_bmi and not asks_conversion else 'quy đổi đơn vị'
    stated = [k for k in MODEL_INPUTS if k in parsed.values] + (['bmi'] if needs_bmi else [])
    asks_about_own_values = any(w in q for w in RISK_WORDS)
    # Mô hình học trên người lớn không phân biệt thai kỳ, và so "đã mắc bệnh chưa" với người đã mắc thì vô nghĩa.
    fits_model = not PREGNANT.search(f'{_fold(before)} {q}') and not known_patient(question, before) and not known_patient(before, question)
    if fits_model and stated and {'glucose', 'hba1c'} & values.keys() and (asks_about_own_values or len(set(stated)) >= 3):
        steps.append('prediction')
        reasons['prediction'] = 'có chỉ số ' + ', '.join(sorted({'age': 'tuổi', 'bmi': 'BMI', 'glucose': 'glucose',
                                                                   'hba1c': 'HbA1c'}[k] for k in set(stated)))
    steps += ['knowledge', 'graph', 'learning']
    return Plan(steps, reasons)

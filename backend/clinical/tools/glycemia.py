"""Phân loại chỉ số đường huyết (mg/dL) theo ADA Standards of Care.

Hai bối cảnh khác nhau, không dùng lẫn:
- `screening_category`: người CHƯA chẩn đoán — ngưỡng chẩn đoán (luồng A).
- `classify_reading`: người ĐÃ chẩn đoán — mục tiêu điều trị chung cho người lớn không mang thai (luồng B).
  Mục tiêu cá thể hóa (thai kỳ, trẻ em, người cao tuổi) do bác sĩ đặt; hàm này chỉ dùng mức chung.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ScreeningTest = Literal['fpg', 'hba1c', 'ogtt_2h', 'random']
ScreeningCategory = Literal['normal', 'prediabetes', 'diabetes_range', 'indeterminate']
ReadingCategory = Literal['hypo_level2', 'hypo_level1', 'below_target', 'in_target', 'above_target', 'high', 'very_high',
                          'context_needed']

HYPO_LEVEL1 = 70     # < 70 mg/dL
HYPO_LEVEL2 = 54     # < 54 mg/dL
PRE_MEAL_TARGET = (80, 130)
POST_MEAL_TARGET_MAX = 180
HIGH = 250           # TAR mức 2
VERY_HIGH = 300      # nên kiểm tra ceton nếu kèm triệu chứng/T1D
HBA1C_TARGET = 7.0   # %, mục tiêu chung cho nhiều người lớn không mang thai (ADA SoC 2025 §6); cá thể hoá bởi bác sĩ


def hypoglycemia_level(mgdl: float) -> Literal[0, 1, 2]:
    """Mức 1: 54–69; mức 2: < 54. Mức 3 là biến cố lâm sàng (thay đổi ý thức), không xác định được bằng số."""
    if mgdl < HYPO_LEVEL2:
        return 2
    if mgdl < HYPO_LEVEL1:
        return 1
    return 0


def screening_category(test: ScreeningTest, value: float, classic_symptoms: bool = False) -> ScreeningCategory:
    """Ngưỡng chẩn đoán ADA. `value`: mg/dL, riêng `hba1c` là %.

    'diabetes_range' KHÔNG phải chẩn đoán: cần xét nghiệm xác nhận (trừ khi có triệu chứng kinh điển + random ≥ 200).
    Glucose ngẫu nhiên không phân loại được tiền đái tháo đường → 'indeterminate' nếu < 200.
    """
    if value <= 0:
        raise ValueError('Giá trị phải dương')
    if test == 'fpg':
        return 'diabetes_range' if value >= 126 else 'prediabetes' if value >= 100 else 'normal'
    if test == 'hba1c':
        return 'diabetes_range' if value >= 6.5 else 'prediabetes' if value >= 5.7 else 'normal'
    if test == 'ogtt_2h':
        return 'diabetes_range' if value >= 200 else 'prediabetes' if value >= 140 else 'normal'
    if test == 'random':
        return 'diabetes_range' if value >= 200 and classic_symptoms else 'indeterminate'
    raise ValueError(f'Xét nghiệm không hỗ trợ: {test}')


@dataclass(frozen=True)
class ReadingAssessment:
    category: ReadingCategory
    hypo_level: int
    check_ketones: bool       # gợi ý kiểm tra ceton (≥ 300, hoặc ≥ 250 ở T1D) — Triage quyết định mức khẩn cấp


def classify_reading(mgdl: float, timing: str, type1: bool = False) -> ReadingAssessment:
    """Một lần đo của người đã chẩn đoán. Thời điểm chưa rõ → chỉ kết luận được khi < 70 hoặc > 180 mg/dL."""
    if mgdl <= 0:
        raise ValueError('Giá trị phải dương')
    level = hypoglycemia_level(mgdl)
    ketones = mgdl >= VERY_HIGH or (type1 and mgdl >= HIGH)
    if level:
        return ReadingAssessment('hypo_level2' if level == 2 else 'hypo_level1', level, False)
    if mgdl >= VERY_HIGH:
        return ReadingAssessment('very_high', 0, ketones)
    if mgdl >= HIGH:
        return ReadingAssessment('high', 0, ketones)
    if timing in ('fasting', 'pre_meal'):
        lo, hi = PRE_MEAL_TARGET
        category = 'below_target' if mgdl < lo else 'in_target' if mgdl <= hi else 'above_target'
        return ReadingAssessment(category, 0, ketones)
    if timing == 'post_meal_2h':
        return ReadingAssessment('in_target' if mgdl < POST_MEAL_TARGET_MAX else 'above_target', 0, ketones)
    if mgdl > POST_MEAL_TARGET_MAX:
        # Cao hơn cả mục tiêu trước ăn lẫn sau ăn → kết luận như nhau dù đo lúc nào; không cần hỏi thời điểm.
        return ReadingAssessment('above_target', 0, ketones)
    return ReadingAssessment('context_needed', 0, ketones)

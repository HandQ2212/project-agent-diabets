"""Đơn vị glucose và HbA1c."""
from __future__ import annotations

import re
from typing import Literal

GlucoseUnit = Literal['mg/dL', 'mmol/L']
UnitCertainty = Literal['certain', 'likely', 'ambiguous']

MGDL_PER_MMOLL = 18.016   # khối lượng mol glucose 180.16 g/mol


def mgdl_to_mmoll(value: float) -> float:
    return value / MGDL_PER_MMOLL


def mmoll_to_mgdl(value: float) -> float:
    return value * MGDL_PER_MMOLL


def normalize_glucose_unit(raw: str | None) -> GlucoseUnit | None:
    """'mg/dl', 'mgdl', 'mg%' → 'mg/dL'; 'mmol', 'mmol/l', 'mM' → 'mmol/L'; không nhận ra → None."""
    if not raw:
        return None
    s = re.sub(r'\s+', '', raw).lower()
    if s in {'mg/dl', 'mgdl', 'mg%', 'mg/100ml'}:
        return 'mg/dL'
    if s in {'mmol/l', 'mmol', 'mmoll', 'mm'}:
        return 'mmol/L'
    return None


def infer_glucose_unit(value: float) -> tuple[GlucoseUnit | None, UnitCertainty]:
    """Đoán đơn vị khi người dùng không nói.

    - > 60: chỉ có thể là mg/dL (60 mmol/L ≈ 1080 mg/dL, ngoài thực tế lâm sàng).
    - < 20: gần như chắc là mmol/L (< 20 mg/dL hiếm và máy đo thường báo "LO"), nhưng chỉ là "likely".
    - 20–60: mơ hồ — có thể là hạ đường huyết nặng (mg/dL) hoặc tăng rất cao (mmol/L) → phải hỏi lại.
    """
    if value <= 0:
        raise ValueError('Giá trị glucose phải dương')
    if value > 60:
        return 'mg/dL', 'certain'
    if value < 20:
        return 'mmol/L', 'likely'
    return None, 'ambiguous'


def glucose_to_mgdl(value: float, unit: GlucoseUnit) -> float:
    return value if unit == 'mg/dL' else mmoll_to_mgdl(value)


# HbA1c: NGSP (%) ↔ IFCC (mmol/mol), và đường huyết trung bình ước tính (ADAG, Nathan 2008).
def hba1c_percent_to_mmolmol(percent: float) -> float:
    return (percent - 2.15) * 10.929


def hba1c_mmolmol_to_percent(mmolmol: float) -> float:
    return mmolmol / 10.929 + 2.15


def estimated_average_glucose_mgdl(hba1c_percent: float) -> float:
    return 28.7 * hba1c_percent - 46.7


def hba1c_plausible(percent: float) -> bool:
    return 3.0 <= percent <= 20.0


# Mỡ máu: hệ số mg/dL ↔ mmol/L theo khối lượng mol (triglycerid ~885,7 g/mol; cholesterol 386,65 g/mol).
MGDL_PER_MMOLL_TG = 88.57
MGDL_PER_MMOLL_CHOL = 38.67   # cholesterol toàn phần, HDL, LDL

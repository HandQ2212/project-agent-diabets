"""Chức năng thận: eGFR CKD-EPI 2021 (không dùng hệ số chủng tộc), phân giai đoạn KDIGO."""
from __future__ import annotations

from typing import Literal

UMOL_PER_MGDL_CREATININE = 88.4


def creatinine_umol_to_mgdl(umol_per_l: float) -> float:
    return umol_per_l / UMOL_PER_MGDL_CREATININE


def egfr_ckd_epi_2021(scr_mgdl: float, age: int, sex: Literal['female', 'male']) -> float:
    """eGFR (mL/phút/1,73 m²) từ creatinine huyết thanh. Chỉ áp dụng cho người ≥ 18 tuổi."""
    if scr_mgdl <= 0:
        raise ValueError('Creatinine phải dương')
    if age < 18:
        raise ValueError('CKD-EPI 2021 chỉ dành cho người ≥ 18 tuổi')
    kappa, alpha, factor = (0.7, -0.241, 1.012) if sex == 'female' else (0.9, -0.302, 1.0)
    ratio = scr_mgdl / kappa
    return 142 * min(ratio, 1) ** alpha * max(ratio, 1) ** -1.200 * 0.9938 ** age * factor


def gfr_category(egfr: float) -> Literal['G1', 'G2', 'G3a', 'G3b', 'G4', 'G5']:
    for limit, cat in ((90, 'G1'), (60, 'G2'), (45, 'G3a'), (30, 'G3b'), (15, 'G4')):
        if egfr >= limit:
            return cat
    return 'G5'


def albuminuria_category(uacr_mg_per_g: float) -> Literal['A1', 'A2', 'A3']:
    if uacr_mg_per_g < 30:
        return 'A1'
    return 'A2' if uacr_mg_per_g <= 300 else 'A3'

"""Biến đầu vào của mô hình nguy cơ — nguồn sự thật chung cho train và cho model.json mà backend đọc.

Hai biến thể:
  core  — 5 chỉ số người dùng thường biết (tuổi, giới, BMI, đường huyết đói, HbA1c): Clinical Interview hỏi được.
  full  — thêm vòng eo, huyết áp, mỡ máu, men gan, gan nhiễm mỡ, rượu, thuốc lá, vận động (cần phiếu xét nghiệm).
Biến lệch phải (TG, men gan, rượu) được lấy log để quan hệ với log-hazard gần tuyến tính hơn.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# name → (đơn vị chuẩn, phép biến đổi, nhãn tiếng Việt)
FEATURES: dict[str, tuple[str, str, str]] = {
    'age': ('năm', 'identity', 'Tuổi'),
    'male': ('0/1', 'identity', 'Giới nam'),
    'bmi': ('kg/m2', 'identity', 'BMI'),
    'fpg_mgdl': ('mg/dL', 'identity', 'Đường huyết lúc đói'),
    'hba1c_pct': ('%', 'identity', 'HbA1c'),
    'waist_cm': ('cm', 'identity', 'Vòng eo'),
    'sbp': ('mmHg', 'identity', 'Huyết áp tâm thu'),
    'dbp': ('mmHg', 'identity', 'Huyết áp tâm trương'),
    'tg_mgdl': ('mg/dL', 'log', 'Triglycerid'),
    'hdl_mgdl': ('mg/dL', 'identity', 'HDL-cholesterol'),
    'tc_mgdl': ('mg/dL', 'identity', 'Cholesterol toàn phần'),
    'alt': ('U/L', 'log', 'ALT'),
    'ast': ('U/L', 'log', 'AST'),
    'ggt': ('U/L', 'log', 'GGT'),
    'fatty_liver': ('0/1', 'identity', 'Gan nhiễm mỡ (siêu âm)'),
    'ethanol_g_wk': ('g/tuần', 'log1p', 'Lượng rượu'),
    'smoking_current': ('0/1', 'identity', 'Đang hút thuốc'),
    'smoking_past': ('0/1', 'identity', 'Đã từng hút thuốc'),
    'exercise': ('0/1', 'identity', 'Tập thể dục đều'),
}

CORE = ['age', 'male', 'bmi', 'fpg_mgdl', 'hba1c_pct']
FULL = list(FEATURES)
FEATURE_SETS = {'core': CORE, 'full': FULL}

_TRANSFORMS = {'identity': lambda x: x, 'log': np.log, 'log1p': np.log1p}


def transform(df: pd.DataFrame, names: list[str]) -> pd.DataFrame:
    """Ma trận thiết kế: áp phép biến đổi của từng biến (cùng công thức backend dùng lúc suy luận)."""
    return pd.DataFrame({n: _TRANSFORMS[FEATURES[n][1]](df[n].astype(float)) for n in names}, index=df.index)


def domain(df: pd.DataFrame, names: list[str]) -> dict[str, dict]:
    """Miền dữ liệu huấn luyện trên thang gốc: min/max (chặn cứng) và p1/p99 (ngoài khoảng → độ tin cậy thấp)."""
    out = {}
    for n in names:
        s = df[n].astype(float)
        out[n] = {'min': float(s.min()), 'max': float(s.max()),
                  'p01': float(s.quantile(0.01)), 'p99': float(s.quantile(0.99))}
    return out

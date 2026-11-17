"""Đọc và làm sạch NAGALA (NAfld in the Gifu Area, Longitudinal Analysis).

Cohort khám sức khỏe định kỳ ở Gifu, Nhật Bản; mỗi người một dòng, có thời gian theo dõi và nhãn mắc ĐTĐ mới.
Phát hiện khi khảo sát (docs/HANDOFF.md §6):
  - Cột giới tính ghi "1:Men, 2:Women" nhưng giá trị là 0/1; đối chiếu cột cờ vòng eo (≥90 nam, ≥80 nữ) → 1 = nam.
  - `Obesity phenotype 1-8` có mã 0–111 không khớp mô tả → bỏ.
  - Vòng eo < 50 cm ở người lớn là lỗi nhập → coi là thiếu.
  - Cột trùng đơn vị (mg/dL & mmol/L, HbA1c % & mmol/mol) → giữ một đơn vị.
  - HDL thiếu ở 11 người (bản mmol/L ghi 0) → coi là thiếu.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

DEFAULT_PATH = Path('data/raw/nagala/nagala.xlsx')
DAYS_PER_YEAR = 365.25

RAW_TO_CANON = {
    'Patient Number': 'subject_id',
    'Sex, 1:Men, 2:Women': 'male',
    'Baseline Age, yrs': 'age',
    'Baseline Ethanol consumption g/wk': 'ethanol_g_wk',
    'Baseline Fatty liver 0/1': 'fatty_liver',
    'Baseline BMI, kg/m2': 'bmi',
    'Baseline Waist circumference(WC), cm': 'waist_cm',
    'Baseline WC≥90 in Men, ≥80 in Women 0/1': 'waist_flag',
    'Follow up duration, days': 'followup_days',
    'Baseline ALT, IU/L': 'alt',
    'Baseline AST, IU/L': 'ast',
    'Baseline Habit of exercise 0/1': 'exercise',
    'Baseline GGT, IU/L': 'ggt',
    'Baseline HDL-cholesterol, mg/dL': 'hdl_mgdl',
    'Baseline Total Cholesterol, mg/dL': 'tc_mgdl',
    'Baseline Triglycerides, mg/dL': 'tg_mgdl',
    'Baseline HbA1c, %': 'hba1c_pct',
    'Baseline Smoking status, 1:never, 2:past, 3:current': 'smoking',
    'Baseline Fasting plasma glucose, mg/dl': 'fpg_mgdl',
    'Baseline Systolic blood pressure, mmHg': 'sbp',
    'Baseline Diastolic blood pressure, mmHg': 'dbp',
    'Incident DM 0/1': 'event',
}


def check_sex_coding(raw: pd.DataFrame) -> float:
    """Tỷ lệ dòng mà cờ vòng eo khớp giả thuyết 1 = nam (ngưỡng 90 cm nam, 80 cm nữ)."""
    male = raw['Sex, 1:Men, 2:Women'] == 1
    waist = raw['Baseline Waist circumference(WC), cm']
    expected = np.where(male, waist >= 90, waist >= 80).astype(int)
    return float((expected == raw['Baseline WC≥90 in Men, ≥80 in Women 0/1']).mean())


def load_nagala(path: Path = DEFAULT_PATH) -> tuple[pd.DataFrame, dict]:
    """Trả về (dữ liệu sạch, báo cáo chất lượng). Chỉ giữ người đủ mọi biến dùng cho huấn luyện."""
    raw = pd.read_excel(path)
    report: dict = {'raw_rows': int(len(raw)), 'raw_columns': int(raw.shape[1])}
    report['sex_coding_agreement_if_1_is_male'] = check_sex_coding(raw)
    if report['sex_coding_agreement_if_1_is_male'] < 0.95:
        raise ValueError('Mã hóa giới tính không như đã khảo sát — kiểm tra lại dữ liệu')

    df = raw[list(RAW_TO_CANON)].rename(columns=RAW_TO_CANON)
    if not df['subject_id'].is_unique:
        raise ValueError('NAGALA phải có mỗi người một dòng')

    report['waist_lt_50_set_missing'] = int((df['waist_cm'] < 50).sum())
    df.loc[df['waist_cm'] < 50, 'waist_cm'] = np.nan
    df['followup_years'] = df['followup_days'] / DAYS_PER_YEAR
    df['smoking_current'] = (df['smoking'] == 3).astype(int)
    df['smoking_past'] = (df['smoking'] == 2).astype(int)
    df = df.drop(columns=['waist_flag', 'followup_days', 'smoking'])

    report['missing_by_column'] = {c: int(n) for c, n in df.isna().sum().items() if n}
    before = len(df)
    df = df.dropna().reset_index(drop=True)
    report['dropped_incomplete_rows'] = int(before - len(df))
    report['rows'] = int(len(df))
    report['events'] = int(df['event'].sum())
    report['followup_years'] = {q: float(df['followup_years'].quantile(v))
                                for q, v in [('min', 0), ('median', .5), ('max', 1)]}
    return df, report

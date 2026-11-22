"""Đọc và làm sạch cohort Rich Healthcare (Trung Quốc) — Chen và cộng sự, BMJ Open 2018;8:e021768.

Nguồn: Dryad doi:10.5061/dryad.ft8750v (bản sao Zenodo 4997196), giấy phép CC0, file
"RC Health Care Data-20180820.xlsx" (MD5 b468cc3704b11ba1bd21532451fe2856). Lưu tại data/raw/rich_healthcare/.

211.833 người ≥ 20 tuổi khám sức khỏe ở 32 điểm / 11 thành phố (2010–2016), đã loại người có ĐTĐ hoặc
FPG ≥ 7,0 mmol/L lúc đầu và người theo dõi < 2 năm. Phát hiện khi khảo sát (17–22/11/2026):
  - Cột "censor of diabetes at followup(1, Yes; 0, No)" thực ra là CỜ MẮC BỆNH (tổng 4.174 = số ca trong bài báo);
    ca mắc = FPG lần cuối ≥ 7,0 mmol/L (3.404) và/hoặc tự khai được chẩn đoán.
  - KHÔNG có HbA1c. HDL, LDL, AST thiếu 44–58%; hút thuốc/rượu thiếu 72% → không dùng (thiếu phụ thuộc điểm khám).
  - Tiền sử gia đình chỉ 2% "có" (có lẽ ghi thiếu) và không có trong NAGALA → không dùng làm biến.
  - Theo dõi 2,0–7,6 năm (trung vị 3,0) → mốc dự báo 3 năm (mốc 5 năm chỉ còn ~8,9 nghìn người biết chắc trạng thái).
  - Giá trị phi lý: FPG < 2,8 mmol/L, triglycerid hoặc ALT ≤ 0 → coi là thiếu.
Đơn vị được quy về mg/dL như NAGALA để dùng chung tên biến (fpg_mgdl, tc_mgdl, tg_mgdl).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from backend.clinical.tools.units import MGDL_PER_MMOLL, MGDL_PER_MMOLL_CHOL, MGDL_PER_MMOLL_TG

DEFAULT_PATH = Path('data/raw/rich_healthcare/rc_health_care_20180820.xlsx')

RAW_TO_CANON = {
    'id': 'subject_id',
    'Age (y)': 'age',
    'Gender(1, male; 2, female)': 'gender',
    'site': 'site',
    'BMI(kg/m2)': 'bmi',
    'SBP(mmHg)': 'sbp',
    'DBP(mmHg)': 'dbp',
    'FPG (mmol/L)': 'fpg_mmol',
    'Cholesterol(mmol/L)': 'tc_mmol',
    'Triglyceride(mmol/L)': 'tg_mmol',
    'ALT(U/L)': 'alt',
    'censor of diabetes at followup(1, Yes; 0, No)': 'event',
    'year of followup': 'followup_years',
    'family histroy of diabetes(1,Yes;0,No)': 'family_history',
}
USED = ['age', 'male', 'bmi', 'fpg_mgdl', 'sbp', 'dbp', 'tc_mgdl', 'tg_mgdl', 'alt']


def load_rich_healthcare(path: Path = DEFAULT_PATH) -> tuple[pd.DataFrame, dict]:
    """Trả về (dữ liệu sạch, báo cáo chất lượng). Giữ người đủ mọi biến trong USED (complete-case)."""
    raw = pd.read_excel(path)
    report: dict = {'raw_rows': int(len(raw)), 'raw_columns': int(raw.shape[1])}
    missing_cols = set(RAW_TO_CANON) - set(raw.columns)
    if missing_cols:
        raise ValueError(f'Thiếu cột: {sorted(missing_cols)}')
    df = raw[list(RAW_TO_CANON)].rename(columns=RAW_TO_CANON)
    if not df['subject_id'].is_unique:
        raise ValueError('Rich Healthcare phải có mỗi người một dòng')
    if int(df['event'].sum()) != 4174:
        raise ValueError('Số ca mắc khác bài báo (4.174) — kiểm tra lại nghĩa cột nhãn')

    df['male'] = (df['gender'] == 1).astype(int)
    report['implausible_set_missing'] = {
        'fpg_lt_2.8_mmol': int((df['fpg_mmol'] < 2.8).sum()),
        'tg_le_0': int((df['tg_mmol'] <= 0).sum()),
        'alt_le_0': int((df['alt'] <= 0).sum()),
    }
    df.loc[df['fpg_mmol'] < 2.8, 'fpg_mmol'] = np.nan
    df.loc[df['tg_mmol'] <= 0, 'tg_mmol'] = np.nan
    df.loc[df['alt'] <= 0, 'alt'] = np.nan
    df['fpg_mgdl'] = df['fpg_mmol'] * MGDL_PER_MMOLL
    df['tc_mgdl'] = df['tc_mmol'] * MGDL_PER_MMOLL_CHOL
    df['tg_mgdl'] = df['tg_mmol'] * MGDL_PER_MMOLL_TG
    df = df[['subject_id', 'site', 'family_history', *USED, 'followup_years', 'event']]

    report['missing_by_column'] = {c: int(n) for c, n in df[USED].isna().sum().items() if n}
    before = len(df)
    df = df.dropna(subset=USED).reset_index(drop=True)
    report['dropped_incomplete_rows'] = int(before - len(df))
    report['rows'] = int(len(df))
    report['events'] = int(df['event'].sum())
    report['sites'] = int(df['site'].nunique())
    report['followup_years'] = {q: float(df['followup_years'].quantile(v))
                                for q, v in [('min', 0), ('median', .5), ('max', 1)]}
    return df, report

"""Cấu hình từng mô hình nguy cơ: dữ liệu, mốc thời gian, biến, mục đích sử dụng, giới hạn, kiểm định ngoài.

Pipeline (ml/risk/train.py) giống nhau cho mọi mô hình; chỉ cấu hình khác. Thêm mô hình mới = thêm một RiskConfig.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pandas as pd

from ml.risk import features as F
from ml.risk.nagala import DEFAULT_PATH as NAGALA_PATH
from ml.risk.nagala import load_nagala
from ml.risk.rich_healthcare import DEFAULT_PATH as RC_PATH
from ml.risk.rich_healthcare import load_rich_healthcare

Loader = Callable[[Path], tuple[pd.DataFrame, dict]]


@dataclass(frozen=True)
class ExternalData:
    name: str
    description: str
    loader: Loader
    default_path: Path


@dataclass(frozen=True)
class RiskConfig:
    name: str
    version: str
    horizon: float
    dataset: str
    population_warning: str
    intended_use: str
    loader: Loader
    default_path: Path
    feature_sets: dict[str, list[str]]
    variant_preference: list[str]
    out_of_scope: list[str]
    limitations: list[str]
    n_boot: int = 500
    external: tuple[ExternalData, ...] = field(default_factory=tuple)
    eligible_statuses: tuple[str, ...] = ('no_diabetes', 'prediabetes', 'unknown')


NAGALA = ExternalData(
    name='NAGALA', description='Cohort khám sức khỏe Gifu, Nhật Bản (15.450 người; chỉ FPG < 110 mg/dL)',
    loader=load_nagala, default_path=NAGALA_PATH)

T2D_RISK_5Y = RiskConfig(
    name='t2d_risk_5y', version='1.0.0', horizon=5.0,
    dataset='NAGALA (Gifu, Nhật Bản) — cohort khám sức khỏe định kỳ',
    population_warning='Mô hình huấn luyện trên dân số Nhật Bản; chưa kiểm định trên người Việt Nam',
    intended_use=('Ước tính nguy cơ mắc đái tháo đường típ 2 trong 5 năm tới ở người trưởng thành CHƯA được chẩn đoán '
                  'đái tháo đường, có đường huyết lúc đói < 110 mg/dL và HbA1c < 6,5%. Là ước tính nguy cơ, '
                  'KHÔNG phải chẩn đoán.'),
    loader=load_nagala, default_path=NAGALA_PATH,
    feature_sets={'core': F.CORE, 'full': F.FULL}, variant_preference=['full', 'core'],
    out_of_scope=['Người đã được chẩn đoán đái tháo đường (bất kỳ típ nào)',
                  'Người có đường huyết đói ≥ 110 mg/dL hoặc HbA1c ≥ 6,5% (ngoài miền huấn luyện / ngưỡng chẩn đoán)',
                  'Phụ nữ mang thai, người < 18 hoặc > 79 tuổi',
                  'Chẩn đoán đái tháo đường hoặc quyết định điều trị'],
    limitations=['Dân số Nhật Bản khám sức khỏe định kỳ; chưa kiểm định ngoài (external validation) trên người Việt.',
                 'Ca mắc hiếm (~2,4%) và test chỉ có vài chục ca trước 5 năm → khoảng tin cậy rộng.',
                 'Định nghĩa ca mắc theo dữ liệu gốc; thời điểm mắc là lần khám phát hiện, không phải thời điểm khởi phát.',
                 'Đầu vào ngoài miền huấn luyện bị từ chối; gần biên miền thì độ tin cậy thấp.',
                 'Mối liên quan trong mô hình là tương quan, không phải quan hệ nhân quả.'],
)

CN_CORE = ['age', 'male', 'bmi', 'fpg_mgdl']
CN_FULL = [*CN_CORE, 'sbp', 'dbp', 'tc_mgdl', 'tg_mgdl', 'alt']

T2D_RISK_3Y_CN = RiskConfig(
    name='t2d_risk_3y_cn', version='1.0.0', horizon=3.0,
    dataset='Rich Healthcare (32 điểm khám, 11 thành phố Trung Quốc, 2010–2016) — Chen 2018, Dryad CC0',
    population_warning='Mô hình huấn luyện trên người Trung Quốc khám sức khỏe định kỳ; chưa kiểm định trên người Việt Nam',
    intended_use=('Ước tính nguy cơ mắc đái tháo đường típ 2 trong 3 năm tới ở người trưởng thành CHƯA được chẩn đoán '
                  'đái tháo đường, có đường huyết lúc đói < 126 mg/dL (7,0 mmol/L). Là ước tính nguy cơ, '
                  'KHÔNG phải chẩn đoán.'),
    loader=load_rich_healthcare, default_path=RC_PATH,
    feature_sets={'core': CN_CORE, 'full': CN_FULL}, variant_preference=['full', 'core'],
    n_boot=200,   # test ~42 nghìn người: 200 lần bootstrap đã đủ ổn định, 500 lần tốn ~20 phút
    external=(NAGALA,),
    out_of_scope=['Người đã được chẩn đoán đái tháo đường (bất kỳ típ nào)',
                  'Người có đường huyết đói ≥ 126 mg/dL hoặc HbA1c ≥ 6,5% (ngưỡng chẩn đoán — cần xét nghiệm xác nhận)',
                  'Phụ nữ mang thai, người < 20 tuổi',
                  'Chẩn đoán đái tháo đường hoặc quyết định điều trị'],
    limitations=['Dân số Trung Quốc khám sức khỏe định kỳ; chưa kiểm định trên người Việt (kiểm định ngoài trên NAGALA, Nhật Bản).',
                 'Không có HbA1c trong dữ liệu; người có HbA1c nên dùng thêm mô hình t2d_risk_5y (NAGALA).',
                 'Ca mắc xác định chủ yếu bằng FPG lần khám cuối ≥ 7,0 mmol/L hoặc tự khai — không có nghiệm pháp dung '
                 'nạp glucose/HbA1c, nên có thể bỏ sót ca mắc.',
                 'Theo dõi 2–7,6 năm (trung vị 3 năm); hơn một nửa bị kiểm duyệt trước mốc 3 năm.',
                 'Đầu vào ngoài miền huấn luyện bị từ chối; gần biên miền thì độ tin cậy thấp.',
                 'Mối liên quan trong mô hình là tương quan, không phải quan hệ nhân quả.'],
)

CONFIGS: dict[str, RiskConfig] = {c.name: c for c in (T2D_RISK_5Y, T2D_RISK_3Y_CN)}

"""Hợp đồng chung cho mọi mô hình ML/DL mà agent gọi như công cụ (REBUILD.md §4).

Agent không tự nghĩ ra kết quả dự đoán: nó gọi `PredictiveTool`, nhận `Prediction` có cấu trúc rồi diễn giải.
Mô hình không train trong lúc phục vụ — chỉ nạp artifact đã duyệt.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

if TYPE_CHECKING:   # tránh import vòng: state.py dùng Prediction
    from backend.clinical.state import PatientContext

Confidence = Literal['low', 'medium', 'high']


class Explanation(BaseModel):
    feature: str
    label: str                     # tên tiếng Việt cho Composer
    value: float                   # giá trị đầu vào trên thang gốc (đã quy đổi đơn vị chuẩn)
    unit: str
    contribution: float            # đóng góp vào log-hazard so với người "trung bình" của dữ liệu huấn luyện
    direction: Literal['increase', 'decrease']


class Prediction(BaseModel):
    value: float | list[float]                 # vd. xác suất mắc trong 5 năm (0–1)
    interval: tuple[float, float] | None = None
    confidence: Confidence
    explanations: list[Explanation] = Field(default_factory=list)
    model: str
    version: str
    variant: str | None = None
    horizon_years: float | None = None          # mốc thời gian của xác suất (vd. 3 hoặc 5 năm)
    intended_use: str
    warnings: list[str] = Field(default_factory=list)
    inputs_used: dict[str, float] = Field(default_factory=dict)   # sau quy đổi — lưu vết/audit
    inputs_hash: str | None = None


class PredictionError(ValueError):
    """Đầu vào không hợp lệ/không đủ điều kiện. `errors` là danh sách thông điệp tiếng Việt cho Orchestrator."""

    def __init__(self, errors: list[str]):
        super().__init__('; '.join(errors))
        self.errors = errors


@runtime_checkable
class PredictiveTool(Protocol):
    name: str
    version: str
    intended_use: str
    eligible_statuses: frozenset[str]

    def check_eligibility(self, context: PatientContext) -> list[str]:
        """Người dùng có thuộc nhóm mô hình được thiết kế cho không (Verifier chặn khi gọi sai nhóm)."""
        ...

    def missing_inputs(self, inputs: dict) -> list[str]:
        """Biến còn thiếu để chạy được biến thể tối thiểu — Clinical Interview dùng để chọn câu hỏi."""
        ...

    def validate(self, inputs: dict) -> list[str]:
        """Thiếu/sai đơn vị/ngoài miền → danh sách lỗi. KHÔNG đoán thay người dùng."""
        ...

    def predict(self, inputs: dict, context: PatientContext | None = None) -> Prediction:
        ...

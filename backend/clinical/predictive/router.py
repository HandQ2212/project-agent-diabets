"""Prediction Agent (Smart Model Router): tự động chọn mô hình ML/DL phù hợp nhất với dữ liệu người dùng cung cấp.

Nguyên tắc:
- Không ép 1 mô hình duy nhất hay tự điền bừa giá trị thiếu (imputation mù).
- Kiểm tra dữ liệu hiện có (bảng chỉ số, HbA1c, hay chuỗi CGM) và miền hợp lệ [min, max].
- Ưu tiên mô hình có độ chính xác/đặc hiệu cao nhất mà dữ liệu hiện tại đáp ứng được:
    1. `glucose_forecast` (DL: LSTM/TCN) — khi có chuỗi CGM liên tục.
    2. `t2d_risk_5y` (ML: TreeEnsemble, full/minimal) — khi có FPG (< 110 mg/dL) + HbA1c.
    3. `t2d_risk_3y_cn` (ML: TreeEnsemble, full/minimal) — khi có FPG (<= 125 mg/dL), không cần HbA1c.
- Hỗ trợ đăng ký thêm mô hình mới (vd: `symptom_screening`, `lifestyle_risk`) qua `ModelSpec`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from backend.clinical.predictive.base import Prediction, PredictionError
from backend.clinical.predictive.forecast import Forecast, ForecastUnavailable, forecast
from backend.clinical.predictive.risk import get_risk_tool, pick_risk_tool
from backend.clinical.state import PatientContext


@dataclass(frozen=True)
class ModelSpec:
    name: str
    modality: str          # 'tabular_ml' | 'timeseries_dl'
    description: str
    priority: int          # nhỏ hơn = ưu tiên cao hơn khi cùng đủ điều kiện


DEFAULT_CATALOG: tuple[ModelSpec, ...] = (
    ModelSpec('glucose_forecast', 'timeseries_dl', 'DL (LSTM/TCN) dự báo đường huyết 30/60 phút từ CGM', 0),
    ModelSpec('t2d_risk_5y', 'tabular_ml', 'ML (TreeEnsemble) dự đoán nguy cơ ĐTĐ 5 năm (có HbA1c)', 1),
    ModelSpec('t2d_risk_3y_cn', 'tabular_ml', 'ML (TreeEnsemble) dự đoán nguy cơ ĐTĐ 3 năm (không cần HbA1c)', 2),
)


@dataclass
class RoutingResult:
    status: str                                    # 'predicted' | 'needs_more_info' | 'refused'
    selected_model: str | None = None
    modality: str | None = None
    reason: str = ''
    prediction: Prediction | None = None
    forecast: Forecast | None = None
    missing: list[str] = field(default_factory=list)
    errors: dict[str, list[str]] = field(default_factory=dict)
    upgrade_hint: str | None = None
    trace: list[str] = field(default_factory=list)


class PredictionAgent:
    """Agent dự đoán thông minh: đánh giá dữ liệu đầu vào → chọn đúng mô hình ML/DL → chạy suy luận."""

    def __init__(self, catalog: tuple[ModelSpec, ...] = DEFAULT_CATALOG):
        self.catalog = {m.name: m for m in catalog}

    def route_risk(self, inputs: dict, ctx: PatientContext | None = None) -> RoutingResult:
        """Chọn và chạy mô hình ML dự đoán nguy cơ phù hợp nhất từ `inputs` và `ctx`."""
        tool, errors = pick_risk_tool(inputs, ctx)
        if tool is not None:
            try:
                pred = tool.predict(inputs, ctx)
            except PredictionError as exc:
                return RoutingResult(
                    status='refused',
                    selected_model=tool.name,
                    modality=self.catalog[tool.name].modality,
                    reason=f'Mô hình {tool.name} từ chối dữ liệu đầu vào.',
                    errors={'input': exc.errors},
                    trace=[f'PredictionAgent: {tool.name} từ chối ({"; ".join(exc.errors)})'],
                )
            has_hba1c = 'hba1c' in inputs or 'hba1c_pct' in inputs
            if pred.model == 't2d_risk_5y':
                reason = f'Chọn {pred.model} ({pred.variant}) vì có cả đường huyết đói và HbA1c trong miền hợp lệ.'
                upgrade = None
            elif has_hba1c:
                reason = (f'Chọn {pred.model} ({pred.variant}) vì đường huyết đói vượt miền của t2d_risk_5y '
                          f'(< 110 mg/dL) nhưng hợp lệ với mô hình 3 năm.')
                upgrade = None
            else:
                reason = f'Chọn {pred.model} ({pred.variant}) vì chưa có HbA1c.'
                upgrade = 'Nếu bổ sung HbA1c (và FPG < 110 mg/dL), hệ thống có thể nâng cấp sang mô hình 5 năm t2d_risk_5y.'
            return RoutingResult(
                status='predicted',
                selected_model=pred.model,
                modality=self.catalog[pred.model].modality,
                reason=reason,
                prediction=pred,
                upgrade_hint=upgrade,
                trace=[f'PredictionAgent → {pred.model} {pred.version} ({pred.variant}): {pred.value:.4f} — {reason}'],
            )

        # Chưa đủ biến hoặc bị từ chối: xác định mô hình mục tiêu tốt nhất để hỏi đúng biến thiếu.
        has_hba1c = 'hba1c' in inputs or 'hba1c_pct' in inputs
        target_name = 't2d_risk_5y' if has_hba1c else 't2d_risk_3y_cn'
        target = get_risk_tool(target_name)
        missing = target.missing_inputs(inputs)
        if not missing:
            return RoutingResult(
                status='refused',
                selected_model=target_name,
                modality=self.catalog[target_name].modality,
                reason='Dữ liệu ngoài phạm vi áp dụng hoặc trạng thái bệnh không phù hợp để ước tính nguy cơ.',
                errors=errors,
                trace=[f'PredictionAgent: từ chối chạy {target_name}'],
            )
        return RoutingResult(
            status='needs_more_info',
            selected_model=target_name,
            modality=self.catalog[target_name].modality,
            reason=f'Dự kiến dùng {target_name}, đang thiếu: {", ".join(missing)}.',
            missing=missing,
            errors=errors,
            trace=[f'PredictionAgent: hướng tới {target_name}, thiếu {", ".join(missing)}'],
        )

    def route_cgm(self, readings: list, now=None) -> RoutingResult:
        """Chọn mô hình DL `glucose_forecast` khi có chuỗi CGM hợp lệ."""
        from datetime import datetime, timezone
        ref_now = now or datetime.now(timezone.utc)
        try:
            result = forecast(readings, ref_now)
        except ForecastUnavailable as exc:
            return RoutingResult(
                status='refused',
                selected_model='glucose_forecast',
                modality='timeseries_dl',
                reason=exc.reason,
                errors={'cgm': [exc.reason]},
                trace=[f'PredictionAgent: không thể chạy glucose_forecast ({exc.reason})'],
            )
        return RoutingResult(
            status='predicted',
            selected_model='glucose_forecast',
            modality='timeseries_dl',
            reason='Có chuỗi CGM liên tục hợp lệ → chọn mô hình Deep Learning (LSTM/TCN) dự báo 30/60 phút.',
            forecast=result,
            trace=['PredictionAgent → glucose_forecast (DL): dự báo 30/60 phút thành công'],
        )


def get_prediction_agent() -> PredictionAgent:
    return PredictionAgent()

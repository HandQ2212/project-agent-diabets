"""API đánh giá nguy cơ đái tháo đường típ 2 (Luồng A)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.clinical.memory.store import ConsentRequired, NotFound, get_store
from backend.clinical.predictive.base import PredictionError
from backend.clinical.predictive.risk import pick_risk_tool
from backend.clinical.state import PatientContext

router = APIRouter(prefix='/api/risk', tags=['risk'])


class RiskEvaluateRequest(BaseModel):
    inputs: dict = Field(..., description='Các chỉ số đầu vào (tuổi, giới, bmi hoặc chiều cao/cân nặng, fpg, hba1c...)')
    patient_id: str | None = Field(default=None, description='Mã hồ sơ bệnh nhân (nếu có)')


@router.post('/evaluate')
def evaluate_risk(req: RiskEvaluateRequest):
    """Đánh giá nguy cơ mắc ĐTĐ típ 2 trong 3–5 năm bằng mô hình Survival ML (Trung Quốc 3y hoặc NAGALA 5y)."""
    context: PatientContext | None = None
    store = get_store()
    if req.patient_id:
        try:
            patient = store.get_patient(req.patient_id)
            context = patient.context()
        except NotFound:
            pass

    tool, errors = pick_risk_tool(req.inputs, context=context)
    if tool is None:
        raise HTTPException(
            status_code=400,
            detail={
                'message': 'Không thể thực hiện đánh giá nguy cơ với các thông tin đã nhập.',
                'errors': errors,
            },
        )

    try:
        prediction = tool.predict(req.inputs, context=context)
    except PredictionError as exc:
        raise HTTPException(status_code=400, detail={'message': str(exc), 'errors': {tool.name: [str(exc)]}})
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f'Lỗi khi chạy mô hình dự đoán: {exc}')

    if req.patient_id:
        try:
            store.add_prediction(req.patient_id, prediction)
        except (ConsentRequired, NotFound):
            pass

    return prediction.model_dump(mode='json')

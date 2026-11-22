"""Trạng thái suy luận dùng chung giữa Orchestrator, agent, công cụ và Verifier (01_AGENT_DCIS §7).

Nguyên tắc: suy đoán của AI không bao giờ thành dữ kiện đã xác nhận. Trạng thái bệnh có nguồn gốc (`status_source`);
giả thuyết nằm riêng trong `hypotheses`, không nằm trong `confirmed_facts`.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from backend.clinical.predictive.base import Prediction

DiabetesStatus = Literal['unknown', 'no_diabetes', 'prediabetes', 'type1', 'type2', 'gestational', 'other']
StatusSource = Literal['confirmed', 'self_reported', 'inferred']
Pathway = Literal['risk', 'monitoring', 'undetermined']
TriageLevel = Literal['unassessed', 'routine', 'assessment_needed', 'urgent', 'emergency']
NextAction = Literal['answer', 'ask_clarification', 'call_model', 'escalate', 'out_of_scope']
Specialist = Literal['diagnosis', 'treatment', 'lifestyle', 'complication', 'data']
ObservationType = Literal['blood_glucose', 'hba1c', 'creatinine', 'egfr', 'uacr', 'weight', 'height', 'bmi',
                          'blood_pressure_systolic', 'blood_pressure_diastolic', 'ketone']
GlucoseTiming = Literal['fasting', 'pre_meal', 'post_meal_2h', 'random', 'bedtime', 'ogtt_2h', 'unknown']
DataSource = Literal['user_message', 'lab', 'meter', 'cgm', 'device']

RISK_STATUSES: frozenset[str] = frozenset({'unknown', 'no_diabetes', 'prediabetes'})
MONITORING_STATUSES: frozenset[str] = frozenset({'type1', 'type2', 'gestational', 'other'})


def pathway_for(status: DiabetesStatus) -> Pathway:
    """Luồng A (risk) cho người chưa chẩn đoán, luồng B (monitoring) cho người đã chẩn đoán.

    `unknown` chưa đủ để chọn: Orchestrator phải hỏi trước nếu câu trả lời phụ thuộc trạng thái.
    """
    if status == 'unknown':
        return 'undetermined'
    return 'monitoring' if status in MONITORING_STATUSES else 'risk'


class Observation(BaseModel):
    type: ObservationType
    value: float
    unit: str | None = None                   # None = người dùng chưa nói đơn vị
    timing: GlucoseTiming = 'unknown'
    measured_at: datetime | None = None
    source: DataSource = 'user_message'
    verified: bool = False                    # chỉ True khi đến từ xét nghiệm/thiết bị đã xác thực


class Hypothesis(BaseModel):
    statement: str
    rationale: str = ''
    proposed_by: str = 'orchestrator'


class Triage(BaseModel):
    level: TriageLevel = 'unassessed'
    red_flags: list[str] = Field(default_factory=list)
    rule_version: str | None = None


class PatientContext(BaseModel):
    diabetes_status: DiabetesStatus = 'unknown'
    status_source: StatusSource | None = None
    age: int | None = Field(default=None, ge=0, le=120)
    sex: Literal['female', 'male'] | None = None
    pregnant: bool | None = None
    medications: list[str] = Field(default_factory=list)
    confirmed_facts: list[str] = Field(default_factory=list)
    hypotheses: list[Hypothesis] = Field(default_factory=list)

    @model_validator(mode='after')
    def _status_has_source(self):
        if self.diabetes_status != 'unknown' and self.status_source is None:
            raise ValueError('diabetes_status khác unknown phải có status_source')
        if self.diabetes_status == 'unknown' and self.status_source is not None:
            raise ValueError('diabetes_status unknown không có status_source')
        return self


class ClinicalState(BaseModel):
    scope: Literal['diabetes', 'out_of_scope', 'unclear'] = 'unclear'
    intent: str | None = None
    triage: Triage = Field(default_factory=Triage)
    patient_context: PatientContext = Field(default_factory=PatientContext)
    observations: list[Observation] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    next_action: NextAction | None = None
    required_specialists: list[Specialist] = Field(default_factory=list)
    predictions: list[Prediction] = Field(default_factory=list)
    # Đoạn tri thức đã đưa vào ngữ cảnh LLM: "<nhãn kho>:<id đoạn>" — chỉ để audit, không hiển thị trích dẫn (Bước 6).
    evidence: list[str] = Field(default_factory=list)
    safety_verified: bool = False
    trace: list[str] = Field(default_factory=list)

    @property
    def pathway(self) -> Pathway:
        return pathway_for(self.patient_context.diabetes_status)

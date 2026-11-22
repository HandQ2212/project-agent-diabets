"""Patient Memory (Bước 9): hồ sơ, đồng ý, chỉ số theo thời gian, thuốc, giả thuyết, dự đoán, nhật ký audit.

Nguyên tắc:
- **Chỉ lưu khi có đồng ý** (`store_health_data`); chat chỉ đọc hồ sơ khi có `use_in_chat`. Rút đồng ý → không ghi mới.
- **Nguồn gốc + mức xác minh** cho mỗi chỉ số (tự nhập / máy đo / xét nghiệm). Giả thuyết của AI nằm bảng riêng.
- **Mọi thao tác ghi audit** (ai, làm gì, khi nào). Xóa hồ sơ xóa toàn bộ dữ liệu, nhật ký giữ dòng "đã xóa".
- Chỉ dữ liệu demo/giả lập (quyết định 22/11).

Hai cài đặt cùng giao diện: `PgPatientStore` (Postgres, `schema.sql`) và `MemoryPatientStore` (test, máy không có DB).
"""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from backend.clinical.predictive.base import Prediction
from backend.clinical.state import DiabetesStatus, GlucoseTiming, PatientContext, StatusSource

Purpose = Literal['store_health_data', 'use_in_chat']
Verification = Literal['self_reported', 'device', 'lab_verified']
ObsSource = Literal['manual', 'meter', 'lab', 'cgm', 'user_message', 'demo']
VERIFICATION_OF: dict[str, Verification] = {'manual': 'self_reported', 'user_message': 'self_reported',
                                            'demo': 'self_reported', 'meter': 'device', 'cgm': 'device',
                                            'lab': 'lab_verified'}
UNITS = {'blood_glucose': 'mg/dL', 'hba1c': '%', 'weight': 'kg', 'blood_pressure_systolic': 'mmHg',
         'blood_pressure_diastolic': 'mmHg', 'egfr': 'mL/min/1.73m2', 'uacr': 'mg/g', 'ketone': 'mmol/L'}


class ConsentRequired(PermissionError):
    pass


class NotFound(KeyError):
    pass


class Profile(BaseModel):
    display_name: str = Field(min_length=1, max_length=60)
    demo: bool = True
    diabetes_status: DiabetesStatus = 'unknown'
    status_source: StatusSource | None = None
    birth_year: int | None = Field(default=None, ge=1900, le=2100)
    sex: Literal['male', 'female'] | None = None
    pregnant: bool | None = None


class Patient(Profile):
    id: str
    created_at: datetime

    def context(self) -> PatientContext:
        status = self.diabetes_status
        source = self.status_source or ('self_reported' if status != 'unknown' else None)
        age = date.today().year - self.birth_year if self.birth_year else None
        return PatientContext(diabetes_status=status, status_source=source, age=age, sex=self.sex,
                              pregnant=self.pregnant)


class ObservationIn(BaseModel):
    type: Literal['blood_glucose', 'hba1c', 'weight', 'blood_pressure_systolic', 'blood_pressure_diastolic', 'egfr',
                  'uacr', 'ketone']
    value: float = Field(gt=0, lt=10000)
    unit: str | None = None                    # glucose: mg/dL hoặc mmol/L (quy về mg/dL khi lưu)
    timing: GlucoseTiming = 'unknown'
    source: ObsSource = 'manual'
    measured_at: datetime


class StoredObservation(BaseModel):
    id: int
    type: str
    value: float
    unit: str
    timing: str
    source: str
    verification_level: Verification
    measured_at: datetime


class MedicationIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    note: str = Field(default='', max_length=200)
    started_on: date | None = None
    stopped_on: date | None = None


class StoredMedication(MedicationIn):
    id: int
    source: str = 'self_reported'


def normalize(obs: ObservationIn) -> tuple[float, str]:
    """Quy đổi về đơn vị lưu chuẩn. Glucose PHẢI có đơn vị (không đoán — Bước 1)."""
    from backend.clinical.tools.units import glucose_to_mgdl, normalize_glucose_unit
    if obs.type == 'blood_glucose':
        unit = normalize_glucose_unit(obs.unit) if obs.unit else None
        if unit is None:
            raise ValueError('Chỉ số đường huyết cần đơn vị mg/dL hoặc mmol/L')
        mgdl = glucose_to_mgdl(obs.value, unit)
        if not 10 <= mgdl <= 1500:
            raise ValueError('Giá trị đường huyết ngoài khoảng đo được của máy')
        return round(mgdl, 1), 'mg/dL'
    return obs.value, obs.unit or UNITS[obs.type]


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---- cài đặt bộ nhớ (test / không có DB) ------------------------------------------------------------------------------
@dataclass
class _Rec:
    patient: Patient
    consents: list[tuple[int, str, bool, datetime]] = field(default_factory=list)
    observations: list[StoredObservation] = field(default_factory=list)
    medications: list[StoredMedication] = field(default_factory=list)
    hypotheses: list[dict] = field(default_factory=list)
    predictions: list[dict] = field(default_factory=list)


class MemoryPatientStore:
    name = 'memory'

    def __init__(self):
        self.rows: dict[str, _Rec] = {}
        self.audit_rows: list[dict] = []
        self._seq = 0

    def _id(self) -> int:
        self._seq += 1
        return self._seq

    def _get(self, pid: str) -> _Rec:
        if pid not in self.rows:
            raise NotFound(pid)
        return self.rows[pid]

    def audit(self, pid: str | None, actor: str, action: str, detail: dict | None = None) -> None:
        self.audit_rows.append({'patient_id': pid, 'actor': actor, 'action': action, 'detail': detail or {},
                                'at': _now()})

    def audit_log(self, pid: str) -> list[dict]:
        return [r for r in self.audit_rows if r['patient_id'] == pid]

    def create_patient(self, profile: Profile) -> Patient:
        p = Patient(id=str(uuid.uuid4()), created_at=_now(), **profile.model_dump())
        self.rows[p.id] = _Rec(p)
        self.audit(p.id, 'user', 'create_patient', {'demo': p.demo})
        return p

    def get_patient(self, pid: str) -> Patient:
        return self._get(pid).patient

    def update_profile(self, pid: str, profile: Profile) -> Patient:
        rec = self._get(pid)
        rec.patient = Patient(id=pid, created_at=rec.patient.created_at, **profile.model_dump())
        self.audit(pid, 'user', 'update_profile', profile.model_dump(exclude={'display_name'}))
        return rec.patient

    def delete_patient(self, pid: str) -> None:
        self._get(pid)
        del self.rows[pid]
        self.audit(pid, 'user', 'delete_patient')

    def set_consent(self, pid: str, purpose: Purpose, granted: bool) -> None:
        self._get(pid).consents.append((self._id(), purpose, granted, _now()))
        self.audit(pid, 'user', 'consent', {'purpose': purpose, 'granted': granted})

    def consents(self, pid: str) -> dict[str, bool]:
        out: dict[str, bool] = {'store_health_data': False, 'use_in_chat': False}
        for _, purpose, granted, _ in self._get(pid).consents:
            out[purpose] = granted
        return out

    def _consent_id(self, pid: str, purpose: Purpose) -> int:
        last = [c for c in self._get(pid).consents if c[1] == purpose]
        if not last or not last[-1][2]:
            raise ConsentRequired(purpose)
        return last[-1][0]

    def add_observation(self, pid: str, obs: ObservationIn, actor: str = 'user') -> StoredObservation:
        self._consent_id(pid, 'store_health_data')
        value, unit = normalize(obs)
        row = StoredObservation(id=self._id(), type=obs.type, value=value, unit=unit, timing=obs.timing,
                                source=obs.source, verification_level=VERIFICATION_OF[obs.source],
                                measured_at=obs.measured_at)
        self._get(pid).observations.append(row)
        self.audit(pid, actor, 'add_observation', {'type': obs.type, 'source': obs.source})
        return row

    def observations(self, pid: str, type: str | None = None) -> list[StoredObservation]:
        rows = [o for o in self._get(pid).observations if type is None or o.type == type]
        return sorted(rows, key=lambda o: o.measured_at)

    def update_timing(self, pid: str, oid: int, timing: str, actor: str = 'assistant') -> None:
        rec = self._get(pid)
        rec.observations = [o.model_copy(update={'timing': timing}) if o.id == oid else o for o in rec.observations]
        self.audit(pid, actor, 'update_timing', {'id': oid, 'timing': timing})

    def delete_observation(self, pid: str, oid: int) -> None:
        rec = self._get(pid)
        rec.observations = [o for o in rec.observations if o.id != oid]
        self.audit(pid, 'user', 'delete_observation', {'id': oid})

    def add_medication(self, pid: str, med: MedicationIn) -> StoredMedication:
        self._consent_id(pid, 'store_health_data')
        row = StoredMedication(id=self._id(), **med.model_dump())
        self._get(pid).medications.append(row)
        self.audit(pid, 'user', 'add_medication', {'name': med.name})
        return row

    def medications(self, pid: str) -> list[StoredMedication]:
        return list(self._get(pid).medications)

    def add_hypothesis(self, pid: str, statement: str, proposed_by: str) -> None:
        self._consent_id(pid, 'store_health_data')
        self._get(pid).hypotheses.append({'statement': statement, 'proposed_by': proposed_by, 'status': 'open',
                                          'created_at': _now()})
        self.audit(pid, 'assistant', 'add_hypothesis', {'proposed_by': proposed_by})

    def hypotheses(self, pid: str) -> list[dict]:
        return list(self._get(pid).hypotheses)

    def add_prediction(self, pid: str, pred: Prediction) -> None:
        self._consent_id(pid, 'store_health_data')
        self._get(pid).predictions.append({'model': pred.model, 'version': pred.version, 'inputs_hash': pred.inputs_hash,
                                           'inputs': pred.inputs_used, 'output': pred.model_dump(mode='json'),
                                           'created_at': _now()})
        self.audit(pid, 'assistant', 'add_prediction', {'model': pred.model, 'version': pred.version})

    def predictions(self, pid: str) -> list[dict]:
        return list(self._get(pid).predictions)


# ---- Postgres ----------------------------------------------------------------------------------------------------------
class PgPatientStore(MemoryPatientStore):
    """Cùng giao diện, lưu vào Postgres. Kế thừa chỉ để dùng lại `audit_log`/kiểu trả về — mọi phương thức được ghi đè."""
    name = 'postgres'

    def __init__(self, dsn: str):
        import psycopg
        from psycopg.rows import dict_row
        self.conn = psycopg.connect(dsn, autocommit=True, connect_timeout=3, row_factory=dict_row)
        self.conn.execute(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))

    def audit(self, pid, actor, action, detail=None):
        self.conn.execute('INSERT INTO audit_log (patient_id, actor, action, detail) VALUES (%s, %s, %s, %s)',
                          (pid, actor, action, json.dumps(detail or {}, ensure_ascii=False, default=str)))

    def audit_log(self, pid):
        return self.conn.execute('SELECT patient_id::text, actor, action, detail, at FROM audit_log '
                                 'WHERE patient_id = %s ORDER BY id', (pid,)).fetchall()

    def _patient(self, row) -> Patient:
        return Patient(**{**row, 'id': str(row['id'])})

    def create_patient(self, profile):
        row = self.conn.execute(
            'INSERT INTO patients (id, display_name, demo, diabetes_status, status_source, birth_year, sex, pregnant) '
            'VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING *',
            (str(uuid.uuid4()), profile.display_name, profile.demo, profile.diabetes_status, profile.status_source,
             profile.birth_year, profile.sex, profile.pregnant)).fetchone()
        p = self._patient(row)
        self.audit(p.id, 'user', 'create_patient', {'demo': p.demo})
        return p

    def get_patient(self, pid):
        try:
            row = self.conn.execute('SELECT * FROM patients WHERE id = %s', (pid,)).fetchone()
        except Exception:          # id không phải uuid
            row = None
        if not row:
            raise NotFound(pid)
        return self._patient(row)

    def update_profile(self, pid, profile):
        self.get_patient(pid)
        row = self.conn.execute(
            'UPDATE patients SET display_name=%s, demo=%s, diabetes_status=%s, status_source=%s, birth_year=%s, sex=%s, '
            'pregnant=%s WHERE id=%s RETURNING *',
            (profile.display_name, profile.demo, profile.diabetes_status, profile.status_source, profile.birth_year,
             profile.sex, profile.pregnant, pid)).fetchone()
        self.audit(pid, 'user', 'update_profile', profile.model_dump(exclude={'display_name'}))
        return self._patient(row)

    def delete_patient(self, pid):
        self.get_patient(pid)
        self.conn.execute('DELETE FROM patients WHERE id = %s', (pid,))
        self.audit(pid, 'user', 'delete_patient')

    def set_consent(self, pid, purpose, granted):
        self.get_patient(pid)
        self.conn.execute('INSERT INTO consents (patient_id, purpose, granted) VALUES (%s, %s, %s)', (pid, purpose, granted))
        self.audit(pid, 'user', 'consent', {'purpose': purpose, 'granted': granted})

    def consents(self, pid):
        self.get_patient(pid)
        out = {'store_health_data': False, 'use_in_chat': False}
        for r in self.conn.execute('SELECT DISTINCT ON (purpose) purpose, granted FROM consents WHERE patient_id = %s '
                                   'ORDER BY purpose, id DESC', (pid,)).fetchall():
            out[r['purpose']] = r['granted']
        return out

    def _consent_id(self, pid, purpose):
        row = self.conn.execute('SELECT id, granted FROM consents WHERE patient_id = %s AND purpose = %s '
                                'ORDER BY id DESC LIMIT 1', (pid, purpose)).fetchone()
        if not row or not row['granted']:
            raise ConsentRequired(purpose)
        return row['id']

    def add_observation(self, pid, obs, actor='user'):
        cid = self._consent_id(pid, 'store_health_data')
        value, unit = normalize(obs)
        row = self.conn.execute(
            'INSERT INTO observations (patient_id, type, value, unit, timing, source, measured_at, verification_level, '
            'consent_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *',
            (pid, obs.type, value, unit, obs.timing, obs.source, obs.measured_at, VERIFICATION_OF[obs.source],
             cid)).fetchone()
        self.audit(pid, actor, 'add_observation', {'type': obs.type, 'source': obs.source})
        return StoredObservation(**row)

    def observations(self, pid, type=None):
        self.get_patient(pid)
        q = 'SELECT * FROM observations WHERE patient_id = %s' + (' AND type = %s' if type else '') + ' ORDER BY measured_at'
        return [StoredObservation(**r) for r in self.conn.execute(q, (pid, type) if type else (pid,)).fetchall()]

    def update_timing(self, pid, oid, timing, actor='assistant'):
        self.conn.execute('UPDATE observations SET timing = %s WHERE patient_id = %s AND id = %s', (timing, pid, oid))
        self.audit(pid, actor, 'update_timing', {'id': oid, 'timing': timing})

    def delete_observation(self, pid, oid):
        self.conn.execute('DELETE FROM observations WHERE patient_id = %s AND id = %s', (pid, oid))
        self.audit(pid, 'user', 'delete_observation', {'id': oid})

    def add_medication(self, pid, med):
        self._consent_id(pid, 'store_health_data')
        row = self.conn.execute('INSERT INTO medications (patient_id, name, note, started_on, stopped_on) '
                                'VALUES (%s, %s, %s, %s, %s) RETURNING *',
                                (pid, med.name, med.note, med.started_on, med.stopped_on)).fetchone()
        self.audit(pid, 'user', 'add_medication', {'name': med.name})
        return StoredMedication(**row)

    def medications(self, pid):
        self.get_patient(pid)
        return [StoredMedication(**r) for r in
                self.conn.execute('SELECT * FROM medications WHERE patient_id = %s ORDER BY id', (pid,)).fetchall()]

    def add_hypothesis(self, pid, statement, proposed_by):
        self._consent_id(pid, 'store_health_data')
        self.conn.execute('INSERT INTO hypotheses (patient_id, statement, proposed_by) VALUES (%s, %s, %s)',
                          (pid, statement, proposed_by))
        self.audit(pid, 'assistant', 'add_hypothesis', {'proposed_by': proposed_by})

    def hypotheses(self, pid):
        return self.conn.execute('SELECT statement, proposed_by, status, created_at FROM hypotheses WHERE patient_id = %s '
                                 'ORDER BY id', (pid,)).fetchall()

    def add_prediction(self, pid, pred):
        self._consent_id(pid, 'store_health_data')
        self.conn.execute('INSERT INTO predictions (patient_id, model, version, inputs_hash, inputs, output) '
                          'VALUES (%s, %s, %s, %s, %s, %s)',
                          (pid, pred.model, pred.version, pred.inputs_hash, json.dumps(pred.inputs_used),
                           json.dumps(pred.model_dump(mode='json'), ensure_ascii=False)))
        self.audit(pid, 'assistant', 'add_prediction', {'model': pred.model, 'version': pred.version})

    def predictions(self, pid):
        return self.conn.execute('SELECT model, version, inputs_hash, inputs, output, created_at FROM predictions '
                                 'WHERE patient_id = %s ORDER BY id', (pid,)).fetchall()


@lru_cache(maxsize=1)
def get_store() -> MemoryPatientStore:
    """Postgres nếu DATABASE_URL kết nối được, không thì bộ nhớ (mất khi khởi động lại — chỉ cho demo/test)."""
    dsn = os.environ.get('DATABASE_URL')
    if dsn and os.environ.get('DCIS_LLM') != 'off':
        try:
            return PgPatientStore(dsn)
        except Exception:
            pass
    return MemoryPatientStore()

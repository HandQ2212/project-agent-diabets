"""API hồ sơ & theo dõi (Bước 9). Chỉ dữ liệu demo/giả lập. Không có đăng nhập (đồ án): id hồ sơ là UUID ngẫu nhiên do
trình duyệt giữ; mọi thao tác ghi nhật ký audit; lưu chỉ số cần đồng ý `store_health_data`."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.clinical.memory.demo import seed_demo_patient
from backend.clinical.memory.store import (ConsentRequired, MedicationIn, MemoryPatientStore, NotFound, ObservationIn,
                                           Profile, get_store)
from backend.clinical.monitoring import Reading, analyze

router = APIRouter(prefix='/api/patients', tags=['patients'])
CONSENT_MESSAGE = {'store_health_data': 'Bạn chưa đồng ý cho lưu dữ liệu sức khỏe. Bật đồng ý trong trang Hồ sơ trước.',
                   'use_in_chat': 'Bạn chưa đồng ý cho trợ lý dùng hồ sơ trong trò chuyện.'}


def store() -> MemoryPatientStore:
    return get_store()


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except NotFound:
        raise HTTPException(404, 'Không tìm thấy hồ sơ.') from None
    except ConsentRequired as e:
        raise HTTPException(403, CONSENT_MESSAGE.get(str(e), 'Cần đồng ý trước.')) from None
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


class ConsentIn(BaseModel):
    purpose: Literal['store_health_data', 'use_in_chat']
    granted: bool


@router.post('')
def create_patient(profile: Profile, s: MemoryPatientStore = Depends(store)):
    return s.create_patient(profile)


@router.post('/demo')
def create_demo(s: MemoryPatientStore = Depends(store)):
    """Hồ sơ GIẢ LẬP có sẵn 45 ngày đo đường huyết, HbA1c, một thuốc — để thử trang Theo dõi."""
    return {'id': seed_demo_patient(s)}


@router.get('/{pid}')
def get_patient(pid: str, s: MemoryPatientStore = Depends(store)):
    return {'patient': _guard(s.get_patient, pid), 'consents': _guard(s.consents, pid)}


@router.put('/{pid}')
def update_patient(pid: str, profile: Profile, s: MemoryPatientStore = Depends(store)):
    return _guard(s.update_profile, pid, profile)


@router.delete('/{pid}')
def delete_patient(pid: str, s: MemoryPatientStore = Depends(store)):
    _guard(s.delete_patient, pid)
    return {'deleted': True}


@router.post('/{pid}/consents')
def set_consent(pid: str, body: ConsentIn, s: MemoryPatientStore = Depends(store)):
    _guard(s.set_consent, pid, body.purpose, body.granted)
    return _guard(s.consents, pid)


@router.get('/{pid}/observations')
def list_observations(pid: str, type: str | None = None, s: MemoryPatientStore = Depends(store)):
    return _guard(s.observations, pid, type)


@router.post('/{pid}/observations')
def add_observation(pid: str, obs: ObservationIn, s: MemoryPatientStore = Depends(store)):
    return _guard(s.add_observation, pid, obs)


@router.delete('/{pid}/observations/{oid}')
def delete_observation(pid: str, oid: int, s: MemoryPatientStore = Depends(store)):
    _guard(s.get_patient, pid)
    s.delete_observation(pid, oid)
    return {'deleted': True}


@router.get('/{pid}/medications')
def list_medications(pid: str, s: MemoryPatientStore = Depends(store)):
    return _guard(s.medications, pid)


@router.post('/{pid}/medications')
def add_medication(pid: str, med: MedicationIn, s: MemoryPatientStore = Depends(store)):
    return _guard(s.add_medication, pid, med)


@router.get('/{pid}/monitoring')
def monitoring(pid: str, s: MemoryPatientStore = Depends(store)):
    glucose = _guard(s.observations, pid, 'blood_glucose')
    rep = analyze([Reading(o.id, o.value, o.timing, o.measured_at) for o in glucose])
    return {'report': rep, 'hba1c': _guard(s.observations, pid, 'hba1c'),
            'readings': [{'id': o.id, 'mgdl': o.value, 'timing': o.timing, 'at': o.measured_at, 'source': o.source}
                         for o in glucose]}


@router.get('/{pid}/audit')
def audit(pid: str, s: MemoryPatientStore = Depends(store)):
    _guard(s.get_patient, pid)
    return s.audit_log(pid)


@router.get('/{pid}/export')
def export(pid: str, s: MemoryPatientStore = Depends(store)):
    """Toàn bộ dữ liệu của hồ sơ (quyền xuất dữ liệu)."""
    return {'patient': _guard(s.get_patient, pid), 'consents': s.consents(pid), 'observations': s.observations(pid),
            'medications': s.medications(pid), 'hypotheses': s.hypotheses(pid), 'predictions': s.predictions(pid),
            'audit': s.audit_log(pid)}

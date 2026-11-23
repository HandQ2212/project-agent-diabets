"""API hồ sơ & theo dõi (Bước 9). Chỉ dữ liệu demo/giả lập. Không có đăng nhập (đồ án): id hồ sơ là UUID ngẫu nhiên do
trình duyệt giữ; mọi thao tác ghi nhật ký audit; lưu chỉ số cần đồng ý `store_health_data`."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, File, UploadFile
from pydantic import BaseModel

from datetime import datetime, timedelta, timezone

from backend.clinical.memory.demo import seed_demo_patient, simulate_cgm
from backend.clinical.memory.store import (ConsentRequired, MedicationIn, MemoryPatientStore, NotFound, ObservationIn,
                                           Profile, get_store)
from backend.clinical.monitoring import Reading, analyze
from backend.clinical.predictive import forecast as fc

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
    # Thống kê/Isolation Forest thiết kế cho lần đo rời rạc (SMBG); CGM (96 điểm/ngày) đi riêng sang /forecast.
    glucose = [o for o in _guard(s.observations, pid, 'blood_glucose') if o.source != 'cgm']
    rep = analyze([Reading(o.id, o.value, o.timing, o.measured_at) for o in glucose])
    return {'report': rep, 'hba1c': _guard(s.observations, pid, 'hba1c'),
            'readings': [{'id': o.id, 'mgdl': o.value, 'timing': o.timing, 'at': o.measured_at, 'source': o.source}
                         for o in glucose]}


class DemoCGM(BaseModel):
    scenario: Literal['stable', 'falling'] = 'stable'


@router.post('/{pid}/demo-cgm')
def demo_cgm(pid: str, body: DemoCGM, s: MemoryPatientStore = Depends(store)):
    """Chỉ cho hồ sơ demo: thêm 24 giờ CGM GIẢ LẬP kết thúc lúc này (để thử dự báo)."""
    if not _guard(s.get_patient, pid).demo:
        raise HTTPException(403, 'Chỉ hồ sơ demo mới được thêm CGM giả lập.')
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    old = [o for o in s.observations(pid, 'blood_glucose') if o.source == 'cgm' and o.measured_at > now - timedelta(days=1)]
    for o in old:                                    # thay chuỗi giả lập cũ trong 24 giờ để không chồng hai chuỗi
        s.delete_observation(pid, o.id)
    seed = int(now.timestamp()) // 900
    for at, v in simulate_cgm(now, seed=seed, scenario=body.scenario):
        _guard(s.add_observation, pid, ObservationIn(type='blood_glucose', value=v, unit='mg/dL', source='cgm',
                                                     measured_at=at), actor='system')
    return {'added': 96}


@router.post('/{pid}/cgm/upload')
async def upload_cgm(pid: str, file: UploadFile = File(...), s: MemoryPatientStore = Depends(store)):
    """Tải lên file dữ liệu CGM (CSV, Excel) từ các thiết bị thông dụng và lưu vào hồ sơ."""
    _guard(s.get_patient, pid)
    content = await file.read()
    if not content:
        raise HTTPException(400, 'File tải lên trống.')

    from backend.clinical.tools.cgm import glucose_metrics, parse_cgm_file
    readings = parse_cgm_file(content, filename=file.filename or '')
    if not readings:
        raise HTTPException(400, 'Không tìm thấy dữ liệu đường huyết hợp lệ trong file. Vui lòng kiểm tra định dạng CSV/Excel.')

    existing_times = {o.measured_at for o in s.observations(pid, 'blood_glucose') if o.source == 'cgm'}
    added = 0
    for r in readings:
        if r.at in existing_times:
            continue
        _guard(s.add_observation, pid, ObservationIn(
            type='blood_glucose', value=r.mgdl, unit='mg/dL', source='cgm',
            timing='unknown', measured_at=r.at,
        ), actor='user')
        added += 1

    metrics = glucose_metrics(readings, interval_minutes=15)
    return {
        'count': added,
        'metrics': {
            'n': metrics.n,
            'span_days': round(metrics.span_days, 1),
            'sufficient': metrics.sufficient,
            'mean': round(metrics.mean, 1),
            'sd': round(metrics.sd, 1),
            'cv': round(metrics.cv, 1),
            'gmi': round(metrics.gmi, 1),
            'tir': round(metrics.tir, 1),
            'tbr_70': round(metrics.tbr_70, 1),
            'tbr_54': round(metrics.tbr_54, 1),
            'tar_180': round(metrics.tar_180, 1),
            'tar_250': round(metrics.tar_250, 1),
        },
    }


@router.get('/{pid}/forecast')
def forecast(pid: str, s: MemoryPatientStore = Depends(store)):
    """Dự báo 30/60 phút — chỉ khi có CGM liên tục; không thì nói rõ lý do (không giả vờ dự báo)."""
    patient = _guard(s.get_patient, pid)
    now = datetime.now(timezone.utc)
    cgm = [o for o in s.observations(pid, 'blood_glucose') if o.source == 'cgm' and o.measured_at > now - timedelta(hours=24)]
    out = {'demo': patient.demo, 'cgm': [{'at': o.measured_at, 'mgdl': o.value} for o in cgm], 'forecast': None,
           'reason': None}
    if patient.diabetes_status not in ('type1', 'type2'):
        out['reason'] = 'Dự báo chỉ dành cho người đã được chẩn đoán đái tháo đường típ 1 hoặc típ 2 có dùng CGM.'
        return out
    if patient.pregnant:
        out['reason'] = 'Mô hình không được huấn luyện cho thai kỳ, nên không dự báo.'
        return out
    if not cgm:
        out['reason'] = ('Chưa có dữ liệu CGM (máy đo liên tục). Với lần đo đầu ngón tay rời rạc, trang này chỉ phân tích '
                         'xu hướng, không dự báo.')
        return out
    try:
        out['forecast'] = fc.forecast([(o.measured_at, o.value) for o in cgm], now)
    except fc.ForecastUnavailable as e:
        out['reason'] = e.reason
    return out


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

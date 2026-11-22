"""Patient Memory & Monitoring (Bước 9): đồng ý, chuẩn hoá đơn vị, audit, xu hướng, Isolation Forest, nối với chat."""
import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.engine import ChatTurn
from backend.app.limiter import limiter
from backend.app.main import app
from backend.clinical.graph import ClinicalEngine
from backend.clinical.knowledge.corpus import get_corpus
from backend.clinical.knowledge.search import Retriever
from backend.clinical.llm import NoLLM, ScriptedLLM
from backend.clinical.memory import store as store_mod
from backend.clinical.memory.demo import simulate_series
from backend.clinical.memory.store import MemoryPatientStore, ObservationIn, PgPatientStore, Profile
from backend.clinical.monitoring import Reading, analyze

NOW = datetime(2026, 11, 20, 7, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def fresh_store(monkeypatch):
    s = MemoryPatientStore()
    store_mod.get_store.cache_clear()
    monkeypatch.setattr(store_mod, 'get_store', lambda: s)
    import backend.app.patients as pat
    import backend.clinical.memory.link as link
    monkeypatch.setattr(pat, 'get_store', lambda: s)
    monkeypatch.setattr(link, 'get_store', lambda: s)
    limiter.requests.clear()
    return s


@pytest.fixture
def client():
    return TestClient(app)


def test_storing_requires_consent_and_units_are_normalised(client):
    pid = client.post('/api/patients', json={'display_name': 'A'}).json()['id']
    obs = {'type': 'blood_glucose', 'value': 7.0, 'unit': 'mmol/L', 'timing': 'fasting',
           'measured_at': NOW.isoformat()}
    assert client.post(f'/api/patients/{pid}/observations', json=obs).status_code == 403
    client.post(f'/api/patients/{pid}/consents', json={'purpose': 'store_health_data', 'granted': True})
    row = client.post(f'/api/patients/{pid}/observations', json=obs).json()
    assert row['unit'] == 'mg/dL' and abs(row['value'] - 7.0 * 18.016) < 0.1 and row['verification_level'] == 'self_reported'
    no_unit = dict(obs, unit=None)
    assert client.post(f'/api/patients/{pid}/observations', json=no_unit).status_code == 422   # không đoán đơn vị
    client.post(f'/api/patients/{pid}/consents', json={'purpose': 'store_health_data', 'granted': False})
    assert client.post(f'/api/patients/{pid}/observations', json=obs).status_code == 403      # rút đồng ý
    actions = [a['action'] for a in client.get(f'/api/patients/{pid}/audit').json()]
    assert actions.count('consent') == 2 and 'add_observation' in actions


def test_delete_and_export(client):
    pid = client.post('/api/patients/demo').json()['id']
    data = client.get(f'/api/patients/{pid}/export').json()
    assert data['patient']['demo'] and len(data['observations']) > 40 and data['medications'][0]['name'] == 'Metformin'
    assert client.delete(f'/api/patients/{pid}').json() == {'deleted': True}
    assert client.get(f'/api/patients/{pid}').status_code == 404


def test_monitoring_endpoint_on_demo_patient(client):
    pid = client.post('/api/patients/demo').json()['id']
    m = client.get(f'/api/patients/{pid}/monitoring').json()
    rep = m['report']
    assert rep['n'] == len(m['readings']) and abs(sum(rep['ranges'].values()) - 1) < 0.01
    assert rep['anomalies'] and rep['model_note'].startswith('Isolation Forest') and len(m['hba1c']) == 2


def test_trend_patterns_and_anomalies():
    up = [Reading(i, 110 + i * 1.5, 'fasting', NOW + timedelta(days=i)) for i in range(30)]
    assert analyze(up).fasting_slope_per_week == pytest.approx(10.5, abs=0.1)        # 1,5 mg/dL/ngày × 7
    hypo = [Reading(i, 120, 'fasting', NOW + timedelta(days=i)) for i in range(10)]
    hypo += [Reading(20, 62, 'bedtime', NOW + timedelta(days=8, hours=15)), Reading(21, 50, 'fasting', NOW + timedelta(days=9, hours=1))]
    assert any('Hạ đường huyết lặp lại' in p for p in analyze(hypo).patterns)
    r, ids, labels = simulate_series(seed=3)
    found = {a.id for a in analyze(r).anomalies}
    assert len(found & ids) >= len(ids) // 2 and len(found) <= 3 * len(ids)
    assert analyze(r[:10]).model_note.startswith('Cần ít nhất 20')


def test_chat_uses_profile_only_with_consent(fresh_store):
    s = fresh_store
    p = s.create_patient(Profile(display_name='B', diabetes_status='type2', status_source='self_reported',
                                 birth_year=1970, sex='male'))
    eng = ClinicalEngine(NoLLM(), Retriever(get_corpus(), mode='bm25'))
    list(eng.stream(ChatTurn('Đường huyết của tôi 150 mg/dL', patient_id=p.id)))
    assert 'diabetes_status' in eng.last_state.missing_information               # chưa đồng ý → vẫn hỏi
    s.set_consent(p.id, 'use_in_chat', True)
    list(eng.stream(ChatTurn('Đường huyết của tôi 150 mg/dL', patient_id=p.id)))
    assert eng.last_state.missing_information == ['glucose_timing']              # hồ sơ có trạng thái → không hỏi lại
    assert any(t.startswith('Hồ sơ (đã đồng ý)') for t in eng.last_state.trace)
    assert not s.observations(p.id)                                              # chưa đồng ý lưu → không lưu
    s.set_consent(p.id, 'store_health_data', True)
    list(eng.stream(ChatTurn('Đường huyết của tôi 150 mg/dL', patient_id=p.id)))
    assert [o.source for o in s.observations(p.id)] == ['user_message']
    assert 'chat_turn' in [a['action'] for a in s.audit_log(p.id)]
    hist = [{'role': 'user', 'content': 'Đường huyết của tôi 150 mg/dL'},
            {'role': 'assistant', 'content': 'Để đánh giá đúng chỉ số này, cho mình hỏi thêm:\n• Chỉ số này đo lúc nào: lúc đói, '
                                             'trước bữa ăn hay sau ăn 2 giờ?'}]
    list(eng.stream(ChatTurn('Đo lúc đói', hist, patient_id=p.id)))
    assert [(o.source, o.timing) for o in s.observations(p.id)] == [('user_message', 'fasting')]   # cập nhật, không thêm


def test_data_agent_reads_stored_history(fresh_store):
    from backend.clinical.memory.demo import seed_demo_patient
    pid = seed_demo_patient(fresh_store)
    llm = ScriptedLLM({'intent': 'general_knowledge', 'in_scope': True, 'current_emergency': False,
                       'emergency_kind': '', 'evidence': '', 'medication_change': False}, text='Tóm tắt.')
    eng = ClinicalEngine(llm, Retriever(get_corpus(), mode='bm25'))
    list(eng.stream(ChatTurn('Tình hình đường huyết của tôi dạo này thế nào?', patient_id=pid)))
    assert 'data' in eng.last_state.required_specialists
    prompt = next(c[1] for c in reversed(llm.calls) if c[0] == 'stream')
    assert 'DỮ LIỆU NGƯỜI DÙNG' in prompt and 'lần đo đường huyết trong 14 ngày' in prompt


def test_postgres_store_roundtrip():
    from backend.clinical.knowledge.ingest import LOCAL_DSN
    try:
        s = PgPatientStore(os.environ.get('DATABASE_URL', LOCAL_DSN))
    except Exception:
        pytest.skip('Postgres không chạy (docker compose up db)')
    p = s.create_patient(Profile(display_name='pytest (giả lập)'))
    try:
        s.set_consent(p.id, 'store_health_data', True)
        s.add_observation(p.id, ObservationIn(type='blood_glucose', value=120, unit='mg/dL', measured_at=NOW))
        assert s.consents(p.id)['store_health_data'] and s.observations(p.id)[0].value == 120
        assert [a['action'] for a in s.audit_log(p.id)][:2] == ['create_patient', 'consent']
    finally:
        s.delete_patient(p.id)
    assert s.audit_log(p.id)[-1]['action'] == 'delete_patient'                  # audit giữ lại sau khi xóa

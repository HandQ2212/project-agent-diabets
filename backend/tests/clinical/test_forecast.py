"""Bước 10 phía backend: chỉ dự báo khi có CGM liên tục; lý do rõ ràng khi không dự báo; API + hồ sơ demo.

Dùng artifact nhỏ trọng số 0 (dự báo = giá trị cuối) để test tất định, không phụ thuộc mô hình đã huấn luyện."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.limiter import limiter
from backend.app.main import app
from backend.clinical.memory import store as store_mod
from backend.clinical.memory.demo import simulate_cgm
from backend.clinical.memory.store import MemoryPatientStore, ObservationIn
from backend.clinical.predictive import forecast as fc

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def tiny_model(tmp_path, monkeypatch):
    zeros = lambda *shape: (0.0 if not shape else [zeros(*shape[1:]) for _ in range(shape[0])])  # noqa: E731
    weights = {'blocks.0.conv1.weight': zeros(2, 1, 2), 'blocks.0.conv1.bias': zeros(2),
               'blocks.0.conv2.weight': zeros(2, 2, 2), 'blocks.0.conv2.bias': zeros(2),
               'blocks.0.skip.weight': zeros(2, 1, 1), 'blocks.0.skip.bias': zeros(2),
               'head.weight': zeros(4, 2), 'head.bias': zeros(4)}
    d = tmp_path / 'glucose_forecast' / fc.MODEL_VERSION
    d.mkdir(parents=True)
    (d / 'model.json').write_text(json.dumps({
        'version': fc.MODEL_VERSION, 'config': {'kind': 'tcn', 'channels': 2, 'kernel': 2, 'dilations': [1], 'horizon': 4},
        'weights': weights, 'scaler': {'mean': 145, 'std': 55}, 'history': 8, 'horizons_min': [30, 60],
        'intervals': {'30': [-15, 15], '60': [-30, 30]}, 'hypo_alarm': {'30': 80, '60': 90},
        'value_range': [39.6, 475.2], 'test_metrics': {}}))
    monkeypatch.setenv('DCIS_ARTIFACTS_DIR', str(tmp_path))
    fc.load_model.cache_clear()
    yield
    fc.load_model.cache_clear()


@pytest.fixture
def store(monkeypatch):
    s = MemoryPatientStore()
    store_mod.get_store.cache_clear()
    import backend.app.patients as pat
    monkeypatch.setattr(store_mod, 'get_store', lambda: s)
    monkeypatch.setattr(pat, 'get_store', lambda: s)
    limiter.requests.clear()
    return s


def cgm(n, end=NOW, step=15, value=150.0):
    return [(end - timedelta(minutes=step * (n - 1 - i)), value) for i in range(n)]


def test_forecast_needs_continuous_recent_cgm():
    f = fc.forecast(cgm(8), NOW + timedelta(minutes=5))
    assert [p['minutes'] for p in f.points] == [30, 60] and f.points[0]['value'] == 150
    assert f.points[1]['low'] == 120 and f.points[1]['high'] == 180          # khoảng 80% từ phân vị val
    assert f.hypo_warning is None and 'không phải chẩn đoán' in f.caution
    with pytest.raises(fc.ForecastUnavailable, match='liên tục'):
        fc.forecast(cgm(7), NOW)                                          # thiếu 1 điểm lịch sử
    gap = cgm(8)
    del gap[3]
    with pytest.raises(fc.ForecastUnavailable, match='ngắt'):
        fc.forecast(gap, NOW)
    with pytest.raises(fc.ForecastUnavailable, match='cũ hơn 20 phút'):
        fc.forecast(cgm(8), NOW + timedelta(minutes=45))
    with pytest.raises(fc.ForecastUnavailable, match='ngoài miền'):
        fc.forecast(cgm(8, value=30), NOW)


def test_five_minute_cgm_is_resampled_to_15():
    f = fc.forecast(cgm(22, step=5), NOW)                                 # 22 điểm 5 phút ≈ 105 phút ≥ 8 mốc 15 phút
    assert f.last == 150


def test_hypo_warning_uses_alarm_threshold():
    f = fc.forecast(cgm(8, value=85), NOW)                                # dự báo 85: < 90 (60 phút) nhưng ≥ 80 (30 phút)
    assert [p['hypo_alarm'] for p in f.points] == [False, True]
    assert '60 phút' in f.hypo_warning and 'đo lại' in f.hypo_warning


def test_api_explains_when_no_forecast_and_demo_cgm(store):
    client = TestClient(app)
    pid = client.post('/api/patients', json={'display_name': 'A', 'diabetes_status': 'type2'}).json()['id']
    r = client.get(f'/api/patients/{pid}/forecast').json()
    assert r['forecast'] is None and 'Chưa có dữ liệu CGM' in r['reason']
    assert client.post(f'/api/patients/{pid}/demo-cgm', json={}).status_code == 403     # không phải hồ sơ demo

    demo = client.post('/api/patients/demo').json()['id']
    assert client.post(f'/api/patients/{demo}/demo-cgm', json={'scenario': 'falling'}).json()['added'] == 96
    r = client.get(f'/api/patients/{demo}/forecast').json()
    assert r['forecast'] is not None and len(r['cgm']) == 96
    # thống kê SMBG không bị chuỗi CGM làm lệch
    mon = client.get(f'/api/patients/{demo}/monitoring').json()
    assert all(x['source'] != 'cgm' for x in mon['readings'])


def test_api_refuses_for_people_without_diabetes(store):
    client = TestClient(app)
    pid = client.post('/api/patients', json={'display_name': 'B', 'diabetes_status': 'no_diabetes'}).json()['id']
    store.set_consent(pid, 'store_health_data', True)
    for at, v in simulate_cgm(datetime.now(timezone.utc), hours=3):
        store.add_observation(pid, ObservationIn(type='blood_glucose', value=v, unit='mg/dL', source='cgm', measured_at=at))
    r = client.get(f'/api/patients/{pid}/forecast').json()
    assert r['forecast'] is None and 'đã được chẩn đoán' in r['reason']

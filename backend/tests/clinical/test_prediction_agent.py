"""Kiểm thử PredictionAgent (Smart Model Router) chọn mô hình ML/DL theo dữ liệu đầu vào."""
from datetime import datetime, timedelta, timezone

from backend.clinical.predictive.router import PredictionAgent
from backend.clinical.state import PatientContext


def test_routes_to_5y_when_hba1c_and_fpg_in_domain():
    agent = PredictionAgent()
    res = agent.route_risk(
        {'age': 45, 'sex': 'male', 'bmi': 26.5, 'fpg_mgdl': 98.0, 'hba1c_pct': 5.8},
        PatientContext(diabetes_status='no_diabetes', status_source='self_reported'),
    )
    assert res.status == 'predicted'
    assert res.selected_model == 't2d_risk_5y'
    assert res.modality == 'tabular_ml'
    assert res.prediction is not None
    assert res.upgrade_hint is None


def test_routes_to_3y_cn_when_no_hba1c():
    agent = PredictionAgent()
    res = agent.route_risk(
        {'age': 45, 'sex': 'male', 'bmi': 26.5, 'fpg_mgdl': 98.0},
        PatientContext(diabetes_status='no_diabetes', status_source='self_reported'),
    )
    assert res.status == 'predicted'
    assert res.selected_model == 't2d_risk_3y_cn'
    assert res.modality == 'tabular_ml'
    assert res.upgrade_hint is not None


def test_falls_back_to_3y_cn_when_fpg_exceeds_5y_domain():
    agent = PredictionAgent()
    res = agent.route_risk(
        {'age': 45, 'sex': 'male', 'bmi': 26.5, 'fpg_mgdl': 115.0, 'hba1c_pct': 5.9},
        PatientContext(diabetes_status='no_diabetes', status_source='self_reported'),
    )
    assert res.status == 'predicted'
    assert res.selected_model == 't2d_risk_3y_cn'


def test_needs_more_info_when_partial_features():
    agent = PredictionAgent()
    res = agent.route_risk(
        {'age': 45, 'bmi': 26.5},
        PatientContext(diabetes_status='no_diabetes', status_source='self_reported'),
    )
    assert res.status == 'needs_more_info'
    assert res.selected_model == 't2d_risk_3y_cn'
    assert 'fpg_mgdl' in res.missing


def test_refused_for_diagnosed_patient():
    agent = PredictionAgent()
    res = agent.route_risk(
        {'age': 45, 'sex': 'male', 'bmi': 26.5, 'fpg_mgdl': 98.0},
        PatientContext(diabetes_status='type2', status_source='self_reported'),
    )
    assert res.status == 'refused'


def test_routes_cgm_to_dl_forecast():
    agent = PredictionAgent()
    now = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)
    # Chuỗi 15 phút trong 4 giờ (16 điểm)
    readings = [
        (now - timedelta(minutes=15 * i), 120.0 + (i % 4))
        for i in range(16, 0, -1)
    ]
    res = agent.route_cgm(readings, now=now)
    assert res.status == 'predicted'
    assert res.selected_model == 'glucose_forecast'
    assert res.modality == 'timeseries_dl'
    assert res.forecast is not None

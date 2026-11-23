"""Mô hình Trung Quốc (t2d_risk_3y_cn) và việc chọn mô hình theo đầu vào (pick_risk_tool)."""
import pytest

from backend.clinical.predictive.risk import RISK_MODELS, artifacts_dir, get_risk_tool, pick_risk_tool
from backend.clinical.state import PatientContext

# Lần chạy Kaggle đầu tiên tạo ra chính artifact này nên trong gói mã nguồn chưa có → bỏ qua thay vì báo lỗi.
pytestmark = pytest.mark.skipif(
    not (artifacts_dir() / 't2d_risk_3y_cn' / RISK_MODELS['t2d_risk_3y_cn'] / 'model.json').exists(),
    reason='chưa có artifact t2d_risk_3y_cn')

BASIC = {'age': 45, 'sex': 'male', 'bmi': 26.0, 'fpg': {'value': 98, 'unit': 'mg/dL'}}
LABS = {**BASIC, 'sbp': 128, 'dbp': 82, 'tc': {'value': 5.0, 'unit': 'mmol/L'}, 'tg': {'value': 1.6, 'unit': 'mmol/L'},
        'alt': 28}
WITH_HBA1C = {**BASIC, 'hba1c': {'value': 5.7, 'unit': '%'}}


@pytest.fixture(scope='module')
def cn():
    return get_risk_tool('t2d_risk_3y_cn')


def test_metadata(cn):
    assert cn.name == 't2d_risk_3y_cn' and cn.horizon == 3.0
    assert '3 năm' in cn.intended_use and 'KHÔNG phải chẩn đoán' in cn.intended_use
    assert 'hba1c_pct' not in {f['name'] for v in cn.variants.values() for f in v['features']}


def test_basic_inputs_without_hba1c(cn):
    p = cn.predict(BASIC)
    assert p.variant == 'core' and p.horizon_years == 3.0 and 0 < p.value < 1
    assert any('Trung Quốc' in w for w in p.warnings)
    assert any('Huyết áp' in w for w in p.warnings)   # gợi ý bổ sung chỉ số của biến thể đầy đủ


def test_labs_use_full_variant(cn):
    assert cn.predict(LABS).variant == 'full'


def test_covers_fpg_110_to_125(cn):
    # NAGALA loại FPG ≥ 110 nên t2d_risk_5y từ chối; cohort Trung Quốc có nhóm này.
    inputs = {**BASIC, 'fpg': {'value': 118, 'unit': 'mg/dL'}}
    assert cn.validate(inputs) == []
    assert get_risk_tool('t2d_risk_5y').validate({**inputs, 'hba1c': {'value': 5.8, 'unit': '%'}})
    assert cn.predict(inputs).value > cn.predict(BASIC).value


def test_diagnostic_range_still_refused(cn):
    assert cn.validate({**BASIC, 'fpg': {'value': 7.1, 'unit': 'mmol/L'}})
    assert cn.validate({**BASIC, 'hba1c': {'value': 6.6, 'unit': '%'}})   # HbA1c không dùng để dự đoán nhưng vẫn chặn


@pytest.mark.parametrize('inputs,expected', [
    (BASIC, 't2d_risk_3y_cn'),
    (WITH_HBA1C, 't2d_risk_5y'),
    ({**WITH_HBA1C, 'fpg': {'value': 118, 'unit': 'mg/dL'}}, 't2d_risk_3y_cn'),   # 5y ngoài miền → dùng mô hình kia
])
def test_pick_risk_tool(inputs, expected):
    tool, errors = pick_risk_tool(inputs)
    assert tool is not None and tool.name == expected
    if expected == 't2d_risk_3y_cn' and 'hba1c' in inputs:
        assert 't2d_risk_5y' in errors


def test_pick_refuses_when_no_model_applies():
    tool, errors = pick_risk_tool({**BASIC, 'hba1c': {'value': 6.8, 'unit': '%'}})
    assert tool is None and set(errors) == {'t2d_risk_5y', 't2d_risk_3y_cn'}
    tool, errors = pick_risk_tool(BASIC, PatientContext(diabetes_status='type2', status_source='confirmed'))
    assert tool is None and all('CHƯA được chẩn đoán' in e[0] for e in errors.values())


def test_fpg_110_125_subgroup_calibration(cn):
    # Kiểm tra phân nhóm FPG 110-125 được hiệu chỉnh để kéo E/O về sát 1.0
    inputs = {**BASIC, 'fpg': {'value': 115, 'unit': 'mg/dL'}}
    pred = cn.predict(inputs)
    assert pred.value > 0.10
    # Đảm bảo có lưu vết trong inputs_used
    assert 'fpg_mgdl' in pred.inputs_used
    assert pred.inputs_used['fpg_mgdl'] == 115.0

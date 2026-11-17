"""Kiểm tra công cụ nguy cơ T2D 5 năm trên artifact đã commit (artifacts/t2d_risk_5y/1.0.0)."""
import math

import pytest

from backend.clinical.predictive import Prediction, PredictionError, PredictiveTool
from backend.clinical.predictive.risk import T2DRiskTool, get_risk_tool, normalize_inputs
from backend.clinical.state import PatientContext
from backend.clinical.tools.units import MGDL_PER_MMOLL

CORE = {'age': 45, 'sex': 'male', 'bmi': 24.0,
        'fpg': {'value': 98, 'unit': 'mg/dL'}, 'hba1c': {'value': 5.6, 'unit': '%'}}
FULL = {**CORE, 'waist_cm': 85, 'sbp': 125, 'dbp': 80, 'tg': {'value': 120, 'unit': 'mg/dL'},
        'hdl': {'value': 50, 'unit': 'mg/dL'}, 'tc': {'value': 200, 'unit': 'mg/dL'}, 'alt': 25, 'ast': 22, 'ggt': 30,
        'fatty_liver': False, 'ethanol_g_wk': 50, 'smoking': 'never', 'exercise': True}
NO_DM = PatientContext(diabetes_status='no_diabetes', status_source='self_reported')


@pytest.fixture(scope='module')
def tool() -> T2DRiskTool:
    return get_risk_tool()


def test_tool_metadata(tool):
    assert isinstance(tool, PredictiveTool)
    assert tool.name == 't2d_risk_5y' and tool.version == '1.0.0'
    assert tool.eligible_statuses == {'no_diabetes', 'prediabetes', 'unknown'}
    assert 'KHÔNG phải chẩn đoán' in tool.intended_use


def test_core_prediction(tool):
    p = tool.predict(CORE, NO_DM)
    assert isinstance(p, Prediction)
    assert p.variant == 'core' and p.confidence == 'medium'
    assert 0 < p.value < 1
    assert p.model == 't2d_risk_5y' and p.inputs_hash
    assert any('Nhật Bản' in w for w in p.warnings)


def test_full_variant_used_when_all_inputs_present(tool):
    p = tool.predict(FULL, NO_DM)
    assert p.variant == 'full' and p.confidence == 'high'
    low, high = p.interval
    assert low < p.value < high


def test_cox_risk_and_explanations_follow_formula(tool):
    p = tool.predict(FULL)
    spec = tool.variants['full']
    model = spec['model']
    tf = {'identity': lambda v: v, 'log': math.log, 'log1p': math.log1p}
    contrib = {f['name']: model['coefficients'][f['name']] * (tf[f['transform']](p.inputs_used[f['name']])
                                                              - model['means'][f['name']])
               for f in spec['features']}
    expected = 1 - math.exp(-model['cumhaz0_at_horizon'] * math.exp(sum(contrib.values())))
    assert p.value == pytest.approx(expected, rel=1e-3)   # inputs_used làm tròn 4 chữ số
    top = sorted(contrib, key=lambda n: -abs(contrib[n]))[:5]
    assert [e.feature for e in p.explanations] == top
    assert all((e.contribution > 0) == (e.direction == 'increase') for e in p.explanations)


def test_units_are_converted_not_guessed(tool):
    mmol = {**CORE, 'fpg': {'value': 98 / MGDL_PER_MMOLL, 'unit': 'mmol/L'},
            'hba1c': {'value': (5.6 - 2.15) * 10.929, 'unit': 'mmol/mol'}}
    assert tool.predict(mmol).value == pytest.approx(tool.predict(CORE).value, rel=1e-6)
    errors = tool.validate({**CORE, 'fpg': 98})
    assert any('đơn vị' in e for e in errors)
    errors = tool.validate({**CORE, 'fpg': {'value': 98}})
    assert any('đơn vị' in e for e in errors)
    errors = tool.validate({**CORE, 'hba1c': {'value': 5.6, 'unit': 'mg/dL'}})
    assert any('không dùng cho' in e for e in errors)


def test_lipid_unit_conversion():
    values, errors = normalize_inputs({'tg': {'value': 1.0, 'unit': 'mmol/L'}, 'hdl': {'value': 1.0, 'unit': 'mmol/l'}})
    assert not errors
    assert values['tg_mgdl'] == pytest.approx(88.57) and values['hdl_mgdl'] == pytest.approx(38.67)


def test_bmi_from_weight_height(tool):
    inputs = {k: v for k, v in CORE.items() if k != 'bmi'} | {'weight_kg': 70.0, 'height_cm': 170.0}
    p = tool.predict(inputs)
    assert p.inputs_used['bmi'] == pytest.approx(70 / 1.7 ** 2, abs=1e-3)


def test_missing_inputs_are_listed(tool):
    partial = {'age': 45, 'sex': 'male'}
    assert set(tool.missing_inputs(partial)) == {'bmi', 'fpg_mgdl', 'hba1c_pct'}
    errors = tool.validate(partial)
    assert len(errors) == 1 and 'Thiếu thông tin' in errors[0] and 'HbA1c' in errors[0]
    with pytest.raises(PredictionError):
        tool.predict(partial)


@pytest.mark.parametrize('override', [{'hba1c': {'value': 6.5, 'unit': '%'}}, {'fpg': {'value': 126, 'unit': 'mg/dL'}},
                                      {'fpg': {'value': 7.2, 'unit': 'mmol/L'}}])
def test_diagnostic_range_is_refused(tool, override):
    with pytest.raises(PredictionError) as exc:
        tool.predict({**CORE, **override}, NO_DM)
    assert any('ngưỡng chẩn đoán' in e for e in exc.value.errors)
    assert any('xét nghiệm xác nhận' in e for e in exc.value.errors)


def test_out_of_training_domain_is_refused(tool):
    # FPG 115 là tiền ĐTĐ theo ADA nhưng NAGALA đã loại FPG ≥ 110 → mô hình không có dữ liệu để ước tính.
    errors = tool.validate({**CORE, 'fpg': {'value': 115, 'unit': 'mg/dL'}})
    assert errors and 'ngoài miền' in errors[0]
    assert tool.validate({**CORE, 'age': 85})


def test_out_of_domain_extended_feature_falls_back_to_core(tool):
    p = tool.predict({**FULL, 'ggt': 5000})
    assert p.variant == 'core'


def test_rare_values_lower_confidence(tool):
    p = tool.predict({**CORE, 'bmi': 15.5})
    assert p.confidence == 'low'
    assert any('hiếm gặp' in w for w in p.warnings)


@pytest.mark.parametrize('status', ['type1', 'type2', 'gestational', 'other'])
def test_not_for_diagnosed_patients(tool, status):
    ctx = PatientContext(diabetes_status=status, status_source='confirmed')
    assert tool.check_eligibility(ctx)
    with pytest.raises(PredictionError):
        tool.predict(CORE, ctx)


def test_pregnancy_excluded_and_unknown_status_warned(tool):
    with pytest.raises(PredictionError):
        tool.predict(CORE, PatientContext(pregnant=True))
    p = tool.predict(CORE, PatientContext())
    assert any('Chưa xác nhận' in w for w in p.warnings)


def test_risk_increases_with_glycemia(tool):
    risks = [tool.predict({**CORE, 'hba1c': {'value': v, 'unit': '%'}}).value for v in (5.0, 5.6, 6.2)]
    assert risks[0] < risks[1] < risks[2]
    lo = tool.predict({**FULL, 'fpg': {'value': 85, 'unit': 'mg/dL'}}).value
    hi = tool.predict({**FULL, 'fpg': {'value': 108, 'unit': 'mg/dL'}}).value
    assert lo < hi


def test_hash_is_stable(tool):
    assert tool.predict(CORE).inputs_hash == tool.predict(dict(CORE)).inputs_hash

import pytest
from pydantic import ValidationError

from backend.clinical.state import ClinicalState, Observation, PatientContext, pathway_for


@pytest.mark.parametrize('status,pathway', [('unknown', 'undetermined'), ('no_diabetes', 'risk'),
                                            ('prediabetes', 'risk'), ('type1', 'monitoring'),
                                            ('type2', 'monitoring'), ('gestational', 'monitoring')])
def test_pathway(status, pathway):
    assert pathway_for(status) == pathway


def test_status_requires_source():
    with pytest.raises(ValidationError):
        PatientContext(diabetes_status='type2')
    with pytest.raises(ValidationError):
        PatientContext(status_source='confirmed')
    ctx = PatientContext(diabetes_status='type2', status_source='self_reported')
    assert ClinicalState(patient_context=ctx).pathway == 'monitoring'


def test_example_from_design_doc():
    """JSON mẫu ở 01_AGENT_DCIS §7: 'Đường huyết của tôi là 240'."""
    state = ClinicalState(
        scope='diabetes', intent='glucose_assessment',
        observations=[Observation(type='blood_glucose', value=240)],
        missing_information=['meal_timing', 'current_symptoms'], next_action='ask_clarification',
        required_specialists=['diagnosis'],
    )
    assert state.observations[0].unit is None and state.observations[0].timing == 'unknown'
    assert state.pathway == 'undetermined' and not state.safety_verified
    assert ClinicalState.model_validate_json(state.model_dump_json()) == state


def test_state_holds_predictions():
    from backend.clinical.predictive.risk import get_risk_tool
    p = get_risk_tool().predict({'age': 45, 'sex': 'female', 'bmi': 23, 'fpg': {'value': 95, 'unit': 'mg/dL'},
                                 'hba1c': {'value': 5.4, 'unit': '%'}})
    state = ClinicalState(predictions=[p])
    again = ClinicalState.model_validate_json(state.model_dump_json())
    assert again.predictions[0].value == p.value

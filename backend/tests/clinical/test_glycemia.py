import pytest

from backend.clinical.tools.glycemia import classify_reading, hypoglycemia_level, screening_category


@pytest.mark.parametrize('mgdl,level', [(53.9, 2), (54, 1), (69.9, 1), (70, 0), (250, 0)])
def test_hypoglycemia_level(mgdl, level):
    assert hypoglycemia_level(mgdl) == level


@pytest.mark.parametrize('test,value,expected', [
    ('fpg', 99, 'normal'), ('fpg', 100, 'prediabetes'), ('fpg', 125, 'prediabetes'), ('fpg', 126, 'diabetes_range'),
    ('hba1c', 5.6, 'normal'), ('hba1c', 5.7, 'prediabetes'), ('hba1c', 6.4, 'prediabetes'), ('hba1c', 6.5, 'diabetes_range'),
    ('ogtt_2h', 139, 'normal'), ('ogtt_2h', 140, 'prediabetes'), ('ogtt_2h', 200, 'diabetes_range'),
    ('random', 250, 'indeterminate'), ('random', 150, 'indeterminate'),
])
def test_screening_thresholds(test, value, expected):
    assert screening_category(test, value) == expected


def test_random_glucose_needs_classic_symptoms():
    assert screening_category('random', 200, classic_symptoms=True) == 'diabetes_range'
    assert screening_category('random', 199, classic_symptoms=True) == 'indeterminate'


def test_screening_rejects_bad_input():
    with pytest.raises(ValueError):
        screening_category('fpg', 0)
    with pytest.raises(ValueError):
        screening_category('urine', 10)  # type: ignore[arg-type]


@pytest.mark.parametrize('mgdl,timing,category', [
    (50, 'unknown', 'hypo_level2'), (65, 'post_meal_2h', 'hypo_level1'),
    (75, 'fasting', 'below_target'), (110, 'fasting', 'in_target'), (131, 'pre_meal', 'above_target'),
    (179, 'post_meal_2h', 'in_target'), (180, 'post_meal_2h', 'above_target'),
    (240, 'unknown', 'above_target'), (180, 'unknown', 'context_needed'), (260, 'unknown', 'high'), (320, 'fasting', 'very_high'),
])
def test_classify_reading(mgdl, timing, category):
    assert classify_reading(mgdl, timing).category == category


def test_ketone_hint():
    assert classify_reading(310, 'unknown').check_ketones
    assert not classify_reading(260, 'unknown').check_ketones
    assert classify_reading(260, 'unknown', type1=True).check_ketones
    assert not classify_reading(60, 'unknown', type1=True).check_ketones

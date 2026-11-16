import pytest

from backend.clinical.tools import units as u


def test_glucose_conversion_roundtrip():
    assert u.mgdl_to_mmoll(180.16) == pytest.approx(10.0, abs=0.01)
    assert u.mmoll_to_mgdl(5.5) == pytest.approx(99.1, abs=0.1)
    assert u.mgdl_to_mmoll(u.mmoll_to_mgdl(7.3)) == pytest.approx(7.3)


@pytest.mark.parametrize('raw,expected', [('mg/dl', 'mg/dL'), (' MG / DL ', 'mg/dL'), ('mgdl', 'mg/dL'),
                                          ('mmol/l', 'mmol/L'), ('mmol', 'mmol/L'), ('mM', 'mmol/L'),
                                          ('', None), (None, None), ('g/L', None)])
def test_normalize_unit(raw, expected):
    assert u.normalize_glucose_unit(raw) == expected


@pytest.mark.parametrize('value,expected', [(240, ('mg/dL', 'certain')), (61, ('mg/dL', 'certain')),
                                            (7.8, ('mmol/L', 'likely')), (19.9, ('mmol/L', 'likely')),
                                            (40, (None, 'ambiguous')), (20, (None, 'ambiguous')),
                                            (60, (None, 'ambiguous'))])
def test_infer_unit(value, expected):
    assert u.infer_glucose_unit(value) == expected


def test_infer_unit_rejects_non_positive():
    with pytest.raises(ValueError):
        u.infer_glucose_unit(0)


def test_glucose_to_mgdl():
    assert u.glucose_to_mgdl(140, 'mg/dL') == 140
    assert u.glucose_to_mgdl(10, 'mmol/L') == pytest.approx(180.16)


def test_hba1c_conversions():
    assert u.hba1c_percent_to_mmolmol(7.0) == pytest.approx(53, abs=0.1)
    assert round(u.hba1c_percent_to_mmolmol(6.5)) == 48   # 47.5 → bảng quy đổi IFCC công bố 48
    assert u.hba1c_mmolmol_to_percent(53) == pytest.approx(7.0, abs=0.01)
    assert u.estimated_average_glucose_mgdl(7.0) == pytest.approx(154.2, abs=0.1)
    assert u.hba1c_plausible(6.1) and not u.hba1c_plausible(61)

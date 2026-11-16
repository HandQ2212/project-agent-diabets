import pytest

from backend.clinical.tools.kidney import (albuminuria_category, creatinine_umol_to_mgdl, egfr_ckd_epi_2021,
                                           gfr_category)


def test_egfr_at_kappa_reduces_to_age_and_sex_terms():
    # Scr = kappa → cả hai số hạng min/max bằng 1: eGFR = 142 × 0.9938^tuổi × (1.012 nếu nữ).
    assert egfr_ckd_epi_2021(0.7, 40, 'female') == pytest.approx(142 * 0.9938 ** 40 * 1.012)
    assert egfr_ckd_epi_2021(0.9, 40, 'male') == pytest.approx(142 * 0.9938 ** 40)


@pytest.mark.parametrize('scr,age,sex,expected', [
    # Tính tay theo Inker et al., NEJM 2021: 142 × min(Scr/κ,1)^α × max(Scr/κ,1)^-1.200 × 0.9938^tuổi × 1.012[nữ]
    (1.0, 50, 'female', 68.63),   # 142 × (1.0/0.7)^-1.2 × 0.9938^50 × 1.012
    (1.0, 50, 'male', 91.69),     # 142 × (1.0/0.9)^-1.2 × 0.9938^50
    (0.6, 30, 'female', 123.76),  # 142 × (0.6/0.7)^-0.241 × 0.9938^30 × 1.012
    (2.0, 70, 'male', 35.24),     # 142 × (2.0/0.9)^-1.2 × 0.9938^70
])
def test_egfr_reference_values(scr, age, sex, expected):
    assert egfr_ckd_epi_2021(scr, age, sex) == pytest.approx(expected, abs=0.01)


def test_egfr_decreases_with_creatinine_and_age():
    assert egfr_ckd_epi_2021(1.2, 50, 'male') < egfr_ckd_epi_2021(1.0, 50, 'male')
    assert egfr_ckd_epi_2021(1.0, 70, 'male') < egfr_ckd_epi_2021(1.0, 50, 'male')


def test_egfr_rejects_children_and_bad_input():
    with pytest.raises(ValueError):
        egfr_ckd_epi_2021(0.5, 12, 'male')
    with pytest.raises(ValueError):
        egfr_ckd_epi_2021(0, 40, 'male')


def test_creatinine_unit():
    assert creatinine_umol_to_mgdl(88.4) == pytest.approx(1.0)


@pytest.mark.parametrize('egfr,cat', [(95, 'G1'), (90, 'G1'), (60, 'G2'), (59.9, 'G3a'), (45, 'G3a'),
                                      (30, 'G3b'), (15, 'G4'), (14.9, 'G5')])
def test_gfr_category(egfr, cat):
    assert gfr_category(egfr) == cat


@pytest.mark.parametrize('uacr,cat', [(29, 'A1'), (30, 'A2'), (300, 'A2'), (301, 'A3')])
def test_albuminuria(uacr, cat):
    assert albuminuria_category(uacr) == cat

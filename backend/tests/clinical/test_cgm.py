from datetime import datetime, timedelta

import pytest

from backend.clinical.tools.cgm import Reading, daily_trend, glucose_metrics, parse_cgm_file, window_exceedance

T0 = datetime(2026, 11, 1, 0, 0)


def cgm(values, minutes=15, start=T0):
    return [Reading(start + timedelta(minutes=minutes * i), v) for i, v in enumerate(values)]


def test_metrics_percentages_and_gmi():
    m = glucose_metrics(cgm([50, 60, 100, 150, 200, 260, 100, 100, 100, 100]), interval_minutes=15)
    assert m.n == 10
    assert m.tbr_54 == pytest.approx(10)
    assert m.tbr_70 == pytest.approx(20)
    assert m.tir == pytest.approx(60)
    assert m.tar_180 == pytest.approx(20)
    assert m.tar_250 == pytest.approx(10)
    assert m.mean == pytest.approx(122)
    assert m.gmi == pytest.approx(3.31 + 0.02392 * 122)
    assert not m.sufficient           # mới 2 giờ dữ liệu


def test_cgm_sufficiency_requires_14_days_and_70_percent():
    per_day = 96   # 15 phút/lần
    full = cgm([120] * (14 * per_day + 1))
    assert glucose_metrics(full, interval_minutes=15).sufficient
    sparse = full[::2]                # độ phủ ~50%
    m = glucose_metrics(sparse, interval_minutes=15)
    assert m.coverage == pytest.approx(0.5, abs=0.01) and not m.sufficient


def test_meter_data_has_no_coverage():
    m = glucose_metrics([Reading(T0, 100), Reading(T0 + timedelta(days=3), 140)])
    assert m.coverage is None and not m.sufficient
    assert m.cv == pytest.approx(100 * m.sd / m.mean)


def test_metrics_rejects_empty():
    with pytest.raises(ValueError):
        glucose_metrics([])


def test_daily_trend():
    rising = [Reading(T0 + timedelta(days=d), 100 + 5 * d) for d in range(7)]
    assert daily_trend(rising) == pytest.approx(5)
    assert daily_trend(rising[:2]) is None                          # quá ít lần đo
    short = [Reading(T0 + timedelta(hours=h), 100 + h) for h in range(10)]
    assert daily_trend(short) is None                               # trải < 3 ngày


def test_window_exceedance_after_dinner():
    rs = []
    for d in range(5):
        day = T0 + timedelta(days=d)
        rs.append(Reading(day.replace(hour=7), 110))
        rs.append(Reading(day.replace(hour=21), 210 if d < 3 else 150))
    assert window_exceedance(rs, 19, 23, 180) == (3, 5)
    assert window_exceedance(rs, 12, 14, 180) == (0, 0)


def test_parse_cgm_file_generic_csv():
    csv_text = """Timestamp,Glucose
2026-11-23 08:00:00,110
2026-11-23 08:15:00,125
2026-11-23 08:30:00,140
"""
    readings = parse_cgm_file(csv_text, filename='export.csv')
    assert len(readings) == 3
    assert readings[0].mgdl == 110.0
    assert readings[1].mgdl == 125.0
    assert readings[2].mgdl == 140.0


def test_parse_cgm_file_libre_format():
    libre_csv = """FreeStyle Libre export
Device,Serial,Device Timestamp,Record Type,Historic Glucose mg/dL,Scan Glucose mg/dL
Libre,12345,2026-11-23 09:00:00,0,105,
Libre,12345,2026-11-23 09:15:00,0,115,
Libre,12345,2026-11-23 09:30:00,0,130,
"""
    readings = parse_cgm_file(libre_csv.encode('utf-8'), filename='libre.csv')
    assert len(readings) == 3
    assert readings[0].mgdl == 105.0
    assert readings[2].mgdl == 130.0


def test_parse_cgm_file_mmol_conversion():
    csv_text = """Time,Glucose (mmol/L)
2026-11-23 10:00:00,5.5
2026-11-23 10:15:00,6.0
2026-11-23 10:30:00,7.2
"""
    readings = parse_cgm_file(csv_text, filename='dexcom.csv')
    assert len(readings) == 3
    assert readings[0].mgdl == pytest.approx(5.5 * 18.016, abs=0.1)


def test_parse_cgm_file_empty_and_corrupt():
    assert parse_cgm_file('', filename='empty.csv') == []
    assert parse_cgm_file('no,valid,data\nhere,is,text', filename='test.csv') == []

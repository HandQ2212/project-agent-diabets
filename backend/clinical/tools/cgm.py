"""Chỉ số chuỗi đường huyết (mg/dL): CGM theo đồng thuận quốc tế (Battelino 2019), và xu hướng cho dữ liệu thưa.

Dữ liệu không đủ thì nói rõ `sufficient=False` — không giả vờ phân tích chính xác (02_ML_DL §B).
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import datetime

CGM_MIN_DAYS = 14
CGM_MIN_COVERAGE = 0.70
TREND_MIN_READINGS = 3
TREND_MIN_DAYS = 3


@dataclass(frozen=True)
class Reading:
    at: datetime
    mgdl: float


@dataclass(frozen=True)
class GlucoseMetrics:
    n: int
    span_days: float
    coverage: float | None    # None khi không biết chu kỳ đo (dữ liệu máy đo cá nhân)
    sufficient: bool
    mean: float
    sd: float
    cv: float                 # % ; mục tiêu ≤ 36
    gmi: float                # Glucose Management Indicator (%)
    tir: float                # % 70–180
    tbr_70: float             # % < 70 (gồm cả < 54)
    tbr_54: float             # % < 54
    tar_180: float            # % > 180 (gồm cả > 250)
    tar_250: float            # % > 250


def _pct(values: list[float], pred) -> float:
    return 100 * sum(1 for v in values if pred(v)) / len(values)


def glucose_metrics(readings: list[Reading], interval_minutes: float | None = None) -> GlucoseMetrics:
    """`interval_minutes`: chu kỳ ghi của CGM (5 hoặc 15). Có chu kỳ → tính độ phủ và tiêu chí đủ dữ liệu CGM."""
    if not readings:
        raise ValueError('Không có dữ liệu')
    rs = sorted(readings, key=lambda r: r.at)
    values = [r.mgdl for r in rs]
    span_minutes = (rs[-1].at - rs[0].at).total_seconds() / 60
    span_days = span_minutes / 1440
    coverage = None
    sufficient = False
    if interval_minutes:
        expected = span_minutes / interval_minutes + 1
        coverage = min(1.0, len(rs) / expected)
        sufficient = span_days >= CGM_MIN_DAYS - 1e-9 and coverage >= CGM_MIN_COVERAGE
    mean = statistics.fmean(values)
    sd = statistics.stdev(values) if len(values) > 1 else 0.0
    return GlucoseMetrics(
        n=len(rs), span_days=span_days, coverage=coverage, sufficient=sufficient, mean=mean, sd=sd,
        cv=100 * sd / mean, gmi=3.31 + 0.02392 * mean,
        tir=_pct(values, lambda v: 70 <= v <= 180), tbr_70=_pct(values, lambda v: v < 70),
        tbr_54=_pct(values, lambda v: v < 54), tar_180=_pct(values, lambda v: v > 180),
        tar_250=_pct(values, lambda v: v > 250),
    )


def daily_trend(readings: list[Reading]) -> float | None:
    """Độ dốc bình phương tối thiểu (mg/dL mỗi ngày). None khi < 3 lần đo hoặc trải < 3 ngày."""
    if len(readings) < TREND_MIN_READINGS:
        return None
    rs = sorted(readings, key=lambda r: r.at)
    t0 = rs[0].at
    xs = [(r.at - t0).total_seconds() / 86400 for r in rs]
    if xs[-1] < TREND_MIN_DAYS:
        return None
    ys = [r.mgdl for r in rs]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)


def window_exceedance(readings: list[Reading], start_hour: int, end_hour: int, threshold: float) -> tuple[int, int]:
    """Số ngày có lần đo trong khung giờ [start, end) vượt ngưỡng / số ngày có đo trong khung giờ đó.

    Dùng cho câu hỏi kiểu "đường huyết hay tăng sau bữa tối": trả về số liệu, không kết luận nguyên nhân.
    """
    days_measured: set = set()
    days_exceeded: set = set()
    for r in readings:
        if start_hour <= r.at.hour < end_hour:
            days_measured.add(r.at.date())
            if r.mgdl > threshold:
                days_exceeded.add(r.at.date())
    return len(days_exceeded), len(days_measured)

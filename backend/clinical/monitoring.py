"""Theo dõi đường huyết theo thời gian (Bước 9): xu hướng + mẫu lặp lại (luật) + bất thường (Isolation Forest).

Ba lớp, nói rõ khác nhau với người dùng:
1. **Thống kê mô tả** theo khoảng ADA cho các lần đo (SMBG — tỉ lệ LẦN ĐO, không phải "thời gian trong khoảng" của CGM):
   < 54, 54–69, 70–180, 181–250, > 250 mg/dL; trung bình, độ lệch chuẩn, hệ số biến thiên (CV, ADA: ổn định khi ≤ 36%).
2. **Xu hướng + mẫu lặp lại** (tất định, có ngưỡng lâm sàng): độ dốc đường huyết lúc đói theo tuần (hồi quy tuyến tính),
   14 ngày gần nhất so với 14 ngày trước; hạ đường huyết lặp lại (≥ 2 lần < 70 trong 7 ngày), lúc đói cao lặp lại
   (≥ 3 lần > 130 trong 7 ngày).
3. **Bất thường so với CHÍNH người đó** (Isolation Forest, học trên chuỗi của từng người, cần ≥ 20 lần đo): chỉ số "lạ"
   so với thói quen — có thể do lỗi máy đo, ghi nhầm đơn vị, ốm, quên thuốc. KHÔNG phải mức nguy hiểm lâm sàng (lớp 2 lo).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

from backend.clinical.tools.glycemia import HYPO_LEVEL1, HYPO_LEVEL2, PRE_MEAL_TARGET

RANGES = [('very_low', 0, 54), ('low', 54, 70), ('in_range', 70, 181), ('high', 181, 251), ('very_high', 251, 10_000)]
CV_STABLE = 36.0        # % — ADA SoC 2025 §7 (độ biến thiên đường huyết)
MIN_FOR_MODEL = 20
# Ngưỡng điểm bất thường (−decision_function ≥ ngưỡng), chọn để tối đa F1 trên 100 chuỗi giả lập DEV
# (`python -m eval.monitoring.run`): test 200 chuỗi khác — AUROC 0,983, precision 0,78, recall 0,74.
ANOMALY_THRESHOLD = 0.096
TIMINGS = ['fasting', 'pre_meal', 'post_meal_2h', 'bedtime', 'random', 'unknown', 'ogtt_2h']


@dataclass
class Reading:
    id: int
    mgdl: float
    timing: str
    at: datetime


@dataclass
class Anomaly:
    id: int
    at: datetime
    mgdl: float
    score: float              # điểm Isolation Forest (càng âm càng lạ)
    reason: str


@dataclass
class Report:
    n: int
    days: int
    mean: float | None = None
    sd: float | None = None
    cv: float | None = None
    ranges: dict[str, float] = field(default_factory=dict)        # tỉ lệ lần đo theo khoảng
    by_timing: dict[str, dict] = field(default_factory=dict)
    fasting_slope_per_week: float | None = None
    fasting_slope_ci: tuple[float, float] | None = None
    recent_vs_previous: dict | None = None
    patterns: list[str] = field(default_factory=list)
    anomalies: list[Anomaly] = field(default_factory=list)
    model_note: str = ''


def describe(readings: list[Reading]) -> Report:
    if not readings:
        return Report(0, 0)
    v = np.array([r.mgdl for r in readings])
    days = (readings[-1].at - readings[0].at).days + 1
    rep = Report(len(readings), days, round(float(v.mean()), 1), round(float(v.std(ddof=1)), 1) if len(v) > 1 else None)
    if rep.sd is not None and rep.mean:
        rep.cv = round(100 * rep.sd / rep.mean, 1)
    rep.ranges = {name: round(float(((v >= lo) & (v < hi)).mean()), 3) for name, lo, hi in RANGES}
    for t in TIMINGS:
        tv = np.array([r.mgdl for r in readings if r.timing == t])
        if len(tv):
            rep.by_timing[t] = {'n': int(len(tv)), 'mean': round(float(tv.mean()), 1), 'min': float(tv.min()),
                                'max': float(tv.max())}
    _trend(readings, rep)
    _patterns(readings, rep)
    return rep


def _trend(readings: list[Reading], rep: Report) -> None:
    fasting = [r for r in readings if r.timing in ('fasting', 'pre_meal')]
    if len(fasting) >= 8 and (fasting[-1].at - fasting[0].at).days >= 14:
        t0 = fasting[0].at
        x = np.array([(r.at - t0).total_seconds() / 86400 / 7 for r in fasting])
        y = np.array([r.mgdl for r in fasting])
        n = len(x)
        slope, intercept = np.polyfit(x, y, 1)
        resid = y - (slope * x + intercept)
        se = math.sqrt(float((resid ** 2).sum()) / (n - 2) / float(((x - x.mean()) ** 2).sum()))
        rep.fasting_slope_per_week = round(float(slope), 1)
        rep.fasting_slope_ci = (round(float(slope - 1.96 * se), 1), round(float(slope + 1.96 * se), 1))
    end = readings[-1].at
    recent = [r.mgdl for r in readings if r.at > end - timedelta(days=14)]
    prev = [r.mgdl for r in readings if end - timedelta(days=28) < r.at <= end - timedelta(days=14)]
    if len(recent) >= 5 and len(prev) >= 5:
        rep.recent_vs_previous = {'recent_mean': round(float(np.mean(recent)), 1),
                                  'previous_mean': round(float(np.mean(prev)), 1)}


def _patterns(readings: list[Reading], rep: Report) -> None:
    end = readings[-1].at
    week = [r for r in readings if r.at > end - timedelta(days=7)]
    hypo = [r for r in week if r.mgdl < HYPO_LEVEL1]
    if len(hypo) >= 2:
        rep.patterns.append(f'Hạ đường huyết lặp lại: {len(hypo)} lần dưới {HYPO_LEVEL1} mg/dL trong 7 ngày gần nhất'
                            + (f' ({sum(r.mgdl < HYPO_LEVEL2 for r in hypo)} lần dưới {HYPO_LEVEL2})'
                               if any(r.mgdl < HYPO_LEVEL2 for r in hypo) else '') + ' — nên báo bác sĩ.')
    hi_fast = [r for r in week if r.timing == 'fasting' and r.mgdl > PRE_MEAL_TARGET[1]]
    if len(hi_fast) >= 3:
        rep.patterns.append(f'Đường huyết lúc đói cao hơn mục tiêu ({PRE_MEAL_TARGET[1]} mg/dL) {len(hi_fast)} lần trong '
                            '7 ngày gần nhất — nên mang nhật ký đo khi tái khám.')
    if rep.cv is not None and rep.cv > CV_STABLE and rep.n >= 14:
        rep.patterns.append(f'Đường huyết dao động nhiều (hệ số biến thiên {rep.cv:g}% > {CV_STABLE:g}%).')


# ---- Isolation Forest ----------------------------------------------------------------------------------------------
def features(readings: list[Reading]) -> np.ndarray:
    """Đặc trưng cho từng lần đo: giá trị, lệch so với trung vị cùng thời điểm đo của người đó, chênh với lần trước, giờ
    trong ngày (sin/cos), thời điểm đo (one-hot)."""
    v = np.array([r.mgdl for r in readings])
    med = {t: float(np.median([r.mgdl for r in readings if r.timing == t])) for t in {r.timing for r in readings}}
    rows = []
    for i, r in enumerate(readings):
        hour = r.at.hour + r.at.minute / 60
        prev = v[i - 1] if i else v[i]
        rows.append([math.log(r.mgdl), math.log(r.mgdl) - math.log(med[r.timing]), math.log(r.mgdl) - math.log(prev),
                     math.sin(2 * math.pi * hour / 24), math.cos(2 * math.pi * hour / 24),
                     *[float(r.timing == t) for t in TIMINGS[:5]]])
    return np.array(rows)


def isolation_scores(readings: list[Reading], seed: int = 0) -> np.ndarray:
    from sklearn.ensemble import IsolationForest
    model = IsolationForest(n_estimators=200, contamination='auto', random_state=seed)
    x = features(readings)
    model.fit(x)
    return model.decision_function(x)       # < 0: bất thường


def robust_z(readings: list[Reading]) -> np.ndarray:
    """Mốc so sánh: |log giá trị − trung vị cùng thời điểm| / (1,4826·MAD) — z-score bền theo từng thời điểm đo."""
    out = np.zeros(len(readings))
    for t in {r.timing for r in readings}:
        idx = [i for i, r in enumerate(readings) if r.timing == t]
        lv = np.log([readings[i].mgdl for i in idx])
        mad = float(np.median(np.abs(lv - np.median(lv)))) or 1e-6
        out[idx] = np.abs(lv - np.median(lv)) / (1.4826 * mad)
    return out


def detect_anomalies(readings: list[Reading], rep: Report) -> None:
    if len(readings) < MIN_FOR_MODEL:
        rep.model_note = f'Cần ít nhất {MIN_FOR_MODEL} lần đo để tìm điểm bất thường (hiện có {len(readings)}).'
        return
    scores = isolation_scores(readings)
    z = robust_z(readings)
    for r, s, zz in zip(readings, scores, z):
        if -s >= ANOMALY_THRESHOLD:
            med = np.median([x.mgdl for x in readings if x.timing == r.timing])
            reason = (f'khác thói quen của bạn: {r.mgdl:.0f} mg/dL so với trung vị {med:.0f} mg/dL cùng thời điểm đo'
                      if zz >= 2 else 'khác thói quen (giờ đo hoặc chênh lệch so với lần trước)')
            rep.anomalies.append(Anomaly(r.id, r.at, r.mgdl, round(float(s), 3), reason))
    rep.model_note = (f'Isolation Forest học trên {len(readings)} lần đo của chính bạn: {len(rep.anomalies)} lần đo khác '
                      'thói quen. "Khác thói quen" không có nghĩa là nguy hiểm — có thể do ghi nhầm, máy đo, ốm, bữa ăn.')


def analyze(readings: list[Reading]) -> Report:
    readings = sorted(readings, key=lambda r: r.at)
    rep = describe(readings)
    if readings:
        detect_anomalies(readings, rep)
    return rep

"""Đánh giá mô hình sống còn (time-to-event) tại một mốc thời gian `t`.

Dữ liệu theo dõi bị kiểm duyệt phải (right-censored): người có nhãn 0 nhưng theo dõi ngắn hơn `t` KHÔNG phải âm tính.
Vì vậy các chỉ số dưới đây dùng trọng số nghịch đảo xác suất kiểm duyệt (IPCW) thay vì coi họ là âm tính.

- `concordance`: C-index Harrell — người mắc sớm hơn có điểm nguy cơ cao hơn không?
- `cumulative_dynamic_auc`: AUC(t) theo Uno/IPCW — phân biệt "mắc trước t" với "chưa mắc tại t".
- `brier_score`: Brier(t) theo Graf/IPCW — sai số bình phương của xác suất dự đoán (thấp hơn = tốt hơn).
- `calibration_table`: so dự đoán trung bình với nguy cơ quan sát Kaplan–Meier theo nhóm phân vị.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from lifelines.utils import concordance_index


@dataclass(frozen=True)
class KM:
    """Ước lượng Kaplan–Meier dạng hàm bậc thang liên tục phải."""
    times: np.ndarray        # các thời điểm có sự kiện, tăng dần
    surv: np.ndarray         # S(t) ngay sau mỗi thời điểm
    var: np.ndarray          # phương sai Greenwood của S(t)

    def at(self, t: float | np.ndarray, left: bool = False) -> np.ndarray:
        """S(t); `left=True` lấy giới hạn trái S(t-) (dùng cho trọng số tại chính thời điểm sự kiện)."""
        idx = np.searchsorted(self.times, t, side='left' if left else 'right') - 1
        s = np.where(idx >= 0, self.surv[np.clip(idx, 0, None)], 1.0) if len(self.times) else np.ones_like(t)
        return s

    def var_at(self, t: float) -> float:
        idx = np.searchsorted(self.times, t, side='right') - 1
        return float(self.var[idx]) if idx >= 0 else 0.0


def kaplan_meier(time: np.ndarray, event: np.ndarray) -> KM:
    time = np.asarray(time, float)
    event = np.asarray(event, int)
    uniq_all, inv = np.unique(time, return_inverse=True)
    n_at_time = np.bincount(inv).astype(float)
    deaths_all = np.bincount(inv, weights=event).astype(float)
    at_risk_all = len(time) - np.concatenate([[0.0], np.cumsum(n_at_time)[:-1]])   # số người có T ≥ u
    keep = deaths_all > 0
    if not keep.any():
        return KM(np.array([]), np.array([]), np.array([]))
    uniq, at_risk, deaths = uniq_all[keep], at_risk_all[keep], deaths_all[keep]
    surv = np.cumprod(1.0 - deaths / at_risk)
    with np.errstate(divide='ignore', invalid='ignore'):
        greenwood = np.cumsum(np.where(at_risk > deaths, deaths / (at_risk * (at_risk - deaths)), 0.0))
    return KM(uniq, surv, surv ** 2 * greenwood)


def observed_risk(time: np.ndarray, event: np.ndarray, t: float) -> tuple[float, float]:
    """Nguy cơ quan sát tại t = 1 − KM(t), kèm sai số chuẩn Greenwood."""
    km = kaplan_meier(time, event)
    return float(1.0 - km.at(t)), float(np.sqrt(km.var_at(t)))


def _censoring_km(time: np.ndarray, event: np.ndarray) -> KM:
    return kaplan_meier(time, 1 - np.asarray(event, int))


def concordance(time: np.ndarray, event: np.ndarray, risk: np.ndarray) -> float:
    # lifelines coi điểm cao = sống lâu hơn, nên đảo dấu nguy cơ.
    return float(concordance_index(time, -np.asarray(risk), event))


def cumulative_dynamic_auc(time: np.ndarray, event: np.ndarray, risk: np.ndarray, t: float,
                           censoring: KM | None = None) -> float:
    time, event, risk = np.asarray(time, float), np.asarray(event, int), np.asarray(risk, float)
    g = censoring or _censoring_km(time, event)
    cases = (time <= t) & (event == 1)
    controls = time > t
    if not cases.any() or not controls.any():
        return float('nan')
    w = 1.0 / np.clip(g.at(time[cases], left=True), 1e-12, None)
    ctrl = np.sort(risk[controls])
    below = np.searchsorted(ctrl, risk[cases], side='left')
    ties = np.searchsorted(ctrl, risk[cases], side='right') - below
    return float((w * (below + 0.5 * ties)).sum() / (w.sum() * len(ctrl)))


def brier_score(time: np.ndarray, event: np.ndarray, pred_risk: np.ndarray, t: float,
                censoring: KM | None = None) -> float:
    time, event, p = np.asarray(time, float), np.asarray(event, int), np.asarray(pred_risk, float)
    g = censoring or _censoring_km(time, event)
    cases = (time <= t) & (event == 1)
    controls = time > t
    loss = np.zeros_like(p)
    loss[cases] = (1.0 - p[cases]) ** 2 / np.clip(g.at(time[cases], left=True), 1e-12, None)
    loss[controls] = p[controls] ** 2 / max(float(g.at(t)), 1e-12)
    return float(loss.mean())


def scaled_brier(time, event, pred_risk, t) -> float:
    """IPA = 1 − Brier(mô hình) / Brier(mô hình rỗng dự đoán nguy cơ KM chung cho mọi người). > 0 là có ích."""
    null = np.full(len(pred_risk), observed_risk(time, event, t)[0])
    bs_null = brier_score(time, event, null, t)
    return float(1.0 - brier_score(time, event, pred_risk, t) / bs_null) if bs_null > 0 else float('nan')


def calibration_table(time, event, pred_risk, t: float, n_groups: int = 10) -> list[dict]:
    """Chia theo phân vị nguy cơ dự đoán; mỗi nhóm: dự đoán TB, quan sát KM (±1,96·SE), số người, số ca mắc trước t."""
    time, event, p = np.asarray(time, float), np.asarray(event, int), np.asarray(pred_risk, float)
    order = np.argsort(p, kind='stable')
    rows = []
    for g, idx in enumerate(np.array_split(order, n_groups)):
        obs, se = observed_risk(time[idx], event[idx], t)
        rows.append({'group': g + 1, 'n': int(len(idx)),
                     'events_by_t': int(((time[idx] <= t) & (event[idx] == 1)).sum()),
                     'predicted': float(p[idx].mean()), 'observed': obs,
                     'observed_low': max(0.0, obs - 1.96 * se), 'observed_high': min(1.0, obs + 1.96 * se)})
    return rows


def expected_observed_ratio(time, event, pred_risk, t: float) -> float:
    """E/O tổng thể (calibration-in-the-large): 1 là khớp; > 1 là dự đoán cao hơn thực tế."""
    obs = observed_risk(time, event, t)[0]
    return float(np.mean(pred_risk) / obs) if obs > 0 else float('nan')


def evaluate(time, event, risk_score, pred_risk, t: float) -> dict:
    """Bộ chỉ số chuẩn cho một tập. `risk_score`: điểm xếp hạng (vd. log-hazard); `pred_risk`: P(mắc trước t)."""
    time, event = np.asarray(time, float), np.asarray(event, int)
    g = _censoring_km(time, event)
    return {
        'n': int(len(time)), 'events': int(event.sum()),
        'events_by_t': int(((time <= t) & (event == 1)).sum()),
        'c_index': concordance(time, event, risk_score),
        'auc_t': cumulative_dynamic_auc(time, event, risk_score, t, g),
        'brier_t': brier_score(time, event, pred_risk, t, g),
        'ipa_t': scaled_brier(time, event, pred_risk, t),
        'mean_predicted_t': float(np.mean(pred_risk)),
        'observed_km_t': observed_risk(time, event, t)[0],
        'e_o_ratio': expected_observed_ratio(time, event, pred_risk, t),
    }


def bootstrap_ci(time, event, risk_score, pred_risk, t: float, n_boot: int = 500, seed: int = 0,
                 keys: tuple[str, ...] = ('c_index', 'auc_t', 'brier_t', 'ipa_t', 'e_o_ratio')) -> dict:
    """Khoảng tin cậy 95% bằng bootstrap theo người (lấy mẫu lại dòng, mỗi dòng một người)."""
    time, event = np.asarray(time, float), np.asarray(event, int)
    risk_score, pred_risk = np.asarray(risk_score, float), np.asarray(pred_risk, float)
    rng = np.random.default_rng(seed)
    samples: dict[str, list[float]] = {k: [] for k in keys}
    n = len(time)
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        if event[idx].sum() < 2:
            continue
        m = evaluate(time[idx], event[idx], risk_score[idx], pred_risk[idx], t)
        for k in keys:
            if np.isfinite(m[k]):
                samples[k].append(m[k])
    return {k: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for k, v in samples.items() if v}

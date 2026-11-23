"""Chỉ số dự báo đường huyết: RMSE/MAE/MARD, lưới lỗi Clarke và Parkes, bắt hạ đường huyết.

Lưới lỗi chép theo **gói R `ega`** (CRAN, https://raw.githubusercontent.com/cran/ega/master/R/ega.R, đọc 23/11/2026):
- Clarke: `getClarkeZones` — gán D, rồi C, rồi A, rồi E ghi đè (ưu tiên E > A > C > D), còn lại B.
  Clarke và cs., Diabetes Care 1987; bản sửa trong ega khớp các hiệu chỉnh của Guevara Codina (MATLAB, 2013).
- Parkes (đồng thuận) típ 1/típ 2: `getParkesZones` — mặc định A, rồi các đa giác B, C, D, E ghi đè theo thứ tự đó.
  Parkes và cs., Diabetes Care 23(8):1143–48, 2000; Pfützner và cs., J Diabetes Sci Technol 7(5):1275–81, 2013.
  Giữ nguyên cả chi tiết của ega ở cạnh D dưới típ 1 (hệ số góc từ (250,40)–(550,150) nhưng neo tại (410,110)).
"""
from __future__ import annotations

import numpy as np
from matplotlib.path import Path as _Path

HYPO = 70.0          # mg/dL — ADA mức 1
ZONES = 'ABCDE'


def rmse(y, p) -> float:
    return float(np.sqrt(np.mean((np.asarray(p) - np.asarray(y)) ** 2)))


def mae(y, p) -> float:
    return float(np.mean(np.abs(np.asarray(p) - np.asarray(y))))


def mard(y, p) -> float:
    y = np.asarray(y, float)
    return float(np.mean(np.abs(np.asarray(p) - y) / y) * 100)


def clarke_zones(ref, pred) -> np.ndarray:
    ref = np.asarray(ref, float)
    test = np.asarray(pred, float)
    zones = np.full(ref.shape, '', dtype='<U1')
    are = np.abs(test - ref) / ref * 100
    eq1 = 7 / 5 * (ref - 130)
    eq2 = ref + 110
    test_d = (test >= 70) & (test < 180)
    zones[((ref < 70) & test_d) | ((ref > 240) & test_d)] = 'D'
    zones[((ref >= 130) & (ref <= 180) & (test < eq1)) | ((ref > 70) & (test > 180) & (test > eq2))] = 'C'
    zones[(are <= 20) | ((ref < 70) & (test < 70))] = 'A'
    zones[((ref <= 70) & (test >= 180)) | ((ref >= 180) & (test <= 70))] = 'E'
    zones[zones == ''] = 'B'
    return zones


def _coef(x, y, xend, yend):
    return (yend - y) / (xend - x)


def _endy(sx, sy, maxx, c):
    return (maxx - sx) * c + sy


def _endx(sx, sy, maxy, c):
    return (maxy - sy) / c + sx


def _parkes_polygons(dtype: int, max_x: float, max_y: float) -> list[tuple[str, list[tuple[float, float]]]]:
    X, Y = max_x, max_y
    if dtype == 1:
        ce, cdu, cdl = _coef(35, 155, 50, 550), _coef(80, 215, 125, 550), _coef(250, 40, 550, 150)
        ccu, ccl = _coef(70, 110, 260, 550), _coef(260, 130, 550, 250)
        cbu, cbl = _coef(280, 380, 430, 550), _coef(385, 300, 550, 450)
        return [
            ('B', [(50, 0), (50, 30), (170, 145), (385, 300), (X, _endy(385, 300, X, cbl)), (X, 0)]),
            ('B', [(0, 50), (30, 50), (140, 170), (280, 380), (_endx(280, 380, Y, cbu), Y), (0, Y)]),
            ('C', [(120, 0), (120, 30), (260, 130), (X, _endy(260, 130, X, ccl)), (X, 0)]),
            ('C', [(0, 60), (30, 60), (50, 80), (70, 110), (_endx(70, 110, Y, ccu), Y), (0, Y)]),
            ('D', [(250, 0), (250, 40), (X, _endy(410, 110, X, cdl)), (X, 0)]),
            ('D', [(0, 100), (25, 100), (50, 125), (80, 215), (_endx(80, 215, Y, cdu), Y), (0, Y)]),
            ('E', [(0, 150), (35, 155), (_endx(35, 155, Y, ce), Y), (0, Y)]),
        ]
    ce, cdu, cdl = _coef(35, 200, 50, 550), _coef(35, 90, 125, 550), _coef(410, 110, 550, 160)
    ccu, ccl = _coef(30, 60, 280, 550), _coef(260, 130, 550, 250)
    cbu, cbl = _coef(230, 330, 440, 550), _coef(330, 230, 550, 450)
    return [
        ('B', [(50, 0), (50, 30), (90, 80), (330, 230), (X, _endy(330, 230, X, cbl)), (X, 0)]),
        ('B', [(0, 50), (30, 50), (230, 330), (_endx(230, 330, Y, cbu), Y), (0, Y)]),
        ('C', [(90, 0), (260, 130), (X, _endy(260, 130, X, ccl)), (X, 0)]),
        ('C', [(0, 60), (30, 60), (_endx(30, 60, Y, ccu), Y), (0, Y)]),
        ('D', [(250, 0), (250, 40), (410, 110), (X, _endy(410, 110, X, cdl)), (X, 0)]),
        ('D', [(0, 80), (25, 80), (35, 90), (_endx(35, 90, Y, cdu), Y), (0, Y)]),
        ('E', [(0, 200), (35, 200), (_endx(35, 200, Y, ce), Y), (0, Y)]),
    ]


def parkes_zones(ref, pred, dtype: int) -> np.ndarray:
    """dtype 1 hoặc 2 (lưới típ 1 / típ 2)."""
    ref = np.asarray(ref, float)
    test = np.asarray(pred, float)
    if ref.size == 0:
        return np.array([], dtype='<U1')
    max_x = max(ref.max() + 20, 550)
    max_y = max((test + 20).max(), max_x, 550)
    zones = np.full(ref.shape, 'A', dtype='<U1')
    pts = np.column_stack([ref, test])
    for zone, poly in _parkes_polygons(dtype, max_x, max_y):
        zones[_Path(poly + [poly[0]], closed=True).contains_points(pts)] = zone
    return zones


def zone_share(zones: np.ndarray) -> dict[str, float]:
    n = max(len(zones), 1)
    return {z: float(np.sum(zones == z) / n) for z in ZONES}


def hypo_detection(y, p, threshold: float = HYPO, alarm: float | None = None) -> dict:
    """Bắt hạ đường huyết tại mốc dự báo: thật < `threshold` vs dự báo < `alarm` (mặc định = threshold), theo cửa sổ."""
    y, p = np.asarray(y), np.asarray(p)
    true, pos = y < threshold, p < (threshold if alarm is None else alarm)
    tp = int(np.sum(true & pos))
    return {'n_events': int(true.sum()), 'n_alarms': int(pos.sum()), 'prevalence': float(true.mean()) if y.size else 0.0,
            'sensitivity': tp / true.sum() if true.sum() else None,
            'precision': tp / pos.sum() if pos.sum() else None,
            'specificity': float(np.sum(~true & ~pos) / np.sum(~true)) if np.sum(~true) else None}


def hypo_threshold(y, p, grid=range(70, 121), beta: float = 2.0) -> float:
    """Ngưỡng báo động trên giá trị dự báo, tối đa F-beta (beta=2: bỏ sót hạ đường huyết nặng hơn báo nhầm).

    Mô hình học bằng MSE kéo dự báo về trung bình nên "dự báo < 70" bỏ sót nhiều; nâng ngưỡng báo động bù lại. Chỉ chọn
    trên tập val."""
    y, p = np.asarray(y), np.asarray(p)
    true = y < HYPO
    best, best_t = -1.0, float(HYPO)
    for t in grid:
        pos = p < t
        tp = np.sum(true & pos)
        if not pos.any() or not tp:
            continue
        prec, rec = tp / pos.sum(), tp / true.sum()
        f = (1 + beta ** 2) * prec * rec / (beta ** 2 * prec + rec)
        if f > best:
            best, best_t = f, float(t)
    return best_t


def evaluate(y, p, dtype: np.ndarray) -> dict:
    """y, p: (n,) tại một mốc; dtype: 'T1DM'/'T2DM' mỗi dòng (chọn lưới Parkes tương ứng)."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    parkes = np.empty(y.shape, dtype='<U1')
    for t, code in (('T1DM', 1), ('T2DM', 2)):
        m = dtype == t
        parkes[m] = parkes_zones(y[m], p[m], code)
    clarke = clarke_zones(y, p)
    return {'n': int(y.size), 'rmse': rmse(y, p), 'mae': mae(y, p), 'mard': mard(y, p),
            'clarke': zone_share(clarke), 'clarke_ab': float(np.isin(clarke, ['A', 'B']).mean()),
            'parkes': zone_share(parkes), 'parkes_ab': float(np.isin(parkes, ['A', 'B']).mean()),
            'hypo': hypo_detection(y, p)}

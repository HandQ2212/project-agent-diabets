"""Chấm phát hiện bất thường trên chuỗi GIẢ LẬP có nhãn: python -m eval.monitoring.run

Không có dữ liệu thật có nhãn bất thường → dùng `memory.demo.simulate_series` (5 loại bất thường cài sẵn). Chọn ngưỡng trên
100 chuỗi DEV (seed 0–99) để tối đa F1, báo cáo trên 200 chuỗi TEST (seed 1000–1199) chưa dùng để chọn.
So sánh: Isolation Forest (2 bộ đặc trưng) với z-score bền theo thời điểm đo. AUROC không phụ thuộc ngưỡng.
"""
from __future__ import annotations

import sys

import numpy as np

from backend.clinical import monitoring as M
from backend.clinical.memory.demo import KINDS, simulate_series


def score_fns():
    def iforest(drop_delta: bool):
        def fn(readings):
            from sklearn.ensemble import IsolationForest
            x = M.features(readings)
            if drop_delta:
                x = np.delete(x, 2, axis=1)
            m = IsolationForest(n_estimators=200, contamination='auto', random_state=0).fit(x)
            return -m.decision_function(x)          # càng lớn càng bất thường
        return fn
    return {'iforest (có chênh lần trước)': iforest(False), 'iforest (không chênh lần trước)': iforest(True),
            'z-score bền': M.robust_z}


def collect(seeds, fn):
    scores, labels, kinds = [], [], []
    for s in seeds:
        r, ids, lab = simulate_series(seed=s)
        sc = fn(r)
        scores += list(sc)
        labels += [x.id in ids for x in r]
        kinds += [lab.get(x.id) for x in r]
    return np.array(scores), np.array(labels), kinds


def auroc(scores, labels):
    order = np.argsort(scores)
    ranks = np.empty(len(scores))
    ranks[order] = np.arange(1, len(scores) + 1)
    pos = labels.sum()
    neg = len(labels) - pos
    return (ranks[labels].sum() - pos * (pos + 1) / 2) / (pos * neg)


def prf(scores, labels, th):
    pred = scores >= th
    tp = (pred & labels).sum()
    p = tp / max(1, pred.sum())
    r = tp / max(1, labels.sum())
    return p, r, 2 * p * r / max(1e-9, p + r)


def main() -> int:
    print('| phương pháp | ngưỡng (chọn trên dev) | AUROC test | precision | recall | F1 | recall theo loại |')
    print('|---|---|---|---|---|---|---|')
    for name, fn in score_fns().items():
        ds, dl, _ = collect(range(100), fn)
        cands = np.quantile(ds, np.linspace(0.80, 0.995, 80))
        th = max(cands, key=lambda t: prf(ds, dl, t)[2])
        ts, tl, tk = collect(range(1000, 1200), fn)
        p, r, f = prf(ts, tl, th)
        per = {k: np.mean([ts[i] >= th for i in range(len(ts)) if tk[i] == k]) for k in KINDS}
        print(f'| {name} | {th:.3f} | {auroc(ts, tl):.3f} | {p:.3f} | {r:.3f} | {f:.3f} | '
              + ', '.join(f'{k} {v:.2f}' for k, v in per.items()) + ' |')
    return 0


if __name__ == '__main__':
    sys.exit(main())

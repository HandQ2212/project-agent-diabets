"""Mốc so sánh: giá trị cuối (persistence) và ARIMA(p,1,0).

ARIMA(p,1,0) hệ số chung: AR(p) trên sai phân bậc 1, ước lượng bình phương tối thiểu có điều kiện trên mọi cửa sổ của tập
train (tương đương MLE có điều kiện của ARIMA(p,1,0) khi gộp nhiều chuỗi), dự báo đệ quy nhiều bước. Chọn p trên tập val.
Không khớp ARIMA riêng cho từng cửa sổ: lịch sử chỉ 2–6 giờ thì ước lượng rất nhiễu.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def last_value(x: np.ndarray, horizon: int) -> np.ndarray:
    return np.repeat(x[:, -1:], horizon, axis=1)


@dataclass
class PooledARIMA:
    p: int
    coef: np.ndarray        # (p+1,) — hằng số + p hệ số AR trên sai phân

    @classmethod
    def fit(cls, x: np.ndarray, y: np.ndarray, p: int) -> 'PooledARIMA':
        series = np.concatenate([x, y[:, :1]], axis=1)          # thêm bước kế tiếp làm đích một bước
        d = np.diff(series, axis=1)
        design = np.column_stack([np.ones(len(d))] + [d[:, -1 - k - 1] for k in range(p)])
        coef, *_ = np.linalg.lstsq(design, d[:, -1], rcond=None)
        return cls(p, coef)

    def predict(self, x: np.ndarray, horizon: int) -> np.ndarray:
        d = list(np.diff(x, axis=1).T)                            # mỗi phần tử: (n,)
        level = x[:, -1].copy()
        out = []
        for _ in range(horizon):
            step = self.coef[0] + sum(self.coef[1 + k] * d[-1 - k] for k in range(self.p))
            level = level + step
            d.append(step)
            out.append(level.copy())
        return np.column_stack(out)

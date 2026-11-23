"""Hai họ mô hình sống còn cho nguy cơ mắc T2D, cùng một giao diện.

Cả hai cho ra "log-hazard tương đối" lp(x). Nguy cơ tuyệt đối tại t dùng hazard nền Breslow ước lượng trên tập train:
    P(mắc trước t | x) = 1 − exp(−H0(t) · exp(lp(x)))
  - CoxModel: lp = β·(x − x̄) — tuyến tính, mỗi hệ số giải thích được (hazard ratio), suy luận chỉ cần JSON.
  - XGBCoxModel: lp = tổng các cây (objective `survival:cox`) — bắt được tương tác/phi tuyến, cần xgboost lúc suy luận.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import xgboost as xgb
from lifelines import CoxPHFitter

from backend.clinical.predictive.trees import TreeEnsemble


def breslow_cumhaz(time: np.ndarray, event: np.ndarray, lp: np.ndarray, t: float) -> float:
    """H0(t) = Σ_{t_k ≤ t} d_k / Σ_{j: T_j ≥ t_k} exp(lp_j)."""
    time, event, w = np.asarray(time, float), np.asarray(event, int), np.exp(np.asarray(lp, float))
    order = np.argsort(time)
    time, event, w = time[order], event[order], w[order]
    at_risk = np.cumsum(w[::-1])[::-1]               # Σ exp(lp) của người còn theo dõi tại time[i]
    first = np.searchsorted(time, time, side='left')  # vị trí đầu tiên của mỗi thời điểm (xử lý trùng)
    mask = (event == 1) & (time <= t)
    return float((1.0 / at_risk[first[mask]]).sum())


def risk_at(cumhaz0: float, lp: np.ndarray) -> np.ndarray:
    return 1.0 - np.exp(-cumhaz0 * np.exp(lp))


class CoxModel:
    kind = 'cox_linear'

    def __init__(self, penalizer: float = 0.0):
        self.penalizer = penalizer

    def fit(self, X: pd.DataFrame, time, event, horizon: float) -> 'CoxModel':
        self.columns = list(X.columns)
        self.mean_ = X.mean()
        data = (X - self.mean_).assign(_T=np.asarray(time), _E=np.asarray(event))
        self.cph_ = CoxPHFitter(penalizer=self.penalizer).fit(data, duration_col='_T', event_col='_E')
        self.beta_ = self.cph_.params_[self.columns]
        self.horizon = horizon
        self.cumhaz0_ = breslow_cumhaz(time, event, self.lp(X), horizon)
        return self

    def lp(self, X: pd.DataFrame) -> np.ndarray:
        return ((X[self.columns] - self.mean_) @ self.beta_).to_numpy()

    def predict_risk(self, X: pd.DataFrame) -> np.ndarray:
        return risk_at(self.cumhaz0_, self.lp(X))

    def contributions(self, X: pd.DataFrame) -> pd.DataFrame:
        """Đóng góp vào log-hazard của từng biến so với người trung bình: β_k·(x_k − x̄_k)."""
        return (X[self.columns] - self.mean_) * self.beta_

    def export(self, X: pd.DataFrame | None = None) -> dict:
        cov = self.cph_.variance_matrix_.loc[self.columns, self.columns]
        return {'kind': self.kind, 'penalizer': self.penalizer,
                'coefficients': {c: float(self.beta_[c]) for c in self.columns},
                'means': {c: float(self.mean_[c]) for c in self.columns},
                'covariance': cov.to_numpy().tolist(),
                'cumhaz0_at_horizon': self.cumhaz0_}


class XGBCoxModel:
    kind = 'xgb_cox'

    def __init__(self, params: dict, num_boost_round: int):
        self.params = {'objective': 'survival:cox', 'eval_metric': 'cox-nloglik', 'tree_method': 'hist',
                       'verbosity': 0, **params}
        self.num_boost_round = num_boost_round

    @staticmethod
    def _label(time, event) -> np.ndarray:
        # Quy ước xgboost: thời gian dương = có sự kiện, âm = bị kiểm duyệt.
        time = np.asarray(time, float)
        return np.where(np.asarray(event) == 1, time, -time)

    def fit(self, X: pd.DataFrame, time, event, horizon: float) -> 'XGBCoxModel':
        self.columns = list(X.columns)
        dtrain = xgb.DMatrix(X, label=self._label(time, event))
        self.booster_ = xgb.train(self.params, dtrain, num_boost_round=self.num_boost_round)
        self.horizon = horizon
        self.cumhaz0_ = breslow_cumhaz(time, event, self.lp(X), horizon)
        return self

    def lp(self, X: pd.DataFrame) -> np.ndarray:
        return self.booster_.predict(xgb.DMatrix(X[self.columns]), output_margin=True)

    def predict_risk(self, X: pd.DataFrame) -> np.ndarray:
        return risk_at(self.cumhaz0_, self.lp(X))

    def contributions(self, X: pd.DataFrame) -> pd.DataFrame:
        """TreeSHAP chính xác của xgboost (cột cuối là bias, bỏ đi)."""
        c = self.booster_.predict(xgb.DMatrix(X[self.columns]), pred_contribs=True)
        return pd.DataFrame(c[:, :-1], columns=self.columns, index=X.index)

    def export(self, X: pd.DataFrame) -> dict:
        """Trích cây sang dạng gọn cho trình suy luận Python thuần của backend, kèm kiểm chứng khớp với xgboost."""
        raw = json.loads(self.booster_.save_raw('json'))
        trees = []
        for t in raw['learner']['gradient_booster']['model']['trees']:
            left = t['left_children']
            trees.append({'left': left, 'right': t['right_children'], 'feature': t['split_indices'],
                          'threshold': t['split_conditions'], 'cover': t['sum_hessian'],
                          # Ở nút lá, split_conditions chứa giá trị lá (đã nhân learning rate).
                          'value': [c if left_idx == -1 else 0.0 for c, left_idx in zip(t['split_conditions'], left)]})
        rows = X[self.columns].to_numpy(float)
        ens = TreeEnsemble(trees, 0.0)
        offset = self.lp(X) - np.array([ens.margin(list(r)) for r in rows])
        if np.ptp(offset) > 1e-4:
            raise AssertionError('base margin không hằng — trình suy luận Python lệch xgboost')
        ens.base_margin = float(np.mean(offset))
        sample = rows[:: max(1, len(rows) // 300)]
        lp_py = np.array([ens.margin(list(r)) for r in sample])
        lp_xgb = self.lp(pd.DataFrame(sample, columns=self.columns))
        max_diff = float(np.max(np.abs(lp_py - lp_xgb)))
        if max_diff > 1e-4:
            raise AssertionError(f'Lệch suy luận Python/xgboost: {max_diff}')
        return {'kind': self.kind, 'params': self.params, 'num_boost_round': self.num_boost_round,
                'base_margin': ens.base_margin, 'trees': trees, 'parity_max_abs_diff': max_diff,
                'cumhaz0_at_horizon': self.cumhaz0_}


def cv_best_rounds(X: pd.DataFrame, time, event, folds, params: dict, max_rounds: int = 2000) -> tuple[int, float]:
    """Số vòng boosting tốt nhất theo early stopping trên từng fold (cox-nloglik), lấy trung vị."""
    label = XGBCoxModel._label(time, event)
    p = {'objective': 'survival:cox', 'eval_metric': 'cox-nloglik', 'tree_method': 'hist', 'verbosity': 0, **params}
    best = []
    for tr, va in folds:
        dtr = xgb.DMatrix(X.iloc[tr], label=label[tr])
        dva = xgb.DMatrix(X.iloc[va], label=label[va])
        b = xgb.train(p, dtr, num_boost_round=max_rounds, evals=[(dva, 'valid')], early_stopping_rounds=100,
                      verbose_eval=False)
        best.append(b.best_iteration + 1)
    return int(np.median(best)), float(np.std(best))

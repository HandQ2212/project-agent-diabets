"""Kiểm chứng phần đánh giá sống còn tự viết với lifelines/sklearn trên dữ liệu giả lập."""
import numpy as np
import pandas as pd
import pytest
from lifelines import CoxPHFitter, KaplanMeierFitter
from sklearn.metrics import roc_auc_score

from ml.common import survival_metrics as sm
from ml.common.split import split_by_subject, subject_folds
from ml.risk.models import CoxModel


def synthetic(n=800, seed=0, censor=True):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, 2))
    t_event = rng.exponential(10 * np.exp(-(0.8 * x[:, 0] - 0.5 * x[:, 1])))
    t_cens = rng.uniform(1, 12, n) if censor else np.full(n, np.inf)
    time = np.minimum(t_event, t_cens)
    event = (t_event <= t_cens).astype(int)
    return pd.DataFrame(x, columns=['a', 'b']), time, event


def test_kaplan_meier_matches_lifelines():
    _, time, event = synthetic()
    km = sm.kaplan_meier(time, event)
    ref = KaplanMeierFitter().fit(time, event)
    for t in [0.5, 2, 5, 8]:
        assert km.at(t) == pytest.approx(float(ref.survival_function_at_times(t).iloc[0]), abs=1e-10)


def test_auc_and_brier_without_censoring_reduce_to_plain_formulas():
    X, time, event = synthetic(censor=False)
    risk = X['a'].to_numpy()
    t = 5.0
    y = (time <= t).astype(int)
    assert sm.cumulative_dynamic_auc(time, event, risk, t) == pytest.approx(roc_auc_score(y, risk))
    p = 1 / (1 + np.exp(-risk))
    assert sm.brier_score(time, event, p, t) == pytest.approx(np.mean((y - p) ** 2))


def test_perfect_ranking_has_auc_one():
    time = np.array([1, 2, 3, 6, 7, 8.0])
    event = np.ones(6, int)
    assert sm.cumulative_dynamic_auc(time, event, -time, 5.0) == 1.0
    assert sm.concordance(time, event, -time) == 1.0


def test_cox_absolute_risk_matches_lifelines():
    X, time, event = synthetic()
    m = CoxModel(0.0).fit(X, time, event, horizon=5.0)
    ref = CoxPHFitter().fit(X.assign(T=time, E=event), 'T', 'E')
    expected = 1 - ref.predict_survival_function(X.iloc[:20], times=[5.0]).to_numpy().ravel()
    assert m.predict_risk(X.iloc[:20]) == pytest.approx(expected, rel=1e-3)


def test_calibration_table_partitions_everyone():
    X, time, event = synthetic()
    rows = sm.calibration_table(time, event, np.linspace(0, 1, len(time)), 5.0, n_groups=4)
    assert sum(r['n'] for r in rows) == len(time)
    assert all(r['observed_low'] <= r['observed'] <= r['observed_high'] for r in rows)


def test_split_by_subject_has_no_leakage():
    df = pd.DataFrame({'sid': np.repeat(np.arange(100), 2), 'event': np.repeat(np.arange(100) % 10 == 0, 2)})
    train, test = split_by_subject(df, 'sid', 'event', 0.2, seed=1)
    assert not set(train.sid) & set(test.sid)
    assert test.event.mean() == pytest.approx(0.1)
    for tr, va in subject_folds(train, 'sid', 'event', 4, seed=1):
        assert not set(train.sid.iloc[tr]) & set(train.sid.iloc[va])


def test_xgb_export_matches_xgboost_and_treeshap():
    xgb = pytest.importorskip('xgboost')
    from backend.clinical.predictive.trees import TreeEnsemble
    from ml.risk.models import XGBCoxModel

    X, time, event = synthetic()
    m = XGBCoxModel({'max_depth': 3, 'eta': 0.1, 'seed': 0}, 40).fit(X, time, event, horizon=5.0)
    spec = m.export(X)
    ens = TreeEnsemble(spec['trees'], spec['base_margin'])
    ref = m.booster_.predict(xgb.DMatrix(X.iloc[:30]), pred_contribs=True)
    for row, r in zip(X.iloc[:30].to_numpy(), ref):
        phi, bias = ens.contributions(list(row), 2)
        assert phi == pytest.approx(r[:-1], abs=1e-4)
        assert bias == pytest.approx(r[-1], abs=1e-4)

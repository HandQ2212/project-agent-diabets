"""Bước 10: lưới lỗi, chia theo bệnh nhân, ARIMA, và suy luận numpy của backend khớp PyTorch.

Điểm kiểm lưới lỗi lấy từ chính định nghĩa trong gói R `ega` (xem docstring ml/forecast/metrics.py), tính tay:
- Clarke: (65, 75) sai số 15% ≤ 20% → A (A ghi đè D); (300, 100): tham chiếu > 240, dự báo trong [70,180) → D;
  (150, 20): 1,4·150 − 182 = 28 > 20 → C; (75, 190): 190 > 75 + 110 và > 180 → C; (50, 200) → E; (200, 60) → E.
- Parkes típ 1: (100, 140) nằm trên cạnh B trên (30,50)–(140,170) tại x=100 (y≈126,4) → B; (100, 250) trên cạnh C
  (70,110)–(260,550) tại x=100 (y≈179,5) nhưng dưới cạnh D (80,215)–(125,550) (y≈363,9) → C; (50, 250) trên cạnh D
  (25,100)–(50,125)… → D. Típ 2: (100, 140) dưới cạnh B trên (30,50)–(230,330) tại x=100 (y=148) → A.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from ml.forecast import data as D
from ml.forecast.baselines import PooledARIMA, last_value
from ml.forecast.metrics import clarke_zones, hypo_detection, hypo_threshold, parkes_zones


def test_clarke_zones_from_ega_definition():
    ref = [65, 300, 150, 75, 50, 200, 100]
    pred = [75, 100, 20, 190, 200, 60, 100]
    assert list(clarke_zones(ref, pred)) == ['A', 'D', 'C', 'C', 'E', 'E', 'A']


def test_parkes_zones_type1_type2():
    assert list(parkes_zones([100, 100, 50], [140, 250, 250], 1)) == ['B', 'C', 'D']
    assert list(parkes_zones([100], [140], 2)) == ['A']
    assert list(parkes_zones([100], [100], 1)) == ['A']


def test_hypo_detection_and_threshold():
    y = np.array([60, 65, 120, 150, 68])
    p = np.array([75, 60, 118, 72, 90])
    d = hypo_detection(y, p)
    assert d['n_events'] == 3 and d['sensitivity'] == pytest.approx(1 / 3) and d['precision'] == 1.0
    d2 = hypo_detection(y, p, alarm=80)               # nâng ngưỡng báo động: bắt thêm 60→75 nhưng báo nhầm 150→72
    assert d2['sensitivity'] == pytest.approx(2 / 3) and d2['precision'] == pytest.approx(2 / 3)
    assert hypo_threshold(y, p) >= 76                  # F2 ưu tiên độ nhạy


def _rec(pid, dtype, start, values, step=15):
    return D.Recording(pid, f'{pid}_0', dtype, [start + timedelta(minutes=step * i) for i in range(len(values))],
                       np.asarray(values, float))


def test_segments_break_on_gap_and_missing():
    t = datetime(2021, 1, 1)
    r = _rec('2001', 'T2DM', t, [100, 110, float('nan'), 120, 130, 140])
    r.times[5] = r.times[4] + timedelta(minutes=30)    # khoảng trống 30 phút
    segs = D.segments([r])
    assert [list(s.cgm) for s in segs] == [[100, 110], [120, 130], [140]]


def test_split_by_patient_no_leak_and_windows_stay_in_segment():
    t = datetime(2021, 1, 1)
    recs = [_rec(f'10{i:02d}', 'T1DM', t, range(100, 130)) for i in range(6)] + \
           [_rec(f'20{i:02d}', 'T2DM', t, range(100, 130)) for i in range(20)]
    recs.append(_rec('1000', 'T1DM', t + timedelta(days=30), range(100, 130)))     # kỳ đo thứ hai của cùng người
    sp = D.split_patients(recs)
    assert not set(sp.train) & set(sp.test) and not set(sp.val) & set(sp.test)
    assert {sp.by_type[p] for p in sp.test} == {'T1DM', 'T2DM'}
    w = D.make_windows(D.segments(recs), set(sp.train), history=8, horizon=4)
    assert np.all(np.diff(np.concatenate([w.x, w.y], axis=1), axis=1) == 1)    # mỗi cửa sổ liên tục trong một đoạn


def test_baselines():
    x = np.array([[100., 102, 104, 106, 108, 110]])
    assert last_value(x, 4).tolist() == [[110] * 4]
    # chuỗi tuyến tính hoàn hảo: ARIMA(1,1,0) học sai phân không đổi → ngoại suy đúng
    xs = np.stack([np.arange(k, k + 6) * 2.0 for k in range(50)])
    ys = np.stack([np.arange(k + 6, k + 10) * 2.0 for k in range(50)])
    m = PooledARIMA.fit(xs, ys, 1)
    assert m.predict(x, 4) == pytest.approx(np.array([[112, 114, 116, 118]]), abs=1e-6)


@pytest.mark.parametrize('kind', ['lstm', 'tcn'])
def test_numpy_inference_matches_torch(kind):
    torch = pytest.importorskip('torch')
    torch.set_num_threads(1)    # xgboost (test khác) và torch cùng nạp OpenMP trong một tiến trình → segfault trên macOS
    from backend.clinical.predictive.forecast import ForecastModel
    from ml.forecast.nets import build, export_weights
    torch.manual_seed(0)
    net = build(kind, 4).eval()
    x = np.random.default_rng(0).normal(140, 40, size=(5, 12))
    mean, std = 145.0, 55.0
    with torch.no_grad():
        ref = x[:, -1:] + net(torch.tensor((x - mean) / std, dtype=torch.float32)).numpy() * std
    m = ForecastModel(config=net.config, weights={k: np.asarray(v) for k, v in export_weights(net).items()}, mean=mean,
                      std=std, history=12, horizons_min=[30, 60], intervals={}, hypo_alarm={}, value_range=(40, 400),
                      version='t', test_metrics={})
    assert m.predict(x) == pytest.approx(ref, abs=1e-3)


def test_asymmetric_mse_loss():
    torch = pytest.importorskip('torch')
    torch.set_num_threads(1)
    from ml.forecast.nets import AsymmetricMSELoss
    loss_fn = AsymmetricMSELoss(w_hypo=4.0, threshold=70.0)

    # Trường hợp 1: True = 60 (<70), Pred = 65 (đoán cao hơn -> nguy hiểm)
    # diff = 5 -> sq = 25 -> weight = 4.0 -> weighted_sq = 100
    x_last = torch.tensor([[60.0]])
    target_delta = torch.tensor([[0.0]])
    pred_delta = torch.tensor([[5.0]])
    loss = loss_fn(pred_delta, target_delta, x_last, mean=0.0, std=1.0)
    assert loss.item() == pytest.approx(100.0)

    # Trường hợp 2: True = 100 (>=70), Pred = 105
    # weight = 1.0 -> weighted_sq = 25
    x_last_normal = torch.tensor([[100.0]])
    loss_normal = loss_fn(pred_delta, target_delta, x_last_normal, mean=0.0, std=1.0)
    assert loss_normal.item() == pytest.approx(25.0)

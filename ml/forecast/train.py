"""Huấn luyện + đánh giá dự báo đường huyết 30/60 phút (Bước 10).

    python -m ml.forecast.train                 # đầy đủ: chọn lịch sử trên val, 3 seed mỗi mạng, xuất artifact
    python -m ml.forecast.train --quick         # chạy thử nhanh (1 seed, ít epoch, không xuất)

Quy trình (chống rò rỉ):
1. Chia **theo bệnh nhân** 70/15/15, phân tầng típ 1/típ 2 (`data.split_patients`, seed 42).
2. Chuẩn hoá bằng trung bình/độ lệch chuẩn của tập train.
3. Mốc: giá trị cuối; ARIMA(p,1,0) hệ số chung (chọn p trên val).
4. LSTM, TCN: chọn độ dài lịch sử trên val (seed 0), rồi 3 seed với lịch sử đã chọn; dừng sớm theo RMSE val.
5. Mạng xuất artifact = mạng có RMSE val trung bình (30+60) thấp nhất; seed tốt nhất trên val. Tập test chỉ dùng để báo cáo.
6. Test: RMSE/MAE/MARD, lưới Clarke + Parkes (theo típ), bắt hạ đường huyết < 70; khoảng tin cậy 95% bootstrap theo
   bệnh nhân cho RMSE và cho chênh lệch RMSE mạng − ARIMA.
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import torch

from ml.common.model_card import ModelCard, write_card, write_json
from ml.forecast import data as D
from ml.forecast.baselines import PooledARIMA, last_value
from ml.forecast.metrics import evaluate, hypo_detection, hypo_threshold, rmse
from ml.forecast.nets import AsymmetricMSELoss, build, export_weights

HORIZON = 4                    # bước 15 phút → 60 phút
HORIZONS = {30: 1, 60: 3}      # phút → chỉ số cột
VERSION = '1.0.0'
OUT = D.REPO / 'artifacts' / 'glucose_forecast' / VERSION


def device() -> torch.device:
    return torch.device('mps' if torch.backends.mps.is_available() else 'cpu')


def fit_net(kind: str, train: D.Windows, val: D.Windows, mean: float, std: float, seed: int, epochs: int,
            patience: int = 6, batch: int = 512, lr: float = 1e-3,
            loss_type: str = 'asymmetric', w_hypo: float = 3.0) -> tuple[torch.nn.Module, float, int]:
    torch.manual_seed(seed)
    np.random.seed(seed)
    dev = device()
    model = build(kind, HORIZON).to(dev)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    xt = torch.tensor((train.x - mean) / std, dtype=torch.float32)
    yt = torch.tensor((train.y - train.x[:, -1:]) / std, dtype=torch.float32)
    asym_loss = AsymmetricMSELoss(w_hypo=w_hypo, threshold=70.0).to(dev) if loss_type == 'asymmetric' else None
    best, best_state, best_ep, bad = float('inf'), None, 0, 0
    for ep in range(epochs):
        model.train()
        perm = torch.randperm(len(xt))
        for i in range(0, len(perm), batch):
            idx = perm[i:i + batch]
            opt.zero_grad()
            pred = model(xt[idx].to(dev))
            if asym_loss is not None:
                x_last = torch.tensor(train.x[idx.numpy(), -1:], dtype=torch.float32, device=dev)
                loss = asym_loss(pred, yt[idx].to(dev), x_last, mean, std)
            else:
                loss = torch.nn.functional.mse_loss(pred, yt[idx].to(dev))
            loss.backward()
            opt.step()
        score = float(np.mean([rmse(val.y[:, c], p[:, c]) for p in [predict(model, val.x, mean, std)]
                               for c in HORIZONS.values()]))
        if score < best - 1e-3:
            best, best_ep, bad = score, ep, 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= patience:
                break
    model.load_state_dict(best_state)
    return model.cpu(), best, best_ep + 1


@torch.no_grad()
def predict(model: torch.nn.Module, x: np.ndarray, mean: float, std: float) -> np.ndarray:
    model.eval()
    dev = next(model.parameters()).device
    out = []
    for i in range(0, len(x), 8192):
        z = torch.tensor((x[i:i + 8192] - mean) / std, dtype=torch.float32, device=dev)
        out.append(model(z).cpu().numpy())
    return x[:, -1:] + np.concatenate(out) * std


def report(w: D.Windows, pred: np.ndarray) -> dict:
    out = {}
    for minutes, c in HORIZONS.items():
        r = {'all': evaluate(w.y[:, c], pred[:, c], w.dtype)}
        for t in ('T1DM', 'T2DM'):
            m = w.dtype == t
            if m.any():
                r[t] = evaluate(w.y[m, c], pred[m, c], w.dtype[m])
        out[str(minutes)] = r
    return out


def bootstrap(w: D.Windows, preds: dict[str, np.ndarray], ref: str, n_boot: int = 1000, seed: int = 0) -> dict:
    """KTC 95% theo bệnh nhân (lấy mẫu lại bệnh nhân, giữ nguyên mọi cửa sổ của người đó)."""
    rng = np.random.default_rng(seed)
    pats = np.unique(w.patient)
    idx = {p: np.flatnonzero(w.patient == p) for p in pats}
    out = {}
    for minutes, c in HORIZONS.items():
        se = {k: (p[:, c] - w.y[:, c]) ** 2 for k, p in preds.items()}
        draws = {k: [] for k in preds}
        diffs = {k: [] for k in preds if k != ref}
        for _ in range(n_boot):
            sel = np.concatenate([idx[p] for p in rng.choice(pats, len(pats), replace=True)])
            r = {k: float(np.sqrt(se[k][sel].mean())) for k in preds}
            for k in preds:
                draws[k].append(r[k])
            for k in diffs:
                diffs[k].append(r[k] - r[ref])
        out[str(minutes)] = {
            'rmse_ci95': {k: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for k, v in draws.items()},
            f'rmse_minus_{ref}_ci95': {k: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]
                                       for k, v in diffs.items()}}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--histories', default='8,12,16,24')
    ap.add_argument('--seeds', type=int, default=3)
    ap.add_argument('--epochs', type=int, default=60)
    ap.add_argument('--loss', choices=['mse', 'asymmetric'], default='asymmetric')
    ap.add_argument('--w-hypo', type=float, default=3.0)
    a = ap.parse_args(argv)
    histories = [int(h) for h in a.histories.split(',')]
    seeds, epochs = (1, 3) if a.quick else (a.seeds, a.epochs)
    loss_type, w_hypo = a.loss, a.w_hypo
    t0 = time.time()

    recs = D.load_recordings()
    segs = D.segments(recs)
    sp = D.split_patients(recs)
    sets = {name: set(getattr(sp, name)) for name in ('train', 'val', 'test')}
    win = {h: {n: D.make_windows(segs, ids, h, HORIZON) for n, ids in sets.items()} for h in histories}
    tr_vals = np.concatenate([s.cgm for s in segs if s.patient in sets['train']])
    mean, std = float(tr_vals.mean()), float(tr_vals.std())
    print(f'Bệnh nhân train/val/test: {len(sp.train)}/{len(sp.val)}/{len(sp.test)}; chuẩn hoá mean {mean:.1f} sd {std:.1f}')

    # ---- mốc ----
    h_eval = max(histories)                       # đánh giá mọi phương pháp trên CÙNG tập cửa sổ (lịch sử dài nhất)

    def common(name: str, h: int) -> D.Windows:   # cửa sổ chung, cắt lịch sử về h điểm cuối
        w = win[h_eval][name]
        return D.Windows(w.x[:, -h:], w.y, w.patient, w.dtype, w.seg)
    log = {'split': {'train': sp.train, 'val': sp.val, 'test': sp.test}, 'scaler': {'mean': mean, 'std': std},
           'eval_history': h_eval, 'selection': {}}
    arima_val = {}
    for p in (1, 2, 3, 4, 6, 8):
        if p >= h_eval:
            continue
        m = PooledARIMA.fit(win[h_eval]['train'].x, win[h_eval]['train'].y, p)
        pv = m.predict(win[h_eval]['val'].x, HORIZON)
        arima_val[p] = float(np.mean([rmse(win[h_eval]['val'].y[:, c], pv[:, c]) for c in HORIZONS.values()]))
    best_p = min(arima_val, key=arima_val.get)
    arima = PooledARIMA.fit(win[h_eval]['train'].x, win[h_eval]['train'].y, best_p)
    log['selection']['arima_p_val_rmse'] = arima_val
    print(f'ARIMA({best_p},1,0) chọn trên val: {arima_val}')

    test = win[h_eval]['test']
    val = win[h_eval]['val']
    preds = {'last_value': last_value(test.x, HORIZON), 'arima': arima.predict(test.x, HORIZON)}
    val_preds = {'last_value': last_value(val.x, HORIZON), 'arima': arima.predict(val.x, HORIZON)}

    # ---- mạng ----
    nets = {}
    for kind in ('lstm', 'tcn'):
        by_h = {}
        for h in histories:
            _, score, ep = fit_net(kind, win[h]['train'], common('val', h), mean, std, 0, epochs,
                                   loss_type=loss_type, w_hypo=w_hypo)
            by_h[h] = score
            print(f'{kind} lịch sử {h} bước ({h * 15} phút): val RMSE TB {score:.2f} (epoch {ep})  [{time.time() - t0:.0f}s]')
        best_h = min(by_h, key=by_h.get)
        runs = []
        for seed in range(seeds):
            model, score, ep = fit_net(kind, win[best_h]['train'], common('val', best_h), mean, std, seed, epochs,
                                       loss_type=loss_type, w_hypo=w_hypo)
            # đánh giá trên cửa sổ chung: cắt lịch sử dài nhất về best_h điểm cuối (cùng mục tiêu, cùng mẫu)
            runs.append({'seed': seed, 'val': score, 'epochs': ep, 'model': model,
                         'pred': predict(model, test.x[:, -best_h:], mean, std)})
            print(f'  {kind} seed {seed}: val {score:.2f}, epoch {ep}')
        nets[kind] = {'history': best_h, 'val_by_history': by_h, 'runs': runs,
                      'val_mean': float(np.mean([r['val'] for r in runs]))}
        log['selection'][kind] = {'val_by_history': by_h, 'history': best_h,
                                  'val_per_seed': [r['val'] for r in runs], 'epochs': [r['epochs'] for r in runs]}
        best_run = min(runs, key=lambda r: r['val'])
        preds[kind] = best_run['pred']
        val_preds[kind] = predict(best_run['model'], val.x[:, -best_h:], mean, std)

    # ---- kết quả test ----
    results = {k: report(test, p) for k, p in preds.items()}
    alarms = {}
    for k in preds:                 # ngưỡng báo động hạ đường huyết chọn trên val (tối đa F2), áp lên test
        alarms[k] = {}
        for m, c in HORIZONS.items():
            thr = hypo_threshold(val.y[:, c], val_preds[k][:, c])
            alarms[k][str(m)] = thr
            results[k][str(m)]['all']['hypo_alarm'] = {'threshold': thr, **hypo_detection(test.y[:, c], preds[k][:, c],
                                                                                          alarm=thr)}
    log['selection']['hypo_alarm_threshold'] = alarms
    seed_spread = {}
    for kind, n in nets.items():
        seed_spread[kind] = {str(m): {'rmse_mean': float(np.mean([rmse(test.y[:, c], r['pred'][:, c]) for r in n['runs']])),
                                      'rmse_sd': float(np.std([rmse(test.y[:, c], r['pred'][:, c]) for r in n['runs']]))}
                             for m, c in HORIZONS.items()}
    boot = bootstrap(test, preds, 'arima')
    chosen = min(nets, key=lambda k: nets[k]['val_mean'])
    log.update({'test_windows': int(len(test.y)), 'test_patients': int(len(np.unique(test.patient))),
                'results': results, 'seed_spread': seed_spread, 'bootstrap': boot, 'chosen': chosen,
                'runtime_s': round(time.time() - t0)})

    print(f'\nTest ({len(test.y)} cửa sổ, {len(np.unique(test.patient))} bệnh nhân, lịch sử {h_eval * 15} phút):')
    for k, r in results.items():
        for m in HORIZONS:
            x = r[str(m)]['all']
            hy = x['hypo']
            print(f'  {k:10s} {m} phút: RMSE {x["rmse"]:.2f} MAE {x["mae"]:.2f} MARD {x["mard"]:.1f}% '
                  f'Clarke A {x["clarke"]["A"]:.3f} A+B {x["clarke_ab"]:.3f} Parkes A+B {x["parkes_ab"]:.3f} '
                  f'hạ: nhạy {hy["sensitivity"] or 0:.2f} chính xác {hy["precision"] or 0:.2f} ({hy["n_events"]} sự kiện)')
            al = x['hypo_alarm']
            print(f'  {"":10s}   báo động < {al["threshold"]:.0f}: nhạy {al["sensitivity"] or 0:.2f} '
                  f'chính xác {al["precision"] or 0:.2f}')
    print(f'Chọn mạng: {chosen} (RMSE val TB {nets[chosen]["val_mean"]:.2f})')

    if a.quick:
        return 0
    best = min(nets[chosen]['runs'], key=lambda r: r['val'])
    hist = nets[chosen]['history']
    val_w = common('val', hist)
    resid = predict(best['model'], val_w.x, mean, std) - val_w.y
    # khoảng dự báo 80%: thật ∈ [dự báo + q10, dự báo + q90] với q của (thật − dự báo) trên val
    intervals = {str(m): [float(np.percentile(-resid[:, c], 10)), float(np.percentile(-resid[:, c], 90))]
                 for m, c in HORIZONS.items()}
    all_vals = np.concatenate([s.cgm for s in segs])
    headline = {str(m): {k: results[chosen][str(m)]['all'][k] for k in ('rmse', 'mae', 'mard', 'clarke_ab', 'parkes_ab')}
                for m in HORIZONS}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'model.json').write_text(json.dumps({
        'name': 'glucose_forecast', 'version': VERSION, 'config': best['model'].config,
        'weights': export_weights(best['model']), 'scaler': {'mean': mean, 'std': std}, 'history': hist,
        'horizons_min': list(HORIZONS), 'intervals': intervals, 'hypo_alarm': alarms[chosen],
        'value_range': [float(all_vals.min()), float(all_vals.max())], 'test_metrics': headline},
        ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')     # gọn: trọng số chiếm gần hết file
    write_json(OUT / 'metrics.json', log)
    write_card(OUT, ModelCard(
        name='glucose_forecast', version=VERSION,
        intended_use=('Ước tính xu hướng đường huyết 30 và 60 phút tới từ chuỗi CGM liên tục (15 phút/điểm) của người '
                      'đã được chẩn đoán đái tháo đường. Hỗ trợ theo dõi, không phải chẩn đoán, không dùng để chỉnh liều.'),
        eligible_statuses=['type1', 'type2'],
        out_of_scope=['Người không có CGM (đo đầu ngón tay rời rạc)', 'Chuỗi CGM bị ngắt quãng', 'Thai kỳ',
                      'Quyết định liều insulin', 'Trẻ em (không có trong dữ liệu)'],
        training_data={'source': 'ShanghaiT1DM/ShanghaiT2DM (Zhao và cs., Sci Data 2023; doi:10.6084/m9.figshare.c.6310860)',
                       'license': 'CC BY 4.0', 'patients': {'T1DM': 12, 'T2DM': 100},
                       'split': 'theo bệnh nhân 70/15/15, phân tầng theo típ',
                       'n_patients': {k: len(getattr(sp, k)) for k in ('train', 'val', 'test')}},
        outcome={'target': 'CGM tại +30 và +60 phút (mg/dL)'},
        method={'kind': best['model'].config['kind'], 'history_min': hist * 15, 'input': 'chỉ chuỗi CGM',
                'target': 'độ lệch so với giá trị cuối, đa bước trực tiếp', 'seed': best['seed']},
        features=[{'name': 'cgm_mgdl', 'history_steps': hist}],
        headline_metrics=headline,
        limitations=['Dữ liệu một trung tâm ở Thượng Hải, chủ yếu T2DM nội trú/ngoại trú 3–14 ngày; chỉ 2 người T1DM ở tập test.',
                     'Lấy mẫu 15 phút: 30 phút = 2 bước; phản ứng chậm với thay đổi nhanh.',
                     'Không dùng bữa ăn, insulin, vận động làm đầu vào.',
                     'Hạ đường huyết hiếm (~3% lần đo): độ nhạy bắt hạ thấp, xem metrics.json.'],
        ethical_considerations=['Không thay đo lại bằng máy khi có triệu chứng; không dùng để quyết định liều.']))
    print(f'Đã xuất {OUT}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

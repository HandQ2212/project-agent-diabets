"""Huấn luyện mô hình nguy cơ mắc ĐTĐ típ 2 (mô hình sống còn) — tái lập được bằng một lệnh:

    python -m ml.risk.train --model t2d_risk_5y       # NAGALA, mốc 5 năm, có HbA1c
    python -m ml.risk.train --model t2d_risk_3y_cn    # Rich Healthcare (Trung Quốc), mốc 3 năm, kiểm định ngoài NAGALA
    python -m ml.risk.train --model ... --quick       # lưới nhỏ, bootstrap ít — để thử nhanh

Cấu hình từng mô hình ở ml/risk/configs.py. Quy trình chung:
  1. Đọc + làm sạch, báo cáo chất lượng.
  2. Chia train/test 80/20 theo người, phân tầng theo nhãn mắc.
  3. Với mỗi biến thể biến: CV 5-fold trên train để chọn siêu tham số Cox (penalizer) và XGBoost; so sánh hai họ trên
     dự đoán out-of-fold. Tiêu chí chọn là IPA (Brier chuẩn hóa — quy tắc chấm điểm đúng, đo cả phân biệt lẫn hiệu
     chỉnh), không phải C-index: C-index không thấy được xác suất bị nén (đã gặp với penalizer lớn).
     Chọn XGBoost chỉ khi IPA cao hơn Cox ≥ 0,01; nếu không, ưu tiên Cox vì đơn giản, giải thích được.
  4. Huấn luyện lại trên toàn bộ train, đánh giá một lần trên test (kèm CI bootstrap), theo nhóm giới/tuổi/FPG,
     calibration, mức quan trọng của biến.
  5. Kiểm định ngoài (nếu cấu hình có): áp mô hình đã chọn lên bộ dữ liệu khác, chỉ trên người nằm trong miền train.
  6. So sánh phụ: Logistic Regression tại mốc cố định (bỏ người bị kiểm duyệt trước mốc).
  7. Xuất model.json (backend đọc), model_card.json, metrics.json, calibration.png.
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.common import survival_metrics as sm
from ml.common.model_card import ModelCard, file_sha256, write_card, write_json
from ml.common.split import split_by_subject, subject_folds
from ml.risk.configs import CONFIGS, ExternalData, RiskConfig
from ml.risk.features import FEATURES, domain, transform
from ml.risk.models import CoxModel, XGBCoxModel, cv_best_rounds

SEED = 42
COX_PENALIZERS = [0.0, 0.01, 0.05, 0.1]
XGB_GRID = {'max_depth': [2, 3], 'min_child_weight': [10, 30], 'reg_lambda': [1.0, 10.0]}
XGB_FIXED = {'eta': 0.05, 'subsample': 0.8, 'colsample_bytree': 0.8, 'seed': SEED}


def _oof(make_model, X: pd.DataFrame, time, event, folds, horizon) -> tuple[np.ndarray, np.ndarray]:
    """Dự đoán out-of-fold: mỗi người được dự đoán bởi mô hình không thấy họ."""
    lp, risk = np.empty(len(X)), np.empty(len(X))
    for tr, va in folds:
        m = make_model().fit(X.iloc[tr], time[tr], event[tr], horizon)
        lp[va], risk[va] = m.lp(X.iloc[va]), m.predict_risk(X.iloc[va])
    return lp, risk


def select_cox(X, time, event, folds, penalizers, horizon) -> tuple[float, dict, list[dict]]:
    trials = []
    for pen in penalizers:
        lp, risk = _oof(lambda: CoxModel(pen), X, time, event, folds, horizon)
        trials.append({'penalizer': pen, **sm.evaluate(time, event, lp, risk, horizon), '_lp': lp, '_risk': risk})
    best = max(trials, key=lambda t: t['ipa_t'])
    return best['penalizer'], best, trials


def select_xgb(X, time, event, folds, grid, horizon) -> tuple[dict, int, dict, list[dict]]:
    trials = []
    for values in itertools.product(*grid.values()):
        params = {**XGB_FIXED, **dict(zip(grid, values))}
        rounds, rounds_sd = cv_best_rounds(X, time, event, folds, params)
        lp, risk = _oof(lambda: XGBCoxModel(params, rounds), X, time, event, folds, horizon)
        trials.append({'params': params, 'rounds': rounds, 'rounds_sd': rounds_sd,
                       **sm.evaluate(time, event, lp, risk, horizon), '_lp': lp, '_risk': risk})
    best = max(trials, key=lambda t: t['ipa_t'])
    return best['params'], best['rounds'], best, trials


def _public(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith('_')}


def subgroups(df: pd.DataFrame, lp, risk, horizon: float) -> list[dict]:
    groups = {'Nữ': df['male'] == 0, 'Nam': df['male'] == 1,
              'Tuổi < 40': df['age'] < 40, 'Tuổi 40–59': df['age'].between(40, 59), 'Tuổi ≥ 60': df['age'] >= 60,
              'FPG < 100 mg/dL': df['fpg_mgdl'] < 100, 'FPG 100–109 mg/dL': df['fpg_mgdl'].between(100, 110,
                                                                                                    inclusive='left'),
              'FPG 110–125 mg/dL': df['fpg_mgdl'] >= 110}
    out = []
    for name, mask in groups.items():
        m = mask.to_numpy()
        if not m.any():
            continue
        t, e = df['followup_years'].to_numpy()[m], df['event'].to_numpy()[m]
        row = {'group': name, 'n': int(m.sum()), 'events_by_t': int(((t <= horizon) & (e == 1)).sum()),
               'mean_predicted_t': float(np.mean(risk[m])), 'observed_km_t': sm.observed_risk(t, e, horizon)[0]}
        row['c_index'] = sm.concordance(t, e, lp[m]) if e.sum() >= 2 else float('nan')
        out.append(row)
    return out


def importance(model, X: pd.DataFrame) -> list[dict]:
    """Mức quan trọng toàn cục = trung bình |đóng góp vào log-hazard| (Cox: β·(x−x̄); XGBoost: TreeSHAP)."""
    c = model.contributions(X).abs().mean().sort_values(ascending=False)
    return [{'feature': f, 'label': FEATURES[f][2], 'mean_abs_contribution': float(v)} for f, v in c.items()]


def logistic_fixed_horizon(train: pd.DataFrame, test: pd.DataFrame, names: list[str], survival_test_risk: np.ndarray,
                           horizon: float) -> dict:
    """So sánh phụ: phân loại nhị phân tại mốc, BỎ người bị kiểm duyệt trước mốc (gây lệch chọn mẫu)."""
    def known(df):
        case = (df['followup_years'] <= horizon) & (df['event'] == 1)
        ctrl = df['followup_years'] > horizon
        return (case | ctrl).to_numpy(), case.astype(int).to_numpy()

    k_tr, y_tr = known(train)
    k_te, y_te = known(test)
    lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))
    lr.fit(transform(train, names)[k_tr], y_tr[k_tr])
    p = lr.predict_proba(transform(test, names)[k_te])[:, 1]
    s = survival_test_risk[k_te]
    return {
        'horizon_years': horizon,
        'train_known': int(k_tr.sum()), 'train_excluded_censored': int((~k_tr).sum()),
        'test_known': int(k_te.sum()), 'test_cases': int(y_te[k_te].sum()),
        'logistic': {'auroc': float(roc_auc_score(y_te[k_te], p)), 'auprc': float(average_precision_score(y_te[k_te], p))},
        'selected_survival_same_subset': {'auroc': float(roc_auc_score(y_te[k_te], s)),
                                          'auprc': float(average_precision_score(y_te[k_te], s))},
        'prevalence_known_subset': float(y_te[k_te].mean()),
        'note': 'Tập con "biết trạng thái" loại người theo dõi ngắn hơn mốc mà chưa mắc; chỉ để minh họa, không triển khai.',
    }


def external_validation(model, names: list[str], dom: dict, ext: ExternalData, path: Path, horizon: float,
                        n_boot: int) -> dict:
    """Áp mô hình đã huấn luyện (không chỉnh gì) lên bộ dữ liệu khác. Chỉ đánh giá người nằm trong miền train,
    vì công cụ ở backend từ chối đầu vào ngoài miền."""
    df, _ = ext.loader(path)
    missing = [n for n in names if n not in df.columns]
    if missing:
        return {'dataset': ext.name, 'skipped': f'thiếu biến {missing}'}
    in_dom = np.ones(len(df), bool)
    excluded = {}
    for n in names:
        ok = df[n].between(dom[n]['min'], dom[n]['max']).to_numpy()
        excluded[n] = int((~ok).sum())
        in_dom &= ok
    sub = df[in_dom].reset_index(drop=True)
    X = transform(sub, names)
    lp, risk = model.lp(X), model.predict_risk(X)
    t, e = sub['followup_years'].to_numpy(), sub['event'].to_numpy()
    return {'dataset': ext.name, 'description': ext.description, 'file_sha256': file_sha256(path),
            'rows': int(len(df)), 'rows_in_domain': int(len(sub)), 'excluded_by_feature': excluded,
            **sm.evaluate(t, e, lp, risk, horizon),
            'ci95': sm.bootstrap_ci(t, e, lp, risk, horizon, n_boot=n_boot, seed=SEED),
            'calibration_5_groups': sm.calibration_table(t, e, risk, horizon, 5),
            'subgroups': subgroups(sub, lp, risk, horizon)}


def plot_calibration(path: Path, panels: dict[str, dict], horizon: float) -> None:
    # Dùng Figure trực tiếp (không qua pyplot) để không đổi backend matplotlib của notebook đang gọi hàm này.
    from matplotlib.figure import Figure

    fig = Figure(figsize=(5.5 * len(panels), 5))
    axes = fig.subplots(1, len(panels), squeeze=False)
    for ax, (title, p) in zip(axes[0], panels.items()):
        series = [(p['oof'], 'o', 'Out-of-fold (train, 10 nhóm)'), (p['test'], 's', 'Test (5 nhóm)')]
        for name, rows in p.get('external', {}).items():
            series.append((rows, '^', f'Kiểm định ngoài {name} (5 nhóm)'))
        lim = max(0.08, max(r['observed_high'] for rows, _, _ in series for r in rows) * 1.1)
        ax.plot([0, lim], [0, lim], ls='--', c='grey', lw=1, label='Hoàn hảo')
        for rows, marker, label in series:
            x = [r['predicted'] for r in rows]
            y = [r['observed'] for r in rows]
            err = [[r['observed'] - r['observed_low'] for r in rows], [r['observed_high'] - r['observed'] for r in rows]]
            ax.errorbar(x, y, yerr=err, fmt=marker, capsize=3, label=label)
        ax.set(xlim=(0, lim), ylim=(0, lim), xlabel=f'Nguy cơ dự đoán {horizon:g} năm',
               ylabel='Nguy cơ quan sát (Kaplan–Meier)', title=title)
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=120)


def run(cfg: RiskConfig | str, data_path: Path | None, out_root: Path, quick: bool = False,
        external_paths: dict[str, Path] | None = None) -> dict:
    cfg = CONFIGS[cfg] if isinstance(cfg, str) else cfg
    data_path = Path(data_path or cfg.default_path)
    external_paths = {e.name: Path((external_paths or {}).get(e.name, e.default_path)) for e in cfg.external}
    H = cfg.horizon

    df, quality = cfg.loader(data_path)
    train, test = split_by_subject(df, 'subject_id', 'event', test_size=0.2, seed=SEED)
    folds = subject_folds(train, 'subject_id', 'event', n_splits=5, seed=SEED)
    t_tr, e_tr = train['followup_years'].to_numpy(), train['event'].to_numpy()
    t_te, e_te = test['followup_years'].to_numpy(), test['event'].to_numpy()
    n_boot = 100 if quick else cfg.n_boot
    pens = [0.01, 0.1] if quick else COX_PENALIZERS
    grid = {'max_depth': [2], 'min_child_weight': [30], 'reg_lambda': [10.0]} if quick else XGB_GRID

    metrics: dict = {'model': cfg.name, 'version': cfg.version, 'horizon_years': H, 'seed': SEED,
                     'dataset': cfg.dataset, 'data_quality': quality,
                     'split': {'train': int(len(train)), 'train_events': int(e_tr.sum()),
                               'train_events_by_t': int(((t_tr <= H) & (e_tr == 1)).sum()),
                               'test': int(len(test)), 'test_events': int(e_te.sum()),
                               'test_events_by_t': int(((t_te <= H) & (e_te == 1)).sum()), 'cv_folds': len(folds)},
                     'variants': {}}
    export_variants, calib_panels = {}, {}
    out_dir = out_root / cfg.name / cfg.version
    out_dir.mkdir(parents=True, exist_ok=True)

    for variant, names in cfg.feature_sets.items():
        print(f'== {cfg.name}/{variant}: {len(names)} biến', flush=True)
        X_tr, X_te = transform(train, names), transform(test, names)
        pen, cox_cv, cox_trials = select_cox(X_tr, t_tr, e_tr, folds, pens, H)
        params, rounds, xgb_cv, xgb_trials = select_xgb(X_tr, t_tr, e_tr, folds, grid, H)
        use_xgb = xgb_cv['ipa_t'] >= cox_cv['ipa_t'] + 0.01
        print(f'   CV Cox(pen={pen}) C={cox_cv["c_index"]:.3f} IPA={cox_cv["ipa_t"]:.3f} | '
              f'XGB(r={rounds}) C={xgb_cv["c_index"]:.3f} IPA={xgb_cv["ipa_t"]:.3f} → {"xgb" if use_xgb else "cox"}',
              flush=True)

        finals = {'cox': CoxModel(pen).fit(X_tr, t_tr, e_tr, H),
                  'xgb': XGBCoxModel(params, rounds).fit(X_tr, t_tr, e_tr, H)}
        test_eval = {}
        for fam, m in finals.items():
            lp, risk = m.lp(X_te), m.predict_risk(X_te)
            test_eval[fam] = {**sm.evaluate(t_te, e_te, lp, risk, H),
                              'ci95': sm.bootstrap_ci(t_te, e_te, lp, risk, H, n_boot=n_boot, seed=SEED)}
        chosen_name = 'xgb' if use_xgb else 'cox'
        chosen = finals[chosen_name]
        cv_chosen = xgb_cv if use_xgb else cox_cv
        lp_te, risk_te = chosen.lp(X_te), chosen.predict_risk(X_te)

        cox = finals['cox']
        summary = cox.cph_.summary
        cox_detail = {
            'hazard_ratios': [{'feature': f, 'label': FEATURES[f][2], 'transform': FEATURES[f][1],
                               'hr': float(summary.loc[f, 'exp(coef)']),
                               'hr_low': float(summary.loc[f, 'exp(coef) lower 95%']),
                               'hr_high': float(summary.loc[f, 'exp(coef) upper 95%']),
                               'p': float(summary.loc[f, 'p'])} for f in names],
        }
        try:
            from lifelines.statistics import proportional_hazard_test
            ph = proportional_hazard_test(cox.cph_, (X_tr - cox.mean_).assign(_T=t_tr, _E=e_tr), time_transform='rank')
            cox_detail['ph_test_p'] = {f: float(ph.summary.loc[f, 'p']) for f in names}
        except Exception as exc:  # kiểm định PH là thông tin phụ, không chặn huấn luyện
            cox_detail['ph_test_error'] = str(exc)

        # Miền đầu vào lấy trên train (thang gốc) — backend chặn ngoài [min, max], hạ độ tin cậy ngoài [p01, p99].
        dom = domain(train, names)
        external = {}
        for ext in cfg.external:
            print(f'   kiểm định ngoài trên {ext.name}', flush=True)
            external[ext.name] = external_validation(chosen, names, dom, ext, external_paths[ext.name], H, n_boot)

        metrics['variants'][variant] = {
            'features': names, 'selected_family': chosen_name,
            'cv': {'cox': {'selected_penalizer': pen, 'trials': [_public(t) for t in cox_trials]},
                   'xgb': {'selected_params': params, 'selected_rounds': rounds,
                           'trials': [_public(t) for t in xgb_trials]}},
            'test': test_eval,
            'test_calibration_5_groups': sm.calibration_table(t_te, e_te, risk_te, H, 5),
            'oof_calibration_10_groups': sm.calibration_table(t_tr, e_tr, cv_chosen['_risk'], H, 10),
            'test_subgroups': subgroups(test, lp_te, risk_te, H),
            'importance_test': importance(chosen, X_te),
            'cox': cox_detail,
            'external_validation': external,
            'logistic_fixed_horizon': logistic_fixed_horizon(train, test, names, risk_te, H),
        }
        calib_panels[f'{variant} — {chosen_name}'] = {
            'oof': metrics['variants'][variant]['oof_calibration_10_groups'],
            'test': metrics['variants'][variant]['test_calibration_5_groups'],
            'external': {k: v['calibration_5_groups'] for k, v in external.items() if 'calibration_5_groups' in v}}

        export_variants[variant] = {
            'features': [{'name': n, 'unit': FEATURES[n][0], 'transform': FEATURES[n][1], 'label': FEATURES[n][2],
                          'domain': dom[n]} for n in names],
            'model': chosen.export(X_tr),
        }

    model_json = {'name': cfg.name, 'version': cfg.version, 'horizon_years': H, 'intended_use': cfg.intended_use,
                  'dataset': cfg.dataset, 'population_warning': cfg.population_warning,
                  'eligible_statuses': list(cfg.eligible_statuses),
                  'variant_preference': cfg.variant_preference, 'variants': export_variants}
    write_json(out_dir / 'model.json', model_json)
    write_json(out_dir / 'metrics.json', metrics)
    plot_calibration(out_dir / 'calibration.png', calib_panels, H)
    write_card(out_dir, build_card(cfg, metrics, data_path))
    print(f'Đã ghi {out_dir}', flush=True)
    return metrics


def build_card(cfg: RiskConfig, metrics: dict, data_path: Path) -> ModelCard:
    H = cfg.horizon
    headline = {}
    for v, m in metrics['variants'].items():
        fam = m['selected_family']
        t = m['test'][fam]
        headline[v] = {'family': fam, 'horizon_years': H, 'c_index': t['c_index'], 'auc_t': t['auc_t'],
                       'brier_t': t['brier_t'], 'ipa_t': t['ipa_t'], 'e_o_ratio': t['e_o_ratio'], 'ci95': t['ci95']}
        for name, ext in m['external_validation'].items():
            if 'c_index' in ext:
                headline[v][f'external_{name}'] = {k: ext[k] for k in ('rows_in_domain', 'c_index', 'auc_t', 'ipa_t',
                                                                       'e_o_ratio', 'ci95')}
    q = metrics['data_quality']
    ph_viol = sorted({FEATURES[f][2] for m in metrics['variants'].values()
                      for f, pv in m['cox'].get('ph_test_p', {}).items() if pv < 0.01})
    extra = []
    if ph_viol:
        extra.append(f'Kiểm định Schoenfeld: giả định hazard tỷ lệ bị vi phạm (p < 0,01) với {", ".join(ph_viol)} — '
                     f'hazard ratio là mức trung bình theo thời gian; nguy cơ tại mốc {H:g} năm được kiểm tra '
                     'calibration trực tiếp thay vì dựa vào giả định này.')
    for v, m in metrics['variants'].items():
        other = 'cox' if m['selected_family'] == 'xgb' else 'xgb'
        if m['test'][other]['ipa_t'] > m['test'][m['selected_family']]['ipa_t']:
            extra.append(f'Biến thể {v}: trên test, họ {other} có IPA cao hơn họ được chọn theo CV '
                         f'({m["test"][other]["ipa_t"]:.3f} so với {m["test"][m["selected_family"]]["ipa_t"]:.3f}); '
                         'không đổi lựa chọn theo test để tránh rò rỉ.')
    validation = 'CV 5-fold theo người trên train để chọn mô hình; test 20% giữ riêng, đánh giá 1 lần'
    if cfg.external:
        validation += '; kiểm định ngoài trên ' + ', '.join(e.name for e in cfg.external) + ' (không chỉnh mô hình)'
    return ModelCard(
        name=cfg.name, version=cfg.version, intended_use=cfg.intended_use,
        eligible_statuses=list(cfg.eligible_statuses), out_of_scope=cfg.out_of_scope,
        training_data={'dataset': cfg.dataset, 'file_sha256': file_sha256(data_path), 'rows_used': q['rows'],
                       'events': q['events'], 'followup_years': q['followup_years'], 'split': metrics['split']},
        outcome={'definition': 'Mắc đái tháo đường mới trong thời gian theo dõi (theo định nghĩa của bộ dữ liệu gốc)',
                 'type': 'time-to-event, kiểm duyệt phải', 'horizon_years': H},
        method={'families_compared': ['Cox PH (lifelines, có penalizer)', 'XGBoost survival:cox'],
                'selection_rule': 'Siêu tham số và họ mô hình chọn theo IPA out-of-fold; XGBoost chỉ khi IPA cao hơn '
                                  'Cox ≥ 0,01, ngược lại Cox',
                'absolute_risk': f'Hazard nền Breslow trên train: P = 1 − exp(−H0({H:g}) · exp(lp))',
                'validation': validation,
                'secondary': f'Logistic Regression mốc {H:g} năm cố định (bỏ người kiểm duyệt) — chỉ so sánh'},
        features=[{'variant': v, 'names': m['features']} for v, m in metrics['variants'].items()],
        headline_metrics=headline,
        limitations=[*cfg.limitations, *extra],
        ethical_considerations=['Không dùng để từ chối bảo hiểm/việc làm.',
                                'Kết quả luôn kèm lời khuyên xét nghiệm và gặp bác sĩ; không thay thế chẩn đoán.'],
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--model', choices=sorted(CONFIGS), default='t2d_risk_5y')
    ap.add_argument('--data', type=Path, default=None, help='mặc định theo cấu hình mô hình')
    ap.add_argument('--external', action='append', default=[], metavar='TÊN=ĐƯỜNG_DẪN',
                    help='đường dẫn bộ kiểm định ngoài, vd. NAGALA=data/raw/nagala/nagala.xlsx')
    ap.add_argument('--out', type=Path, default=Path('artifacts'))
    ap.add_argument('--quick', action='store_true')
    args = ap.parse_args()
    ext = dict(e.split('=', 1) for e in args.external)
    m = run(args.model, args.data, args.out, quick=args.quick, external_paths=ext)
    H = m['horizon_years']
    for v, d in m['variants'].items():
        t = d['test'][d['selected_family']]
        print(f'{v}: {d["selected_family"]} test C={t["c_index"]:.3f} AUC{H:g}={t["auc_t"]:.3f} '
              f'Brier={t["brier_t"]:.4f} IPA={t["ipa_t"]:.3f} E/O={t["e_o_ratio"]:.2f} CI={json.dumps(t["ci95"])}')
        for name, x in d['external_validation'].items():
            if 'c_index' in x:
                print(f'   ngoài {name} (n={x["rows_in_domain"]}): C={x["c_index"]:.3f} AUC={x["auc_t"]:.3f} '
                      f'IPA={x["ipa_t"]:.3f} E/O={x["e_o_ratio"]:.2f}')


if __name__ == '__main__':
    main()

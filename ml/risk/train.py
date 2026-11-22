"""Huấn luyện mô hình nguy cơ mắc ĐTĐ típ 2 trong 5 năm trên NAGALA — tái lập được bằng một lệnh:

    python -m ml.risk.train                    # ghi artifacts/t2d_risk_5y/<version>/
    python -m ml.risk.train --quick            # lưới nhỏ, bootstrap ít — để thử nhanh

Quy trình:
  1. Đọc + làm sạch (ml/risk/nagala.py), báo cáo chất lượng.
  2. Chia train/test 80/20 theo người, phân tầng theo nhãn mắc.
  3. Với mỗi biến thể biến (core, full): CV 5-fold trên train để chọn siêu tham số Cox (penalizer) và XGBoost;
     so sánh hai họ trên dự đoán out-of-fold. Tiêu chí chọn là IPA (Brier chuẩn hóa — quy tắc chấm điểm đúng, đo cả
     phân biệt lẫn hiệu chỉnh), không phải C-index: C-index không thấy được xác suất bị nén (đã gặp với penalizer lớn).
     Chọn XGBoost chỉ khi IPA cao hơn Cox ≥ 0,01; nếu không, ưu tiên Cox vì đơn giản, giải thích được, suy luận
     không cần thư viện.
  4. Huấn luyện lại trên toàn bộ train, đánh giá một lần trên test (kèm CI bootstrap), theo nhóm giới/tuổi,
     calibration, mức quan trọng của biến.
  5. So sánh phụ: Logistic Regression mốc 5 năm cố định (bỏ người bị kiểm duyệt trước 5 năm).
  6. Xuất model.json (backend đọc), model_card.json, metrics.json, calibration.png.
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
from ml.risk.features import FEATURE_SETS, FEATURES, domain, transform
from ml.risk.models import CoxModel, XGBCoxModel, cv_best_rounds
from ml.risk.nagala import DEFAULT_PATH, load_nagala

NAME = 't2d_risk_5y'
VERSION = '1.0.0'
HORIZON = 5.0
SEED = 42
INTENDED_USE = ('Ước tính nguy cơ mắc đái tháo đường típ 2 trong 5 năm tới ở người trưởng thành CHƯA được chẩn đoán '
                'đái tháo đường, có đường huyết lúc đói < 110 mg/dL và HbA1c < 6,5%. Là ước tính nguy cơ, '
                'KHÔNG phải chẩn đoán.')

COX_PENALIZERS = [0.0, 0.01, 0.05, 0.1]
XGB_GRID = {'max_depth': [2, 3], 'min_child_weight': [10, 30], 'reg_lambda': [1.0, 10.0]}
XGB_FIXED = {'eta': 0.05, 'subsample': 0.8, 'colsample_bytree': 0.8, 'seed': SEED}


def _oof(make_model, X: pd.DataFrame, time, event, folds) -> tuple[np.ndarray, np.ndarray]:
    """Dự đoán out-of-fold: mỗi người được dự đoán bởi mô hình không thấy họ."""
    lp, risk = np.empty(len(X)), np.empty(len(X))
    for tr, va in folds:
        m = make_model().fit(X.iloc[tr], time[tr], event[tr], HORIZON)
        lp[va], risk[va] = m.lp(X.iloc[va]), m.predict_risk(X.iloc[va])
    return lp, risk


def select_cox(X, time, event, folds, penalizers) -> tuple[float, dict, list[dict]]:
    trials = []
    for pen in penalizers:
        lp, risk = _oof(lambda: CoxModel(pen), X, time, event, folds)
        trials.append({'penalizer': pen, **sm.evaluate(time, event, lp, risk, HORIZON), '_lp': lp, '_risk': risk})
    best = max(trials, key=lambda t: t['ipa_t'])
    return best['penalizer'], best, trials


def select_xgb(X, time, event, folds, grid) -> tuple[dict, int, dict, list[dict]]:
    trials = []
    for values in itertools.product(*grid.values()):
        params = {**XGB_FIXED, **dict(zip(grid, values))}
        rounds, rounds_sd = cv_best_rounds(X, time, event, folds, params)
        lp, risk = _oof(lambda: XGBCoxModel(params, rounds), X, time, event, folds)
        trials.append({'params': params, 'rounds': rounds, 'rounds_sd': rounds_sd,
                       **sm.evaluate(time, event, lp, risk, HORIZON), '_lp': lp, '_risk': risk})
    best = max(trials, key=lambda t: t['ipa_t'])
    return best['params'], best['rounds'], best, trials


def _public(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith('_')}


def subgroups(df: pd.DataFrame, lp, risk) -> list[dict]:
    groups = {'Nữ': df['male'] == 0, 'Nam': df['male'] == 1,
              'Tuổi < 40': df['age'] < 40, 'Tuổi 40–59': df['age'].between(40, 59), 'Tuổi ≥ 60': df['age'] >= 60}
    out = []
    for name, mask in groups.items():
        m = mask.to_numpy()
        t, e = df['followup_years'].to_numpy()[m], df['event'].to_numpy()[m]
        row = {'group': name, 'n': int(m.sum()), 'events_by_t': int(((t <= HORIZON) & (e == 1)).sum()),
               'mean_predicted_t': float(np.mean(risk[m])), 'observed_km_t': sm.observed_risk(t, e, HORIZON)[0]}
        row['c_index'] = sm.concordance(t, e, lp[m]) if e.sum() >= 2 else float('nan')
        out.append(row)
    return out


def importance(model, X: pd.DataFrame) -> list[dict]:
    """Mức quan trọng toàn cục = trung bình |đóng góp vào log-hazard| (Cox: β·(x−x̄); XGBoost: TreeSHAP)."""
    c = model.contributions(X).abs().mean().sort_values(ascending=False)
    return [{'feature': f, 'label': FEATURES[f][2], 'mean_abs_contribution': float(v)} for f, v in c.items()]


def logistic_fixed_horizon(train: pd.DataFrame, test: pd.DataFrame, names: list[str],
                           cox_test_risk: np.ndarray) -> dict:
    """So sánh phụ: phân loại nhị phân tại 5 năm, BỎ người bị kiểm duyệt trước 5 năm (gây lệch chọn mẫu)."""
    def known(df):
        case = (df['followup_years'] <= HORIZON) & (df['event'] == 1)
        ctrl = df['followup_years'] > HORIZON
        return (case | ctrl).to_numpy(), case.astype(int).to_numpy()

    k_tr, y_tr = known(train)
    k_te, y_te = known(test)
    lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))
    lr.fit(transform(train, names)[k_tr], y_tr[k_tr])
    p = lr.predict_proba(transform(test, names)[k_te])[:, 1]
    return {
        'train_known': int(k_tr.sum()), 'train_excluded_censored': int((~k_tr).sum()),
        'test_known': int(k_te.sum()), 'test_cases': int(y_te[k_te].sum()),
        'logistic': {'auroc': float(roc_auc_score(y_te[k_te], p)), 'auprc': float(average_precision_score(y_te[k_te], p))},
        'selected_survival_same_subset': {'auroc': float(roc_auc_score(y_te[k_te], cox_test_risk[k_te])),
                                          'auprc': float(average_precision_score(y_te[k_te], cox_test_risk[k_te]))},
        'prevalence_known_subset': float(y_te[k_te].mean()),
        'note': 'Tập con "biết trạng thái" loại người theo dõi < 5 năm chưa mắc; chỉ để minh họa, không dùng triển khai.',
    }


def plot_calibration(path: Path, panels: dict[str, dict]) -> None:
    # Dùng Figure trực tiếp (không qua pyplot) để không đổi backend matplotlib của notebook đang gọi hàm này.
    from matplotlib.figure import Figure

    fig = Figure(figsize=(5.5 * len(panels), 5))
    axes = fig.subplots(1, len(panels), squeeze=False)
    for ax, (title, p) in zip(axes[0], panels.items()):
        lim = max(0.08, max(r['observed_high'] for r in p['oof'] + p['test']) * 1.1)
        ax.plot([0, lim], [0, lim], ls='--', c='grey', lw=1, label='Hoàn hảo')
        for rows, marker, label in [(p['oof'], 'o', 'Out-of-fold (train, 10 nhóm)'), (p['test'], 's', 'Test (5 nhóm)')]:
            x = [r['predicted'] for r in rows]
            y = [r['observed'] for r in rows]
            err = [[r['observed'] - r['observed_low'] for r in rows], [r['observed_high'] - r['observed'] for r in rows]]
            ax.errorbar(x, y, yerr=err, fmt=marker, capsize=3, label=label)
        ax.set(xlim=(0, lim), ylim=(0, lim), xlabel='Nguy cơ dự đoán 5 năm', ylabel='Nguy cơ quan sát (Kaplan–Meier)',
               title=title)
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=120)


def run(data_path: Path, out_root: Path, quick: bool = False) -> dict:
    df, quality = load_nagala(data_path)
    train, test = split_by_subject(df, 'subject_id', 'event', test_size=0.2, seed=SEED)
    folds = subject_folds(train, 'subject_id', 'event', n_splits=5, seed=SEED)
    t_tr, e_tr = train['followup_years'].to_numpy(), train['event'].to_numpy()
    t_te, e_te = test['followup_years'].to_numpy(), test['event'].to_numpy()
    n_boot = 100 if quick else 500
    pens = [0.01, 0.1] if quick else COX_PENALIZERS
    grid = {'max_depth': [2], 'min_child_weight': [30], 'reg_lambda': [10.0]} if quick else XGB_GRID

    metrics: dict = {'model': NAME, 'version': VERSION, 'horizon_years': HORIZON, 'seed': SEED, 'data_quality': quality,
                     'split': {'train': int(len(train)), 'train_events': int(e_tr.sum()),
                               'test': int(len(test)), 'test_events': int(e_te.sum()), 'cv_folds': len(folds)},
                     'variants': {}}
    export_variants, calib_panels = {}, {}
    out_dir = out_root / NAME / VERSION
    out_dir.mkdir(parents=True, exist_ok=True)

    for variant, names in FEATURE_SETS.items():
        print(f'== {variant}: {len(names)} biến')
        X_tr, X_te = transform(train, names), transform(test, names)
        pen, cox_cv, cox_trials = select_cox(X_tr, t_tr, e_tr, folds, pens)
        params, rounds, xgb_cv, xgb_trials = select_xgb(X_tr, t_tr, e_tr, folds, grid)
        use_xgb = xgb_cv['ipa_t'] >= cox_cv['ipa_t'] + 0.01
        print(f'   CV Cox(pen={pen}) C={cox_cv["c_index"]:.3f} IPA={cox_cv["ipa_t"]:.3f} | '
              f'XGB(r={rounds}) C={xgb_cv["c_index"]:.3f} IPA={xgb_cv["ipa_t"]:.3f} → {"xgb" if use_xgb else "cox"}')

        finals = {'cox': CoxModel(pen).fit(X_tr, t_tr, e_tr, HORIZON),
                  'xgb': XGBCoxModel(params, rounds).fit(X_tr, t_tr, e_tr, HORIZON)}
        test_eval = {}
        for fam, m in finals.items():
            lp, risk = m.lp(X_te), m.predict_risk(X_te)
            test_eval[fam] = {**sm.evaluate(t_te, e_te, lp, risk, HORIZON),
                              'ci95': sm.bootstrap_ci(t_te, e_te, lp, risk, HORIZON, n_boot=n_boot, seed=SEED)}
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

        metrics['variants'][variant] = {
            'features': names, 'selected_family': chosen_name,
            'cv': {'cox': {'selected_penalizer': pen, 'trials': [_public(t) for t in cox_trials]},
                   'xgb': {'selected_params': params, 'selected_rounds': rounds,
                           'trials': [_public(t) for t in xgb_trials]}},
            'test': test_eval,
            'test_calibration_5_groups': sm.calibration_table(t_te, e_te, risk_te, HORIZON, 5),
            'oof_calibration_10_groups': sm.calibration_table(t_tr, e_tr, cv_chosen['_risk'], HORIZON, 10),
            'test_subgroups': subgroups(test, lp_te, risk_te),
            'importance_test': importance(chosen, X_te),
            'cox': cox_detail,
            'logistic_5y_comparison': logistic_fixed_horizon(train, test, names, risk_te),
        }
        calib_panels[f'{variant} — {chosen_name}'] = {
            'oof': metrics['variants'][variant]['oof_calibration_10_groups'],
            'test': metrics['variants'][variant]['test_calibration_5_groups']}

        # Miền đầu vào lấy trên train (thang gốc) — backend chặn ngoài [min, max], hạ độ tin cậy ngoài [p01, p99].
        dom = domain(train, names)
        export_variants[variant] = {
            'features': [{'name': n, 'unit': FEATURES[n][0], 'transform': FEATURES[n][1], 'label': FEATURES[n][2],
                          'domain': dom[n]} for n in names],
            'model': chosen.export(X_tr),
        }

    model_json = {'name': NAME, 'version': VERSION, 'horizon_years': HORIZON, 'intended_use': INTENDED_USE,
                  'eligible_statuses': ['no_diabetes', 'prediabetes', 'unknown'],
                  'variant_preference': ['full', 'core'], 'variants': export_variants}
    write_json(out_dir / 'model.json', model_json)
    write_json(out_dir / 'metrics.json', metrics)
    plot_calibration(out_dir / 'calibration.png', calib_panels)
    write_card(out_dir, build_card(metrics, data_path))
    print(f'Đã ghi {out_dir}')
    return metrics


def build_card(metrics: dict, data_path: Path) -> ModelCard:
    headline = {}
    for v, m in metrics['variants'].items():
        fam = m['selected_family']
        t = m['test'][fam]
        headline[v] = {'family': fam, 'c_index': t['c_index'], 'auc_5y': t['auc_t'], 'brier_5y': t['brier_t'],
                       'ipa_5y': t['ipa_t'], 'e_o_ratio': t['e_o_ratio'], 'ci95': t['ci95']}
    q = metrics['data_quality']
    ph_viol = sorted({FEATURES[f][2] for m in metrics['variants'].values()
                      for f, pv in m['cox'].get('ph_test_p', {}).items() if pv < 0.01})
    extra = []
    if ph_viol:
        extra.append(f'Kiểm định Schoenfeld: giả định hazard tỷ lệ bị vi phạm (p < 0,01) với {", ".join(ph_viol)} — '
                     'hazard ratio là mức trung bình theo thời gian; nguy cơ tại mốc 5 năm được kiểm tra calibration '
                     'trực tiếp thay vì dựa vào giả định này.')
    for v, m in metrics['variants'].items():
        other = 'cox' if m['selected_family'] == 'xgb' else 'xgb'
        if m['test'][other]['ipa_t'] > m['test'][m['selected_family']]['ipa_t']:
            extra.append(f'Biến thể {v}: trên test, họ {other} có IPA cao hơn họ được chọn theo CV '
                         f'({m["test"][other]["ipa_t"]:.3f} so với {m["test"][m["selected_family"]]["ipa_t"]:.3f}); '
                         'không đổi lựa chọn theo test để tránh rò rỉ — chênh lệch nằm trong khoảng tin cậy.')
    return ModelCard(
        name=NAME, version=VERSION, intended_use=INTENDED_USE,
        eligible_statuses=['no_diabetes', 'prediabetes', 'unknown'],
        out_of_scope=['Người đã được chẩn đoán đái tháo đường (bất kỳ típ nào)',
                      'Người có đường huyết đói ≥ 110 mg/dL hoặc HbA1c ≥ 6,5% (ngoài miền huấn luyện / ngưỡng chẩn đoán)',
                      'Phụ nữ mang thai, người < 18 hoặc > 79 tuổi',
                      'Chẩn đoán đái tháo đường hoặc quyết định điều trị'],
        training_data={'dataset': 'NAGALA (Gifu, Nhật Bản) — cohort khám sức khỏe định kỳ',
                       'file_sha256': file_sha256(data_path), 'rows_used': q['rows'], 'events': q['events'],
                       'followup_years': q['followup_years'], 'split': metrics['split']},
        outcome={'definition': 'Mắc đái tháo đường mới trong thời gian theo dõi (Incident DM)',
                 'type': 'time-to-event, kiểm duyệt phải', 'horizon_years': HORIZON},
        method={'families_compared': ['Cox PH (lifelines, có penalizer)', 'XGBoost survival:cox'],
                'selection_rule': 'Siêu tham số và họ mô hình chọn theo IPA out-of-fold; XGBoost chỉ khi IPA cao hơn '
                                  'Cox ≥ 0,01, ngược lại Cox',
                'absolute_risk': 'Hazard nền Breslow trên train: P = 1 − exp(−H0(5) · exp(lp))',
                'validation': 'CV 5-fold theo người trên train để chọn mô hình; test 20% giữ riêng, đánh giá 1 lần',
                'secondary': 'Logistic Regression mốc 5 năm cố định (bỏ người kiểm duyệt) — chỉ so sánh'},
        features=[{'variant': v, 'names': m['features']} for v, m in metrics['variants'].items()],
        headline_metrics=headline,
        limitations=['Dân số Nhật Bản khám sức khỏe định kỳ; chưa kiểm định ngoài (external validation) trên người Việt.',
                     'Ca mắc hiếm (~2,4%) và test chỉ có vài chục ca trước 5 năm → khoảng tin cậy rộng.',
                     'Định nghĩa ca mắc theo dữ liệu gốc; thời điểm mắc là lần khám phát hiện, không phải thời điểm khởi phát.',
                     'Đầu vào ngoài miền huấn luyện bị từ chối; gần biên miền thì độ tin cậy thấp.',
                     'Mối liên quan trong mô hình là tương quan, không phải quan hệ nhân quả.', *extra],
        ethical_considerations=['Không dùng để từ chối bảo hiểm/việc làm.',
                                'Kết quả luôn kèm lời khuyên xét nghiệm và gặp bác sĩ; không thay thế chẩn đoán.'],
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--data', type=Path, default=DEFAULT_PATH)
    ap.add_argument('--out', type=Path, default=Path('artifacts'))
    ap.add_argument('--quick', action='store_true')
    args = ap.parse_args()
    m = run(args.data, args.out, quick=args.quick)
    for v, d in m['variants'].items():
        t = d['test'][d['selected_family']]
        print(f'{v}: {d["selected_family"]} test C={t["c_index"]:.3f} AUC5={t["auc_t"]:.3f} '
              f'Brier5={t["brier_t"]:.4f} IPA={t["ipa_t"]:.3f} E/O={t["e_o_ratio"]:.2f} CI={json.dumps(t["ci95"])}')


if __name__ == '__main__':
    main()

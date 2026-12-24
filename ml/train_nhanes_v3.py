"""NHANES v3: mô hình của Prediction Agent trong chat, chạy được khi thiếu đường huyết HOẶC thiếu HbA1c.

    python -m ml.train_nhanes_v3                 # huấn luyện, chấm, ghi artifacts/nhanes4_v3
    python -m ml.train_nhanes_v3 --cross-cycles  # giữ lại từng chu kỳ 2005–2018 để so với v2 (chạy trước, ghi cross_cycle.json)

Khác v2 (ml/train_nhanes_v2.py):
- Dữ liệu học lấy cả người chỉ có một trong hai xét nghiệm (v2 bỏ họ đi: chỉ khoảng một nửa số người được hẹn nhịn đói).
  Chỗ thiếu điền trung vị của tập học và có thêm hai cột cờ "thiếu đường huyết", "thiếu HbA1c".
- Tập học thêm bản sao che bớt một xét nghiệm, để mạng quen với cả hai kiểu thiếu.
- Học sâu trả lời chính; gradient boosting (học máy) là ý kiến thứ hai. Hai bên khác nhau thì chat nói là chưa chắc.
- Ngưỡng riêng cho từng tình huống: đủ hai xét nghiệm, thiếu đường huyết, thiếu HbA1c.

Giữ như v2: học và chọn mô hình trên 2005–2018, chia 80/20 theo cụm khảo sát, kiểm tra trên 2021–2023, chọn mạng theo
ROC-AUC validation (ở đây: trung bình ba tình huống), ngưỡng theo F1 validation.
Quy tắc thay thế, đặt trước khi chạy: chỉ thay v2 nếu ở tình huống đủ hai xét nghiệm, ROC-AUC trung bình khi giữ lại từng
chu kỳ không thấp hơn v2 quá 0,002.
"""
import argparse
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import torch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupShuffleSplit

from backend.app.prediction import V3Inputs
from ml import train_nhanes_v2 as v2

FEATURES = ['RIDAGEYR', 'BMXBMI', 'LBXGLU', 'LBXGH']
CASES = ('full', 'no_glucose', 'no_hba1c')
HIDE = {'no_glucose': 'LBXGLU', 'no_hba1c': 'LBXGH'}
MASK_FRACTION = 0.3
OUTPUT = Path('artifacts/nhanes4_v3')
CONFIG = {'max_epochs': 100, 'min_epochs': 10, 'patience': 15, 'batch_size': 256}
RACE = {1: 'Người gốc Mexico', 2: 'Người gốc Tây Ban Nha khác', 3: 'Da trắng', 4: 'Da đen', 6: 'Gốc Á', 7: 'Khác'}


def load(cycles) -> dict[str, pd.DataFrame]:
    out = {}
    for s in cycles:
        df = v2.clean(v2.read_cycle(s, {}), ['RIDAGEYR', 'BMXBMI'])
        out[s] = df[df.LBXGLU.notna() | df.LBXGH.notna()].copy()
    return out


def both(df):
    return df[df.LBXGLU.notna() & df.LBXGH.notna()]


def hide(df, case):
    """Người có đủ hai xét nghiệm, che đi một cái: ba tình huống được chấm trên CÙNG những người đó."""
    df = both(df).copy()
    if case in HIDE:
        df[HIDE[case]] = np.nan
    return df


def with_masked_copies(df):
    extra = []
    for i, case in enumerate(HIDE):
        copy = both(df).sample(frac=MASK_FRACTION, random_state=i).copy()
        copy[HIDE[case]] = np.nan
        extra.append(copy)
    return pd.concat([df, *extra], ignore_index=True)


def split(pool):
    a, b = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42).split(pool, groups=pool.group))
    return pool.iloc[a], pool.iloc[b]


def y_of(df):
    return df.target.to_numpy(dtype='float32')


def net_scores(model, x):
    with torch.no_grad():
        return torch.sigmoid(model(torch.tensor(x))).numpy()


def fit_net(arch, seed, train, val, inputs):
    torch.set_num_threads(2)
    v2.CONFIG.update(CONFIG)
    xva = np.concatenate([inputs.transform(hide(val, c)) for c in CASES])
    yva = np.tile(y_of(both(val)), len(CASES))
    model, _, info = v2.train_net(arch, seed, inputs.transform(train), y_of(train), xva, yva)
    aucs = {c: float(roc_auc_score(y_of(both(val)), net_scores(model, inputs.transform(hide(val, c))))) for c in CASES}
    return model, {'architecture': arch, 'seed': seed, 'best_epoch': info['best_epoch'], 'val_auc': aucs,
                   'val_auc_mean': float(np.mean(list(aucs.values())))}


def fit_boosting(train):
    return HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42).fit(train[FEATURES], train.target)


def one_cycle(held, data):
    """Giữ lại một chu kỳ: v2 và v3 cùng học trên sáu chu kỳ còn lại, chấm trên chu kỳ giữ lại."""
    torch.set_num_threads(2)
    train, val = split(pd.concat([df for s, df in data.items() if s != held], ignore_index=True))
    test, y = data[held], y_of(both(data[held]))
    small, small_val = both(train), both(val)
    mean, std = small[FEATURES].mean(), small[FEATURES].std(ddof=0)
    x = lambda d: ((d[FEATURES] - mean) / std).to_numpy('float32')
    v2.CONFIG.update(CONFIG)
    old, _, _ = v2.train_net('CNN', 42, x(small), y_of(small), x(small_val), y_of(small_val))
    more = with_masked_copies(train)
    inputs = V3Inputs.fit(train[FEATURES])
    net, boost = fit_net('CNN', 42, more, val, inputs)[0], fit_boosting(more)
    out = {'held_out': v2.CYCLES[held], 'n': len(y), 'train_v2': len(small), 'train_v3': len(train),
           'v2_auc': float(roc_auc_score(y, net_scores(old, x(both(test)))))}
    for case in CASES:
        v, t = hide(val, case), hide(test, case)
        sn, sb = net_scores(net, inputs.transform(t)), boost.predict_proba(t[FEATURES])[:, 1]
        pn = sn >= v2.best_f1_threshold(y_of(v), net_scores(net, inputs.transform(v)))
        pb = sb >= v2.best_f1_threshold(y_of(v), boost.predict_proba(v[FEATURES])[:, 1])
        same = pn == pb
        out[case] = {'net_auc': float(roc_auc_score(y, sn)), 'boost_auc': float(roc_auc_score(y, sb)),
                     'agree_n': int(same.sum()), 'agree_wrong': int((same & (pn != y)).sum()),
                     'differ_n': int((~same).sum()), 'differ_wrong': int((~same & (pn != y)).sum())}
    return out


def cross_cycles(output):
    data = load(v2.TRAIN_CYCLES)
    rows = joblib.Parallel(n_jobs=4)(joblib.delayed(one_cycle)(s, data) for s in v2.TRAIN_CYCLES)
    summary = {'v2_auc': float(np.mean([r['v2_auc'] for r in rows]))}
    for c in CASES:
        total = {k: sum(r[c][k] for r in rows) for k in ('agree_n', 'agree_wrong', 'differ_n', 'differ_wrong')}
        summary[c] = {'net_auc': float(np.mean([r[c]['net_auc'] for r in rows])),
                      'boost_auc': float(np.mean([r[c]['boost_auc'] for r in rows])), **total,
                      'error_when_agree': total['agree_wrong'] / total['agree_n'],
                      'error_when_differ': total['differ_wrong'] / max(1, total['differ_n'])}
    summary['accept_v3'] = summary['full']['net_auc'] >= summary['v2_auc'] - 0.002
    output.mkdir(parents=True, exist_ok=True)
    (output / 'cross_cycle.json').write_text(json.dumps({'summary': summary, 'cycles': rows}, indent=1, ensure_ascii=False) + '\n')
    print(json.dumps(summary, indent=1))


def main(output):
    cross = json.loads((output / 'cross_cycle.json').read_text())['summary']
    if not cross['accept_v3']:
        raise SystemExit('v3 kém v2 quá 0,002 khi giữ lại từng chu kỳ: không thay.')
    data = load([*v2.TRAIN_CYCLES, v2.TEST_CYCLE])
    test = data.pop(v2.TEST_CYCLE)
    train, val = split(pd.concat(data.values(), ignore_index=True))
    assert set(train.group).isdisjoint(val.group)
    inputs, more = V3Inputs.fit(train[FEATURES]), with_masked_copies(train)
    runs = joblib.Parallel(n_jobs=5)(joblib.delayed(fit_net)(a, s, more, val, inputs) for a in ('MLP', 'CNN') for s in v2.SEEDS)
    net, chosen = max(runs, key=lambda r: r[1]['val_auc_mean'])
    boost = fit_boosting(more)
    logit = LogisticRegression(max_iter=2000).fit(inputs.transform(more), more.target)

    y, yv = y_of(both(test)), y_of(both(val))
    thresholds, second, metrics = {}, {}, {}
    for c in CASES:
        v, t = hide(val, c), hide(test, c)
        thresholds[c] = v2.best_f1_threshold(yv, net_scores(net, inputs.transform(v)))
        second[c] = v2.best_f1_threshold(yv, boost.predict_proba(v[FEATURES])[:, 1])
        sn, sb = net_scores(net, inputs.transform(t)), boost.predict_proba(t[FEATURES])[:, 1]
        pn, pb = sn >= thresholds[c], sb >= second[c]
        same = pn == pb
        metrics[c] = {'network': v2.scores_at(y, sn, thresholds[c]) | {'roc_auc_bootstrap_95': v2.bootstrap_auc(y, sn)},
                      'boosting': v2.scores_at(y, sb, second[c]) | {'roc_auc_bootstrap_95': v2.bootstrap_auc(y, sb)},
                      'agreement': {'agree_n': int(same.sum()), 'agree_wrong': int((same & (pn != y)).sum()),
                                    'differ_n': int((~same).sum()), 'differ_wrong': int((~same & (pn != y)).sum())}}
        if c == 'full':
            sl = logit.predict_proba(inputs.transform(t))[:, 1]
            vl = logit.predict_proba(inputs.transform(v))[:, 1]
            logistic = v2.scores_at(y, sl, v2.best_f1_threshold(yv, vl)) | {'roc_auc_bootstrap_95': v2.bootstrap_auc(y, sl)}
            t0, lab = t, ((t.LBXGLU >= 126) | (t.LBXGH >= 6.5)).to_numpy()
            race = pd.read_sas(v2.DATA / f'DEMO_{v2.TEST_CYCLE}.xpt', format='xport').set_index('SEQN').RIDRETH3.reindex(t0.SEQN).to_numpy()
            labels = {'lab_rule': v2.scores_at(y, lab.astype(float), 0.5),
                      'missed': int((~pn & (y == 1)).sum()), 'missed_below_lab_cutoffs': int((~pn & (y == 1) & ~lab).sum()),
                      'false_alarm': int((pn & (y == 0)).sum()), 'false_alarm_meeting_lab_cutoffs': int((pn & (y == 0) & lab).sum())}
            groups = {name: {'n': int((race == k).sum()), 'positive': int(y[race == k].sum()),
                             'roc_auc': float(roc_auc_score(y[race == k], sn[race == k]))} for k, name in RACE.items()}

    output.mkdir(parents=True, exist_ok=True)
    joblib.dump(boost, output / 'second_opinion.joblib')
    torch.save({'architecture': chosen['architecture'], 'input_size': inputs.size, 'state_dict': net.state_dict()}, output / 'model.pt')
    counts = lambda f: {'n': int(len(f)), 'positive': int(f.target.sum())}
    report = {
        'experiment': 'nhanes4_v3', 'created_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'purpose': 'Prediction Agent trong chat: so hồ sơ với người "đã được chẩn đoán tiểu đường" (DIQ010); chạy được khi thiếu một xét nghiệm.',
        'features': FEATURES, 'inputs': inputs.to_json(), 'cycles': v2.CYCLES, 'train_validation_cycles': v2.TRAIN_CYCLES,
        'test_cycle': v2.TEST_CYCLE,
        'sizes': {'train': counts(train), 'train_both_tests': counts(both(train)), 'validation': counts(both(val)), 'test': counts(both(test))},
        'training_config': v2.CONFIG | CONFIG | {'seeds': v2.SEEDS, 'architectures': ['MLP', 'CNN'], 'mask_fraction': MASK_FRACTION,
                                                 'early_stopping': 'ROC-AUC validation gộp ba tình huống'},
        'selection_rule': 'mô hình học sâu có ROC-AUC validation trung bình ba tình huống cao nhất; ngưỡng = F1 lớn nhất trên validation, riêng từng tình huống',
        'selected_model': f"{chosen['architecture'].lower()}_seed_{chosen['seed']}", 'architecture': chosen['architecture'],
        'selected_threshold': thresholds['full'], 'thresholds': thresholds, 'second_opinion_thresholds': second,
        'neural_runs': [r[1] for r in runs], 'test_selected': metrics['full']['network'],
        'test_baselines': {'logistic_regression': logistic, 'hist_gradient_boosting': metrics['full']['boosting']},
        'test_by_case': metrics, 'label_analysis_test': labels, 'test_by_race': groups, 'cross_cycle': cross,
        'libraries': {'python': platform.python_version(), 'torch': torch.__version__, 'sklearn': sklearn.__version__},
        'limitations': [
            'Nhãn tự khai (DIQ010), dữ liệu cắt ngang: phân loại tình trạng đã được chẩn đoán, không dự báo mắc mới.',
            'Phần lớn người bị bỏ sót có xét nghiệm dưới ngưỡng chẩn đoán; phần lớn người báo nhầm có xét nghiệm đạt ngưỡng (label_analysis_test).',
            'Tập kiểm tra 2021–2023 đã được dùng để báo cáo v2, nên không còn là lần nhìn đầu tiên; so v2 với v3 dựa vào cross_cycle.',
            'Dữ liệu người Mỹ; nhóm gốc Á trong tập kiểm tra nhỏ; chưa kiểm định trên người Việt Nam.'],
    }
    (output / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('selected_model', 'thresholds', 'second_opinion_thresholds', 'sizes', 'label_analysis_test', 'test_by_race')}, ensure_ascii=False, indent=1))
    for c in CASES:
        print(c, {k: round(metrics[c]['network'][k], 4) for k in ('roc_auc', 'f1', 'recall', 'precision')},
              'GB', round(metrics[c]['boosting']['roc_auc'], 4), metrics[c]['agreement'])


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--cross-cycles', action='store_true')
    p.add_argument('--output', type=Path, default=OUTPUT)
    a = p.parse_args()
    cross_cycles(a.output) if a.cross_cycles else main(a.output)

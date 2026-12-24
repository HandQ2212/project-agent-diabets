"""NHANES v2: huấn luyện mô hình học sâu cho Prediction Agent trên 7 chu kỳ 2005–2018.

    python -m ml.train_nhanes_v2 --features 4     # tuổi, BMI, glucose lúc đói, HbA1c (tool trong chat)
    python -m ml.train_nhanes_v2 --features 15    # 15 chỉ số (trang Đánh giá mô hình)

Thiết kế (cố định TRƯỚC khi nhìn test):
- Train + validation: chu kỳ 2005–2006 (D) đến 2017–2018 (J); chia 80/20 theo cụm khảo sát
  (chu kỳ + tầng + PSU) để một cụm không nằm ở cả hai phía.
- Test: chu kỳ 2021–2023 (L) — chưa mô hình học sâu nào của dự án được đánh giá trên đó (notebook 09
  đã xem nó một lần với HistGradientBoosting). Huyết áp ở L đo bằng máy tự động (BPXO): dịch chuyển phân phối.
- Ứng viên học sâu: MLP và CNN 1D, 5 seed mỗi loại. Chọn mô hình học sâu có ROC-AUC validation cao nhất
  (yêu cầu môn học: Prediction Agent là mô hình học sâu); ngưỡng = F1 lớn nhất trên validation.
- Đường cơ sở (khai báo trước): Dummy, Logistic Regression, HistGradientBoosting; chấm cả trên test để so sánh,
  không dùng để chọn.
Nhãn: DIQ010 "đã từng được bác sĩ nói mắc tiểu đường" (tự khai). Không phải mô hình chẩn đoán.
"""
import argparse
import hashlib
import json
import platform
import random
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import torch
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score, brier_score_loss, confusion_matrix, f1_score,
                             precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from torch import nn

from backend.app import nhanes15

DATA = Path('data/raw/nhanes')
CYCLES = {'D': '2005–2006', 'E': '2007–2008', 'F': '2009–2010', 'G': '2011–2012', 'H': '2013–2014',
          'I': '2015–2016', 'J': '2017–2018', 'L': '2021–2023'}
TRAIN_CYCLES, TEST_CYCLE = list('DEFGHIJ'), 'L'
FEATURE_SETS = {'4': ['RIDAGEYR', 'BMXBMI', 'LBXGLU', 'LBXGH'], '15': list(nhanes15.FEATURES)}
COLUMNS = {
    'DEMO': ['SEQN', 'RIDAGEYR', 'RIAGENDR', 'SDMVSTRA', 'SDMVPSU'], 'DIQ': ['SEQN', 'DIQ010'],
    'BMX': ['SEQN', 'BMXBMI', 'BMXWAIST', 'BMXWT', 'BMXHT'], 'BPX': ['SEQN', 'BPXSY1', 'BPXDI1'],
    'GLU': ['SEQN', 'LBXGLU'], 'GHB': ['SEQN', 'LBXGH'], 'TCHOL': ['SEQN', 'LBXTC'],
    'HDL': ['SEQN', 'LBDHDD'], 'TRIGLY': ['SEQN', 'LBXTR'], 'BIOPRO': ['SEQN', 'LBXSATSI', 'LBXSCR'],
}
# Chu kỳ L đổi tên file/biến: huyết áp máy tự động BPXO, triglyceride LBXTLG.
RENAMES = {'L': {'BPX': ('BPXO', {'BPXOSY1': 'BPXSY1', 'BPXODI1': 'BPXDI1'}), 'TRIGLY': ('TRIGLY', {'LBXTLG': 'LBXTR'})}}
SEEDS = [42, 43, 44, 45, 46]
CONFIG = {'max_epochs': 300, 'min_epochs': 10, 'patience': 25, 'batch_size': 128, 'learning_rate': 1e-3,
          'weight_decay': 1e-4, 'loss': 'BCEWithLogits (không pos_weight, để điểm số gần xác suất hơn)',
          'early_stopping': 'ROC-AUC validation'}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_cycle(suffix: str, hashes: dict) -> pd.DataFrame:
    data = None
    for name, cols in COLUMNS.items():
        file_name, renames = RENAMES.get(suffix, {}).get(name, (name, {}))
        path = DATA / f'{file_name}_{suffix}.xpt'
        hashes[str(path)] = sha256(path)
        frame = pd.read_sas(path, format='xport').rename(columns=renames)[cols]
        if frame.SEQN.duplicated().any():
            raise ValueError(f'SEQN trùng trong {path}')
        data = frame if data is None else data.merge(frame, on='SEQN', how='left', validate='one_to_one')
    data['cycle'] = suffix
    return data


def clean(raw: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    df = raw[(raw.RIDAGEYR >= 18) & raw.DIQ010.isin([1, 2])].copy()
    for col in ('BPXSY1', 'BPXDI1'):
        df.loc[df[col] <= 0, col] = np.nan
    df = df.dropna(subset=features + ['SDMVSTRA', 'SDMVPSU']).copy()
    df['target'] = (df.DIQ010 == 1).astype(int)
    df['group'] = df.cycle + '_' + df.SDMVSTRA.astype(int).astype(str) + '_' + df.SDMVPSU.astype(int).astype(str)
    return df


def scores_at(y, s, threshold):
    pred = (s >= threshold).astype(int)
    return {'roc_auc': float(roc_auc_score(y, s)), 'pr_auc': float(average_precision_score(y, s)),
            'precision': float(precision_score(y, pred, zero_division=0)),
            'recall': float(recall_score(y, pred, zero_division=0)), 'f1': float(f1_score(y, pred, zero_division=0)),
            'accuracy': float(accuracy_score(y, pred)), 'brier': float(brier_score_loss(y, s)),
            'confusion_matrix': confusion_matrix(y, pred, labels=[0, 1]).tolist()}


def best_f1_threshold(y, s) -> float:
    grid = np.round(np.arange(0.05, 0.951, 0.01), 2)
    f1s = [f1_score(y, (s >= t).astype(int), zero_division=0) for t in grid]
    return float(grid[int(np.argmax(f1s))])


def bootstrap_auc(y, s, seed=42, n=1000):
    rng = np.random.default_rng(seed)
    neg, pos = np.flatnonzero(y == 0), np.flatnonzero(y == 1)
    aucs = [roc_auc_score(y[ix], s[ix]) for ix in
            (np.concatenate([rng.choice(neg, len(neg)), rng.choice(pos, len(pos))]) for _ in range(n))]
    return [float(np.percentile(aucs, 2.5)), float(np.percentile(aucs, 97.5))]


def train_net(arch: str, seed: int, xtr, ytr, xva, yva):
    torch.manual_seed(seed); random.seed(seed); np.random.seed(seed)
    model = nhanes15.build(arch, xtr.shape[1])
    opt = torch.optim.AdamW(model.parameters(), lr=CONFIG['learning_rate'], weight_decay=CONFIG['weight_decay'])
    loss_fn = nn.BCEWithLogitsLoss()
    loader = torch.utils.data.DataLoader(torch.utils.data.TensorDataset(torch.tensor(xtr), torch.tensor(ytr)),
                                         batch_size=CONFIG['batch_size'], shuffle=True,
                                         generator=torch.Generator().manual_seed(seed))
    xv = torch.tensor(xva)
    best, best_state, best_epoch, wait, history = -1.0, None, 0, 0, []
    for epoch in range(1, CONFIG['max_epochs'] + 1):
        model.train(); total = 0.0
        for xb, yb in loader:
            opt.zero_grad(); loss = loss_fn(model(xb), yb); loss.backward(); opt.step()
            total += float(loss.detach()) * len(yb)
        model.eval()
        with torch.no_grad():
            val_scores = torch.sigmoid(model(xv)).numpy()
        auc = roc_auc_score(yva, val_scores)
        history.append({'epoch': epoch, 'train_loss': total / len(ytr), 'val_auc': float(auc)})
        if auc > best + 1e-5:
            best, best_epoch, wait = auc, epoch, 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            wait += 1
            if epoch >= CONFIG['min_epochs'] and wait >= CONFIG['patience']:
                break
    model.load_state_dict(best_state); model.eval()
    with torch.no_grad():
        val_scores = torch.sigmoid(model(xv)).numpy()
    return model, val_scores, {'architecture': arch, 'seed': seed, 'best_epoch': best_epoch,
                               'epochs_run': len(history), 'val_auc': float(best), 'history': history}


def main(feature_set: str, output: Path):
    features = FEATURE_SETS[feature_set]
    torch.set_num_threads(4)
    hashes: dict = {}
    raw = {s: read_cycle(s, hashes) for s in CYCLES}
    cleaned = {s: clean(df, features) for s, df in raw.items()}
    seqns = [set(df.SEQN) for df in cleaned.values()]
    if sum(map(len, seqns)) != len(set().union(*seqns)):
        raise ValueError('SEQN trùng giữa các chu kỳ')
    pool = pd.concat([cleaned[s] for s in TRAIN_CYCLES], ignore_index=True)
    test = cleaned[TEST_CYCLE]
    a, b = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42).split(pool, pool.target, groups=pool.group))
    train, val = pool.iloc[a], pool.iloc[b]
    assert set(train.group).isdisjoint(val.group)

    pre = ColumnTransformer([('num', make_pipeline(SimpleImputer(strategy='median'), StandardScaler()), features)],
                            sparse_threshold=0)
    xtr = pre.fit_transform(train[features]).astype('float32')
    xva, xte = (pre.transform(f[features]).astype('float32') for f in (val, test))
    ytr, yva, yte = (f.target.to_numpy(dtype='float32') for f in (train, val, test))

    baselines = {
        'dummy': DummyClassifier(strategy='prior'),
        'logistic_regression': LogisticRegression(max_iter=2000, random_state=42),
        'hist_gradient_boosting': HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=42),
    }
    val_scores = {}
    for name, est in baselines.items():
        est.fit(xtr, ytr); val_scores[name] = est.predict_proba(xva)[:, 1]

    runs, nets = [], {}
    for arch in ('MLP', 'CNN'):
        for seed in SEEDS:
            model, vs, info = train_net(arch, seed, xtr, ytr, xva, yva)
            key = f'{arch.lower()}_seed_{seed}'
            runs.append(info); nets[key] = model; val_scores[key] = vs
            print(f'{key}: val ROC-AUC {info["val_auc"]:.4f} (epoch {info["best_epoch"]})', flush=True)

    selected = max(nets, key=lambda k: roc_auc_score(yva, val_scores[k]))
    threshold = best_f1_threshold(yva, val_scores[selected])
    validation = {k: scores_at(yva, s, threshold if k == selected else best_f1_threshold(yva, s))
                  for k, s in val_scores.items() if k != 'dummy'}
    validation['dummy'] = {'roc_auc': 0.5, 'pr_auc': float(average_precision_score(yva, val_scores['dummy']))}

    model = nets[selected]
    with torch.no_grad():
        test_scores = torch.sigmoid(model(torch.tensor(xte))).numpy()
    test_metrics = scores_at(yte, test_scores, threshold) | {'roc_auc_bootstrap_95': bootstrap_auc(yte, test_scores)}
    baseline_test = {}
    for name in ('logistic_regression', 'hist_gradient_boosting'):
        s = baselines[name].predict_proba(xte)[:, 1]
        baseline_test[name] = scores_at(yte, s, best_f1_threshold(yva, val_scores[name])) | {
            'roc_auc_bootstrap_95': bootstrap_auc(yte, s)}

    # Đường học (chỉ trên validation): cùng kiến trúc/seed đã chọn, train trên một phần dữ liệu train.
    arch, seed = runs[list(nets).index(selected)]['architecture'], runs[list(nets).index(selected)]['seed']
    curve = []
    for frac in (0.1, 0.25, 0.5, 1.0):
        idx = np.random.default_rng(0).permutation(len(ytr))[:int(len(ytr) * frac)]
        _, vs, _ = train_net(arch, seed, xtr[idx], ytr[idx], xva, yva)
        curve.append({'fraction': frac, 'train_n': int(len(idx)), 'val_roc_auc': float(roc_auc_score(yva, vs))})
        print('learning curve', curve[-1], flush=True)

    output.mkdir(parents=True, exist_ok=True)
    joblib.dump(pre, output / 'preprocessor.joblib')
    torch.save({'architecture': arch, 'input_size': len(features), 'state_dict': model.state_dict()}, output / 'model.pt')
    counts = lambda f: {'n': int(len(f)), 'positive': int(f.target.sum())}
    report = {
        'experiment': f'nhanes{feature_set}_v2', 'created_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'purpose': 'Prediction Agent: phân loại nhãn khảo sát "đã được chẩn đoán tiểu đường" (DIQ010) từ chỉ số đo cùng thời điểm.',
        'features': features, 'cycles': CYCLES, 'train_validation_cycles': TRAIN_CYCLES, 'test_cycle': TEST_CYCLE,
        'per_cycle': {CYCLES[s]: counts(df) for s, df in cleaned.items()},
        'sizes': {'train': counts(train), 'validation': counts(val), 'test': counts(test)},
        'training_config': CONFIG | {'seeds': SEEDS, 'architectures': ['MLP', 'CNN']},
        'selection_rule': 'mô hình học sâu có ROC-AUC validation cao nhất; ngưỡng = F1 lớn nhất trên validation',
        'selected_model': selected, 'architecture': arch, 'selected_threshold': threshold,
        'neural_runs': [{k: v for k, v in r.items() if k != 'history'} for r in runs],
        'validation_metrics': validation, 'test_selected': test_metrics, 'test_baselines': baseline_test,
        'learning_curve_validation': curve, 'source_sha256': hashes,
        'libraries': {'python': platform.python_version(), 'torch': torch.__version__, 'sklearn': sklearn.__version__,
                      'pandas': pd.__version__, 'numpy': np.__version__},
        'limitations': [
            'Nhãn tự khai (DIQ010), dữ liệu cắt ngang: phân loại tình trạng đã được chẩn đoán, không dự báo mắc mới.',
            'Đầu vào gồm glucose và HbA1c — chính là tiêu chí chẩn đoán — nên mô hình dựa nhiều vào hai biến này.',
            'Dữ liệu người Mỹ; chưa kiểm định trên người Việt Nam.',
            'Không hiệu chỉnh chênh lệch phương pháp xét nghiệm glucose giữa các chu kỳ; huyết áp ở 2021–2023 đo bằng máy tự động.',
            'Chu kỳ test 2021–2023 đã được xem một lần ở notebook 09 (với HistGradientBoosting).',
        ],
    }
    (output / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'selected': selected, 'threshold': threshold, 'sizes': report['sizes'],
                      'test': {k: test_metrics[k] for k in ('roc_auc', 'roc_auc_bootstrap_95', 'pr_auc', 'f1', 'recall', 'precision', 'brier')},
                      'baselines': {k: round(v['roc_auc'], 4) for k, v in baseline_test.items()}}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--features', choices=sorted(FEATURE_SETS), required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    main(args.features, args.output or Path(f'artifacts/nhanes{args.features}_v2'))

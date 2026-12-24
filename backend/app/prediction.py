"""Prediction Agent: chạy mô hình học sâu NHANES (ml/train_nhanes_v3.py cho chat, ml/train_nhanes_v2.py cho bản 15 chỉ số).

Bản 4 chỉ số nhận hồ sơ thiếu đường huyết hoặc thiếu HbA1c, và hỏi thêm gradient boosting làm ý kiến thứ hai.
Dùng chung cho /api/predict (trang Đánh giá mô hình) và cho tool `predict` trong luồng chat.
Mô hình và bộ tiền xử lý được nạp MỘT lần rồi giữ trong bộ nhớ; nạp lại khi một trong ba file thay đổi (mtime).
Hợp đồng được kiểm khi nạp: thứ tự đặc trưng, kiến trúc, kích thước đầu vào, ngưỡng hợp lệ — sai thì báo lỗi
(API trả 503) thay vì dự đoán sai.
"""
import json
import math
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

import joblib
import numpy as np
import pandas as pd
import torch

from backend.app import nhanes15

FEATURES4 = ['RIDAGEYR', 'BMXBMI', 'LBXGLU', 'LBXGH']
# kind của API -> (thư mục artifacts, thứ tự đặc trưng mà API cam kết)
MODELS = {
    'nhanes_research': ('nhanes4_v3', FEATURES4),
    'nhanes15_research': ('nhanes15_v2', list(nhanes15.FEATURES)),
}
CASES = ('full', 'no_glucose', 'no_hba1c')   # đủ hai xét nghiệm, thiếu đường huyết, thiếu HbA1c
MEANING = ('Mô phỏng nhãn khảo sát "đã từng được bác sĩ chẩn đoán tiểu đường" trong dữ liệu NHANES Hoa Kỳ '
           '(2005–2018), từ các chỉ số đo cùng thời điểm. Không dự báo bệnh mới, không dùng để sàng lọc hay chẩn đoán.')


@dataclass(frozen=True)
class V3Inputs:
    """Bốn chỉ số đã chuẩn hoá (thiếu thì điền trung vị) và hai cờ thiếu đường huyết / thiếu HbA1c.
    Lưu trong report.json thay cho file joblib, vì chỉ có 12 con số."""
    median: tuple[float, ...]
    mean: tuple[float, ...]
    std: tuple[float, ...]
    size: ClassVar[int] = 6

    @classmethod
    def fit(cls, frame: pd.DataFrame) -> 'V3Inputs':
        return cls(*(tuple(map(float, x)) for x in (frame.median(), frame.mean(), frame.std(ddof=0))))

    def transform(self, frame: pd.DataFrame) -> np.ndarray:
        raw = frame[FEATURES4].to_numpy(dtype='float64')
        missing = np.isnan(raw)
        z = (np.where(missing, self.median, raw) - self.mean) / self.std
        return np.concatenate([z, missing[:, 2:]], axis=1).astype('float32')

    def to_json(self) -> dict:
        return {'median': list(self.median), 'mean': list(self.mean), 'std': list(self.std)}


@dataclass(frozen=True)
class LoadedModel:
    kind: str
    preprocessor: object
    network: torch.nn.Module
    threshold: float
    features: list[str]
    architecture: str
    selected: str
    report: dict
    second: object = None      # gradient boosting, chỉ có ở bản 4 chỉ số

    def label(self) -> str:
        cycles = self.report.get('cycles') or {}
        train = [cycles.get(c, c) for c in self.report.get('train_validation_cycles', [])]
        span = f"{train[0].split('–')[0]}–{train[-1].split('–')[-1]}" if train else ''
        return f"NHANES {len(self.features)} chỉ số, {self.architecture} ({self.selected}, dữ liệu {span})"


_cache: dict[tuple[str, Path], tuple[tuple, LoadedModel]] = {}
_lock = threading.Lock()


def _files(kind: str) -> tuple[str, ...]:
    return ('model.pt', 'report.json', 'second_opinion.joblib' if kind == 'nhanes_research' else 'preprocessor.joblib')


def available(kind: str, root: Path) -> bool:
    directory, _ = MODELS[kind]
    return all((root / directory / f).exists() for f in _files(kind))


def _threshold(value) -> float:
    if not math.isfinite(value := float(value)) or not 0 < value < 1:
        raise ValueError('Invalid selected threshold')
    return value


def load(kind: str, root: Path) -> LoadedModel:
    directory, features = MODELS[kind]
    path = root / directory
    stamp = tuple((path / f).stat().st_mtime_ns for f in _files(kind))
    with _lock:
        cached = _cache.get((kind, path))
        if cached and cached[0] == stamp:
            return cached[1]
        report = json.loads((path / 'report.json').read_text(encoding='utf-8'))
        if report.get('features') != features:
            raise ValueError('Feature order mismatch between report and API contract')
        second = None
        if kind == 'nhanes_research':
            pre = V3Inputs(**{k: tuple(v) for k, v in report['inputs'].items()})
            second = joblib.load(path / 'second_opinion.joblib')
            for case in CASES:
                _threshold(report['thresholds'][case]), _threshold(report['second_opinion_thresholds'][case])
        else:
            pre = joblib.load(path / 'preprocessor.joblib')
        size = pre.size if second is not None else len(features)
        weights = torch.load(path / 'model.pt', map_location='cpu', weights_only=True)
        if weights['architecture'] != report.get('architecture') or weights['input_size'] != size:
            raise ValueError('Model architecture or input size mismatch')
        network = nhanes15.build(weights['architecture'], size)
        network.load_state_dict(weights['state_dict'])
        network.eval()
        model = LoadedModel(kind, pre, network, _threshold(report['selected_threshold']), features,
                            weights['architecture'], report.get('selected_model', ''), report, second)
        _cache[(kind, path)] = (stamp, model)
        return model


def score(kind: str, values: dict[str, float], root: Path) -> dict:
    """Điểm của mạng và nhãn theo ngưỡng; `values` đã được kiểm miền giá trị.

    Bản 4 chỉ số: thiếu LBXGLU hoặc LBXGH thì dùng ngưỡng của tình huống đó; `second` là ý kiến của gradient boosting và
    `agree` cho biết hai mô hình có cùng kết luận không.
    """
    model = load(kind, root)
    frame = pd.DataFrame([values], columns=model.features).astype('float64')
    x = np.asarray(model.preprocessor.transform(frame)).astype('float32')
    with torch.no_grad():
        s = float(torch.sigmoid(model.network(torch.from_numpy(x)))[0])
    case, threshold = 'full', model.threshold
    out = {}
    if model.second is not None:
        missing = [f for f in model.features if f not in values]
        if missing not in ([], ['LBXGLU'], ['LBXGH']):
            raise ValueError('Cần tuổi, BMI và ít nhất một trong hai xét nghiệm')
        case = {'LBXGLU': 'no_glucose', 'LBXGH': 'no_hba1c'}[missing[0]] if missing else 'full'
        threshold = float(model.report['thresholds'][case])
        s2, t2 = float(model.second.predict_proba(frame)[0, 1]), float(model.report['second_opinion_thresholds'][case])
        out = {'second': {'score': s2, 'threshold': t2, 'classification': int(s2 >= t2)}, 'agree': (s >= threshold) == (s2 >= t2)}
    return {'score': s, 'threshold': threshold, 'classification': int(s >= threshold), 'case': case,
            'model_label': model.label(), 'architecture': model.architecture,
            'test_roc_auc': (model.report.get('test_selected') or {}).get('roc_auc'), **out}

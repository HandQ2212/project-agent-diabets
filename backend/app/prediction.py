"""Prediction Agent: chạy mô hình học sâu NHANES v2 (ml/train_nhanes_v2.py).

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

import joblib
import pandas as pd
import torch

from backend.app import nhanes15

FEATURES4 = ['RIDAGEYR', 'BMXBMI', 'LBXGLU', 'LBXGH']
# kind của API -> (thư mục artifacts, thứ tự đặc trưng mà API cam kết)
MODELS = {
    'nhanes_research': ('nhanes4_v2', FEATURES4),
    'nhanes15_research': ('nhanes15_v2', list(nhanes15.FEATURES)),
}
MEANING = ('Mô phỏng nhãn khảo sát "đã từng được bác sĩ chẩn đoán tiểu đường" trong dữ liệu NHANES Hoa Kỳ '
           '(2005–2018), từ các chỉ số đo cùng thời điểm. Không dự báo bệnh mới, không dùng để sàng lọc hay chẩn đoán.')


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

    def label(self) -> str:
        cycles = self.report.get('cycles') or {}
        train = [cycles.get(c, c) for c in self.report.get('train_validation_cycles', [])]
        span = f"{train[0].split('–')[0]}–{train[-1].split('–')[-1]}" if train else ''
        return f"NHANES {len(self.features)} chỉ số, {self.architecture} ({self.selected}, dữ liệu {span})"


_cache: dict[tuple[str, Path], tuple[tuple, LoadedModel]] = {}
_lock = threading.Lock()


def available(kind: str, root: Path) -> bool:
    directory, _ = MODELS[kind]
    return all((root / directory / f).exists() for f in ('model.pt', 'preprocessor.joblib', 'report.json'))


def load(kind: str, root: Path) -> LoadedModel:
    directory, features = MODELS[kind]
    path = root / directory
    stamp = tuple((path / f).stat().st_mtime_ns for f in ('model.pt', 'preprocessor.joblib', 'report.json'))
    with _lock:
        cached = _cache.get((kind, path))
        if cached and cached[0] == stamp:
            return cached[1]
        report = json.loads((path / 'report.json').read_text(encoding='utf-8'))
        if report.get('features') != features:
            raise ValueError('Feature order mismatch between report and API contract')
        threshold = float(report['selected_threshold'])
        if not math.isfinite(threshold) or not 0 < threshold < 1:
            raise ValueError('Invalid selected threshold')
        weights = torch.load(path / 'model.pt', map_location='cpu', weights_only=True)
        if weights['architecture'] != report.get('architecture') or weights['input_size'] != len(features):
            raise ValueError('Model architecture or input size mismatch')
        network = nhanes15.build(weights['architecture'], len(features))
        network.load_state_dict(weights['state_dict'])
        network.eval()
        model = LoadedModel(kind, joblib.load(path / 'preprocessor.joblib'), network, threshold, features,
                            weights['architecture'], report.get('selected_model', ''), report)
        _cache[(kind, path)] = (stamp, model)
        return model


def score(kind: str, values: dict[str, float], root: Path) -> dict:
    """Điểm sigmoid và nhãn theo ngưỡng của mô hình đã chọn; `values` đã được kiểm miền giá trị."""
    model = load(kind, root)
    x = model.preprocessor.transform(pd.DataFrame([values], columns=model.features)).astype('float32')
    with torch.no_grad():
        s = float(torch.sigmoid(model.network(torch.from_numpy(x)))[0])
    return {'score': s, 'threshold': model.threshold, 'classification': int(s >= model.threshold),
            'model_label': model.label(), 'architecture': model.architecture,
            'test_roc_auc': (model.report.get('test_selected') or {}).get('roc_auc')}

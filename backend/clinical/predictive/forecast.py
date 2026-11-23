"""Dự báo đường huyết 30/60 phút từ CGM (Bước 10) — chạy bằng numpy từ artifact JSON, không cần PyTorch.

Artifact: `artifacts/glucose_forecast/<phiên bản>/model.json` do `python -m ml.forecast.train` tạo (LSTM hoặc TCN đã chọn
trên tập val, huấn luyện trên ShanghaiT1DM/T2DM, lấy mẫu 15 phút).

**Chỉ dự báo khi có CGM liên tục** (REBUILD: người không có CGM → chỉ phân tích xu hướng, không giả vờ dự báo):
- các lần đo nguồn `cgm`, đủ `history` điểm cách nhau 15 phút (±3 phút; CGM 5 phút được lấy điểm gần mốc 15 phút);
- lần đo cuối không cũ hơn 20 phút so với "bây giờ";
- giá trị trong miền cảm biến của dữ liệu huấn luyện (39,6–475,2 mg/dL); ngoài miền → từ chối.
Kết quả kèm khoảng dự báo 80% lấy từ phân vị sai số trên tập val (không phải khoảng tin cậy của từng người) và câu
cảnh báo: dự báo không thay cho đo lại bằng máy khi có triệu chứng. Cảnh báo sắp hạ đường huyết dùng ngưỡng báo động
chọn trên val (cao hơn 70 vì mô hình MSE kéo dự báo về trung bình) — nhạy hơn nhưng nhiều báo nhầm, nên chỉ nhắc đo lại.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache

import numpy as np

from backend.clinical.predictive.risk import artifacts_dir

MODEL_NAME = 'glucose_forecast'
MODEL_VERSION = '1.0.0'
STEP = timedelta(minutes=15)
TOLERANCE = timedelta(minutes=3)
MAX_AGE = timedelta(minutes=20)
HYPO = 70.0


class ForecastUnavailable(Exception):
    """Không đủ điều kiện dự báo — `reason` là câu tiếng Việt cho người dùng."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# ---- mạng (numpy) ---------------------------------------------------------------------------------------------------

def _sigmoid(x):
    return 1 / (1 + np.exp(-x))


def _lstm(w: dict, cfg: dict, x: np.ndarray) -> np.ndarray:
    """x: (n, L) → (n, H). Thứ tự cổng của PyTorch: i, f, g, o."""
    h_in = x[:, :, None]
    for layer in range(cfg['layers']):
        wi, wh = w[f'lstm.weight_ih_l{layer}'], w[f'lstm.weight_hh_l{layer}']
        b = w[f'lstm.bias_ih_l{layer}'] + w[f'lstm.bias_hh_l{layer}']
        n, steps, hid = h_in.shape[0], h_in.shape[1], cfg['hidden']
        h, c = np.zeros((n, hid)), np.zeros((n, hid))
        outs = []
        for t in range(steps):
            z = h_in[:, t] @ wi.T + h @ wh.T + b
            i, f, g, o = np.split(z, 4, axis=1)
            c = _sigmoid(f) * c + _sigmoid(i) * np.tanh(g)
            h = _sigmoid(o) * np.tanh(c)
            outs.append(h)
        h_in = np.stack(outs, axis=1)
    return h_in[:, -1] @ w['head.weight'].T + w['head.bias']


def _conv(x: np.ndarray, weight: np.ndarray, bias: np.ndarray, dilation: int) -> np.ndarray:
    """Conv1d nhân quả: x (n, C_in, L), weight (C_out, C_in, k) → (n, C_out, L)."""
    k = weight.shape[2]
    pad = (k - 1) * dilation
    xp = np.pad(x, ((0, 0), (0, 0), (pad, 0)))
    length = x.shape[2]
    out = np.zeros((x.shape[0], weight.shape[0], length)) + bias[None, :, None]
    for j in range(k):
        out += np.einsum('oi,nil->nol', weight[:, :, j], xp[:, :, j * dilation:j * dilation + length])
    return out


def _tcn(w: dict, cfg: dict, x: np.ndarray) -> np.ndarray:
    h = x[:, None, :]
    for b, d in enumerate(cfg['dilations']):
        p = f'blocks.{b}.'
        y = np.maximum(_conv(h, w[p + 'conv1.weight'], w[p + 'conv1.bias'], d), 0)
        y = np.maximum(_conv(y, w[p + 'conv2.weight'], w[p + 'conv2.bias'], d), 0)
        skip = h if p + 'skip.weight' not in w else _conv(h, w[p + 'skip.weight'], w[p + 'skip.bias'], 1)
        h = np.maximum(y + skip, 0)
    return h[:, :, -1] @ w['head.weight'].T + w['head.bias']


@dataclass
class ForecastModel:
    config: dict
    weights: dict
    mean: float
    std: float
    history: int
    horizons_min: list[int]
    intervals: dict            # '30' → [q10, q90] sai số (mg/dL) trên tập val
    hypo_alarm: dict           # '30' → ngưỡng báo động trên giá trị dự báo (chọn trên val, tối đa F2)
    value_range: tuple[float, float]
    version: str
    test_metrics: dict

    def predict_deltas(self, x: np.ndarray) -> np.ndarray:
        """x: (n, history) mg/dL → (n, H) mg/dL cho bước 1..H (15 phút/bước)."""
        z = (x - self.mean) / self.std
        fn = _lstm if self.config['kind'] == 'lstm' else _tcn
        return fn(self.weights, self.config, z) * self.std

    def predict(self, x: np.ndarray) -> np.ndarray:
        x = np.atleast_2d(np.asarray(x, float))
        return x[:, -1:] + self.predict_deltas(x)


@lru_cache(maxsize=2)
def load_model(version: str = MODEL_VERSION) -> ForecastModel:
    path = artifacts_dir() / MODEL_NAME / version / 'model.json'
    m = json.loads(path.read_text(encoding='utf-8'))
    return ForecastModel(config=m['config'], weights={k: np.asarray(v, float) for k, v in m['weights'].items()},
                         mean=m['scaler']['mean'], std=m['scaler']['std'], history=m['history'],
                         horizons_min=m['horizons_min'], intervals=m['intervals'], hypo_alarm=m['hypo_alarm'],
                         value_range=tuple(m['value_range']), version=m['version'], test_metrics=m['test_metrics'])


def available() -> bool:
    try:
        load_model()
        return True
    except (FileNotFoundError, KeyError, json.JSONDecodeError):
        return False


# ---- lấy chuỗi đều 15 phút từ các lần đo -------------------------------------------------------------------------

def regular_series(readings: list[tuple[datetime, float]], history: int, now: datetime) -> list[float]:
    """Lấy `history` điểm đều 15 phút kết thúc ở lần đo cuối. Thiếu điểm nào → ForecastUnavailable."""
    pts = sorted(readings)
    if not pts:
        raise ForecastUnavailable('Chưa có dữ liệu CGM.')
    last_t = pts[-1][0]
    if now - last_t > MAX_AGE:
        raise ForecastUnavailable('Lần đo CGM gần nhất đã cũ hơn 20 phút, nên không dự báo được cho lúc này.')
    times = [t for t, _ in pts]
    out = []
    for k in range(history - 1, -1, -1):
        target = last_t - k * STEP
        i = min(range(len(times)), key=lambda j: abs(times[j] - target))
        if abs(times[i] - target) > TOLERANCE:
            need = history * STEP.seconds // 3600
            raise ForecastUnavailable(f'Cần CGM liên tục {need:g} giờ gần nhất (15 phút một điểm); chuỗi hiện có bị ngắt '
                                      f'quãng, nên không dự báo.')
        out.append(pts[i][1])
    return out


@dataclass
class Forecast:
    at: datetime                       # thời điểm lần đo cuối
    last: float
    points: list[dict]                 # {minutes, value, low, high, hypo_alarm}
    hypo_warning: str | None           # có mốc chạm ngưỡng báo động → câu nhắc đo lại
    model: str
    caution: str


CAUTION = ('Đây là ước tính xu hướng từ mô hình học máy, có sai số (xem khoảng dự báo); không phải chẩn đoán và không thay '
           'cho đo lại bằng máy. Nếu có triệu chứng hạ đường huyết (run, vã mồ hôi, lú lẫn), hãy đo lại và xử trí ngay.')


def forecast(readings: list[tuple[datetime, float]], now: datetime) -> Forecast:
    """readings: (thời điểm, mg/dL) chỉ từ CGM."""
    try:
        model = load_model()
    except FileNotFoundError:
        raise ForecastUnavailable('Chưa có mô hình dự báo trên máy chủ này.') from None
    series = regular_series(readings, model.history, now)
    lo, hi = model.value_range
    if any(not (lo <= v <= hi) or math.isnan(v) for v in series):
        raise ForecastUnavailable('Có giá trị CGM ngoài miền đo của dữ liệu huấn luyện, nên không dự báo.')
    pred = model.predict(np.asarray([series]))[0]
    points = []
    for minutes in model.horizons_min:
        step = minutes // 15 - 1
        q_lo, q_hi = model.intervals[str(minutes)]
        v = float(pred[step])
        alarm = v < model.hypo_alarm[str(minutes)]
        points.append({'minutes': minutes, 'value': round(v), 'low': round(max(v + q_lo, 0)), 'high': round(v + q_hi),
                       'hypo_alarm': alarm})
    at = max(t for t, _ in readings)
    first = next((p for p in points if p['hypo_alarm']), None)
    warning = None
    if first:
        warning = (f'Xu hướng cho thấy đường huyết có thể xuống dưới {HYPO:g} mg/dL trong khoảng {first["minutes"]} phút '
                   f'tới. Cảnh báo này được chỉnh để ít bỏ sót nên hay báo nhầm. Hãy đo lại bằng máy và theo dõi triệu '
                   f'chứng; nếu dưới {HYPO:g} mg/dL, xử trí hạ đường huyết theo hướng dẫn của bác sĩ.')
    return Forecast(at=at, last=series[-1], points=points, hypo_warning=warning,
                    model=f'{MODEL_NAME} {model.version} ({model.config["kind"].upper()})', caution=CAUTION)

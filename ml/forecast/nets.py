"""LSTM và TCN (PyTorch) dự báo trực tiếp nhiều bước.

Cả hai nhận chuỗi CGM đã chuẩn hoá (thống kê của tập train) và dự báo **độ lệch so với giá trị cuối** cho bước 1..H
(dễ học hơn dự báo mức tuyệt đối). Trọng số được xuất sang JSON để backend chạy bằng numpy (`backend/clinical/predictive/
forecast.py`), không cần PyTorch lúc phục vụ.
"""
from __future__ import annotations

import torch
from torch import nn


class LSTMForecaster(nn.Module):
    def __init__(self, horizon: int, hidden: int = 64, layers: int = 2, dropout: float = 0.1):
        super().__init__()
        self.lstm = nn.LSTM(1, hidden, num_layers=layers, batch_first=True, dropout=dropout if layers > 1 else 0)
        self.head = nn.Linear(hidden, horizon)
        self.config = {'kind': 'lstm', 'hidden': hidden, 'layers': layers, 'horizon': horizon}

    def forward(self, x):                       # x: (n, L)
        h, _ = self.lstm(x.unsqueeze(-1))
        return self.head(h[:, -1])


class CausalBlock(nn.Module):
    def __init__(self, ch_in: int, ch: int, kernel: int, dilation: int, dropout: float):
        super().__init__()
        self.pad = (kernel - 1) * dilation
        self.conv1 = nn.Conv1d(ch_in, ch, kernel, dilation=dilation)
        self.conv2 = nn.Conv1d(ch, ch, kernel, dilation=dilation)
        self.drop = nn.Dropout(dropout)
        self.skip = nn.Conv1d(ch_in, ch, 1) if ch_in != ch else None

    def forward(self, x):                       # (n, C, L)
        h = self.drop(torch.relu(self.conv1(nn.functional.pad(x, (self.pad, 0)))))
        h = self.drop(torch.relu(self.conv2(nn.functional.pad(h, (self.pad, 0)))))
        return torch.relu(h + (x if self.skip is None else self.skip(x)))


class TCNForecaster(nn.Module):
    def __init__(self, horizon: int, channels: int = 32, kernel: int = 3, dilations=(1, 2, 4, 8), dropout: float = 0.1):
        super().__init__()
        blocks, ch_in = [], 1
        for d in dilations:
            blocks.append(CausalBlock(ch_in, channels, kernel, d, dropout))
            ch_in = channels
        self.blocks = nn.Sequential(*blocks)
        self.head = nn.Linear(channels, horizon)
        self.config = {'kind': 'tcn', 'channels': channels, 'kernel': kernel, 'dilations': list(dilations),
                       'horizon': horizon}

    def forward(self, x):                       # x: (n, L)
        h = self.blocks(x.unsqueeze(1))
        return self.head(h[:, :, -1])


def build(kind: str, horizon: int, **kw) -> nn.Module:
    return {'lstm': LSTMForecaster, 'tcn': TCNForecaster}[kind](horizon, **kw)


class AsymmetricMSELoss(nn.Module):
    """Hàm mất mát bất đối xứng: phạt nặng hơn khi dự đoán đường huyết cao hơn thực tế ở vùng hạ đường huyết (< 70 mg/dL)."""

    def __init__(self, w_hypo: float = 3.0, threshold: float = 70.0):
        super().__init__()
        self.w_hypo = w_hypo
        self.threshold = threshold

    def forward(self, pred_delta: torch.Tensor, target_delta: torch.Tensor,
                x_last: torch.Tensor, mean: float, std: float) -> torch.Tensor:
        # pred_delta, target_delta: (batch, horizon)
        # x_last: (batch, 1) giá trị thực mg/dL
        pred_abs = x_last + pred_delta * std
        target_abs = x_last + target_delta * std

        diff = pred_delta - target_delta
        sq = diff ** 2

        # Phạt khi đường huyết thật < 70 mà mô hình lại dự đoán cao hơn giá trị thật
        is_hypo = target_abs < self.threshold
        under_estimated_hypo = (pred_abs >= target_abs) & is_hypo

        weights = torch.ones_like(sq)
        weights[under_estimated_hypo] = self.w_hypo
        return (weights * sq).mean()


def export_weights(model: nn.Module) -> dict:
    """Trọng số → danh sách lồng nhau, làm tròn 7 chữ số có nghĩa (float32 có ~7; file nhỏ một nửa)."""
    import numpy as np
    return {k: np.vectorize(lambda v: float(f'{v:.7g}'))(v.detach().cpu().numpy()).tolist()
            for k, v in model.state_dict().items()}

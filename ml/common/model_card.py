"""Model card và ghi artifact.

Mỗi mô hình xuất ra `artifacts/<model>/<version>/`:
  model.json        tham số để backend nạp (không cần thư viện huấn luyện)
  model_card.json   mục đích, đối tượng, dữ liệu, giới hạn, chỉ số chính — Verifier/Composer đọc `intended_use`
  metrics.json      toàn bộ kết quả đánh giá
"""
from __future__ import annotations

import hashlib
import json
import platform
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path


@dataclass
class ModelCard:
    name: str
    version: str
    intended_use: str
    eligible_statuses: list[str]
    out_of_scope: list[str]
    training_data: dict
    outcome: dict
    method: dict
    features: list[dict]
    headline_metrics: dict
    limitations: list[str]
    ethical_considerations: list[str] = field(default_factory=list)
    created: str = field(default_factory=lambda: date.today().isoformat())
    environment: dict = field(default_factory=lambda: {'python': platform.python_version()})


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=float) + '\n', encoding='utf-8')


def write_card(out_dir: Path, card: ModelCard) -> None:
    write_json(out_dir / 'model_card.json', asdict(card))

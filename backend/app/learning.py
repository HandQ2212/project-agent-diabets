"""Learning Agent trong luồng chat: chính sách DQN (ml/rl.py) gợi ý chủ đề nên tìm hiểu tiếp.

Trạng thái của DQN là vector 4 chủ đề (1 = chưa tìm hiểu). Ở đây "đã tìm hiểu" suy từ các câu đã hỏi trong phiên
(bộ nhớ phiên ở trình duyệt gửi lên), nên RL và luật cùng tác động lên Agent: DQN chọn, luật chặn việc gợi ý
lại chủ đề đã học (bất biến giống /api/learning).
"""
import logging
import re
import threading
from pathlib import Path

import numpy as np

from backend.app.tools import _fold

log = logging.getLogger(__name__)
TOPICS = ['Tổng quan về tiểu đường', 'Ăn uống cân bằng', 'Vận động thể chất', 'Theo dõi sức khỏe']  # = ml.rl.TOPICS
SUGGESTED_QUESTIONS = [
    'Đái tháo đường típ 1 và típ 2 khác nhau thế nào?',
    'Người tiểu đường nên ăn tinh bột thế nào?',
    'Người tiểu đường nên vận động bao nhiêu mỗi tuần?',
    'Người tiểu đường cần theo dõi những chỉ số nào?',
]
KEYWORDS = [
    r'la gi|dinh nghia|phan loai|typ|type|trieu chung|chan doan|nguyen nhan|tien dai thao duong|tien tieu duong|nguy co',
    r'\ban\b|an uong|tinh bot|\bcom\b|dia an|chat xo|ruou|\bbia\b|do ngot|trai cay|thuc pham|dinh duong|chi so duong huyet gi',
    r'van dong|\btap\b|the duc|di bo|khang luc|ngoi lau|the thao',
    r'theo doi|tu do|hba1c|bien chung|\bkham\b|cgm|muc tieu|huyet ap|\bthan\b|\bmat\b|ban chan|mo mau|ldl|hdl',
]
_model = None
_lock = threading.Lock()


def topics_in(text: str) -> set[int]:
    q = _fold(text)
    return {i for i, pattern in enumerate(KEYWORDS) if re.search(pattern, q)}


def _policy(path: Path):
    global _model
    with _lock:
        if _model is None:
            from stable_baselines3 import DQN
            _model = DQN.load(path)
        return _model


def suggest(covered: set[int], path: Path) -> tuple[dict | None, str]:
    """(gợi ý | None, dòng trace)."""
    needs = [0 if i in covered else 1 for i in range(len(TOPICS))]
    if not any(needs):
        return None, 'Learning Agent (đã tìm hiểu đủ 4 chủ đề)'
    if not path.exists():
        return None, 'Learning Agent (bỏ qua: chưa có mô hình DQN)'
    try:
        action, _ = _policy(path).predict(np.array(needs, dtype=np.int8), deterministic=True)
        action = int(action)
    except Exception:
        log.warning('DQN policy failed; skipping suggestion', exc_info=True)
        return None, 'Learning Agent (lỗi mô hình DQN, bỏ qua)'
    overridden = needs[action] == 0
    if overridden:
        action = needs.index(1)
    trace = f"Learning Agent (DQN gợi ý: {TOPICS[action]}{', luật chọn chủ đề chưa học' if overridden else ''})"
    return {'topic': TOPICS[action], 'question': SUGGESTED_QUESTIONS[action]}, trace

"""Đếm lượt dùng theo ngày cho trang quản lý. Chỉ có số đếm: không câu hỏi, không chỉ số sức khỏe, không địa chỉ máy.

Mỗi dòng của bảng usage_daily là (ngày, loại kết quả) -> số lượt và tổng thời gian, nên không tách ra được từng người.
Ghi ở luồng nền: MySQL chậm hay tắt cũng không làm chậm câu trả lời. Tắt hẳn bằng USAGE_STATS=false.
"""
import functools
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, text

log = logging.getLogger(__name__)
VN = ZoneInfo('Asia/Ho_Chi_Minh')
_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix='usage')
_BLOCKED = re.compile(r'^Rule Agent \(Blocked: (\w+)\)$')


def outcome(trace: list[str]) -> str:
    """Loại kết quả của một lượt hỏi, suy từ các bước đã chạy."""
    for line in trace:
        if found := _BLOCKED.match(line):
            return f'blocked_{found[1].lower()}'
    if 'Conversation Agent' in trace:
        return 'conversation'
    if 'Response Agent (No source)' in trace or 'Response Agent (Links to unreviewed sources)' in trace:
        return 'no_source'
    return 'answered'


def enabled() -> bool:
    return bool(os.getenv('DATABASE_URL')) and os.getenv('USAGE_STATS', 'true').lower() != 'false'


@functools.lru_cache
def _engine():
    engine = create_engine(os.environ['DATABASE_URL'], pool_pre_ping=True, pool_recycle=1800, connect_args={'connect_timeout': 3})
    with engine.begin() as db:
        db.execute(text('CREATE TABLE IF NOT EXISTS usage_daily (day DATE NOT NULL, kind VARCHAR(40) NOT NULL, '
                        'n INT NOT NULL, total_ms BIGINT NOT NULL, PRIMARY KEY (day, kind))'))
    return engine


def _write(day, kind: str, ms: int) -> None:
    try:
        with _engine().begin() as db:
            db.execute(text('INSERT INTO usage_daily (day, kind, n, total_ms) VALUES (:day, :kind, 1, :ms) '
                            'ON DUPLICATE KEY UPDATE n = n + 1, total_ms = total_ms + :ms'), {'day': day, 'kind': kind, 'ms': ms})
    except Exception:
        log.warning('Could not count usage (MySQL)', exc_info=True)


def record(kind: str, seconds: float = 0.0) -> None:
    if enabled():
        _writer.submit(_write, datetime.now(VN).date(), kind[:40], round(seconds * 1000))


def summary(days: int = 14) -> list[dict]:
    """[{day, kind, n, total_ms}] của `days` ngày gần nhất, kể cả hôm nay."""
    since = datetime.now(VN).date() - timedelta(days=days - 1)
    with _engine().connect() as db:
        rows = db.execute(text('SELECT day, kind, n, total_ms FROM usage_daily WHERE day >= :since ORDER BY day, kind'), {'since': since})
        return [{'day': r.day.isoformat(), 'kind': r.kind, 'n': int(r.n), 'total_ms': int(r.total_ms)} for r in rows]

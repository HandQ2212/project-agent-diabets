"""Thư viện tri thức của trang quản lý: nhận tài liệu, xếp hàng, chạy từng việc, giữ trạng thái.

Mỗi lúc chỉ nạp một tài liệu. Việc nặng (đọc PDF, tạo vector) chạy ở tiến trình con `ml.add_knowledge`; ở đây chỉ đọc
tiến độ nó in ra. Danh sách tài liệu nằm trong library.json nên tắt máy giữa chừng thì lần mở sau chạy tiếp.
Neo4j vẫn là nơi giữ tri thức; library.json chỉ là sổ ghi việc thêm.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import re
import subprocess
import sys
import threading
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)
VN = ZoneInfo('Asia/Ho_Chi_Minh')
EXPORT_TO = 'knowledge/knowledge_graph.cypher'
ACTIVE = ('queued', 'running')


class LibraryError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def source_id(name: str) -> str:
    """Mã ổn định theo tên: thêm lại file cùng tên là thay bản cũ. Phần băm tránh hai tên khác nhau ra cùng một mã."""
    name = unicodedata.normalize('NFC', name)
    plain = unicodedata.normalize('NFD', name.lower().replace('đ', 'd'))
    slug = re.sub(r'[^a-z0-9]+', '-', ''.join(c for c in plain if not unicodedata.combining(c))).strip('-')[:40].strip('-')
    return f"them-{slug or 'tai-lieu'}-{hashlib.sha1(name.encode()).hexdigest()[:6]}"


def title_of(filename: str) -> str:
    stem = re.sub(r'\.pdf$', '', unicodedata.normalize('NFC', filename), flags=re.IGNORECASE)
    title = re.sub(r'[\s_]+', ' ', stem).strip(' .-')
    return title[:160] or 'Tài liệu chưa đặt tên'


def run_command(args: list[str], on_line: Callable[[dict], None]) -> int:
    """Chạy `python -m ...` và chuyển từng dòng JSON cho on_line; dòng khác (log) thì ghi log."""
    with subprocess.Popen([sys.executable, '-m', *args], stdout=subprocess.PIPE, text=True, encoding='utf-8') as child:
        for line in child.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                log.info('%s: %s', args[0], line.rstrip())
                continue
            on_line(event)
    return child.returncode


class Library:
    def __init__(self, folder: Path, *, on_change: Callable[[], None] = lambda: None, runner=run_command,
                 loaded_sha: Callable[[str], str | None] = lambda sha: None, remove: Callable[[str], None] = lambda sid: None,
                 now: Callable[[], datetime] = lambda: datetime.now(VN)):
        self.folder, self._runner, self._on_change, self._now = folder, runner, on_change, now
        self._loaded_sha, self._remove = loaded_sha, remove
        self._file = folder / 'library.json'
        self._lock = threading.RLock()
        self._jobs: queue.Queue[tuple[str, str | None]] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._cypher: dict = {'state': 'idle', 'at': None}
        try:
            self._items: dict[str, dict] = {i['id']: i for i in json.loads(self._file.read_text(encoding='utf-8'))}
        except FileNotFoundError:
            self._items = {}

    # --- đọc

    def items(self) -> list[dict]:
        with self._lock:
            return sorted((dict(i) for i in self._items.values()), key=lambda i: i['added_at'], reverse=True)

    def cypher(self) -> dict:
        with self._lock:
            return dict(self._cypher)

    def path(self, sid: str) -> Path:
        with self._lock:
            if self._items.get(sid, {}).get('kind') != 'pdf':
                raise LibraryError('Không có tài liệu này.', 404)
        return self.folder / f'{sid}.pdf'

    # --- thêm, thử lại, xoá

    def add_pdf(self, filename: str, uploaded: Path, sha256: str, size: int) -> dict:
        """Nhận file đã tải lên đầy đủ (file tạm). Trùng nội dung với tài liệu đã có thì từ chối."""
        sid = source_id(title_of(filename))
        with self._lock:
            same = next((i for i in self._items.values() if i.get('sha256') == sha256 and i['status'] != 'failed'), None)
            title = same['title'] if same else self._loaded_sha(sha256)
            if title:
                raise LibraryError(f'File này đã có trong kho: {title}.', 409)
            self._refuse_if_active(sid)
            uploaded.replace(self.folder / f'{sid}.pdf')
            return self._enqueue({'id': sid, 'kind': 'pdf', 'title': title_of(filename), 'sha256': sha256, 'size': size})

    def add_note(self, title: str, text: str, url: str | None) -> dict:
        sid = source_id(title)
        with self._lock:
            self._refuse_if_active(sid)
            if self._items.get(sid, {}).get('kind') == 'pdf':
                raise LibraryError('Đã có một PDF trùng tên. Hãy đặt tên khác.', 409)
            return self._enqueue({'id': sid, 'kind': 'note', 'title': title, 'text': text, 'url': url, 'size': len(text)})

    def retry(self, sid: str) -> dict:
        with self._lock:
            item = self._require(sid)
            self._refuse_if_active(sid)
            return self._enqueue({k: item[k] for k in ('id', 'kind', 'title', 'sha256', 'size', 'text', 'url') if k in item},
                                 added_at=item['added_at'])

    def delete(self, sid: str) -> None:
        with self._lock:
            self._require(sid)
            self._refuse_if_active(sid)
            self._remove(sid)                       # Neo4j trước: lỗi thì sổ vẫn còn để xoá lại
            (self.folder / f'{sid}.pdf').unlink(missing_ok=True)
            del self._items[sid]
            self._save()
        self.changed()

    def _require(self, sid: str) -> dict:
        if sid not in self._items:
            raise LibraryError('Không có tài liệu này.', 404)
        return self._items[sid]

    def _refuse_if_active(self, sid: str) -> None:
        if self._items.get(sid, {}).get('status') in ACTIVE:
            raise LibraryError('Tài liệu này đang được nạp. Chờ xong rồi làm tiếp.', 409)

    def _enqueue(self, item: dict, added_at: str | None = None) -> dict:
        item |= {'status': 'queued', 'step': None, 'done': 0, 'total': 0, 'error': None, 'result': None,
                 'added_at': added_at or self._now().isoformat(timespec='seconds')}
        self._items[item['id']] = item
        self._save()
        self._jobs.put(('add', item['id']))
        return dict(item)

    def _save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_suffix('.tmp')
        tmp.write_text(json.dumps(list(self._items.values()), ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(self._file)

    def changed(self) -> None:
        """Kho vừa đổi: xoá cache của API và xuất lại file Cypher (một lần, kể cả khi vừa thêm nhiều file)."""
        self._on_change()
        with self._lock:
            self._cypher = {'state': 'waiting', 'at': self._cypher['at']}
        self._jobs.put(('export', None))

    # --- luồng nền

    def start(self) -> None:
        if self._thread:
            return
        with self._lock:
            waiting = [i for i in self._items.values() if i['status'] in ACTIVE]
            for item in sorted(waiting, key=lambda i: i['added_at']):     # lần trước tắt giữa chừng: chạy lại từ đầu
                item.update(status='queued', step=None, done=0, total=0)
                self._jobs.put(('add', item['id']))
        self._thread = threading.Thread(target=self._loop, name='library', daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while True:
            job = self._jobs.get()
            try:
                self.run_job(*job)
            except Exception:
                log.exception('Library job %s failed', job)

    def run_pending(self) -> None:
        """Chạy hết hàng đợi ngay tại chỗ (dùng trong kiểm thử)."""
        while not self._jobs.empty():
            self.run_job(*self._jobs.get())

    def run_job(self, kind: str, sid: str | None) -> None:
        self._export() if kind == 'export' else self._add(sid)

    def _add(self, sid: str) -> None:
        with self._lock:
            item = self._items.get(sid)
            if not item or item['status'] != 'queued':
                return
            item['status'] = 'running'
            self._save()
            spec = {k: item.get(k) for k in ('kind', 'id', 'title', 'text', 'url')} | {
                'path': str(self.folder / f'{sid}.pdf'), 'date': item['added_at'][:10]}
        outcome: dict = {}

        def progress(event: dict) -> None:
            if 'step' in event:
                with self._lock:
                    item.update(step=event['step'], done=event['done'], total=event['total'])
            else:
                outcome.update(event)
        try:
            self._runner(['ml.add_knowledge', json.dumps(spec, ensure_ascii=False)], progress)
        except OSError:
            log.exception('Could not start ml.add_knowledge')
        with self._lock:
            if 'result' in outcome:
                item.update(status='done', result=outcome['result'], error=None)
            else:
                item.update(status='failed', retry=outcome.get('retry', True),
                            error=outcome.get('error', 'Tiến trình nạp dừng giữa chừng. Bấm Thử lại.'))
            self._save()
        log.info('Library: %s -> %s', sid, item['status'])
        if item['status'] == 'done':
            self.changed()

    def _export(self) -> None:
        if any(kind == 'export' for kind, _ in list(self._jobs.queue)):
            return                                  # còn lần xuất khác ở sau: để lần cuối làm
        with self._lock:
            self._cypher['state'] = 'running'
        try:
            ok = self._runner(['ml.export_graph', '--out', EXPORT_TO], lambda event: None) == 0
        except OSError:
            log.exception('Could not start ml.export_graph')
            ok = False
        with self._lock:
            self._cypher = {'state': 'done' if ok else 'failed',
                            'at': self._now().isoformat(timespec='seconds') if ok else self._cypher['at']}


def library_folder() -> Path:
    return Path(os.getenv('LIBRARY_DIR', 'data/raw/them'))

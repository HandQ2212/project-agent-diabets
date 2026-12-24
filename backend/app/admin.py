"""API của trang quản lý (/api/admin/*). Mọi đường dẫn trừ đăng nhập đều cần phiên hợp lệ.

- Mật khẩu ở biến ADMIN_PASSWORD; để trống thì trang quản lý bị khoá, không có mật khẩu mặc định.
- Phiên là cookie HttpOnly, SameSite=Strict, ký HMAC bằng khoá suy từ mật khẩu: đổi mật khẩu là mọi phiên cũ hết hạn.
- Trang người dùng không chuyển tiếp /api/admin (frontend/nginx.user.conf), nên từ đó không gọi được.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import run_in_threadpool

from backend.app import history, knowledge_admin as kb
from backend.app.library import EXPORT_TO, Library, LibraryError

log = logging.getLogger(__name__)
COOKIE = 'quan_ly'
SESSION_S = 12 * 3600
MAX_PDF_BYTES = 50 * 1024 * 1024
MAX_FAILED, FAILED_WINDOW_S = 5, 60


# --- đăng nhập

def _password() -> str:
    return os.getenv('ADMIN_PASSWORD', '').strip()


def _sign(expires: int, password: str) -> str:
    key = hashlib.sha256(b'project-diabetes/quan-ly/' + password.encode()).digest()
    return hmac.new(key, str(expires).encode(), hashlib.sha256).hexdigest()


def make_session(password: str, now: float | None = None) -> str:
    expires = int(now or time.time()) + SESSION_S
    return f'{expires}.{_sign(expires, password)}'


def valid_session(token: str | None, now: float | None = None) -> bool:
    password = _password()
    expires, _, signature = (token or '').partition('.')
    return bool(password and expires.isascii() and expires.isdigit() and hmac.compare_digest(signature.encode(), _sign(int(expires), password).encode())
                and int(expires) > (now or time.time()))


def same_origin(request: Request) -> None:
    """Chặn trang khác (kể cả trang người dùng ở cổng bên cạnh) gửi lệnh ghi bằng phiên của người quản lý."""
    origin = request.headers.get('origin')
    if origin and urlsplit(origin).netloc != request.headers.get('host'):
        raise HTTPException(403, 'Yêu cầu không đến từ trang quản lý.')


def require_session(request: Request) -> None:
    if not valid_session(request.cookies.get(COOKIE)):
        raise HTTPException(401, 'Phiên đăng nhập đã hết. Hãy đăng nhập lại.')
    if request.method != 'GET':
        same_origin(request)


class Login(BaseModel):
    password: str = Field(max_length=200)


def _strip(value):
    return value.strip() or None if isinstance(value, str) else value


def _web_address(value: str | None) -> str | None:
    if value and not value.startswith(('https://', 'http://')):
        raise ValueError('Địa chỉ nguồn phải bắt đầu bằng http:// hoặc https://')
    return value


class Note(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    text: str = Field(min_length=40, max_length=3000)
    url: str | None = Field(default=None, max_length=500)

    _tidy = field_validator('title', 'text', 'url', mode='before')(_strip)
    _url = field_validator('url')(_web_address)


class Enabled(BaseModel):
    enabled: bool


class Entity(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    kind: str
    aliases: list[str] = Field(default_factory=list, max_length=12)

    @field_validator('aliases')
    @classmethod
    def tidy(cls, value):
        return [a.strip()[:80] for a in value if a.strip()]


class Relation(BaseModel):
    start: str
    type: str
    end: str
    threshold: str | None = Field(default=None, max_length=160)
    note: str | None = Field(default=None, max_length=300)
    url: str | None = Field(default=None, max_length=500)

    _tidy = field_validator('threshold', 'note', 'url', mode='before')(_strip)
    _url = field_validator('url')(_web_address)


_failed: list[float] = []


def build_router(library: Library) -> APIRouter:
    public = APIRouter(prefix='/api/admin')
    router = APIRouter(dependencies=[Depends(require_session)])

    def guarded(call, *args):
        """Đổi lỗi nghiệp vụ và lỗi dịch vụ thành thông báo người quản lý hiểu được."""
        try:
            return call(*args)
        except LibraryError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        except (httpx.HTTPError, DriverError, Neo4jError) as exc:
            log.warning('Admin request failed', exc_info=True)
            raise HTTPException(503, kb.SERVICES_DOWN) from exc

    def changed(result=None):
        library.changed()
        return result or {'ok': True}

    @public.get('/session')
    def session(request: Request):
        return {'configured': bool(_password()), 'signed_in': valid_session(request.cookies.get(COOKIE))}

    @public.post('/login')
    def login(body: Login, request: Request, response: Response):
        same_origin(request)
        password = _password()
        if not password:
            raise HTTPException(503, 'Chưa đặt ADMIN_PASSWORD trong file .env nên trang quản lý đang khoá.')
        now = time.monotonic()
        _failed[:] = [t for t in _failed if t > now - FAILED_WINDOW_S]
        if len(_failed) >= MAX_FAILED:
            raise HTTPException(429, 'Sai mật khẩu nhiều lần. Hãy chờ một phút rồi thử lại.')
        if not hmac.compare_digest(body.password.encode(), password.encode()):
            _failed.append(now)
            raise HTTPException(401, 'Mật khẩu không đúng.')
        _failed.clear()
        response.set_cookie(COOKIE, make_session(password), max_age=SESSION_S, httponly=True, samesite='strict', path='/api/admin',
                            secure=request.headers.get('x-forwarded-proto') == 'https')
        return {'ok': True}

    @public.post('/logout')
    def logout(response: Response):
        response.delete_cookie(COOKIE, path='/api/admin')
        return {'ok': True}

    # --- tri thức

    @router.get('/knowledge')
    def knowledge():
        """Danh sách tài liệu đã thêm kèm tiến độ. Trang quản lý hỏi lại mỗi giây khi đang nạp."""
        state, core, online = {}, [], True
        try:
            state, core = kb.added_state(), kb.core_documents()
        except (DriverError, Neo4jError):
            online = False
        items = []
        for item in library.items():
            item.pop('text', None)
            stored = state.get(item['id'])
            items.append(item | {'stored': stored['chunks'] if stored else 0, 'enabled': stored['enabled'] if stored else True})
        return {'online': online, 'items': items, 'core': core, 'cypher': library.cypher()}

    @router.post('/pdf', status_code=202)
    async def add_pdf(request: Request, name: str):
        """Thân yêu cầu là chính file PDF. Ghi ra file tạm từng khúc nên file lớn không chiếm bộ nhớ."""
        library.folder.mkdir(parents=True, exist_ok=True)
        digest, size = hashlib.sha256(), 0
        with tempfile.NamedTemporaryFile(dir=library.folder, suffix='.part', delete=False) as tmp:
            path = Path(tmp.name)
            try:
                async for chunk in request.stream():
                    if size == 0 and chunk and not chunk.startswith(b'%PDF'):
                        raise HTTPException(415, 'File này không phải PDF.')
                    size += len(chunk)
                    if size > MAX_PDF_BYTES:
                        raise HTTPException(413, 'File lớn hơn 50 MB.')
                    digest.update(chunk)
                    tmp.write(chunk)
                if not size:
                    raise HTTPException(400, 'File trống.')
                tmp.flush()
                return await run_in_threadpool(guarded, library.add_pdf, name, path, digest.hexdigest(), size)
            finally:
                path.unlink(missing_ok=True)

    @router.post('/note', status_code=202)
    def add_note(note: Note):
        return guarded(library.add_note, note.title, note.text, note.url)

    @router.get('/knowledge/{sid}/chunks')
    def chunks(sid: str):
        return guarded(kb.chunks, sid)

    @router.post('/knowledge/{sid}/retry', status_code=202)
    def retry(sid: str):
        return guarded(library.retry, sid)

    @router.post('/knowledge/{sid}/enabled')
    def set_enabled(sid: str, body: Enabled):
        guarded(kb.set_enabled, sid, body.enabled)
        return changed()

    @router.delete('/knowledge/{sid}')
    def delete(sid: str):
        guarded(library.delete, sid)
        return {'ok': True}

    @router.get('/pdf/{sid}')
    def open_pdf(sid: str):
        path = guarded(library.path, sid)
        if not path.exists():
            raise HTTPException(404, 'File gốc không còn trên máy.')
        return FileResponse(path, media_type='application/pdf', content_disposition_type='inline', filename=f'{sid}.pdf')

    @router.get('/cypher')
    def cypher():
        path = Path(EXPORT_TO)
        if not path.exists():
            raise HTTPException(404, 'Chưa có file Cypher.')
        return FileResponse(path, media_type='text/plain; charset=utf-8', filename=path.name)

    # --- thử tìm, đồ thị, thống kê

    @router.get('/probe')
    def probe(q: str):
        if not 2 <= len(q.strip()) <= 500:
            raise HTTPException(400, 'Câu hỏi cần từ 2 đến 500 ký tự.')
        return guarded(kb.probe, q.strip())

    @router.get('/graph')
    def graph():
        return guarded(kb.graph)

    @router.post('/graph/entities', status_code=201)
    def add_entity(entity: Entity):
        return changed(guarded(kb.add_entity, entity.name.strip(), entity.kind, entity.aliases))

    @router.delete('/graph/entities/{eid}')
    def delete_entity(eid: str):
        guarded(kb.delete_entity, eid)
        return changed()

    @router.post('/graph/relations', status_code=201)
    def add_relation(r: Relation):
        guarded(kb.add_relation, r.start, r.type, r.end, r.threshold, r.note, r.url)
        return changed()

    @router.delete('/graph/relations')
    def delete_relation(start: str, type: str, end: str):
        guarded(kb.delete_relation, start, type, end)
        return changed()

    @router.get('/usage')
    def usage():
        if not history.enabled():
            return {'enabled': False, 'rows': []}
        try:
            return {'enabled': True, 'rows': history.summary()}
        except Exception as exc:
            log.warning('Usage statistics unavailable', exc_info=True)
            raise HTTPException(503, 'Không đọc được thống kê vì MySQL chưa chạy.') from exc

    public.include_router(router)
    return public

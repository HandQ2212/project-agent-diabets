"""FastAPI app: hạ tầng web (CORS, security headers, rate limit, stream NDJSON). Không chứa logic AI."""
import json
import logging
import time
from typing import Iterator

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import iterate_in_threadpool

from backend.app.engine import ChatEngine, ChatTurn, get_engine
from backend.app.limiter import limiter
from backend.app.patients import router as patients_router
from backend.app.risk import router as risk_router

log = logging.getLogger(__name__)

DISCLAIMER = 'Hệ thống hỗ trợ thông tin, không phải bác sĩ và không thay thế tư vấn của nhân viên y tế.'
STREAM_ERROR_MESSAGE = 'Không thể hoàn tất câu trả lời. Vui lòng thử lại sau.'

app = FastAPI(title='DCIS — Diabetes Clinical Intelligence System', version='0.1.0')

app.add_middleware(
    CORSMiddleware,
    allow_origins=['http://localhost:5173', 'http://localhost:8080', 'https://diabetes.handq2212.site'],
    allow_origin_regex=r'https?://(localhost|127\.0\.0\.1|.*\.handq2212\.site)(:[0-9]+)?',
    allow_credentials=True,
    allow_methods=['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'],
    allow_headers=['*'],
)


@app.middleware('http')
async def add_security_headers(request: Request, call_next):
    if request.url.path.startswith('/api/'):
        try:
            limiter.check(request)
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={'detail': exc.detail},
                                headers={'Retry-After': str(limiter.window_seconds)})
    start = time.time()
    response: Response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-Process-Time'] = f'{time.time() - start:.4f}s'
    return response


class ChatMessage(BaseModel):
    role: str = Field(pattern='^(user|assistant)$')
    content: str = Field(min_length=1, max_length=1500)


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1500)
    history: list[ChatMessage] = Field(default_factory=list, max_length=10)
    session_id: str | None = Field(default=None, max_length=64)
    patient_id: str | None = Field(default=None, max_length=64)    # hồ sơ (Bước 9) — chỉ dùng khi có đồng ý

    @field_validator('question')
    @classmethod
    def no_blank(cls, value: str):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError('Câu hỏi không được để trống.')
        return cleaned

    def to_turn(self) -> ChatTurn:
        return ChatTurn(self.question, [m.model_dump() for m in self.history], self.session_id, self.patient_id)


app.include_router(patients_router)
app.include_router(risk_router)


@app.get('/api/health')
def health(engine: ChatEngine = Depends(get_engine)):
    return {'status': 'ok', 'engine': {'name': engine.name, 'ready': engine.ready()}}


@app.post('/api/chat/stream')
def chat_stream(req: ChatRequest, engine: ChatEngine = Depends(get_engine)):
    """Stream NDJSON: sự kiện của engine, rồi `done` (kèm disclaimer) hoặc đúng một `error`."""
    return StreamingResponse(_closing(stream_events(engine, req.to_turn())), media_type='application/x-ndjson',
                             headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


def _line(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + '\n'


def stream_events(engine: ChatEngine, turn: ChatTurn) -> Iterator[str]:
    try:
        for event in engine.stream(turn):
            payload = event.payload()
            if event.type == 'done':
                payload['disclaimer'] = DISCLAIMER
            yield _line(payload)
            if event.type == 'done':
                return
        raise RuntimeError(f'Engine {engine.name!r} kết thúc mà không gửi done')
    except Exception:
        log.exception('Chat engine error')
        yield _line({'type': 'error', 'message': STREAM_ERROR_MESSAGE})


async def _closing(lines: Iterator[str]):
    """Phát generator đồng bộ qua threadpool và luôn đóng nó khi client ngắt (để engine giải phóng kết nối)."""
    try:
        async for line in iterate_in_threadpool(lines):
            yield line
    finally:
        lines.close()

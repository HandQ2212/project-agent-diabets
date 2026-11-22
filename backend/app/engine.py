"""Điểm cắm phần AI: mọi bộ não (Orchestrator, agent, RAG...) chỉ cần cài `ChatEngine`.

Web/API không biết gì về LLM. Engine nhận một `ChatTurn` và sinh ra các `EngineEvent`; `main.py` chuyển
chúng thành dòng NDJSON gửi cho frontend. Đổi engine = đổi một dòng trong `get_engine()`.

Các loại sự kiện (giao thức stream v1 — xem REBUILD.md):
- delta      : một mẩu văn bản câu trả lời (0..n lần)
- clarify    : danh sách câu hỏi gợi ý để người dùng trả lời nhanh (Clinical Interview)
- emergency  : thông điệp cấp cứu — UI hiện banner nổi bật (Safety Gate)
- done       : kết thúc lượt, kèm trace (các bước đã chạy) — luôn là sự kiện cuối khi thành công
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterator, Literal, Protocol

EventType = Literal['delta', 'clarify', 'emergency', 'done']


@dataclass(frozen=True)
class EngineEvent:
    type: EventType
    text: str | None = None
    questions: list[str] | None = None
    trace: list[str] | None = None

    def payload(self) -> dict:
        data: dict = {'type': self.type}
        if self.text is not None:
            data['text'] = self.text
        if self.questions is not None:
            data['questions'] = self.questions
        if self.trace is not None:
            data['trace'] = self.trace
        return data


@dataclass(frozen=True)
class ChatTurn:
    """Đầu vào của một lượt hội thoại. `session_id` dành cho Working Memory/Patient Memory sau này."""
    question: str
    history: list[dict] = field(default_factory=list)
    session_id: str | None = None
    patient_id: str | None = None          # Patient Memory (Bước 9): hồ sơ được dùng khi người dùng đồng ý


class ChatEngine(Protocol):
    name: str

    def stream(self, turn: ChatTurn) -> Iterator[EngineEvent]:
        """Sinh sự kiện cho một lượt; phải kết thúc bằng đúng một `done`. Ném exception khi lỗi."""
        ...

    def ready(self) -> bool:
        """Engine đã sẵn sàng phục vụ chưa (model đã tải, DB kết nối được...)."""
        ...


class PlaceholderEngine:
    """Engine tạm khi phần AI chưa được xây: trả lời cố định để kiểm tra giao diện và giao thức stream."""
    name = 'placeholder'

    def ready(self) -> bool:
        return True

    def stream(self, turn: ChatTurn) -> Iterator[EngineEvent]:
        yield EngineEvent('delta', text='Phần AI của hệ thống đang được xây dựng lại. ')
        yield EngineEvent('delta', text=f'Mình đã nhận câu hỏi ({len(turn.question)} ký tự) nhưng chưa thể trả lời.')
        yield EngineEvent('done', trace=['PlaceholderEngine'])


@lru_cache(maxsize=1)
def get_engine() -> ChatEngine:
    """Safety Gate (luật) bọc ngoài cùng ClinicalEngine (LangGraph). `DCIS_ENGINE=placeholder` để chạy engine giả."""
    import os

    from backend.clinical.safety.gate import SafetyGateEngine   # import muộn: các module này phụ thuộc engine.py
    if os.getenv('DCIS_ENGINE') == 'placeholder':
        return SafetyGateEngine(PlaceholderEngine())
    from backend.clinical.graph import ClinicalEngine, conversation_context
    return SafetyGateEngine(ClinicalEngine(), context_provider=conversation_context)

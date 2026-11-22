"""SafetyGateEngine: bọc mọi `ChatEngine`, chạy triage TRƯỚC engine bên trong.

| Kết quả triage | Hành vi |
|---|---|
| emergency (tình trạng hiện tại) | `emergency` (banner) + hướng dẫn + câu hỏi + nút trả lời → `done`. **Không gọi engine bên trong.** |
| chỉ có `possible` emergency (câu hỏi chung, sự kiện đã qua) | banner có điều kiện ("Nếu bạn hoặc người bên cạnh đang…"), rồi engine trả lời |
| urgent | đoạn "Cần xử lý ngay" ở ĐẦU câu trả lời, rồi engine trả lời |
| assessment_needed / routine | chỉ ghi trace; engine trả lời |

`context_provider(turn)` (tùy chọn) trả hồ sơ suy ra từ hội thoại và các lần đo glucose từ lượt TRƯỚC — để câu trả lời
ngắn như "Đơn vị là mmol/L" hoặc "Có buồn nôn" được đánh giá cùng chỉ số đã nói trước đó.

Văn bản thuần (giao diện hiển thị pre-wrap, không render markdown). Trace luôn có phiên bản luật và id luật khớp (audit).
"""
from __future__ import annotations

from typing import Callable, Iterator

from backend.app.engine import ChatEngine, ChatTurn, EngineEvent
from backend.clinical.safety.extract import GlucoseReading
from backend.clinical.safety.triage import TriageEngine, TriageResult, get_triage_engine
from backend.clinical.state import PatientContext

ContextProvider = Callable[[ChatTurn], tuple[PatientContext | None, list[GlucoseReading]]]


def emergency_banner(result: TriageResult, number: str) -> str:
    text = result.hits[0].rule.banner or ''
    return text if number in text else f'{text} Gọi {number} nếu cần hỗ trợ khẩn cấp.'.strip()


def questions_text(questions: list[str]) -> str:
    return ('\n\nCho mình hỏi thêm: ' + ' '.join(questions)) if questions else ''


def emergency_body(result: TriageResult) -> str:
    rules = [h.rule for h in result.hits if h.rule.level == 'emergency']
    lines = ['Dấu hiệu nguy hiểm: ' + '; '.join(r.title for r in rules) + '.', '']
    seen: set[str] = set()
    for r in rules[:3]:      # tối đa 3 lời khuyên: luật cụ thể đứng trước trong file
        if r.advice not in seen:
            seen.add(r.advice)
            lines.append(f'• {r.advice}')
    lines += ['', 'Mình là trợ lý AI, không thay thế nhân viên y tế. Khi đã an toàn, bạn có thể hỏi tiếp.']
    return '\n'.join(lines) + questions_text(result.questions)


def conditional_banner(result: TriageResult, number: str) -> str:
    rules = [h.rule for h in result.possible if h.rule.level == 'emergency']
    titles = '; '.join(dict.fromkeys(r.title.lower() for r in rules))
    return (f'Nếu bạn hoặc người bên cạnh ĐANG có: {titles} — hãy gọi {number} hoặc đến cơ sở cấp cứu gần nhất ngay, '
            'đừng chờ câu trả lời.')


def urgent_preface(result: TriageResult) -> str:
    advice = list(dict.fromkeys(h.rule.advice for h in result.hits if h.rule.level == 'urgent'))
    return 'Cần xử lý ngay: ' + ' '.join(advice) + questions_text(result.questions) + '\n\n'


class SafetyGateEngine:
    """Engine ngoài cùng: Safety Gate có quyền dừng luồng (01_AGENT_DCIS §7)."""

    def __init__(self, inner: ChatEngine, triage: TriageEngine | None = None,
                 context_provider: ContextProvider | None = None):
        self.inner = inner
        self.triage = triage or get_triage_engine()
        self.context_provider = context_provider
        self.name = inner.name

    def ready(self) -> bool:
        return self.inner.ready()

    def assess(self, turn: ChatTurn) -> TriageResult:
        context, carried = self.context_provider(turn) if self.context_provider else (None, [])
        return self.triage.assess(turn.question, context, carried)

    def stream(self, turn: ChatTurn) -> Iterator[EngineEvent]:
        result = self.assess(turn)
        number = self.triage.emergency_number
        trace = [f'SafetyGate {result.rule_version}: {result.level}'
                 + (f' [{", ".join(result.red_flags)}]' if result.red_flags else '')
                 + (f' (có điều kiện: {", ".join(h.rule.id for h in result.possible)})' if result.possible else '')]

        if result.stop_flow:
            yield EngineEvent('emergency', text=emergency_banner(result, number))
            yield EngineEvent('delta', text=emergency_body(result))
            if result.replies:
                yield EngineEvent('clarify', questions=result.replies)
            yield EngineEvent('done', trace=trace + ['Dừng luồng: không chuyển cho engine trả lời'])
            return

        if result.possible_emergency:
            yield EngineEvent('emergency', text=conditional_banner(result, number))
        if result.level == 'urgent':
            yield EngineEvent('delta', text=urgent_preface(result))

        pending = list(result.replies) if result.level == 'urgent' else []
        for ev in self.inner.stream(turn):
            if ev.type == 'clarify':
                pending = list(dict.fromkeys([*pending, *(ev.questions or [])]))
                continue
            if ev.type == 'done':
                if pending:
                    yield EngineEvent('clarify', questions=pending[:4])
                yield EngineEvent('done', trace=trace + list(ev.trace or []))
                return
            yield ev

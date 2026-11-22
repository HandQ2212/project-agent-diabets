"""SafetyGateEngine (văn bản thuần — giao diện hiển thị pre-wrap, không render markdown): bọc mọi `ChatEngine`, chạy triage TRƯỚC engine bên trong.

| Kết quả triage | Hành vi |
|---|---|
| emergency (tình trạng hiện tại) | phát `emergency` (banner) + hướng dẫn xử lý + `clarify` → `done`. **Không gọi engine bên trong.** |
| chỉ có `possible` emergency (câu hỏi chung, sự kiện đã qua) | banner có điều kiện ("Nếu bạn hoặc người bên cạnh đang…"), rồi engine trả lời bình thường |
| urgent | đoạn hướng dẫn xử lý ngay đứng ĐẦU câu trả lời, rồi engine trả lời |
| assessment_needed / routine | chỉ ghi trace; engine trả lời |

Trace luôn có phiên bản luật và id luật khớp (audit).
"""
from __future__ import annotations

from typing import Iterator

from backend.app.engine import ChatEngine, ChatTurn, EngineEvent
from backend.clinical.safety.triage import TriageEngine, TriageResult, get_triage_engine


def emergency_banner(result: TriageResult, number: str) -> str:
    top = result.hits[0].rule
    text = top.banner or ''
    return text if number in text else f'{text} Gọi {number} nếu cần hỗ trợ khẩn cấp.'.strip()


def emergency_body(result: TriageResult) -> str:
    rules = [h.rule for h in result.hits if h.rule.level == 'emergency']
    lines = ['Dấu hiệu nguy hiểm: ' + '; '.join(r.title for r in rules) + '.', '']
    seen: set[str] = set()
    for r in rules[:3]:      # tối đa 3 lời khuyên: luật cụ thể đứng trước trong file
        if r.advice not in seen:
            seen.add(r.advice)
            lines.append(f'• {r.advice}')
    lines += ['', 'Mình là trợ lý AI, không thay thế nhân viên y tế. Khi đã an toàn, bạn có thể hỏi tiếp.']
    return '\n'.join(lines)


def conditional_banner(result: TriageResult, number: str) -> str:
    rules = [h.rule for h in result.possible if h.rule.level == 'emergency']
    titles = '; '.join(dict.fromkeys(r.title.lower() for r in rules))
    return (f'Nếu bạn hoặc người bên cạnh ĐANG có: {titles} — hãy gọi {number} hoặc đến cơ sở cấp cứu gần nhất ngay, '
            'đừng chờ câu trả lời.')


def urgent_preface(result: TriageResult) -> str:
    rules = [h.rule for h in result.hits if h.rule.level == 'urgent']
    advice = list(dict.fromkeys(r.advice for r in rules))
    return 'Cần xử lý ngay: ' + ' '.join(advice) + '\n\n'


class SafetyGateEngine:
    """Engine ngoài cùng: Safety Gate có quyền dừng luồng (01_AGENT_DCIS §7)."""

    def __init__(self, inner: ChatEngine, triage: TriageEngine | None = None):
        self.inner = inner
        self.triage = triage or get_triage_engine()
        self.name = inner.name

    def ready(self) -> bool:
        return self.inner.ready()

    def stream(self, turn: ChatTurn) -> Iterator[EngineEvent]:
        result = self.triage.assess(turn.question)
        number = self.triage.emergency_number
        trace = [f'SafetyGate {result.rule_version}: {result.level}'
                 + (f' [{", ".join(result.red_flags)}]' if result.red_flags else '')
                 + (f' (có điều kiện: {", ".join(h.rule.id for h in result.possible)})' if result.possible else '')]

        if result.stop_flow:
            yield EngineEvent('emergency', text=emergency_banner(result, number))
            yield EngineEvent('delta', text=emergency_body(result))
            if result.questions:
                yield EngineEvent('clarify', questions=result.questions)
            yield EngineEvent('done', trace=trace + ['Dừng luồng: không chuyển cho engine trả lời'])
            return

        if result.possible_emergency:
            yield EngineEvent('emergency', text=conditional_banner(result, number))
        if result.level == 'urgent':
            yield EngineEvent('delta', text=urgent_preface(result))

        pending_questions = list(result.questions) if result.level == 'urgent' else []
        for ev in self.inner.stream(turn):
            if ev.type == 'clarify':
                pending_questions = list(dict.fromkeys([*pending_questions, *(ev.questions or [])]))
                continue
            if ev.type == 'done':
                if pending_questions:
                    yield EngineEvent('clarify', questions=pending_questions[:4])
                yield EngineEvent('done', trace=trace + list(ev.trace or []))
                return
            yield ev

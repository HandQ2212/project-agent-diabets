"""SafetyGateEngine: dừng luồng khi cấp cứu, cảnh báo có điều kiện, chèn hướng dẫn khẩn, gộp câu hỏi, trace."""
import json

from fastapi.testclient import TestClient

from backend.app.engine import ChatTurn, EngineEvent, get_engine
from backend.app.limiter import limiter
from backend.app.main import app
from backend.clinical.safety.gate import SafetyGateEngine


class Inner:
    name = 'inner'

    def __init__(self, extra=()):
        self.calls = 0
        self.extra = list(extra)

    def ready(self):
        return True

    def stream(self, turn):
        self.calls += 1
        yield EngineEvent('delta', text='trả lời')
        yield from self.extra
        yield EngineEvent('done', trace=['Inner'])


def events(engine, q):
    return [e.payload() for e in engine.stream(ChatTurn(question=q))]


def test_emergency_stops_flow_without_calling_inner():
    inner = Inner()
    ev = events(SafetyGateEngine(inner), 'Mẹ tôi đường huyết 2.5 mmol/L, gọi không tỉnh')
    assert inner.calls == 0
    assert ev[0]['type'] == 'emergency' and '115' in ev[0]['text']
    assert ev[1]['type'] == 'delta' and 'không cho ăn uống' in ev[1]['text'].lower()
    assert ev[-1]['type'] == 'done' and 'emergency' in ev[-1]['trace'][0] and 'E-HYPO-L3' in ev[-1]['trace'][0]
    assert [e['type'] for e in ev].count('done') == 1


def test_ambiguous_unit_emergency_asks_for_unit():
    ev = events(SafetyGateEngine(Inner()), 'đường huyết 45')
    assert ev[0]['type'] == 'emergency'
    assert 'mg/dL hay mmol/L' in ev[1]['text']                       # câu hỏi nằm trong lời nhắn
    assert {'type': 'clarify', 'questions': ['Đơn vị là mg/dL', 'Đơn vị là mmol/L']} in ev   # nút = câu trả lời


def test_urgent_prefaces_then_answers():
    inner = Inner()
    ev = events(SafetyGateEngine(inner), 'Đường huyết 65 mg/dL')
    assert inner.calls == 1
    assert ev[0]['type'] == 'delta' and ev[0]['text'].startswith('Cần xử lý ngay:')
    assert ev[1] == {'type': 'delta', 'text': 'trả lời'}
    assert not any(e['type'] == 'emergency' for e in ev)


def test_generic_question_gets_conditional_banner_and_answer():
    inner = Inner()
    ev = events(SafetyGateEngine(inner), 'Đau ngực có phải biến chứng tiểu đường không?')
    assert inner.calls == 1
    assert ev[0]['type'] == 'emergency' and ev[0]['text'].startswith('Nếu bạn hoặc người bên cạnh ĐANG')
    assert {'type': 'delta', 'text': 'trả lời'} in ev


def test_routine_passes_through_and_merges_trace():
    ev = events(SafetyGateEngine(Inner()), 'Người tiểu đường nên ăn gì?')
    assert ev[0] == {'type': 'delta', 'text': 'trả lời'}
    assert ev[-1]['trace'][0].startswith('SafetyGate triage-') and ev[-1]['trace'][1] == 'Inner'


def test_clarify_questions_merged_into_one_event_before_done():
    inner = Inner([EngineEvent('clarify', questions=['Bạn bao nhiêu tuổi?'])])
    ev = events(SafetyGateEngine(inner), 'Đường huyết 320 mg/dL')
    clar = [e for e in ev if e['type'] == 'clarify']
    assert len(clar) == 1 and clar[0]['questions'][0] == 'Không có triệu chứng nào'
    assert 'Bạn bao nhiêu tuổi?' in clar[0]['questions']
    assert ev[-2]['type'] == 'clarify' and ev[-1]['type'] == 'done'


def test_api_uses_safety_gate():
    limiter.requests.clear()
    from backend.clinical.graph import ClinicalEngine
    assert isinstance(get_engine(), SafetyGateEngine) and isinstance(get_engine().inner, ClinicalEngine)
    r = TestClient(app).post('/api/chat/stream', json={'question': 'Bố tôi đột nhiên méo miệng, nói ngọng'})
    ev = [json.loads(line) for line in r.text.splitlines() if line.strip()]
    assert ev[0]['type'] == 'emergency'
    assert not any('đang được xây dựng' in e.get('text', '') for e in ev)
    assert ev[-1]['type'] == 'done'

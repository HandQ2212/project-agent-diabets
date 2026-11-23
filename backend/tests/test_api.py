"""Hợp đồng web/API: health, validate đầu vào, giao thức stream NDJSON, security headers, rate limit."""
import json

import pytest
from fastapi.testclient import TestClient

from backend.app.engine import EngineEvent, get_engine
from backend.app.limiter import limiter
from backend.app.main import DISCLAIMER, STREAM_ERROR_MESSAGE, app


@pytest.fixture(autouse=True)
def reset():
    limiter.requests.clear()
    yield
    app.dependency_overrides.clear()


client = TestClient(app)


def events(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


class FakeEngine:
    name = 'fake'

    def __init__(self, items, fail=False):
        self.items, self.fail = items, fail

    def ready(self):
        return True

    def stream(self, turn):
        yield from self.items
        if self.fail:
            raise RuntimeError('boom')


def use(engine):
    app.dependency_overrides[get_engine] = lambda: engine


def test_health_reports_engine():
    r = client.get('/api/health')
    assert r.status_code == 200
    assert r.json() == {'status': 'ok', 'engine': {'name': 'clinical', 'ready': True}}


def test_security_headers():
    r = client.get('/api/health')
    assert r.headers['X-Content-Type-Options'] == 'nosniff'
    assert r.headers['X-Frame-Options'] == 'DENY'


def test_stream_asks_for_context_and_ends_with_done_and_disclaimer():
    """Ca "xong khi" của Bước 4: 240 chưa rõ thời điểm/trạng thái → hỏi qua `clarify`, không kết luận vội."""
    r = client.post('/api/chat/stream', json={'question': 'Đường huyết 240 có nguy hiểm không?'})
    assert r.status_code == 200
    assert r.headers['content-type'].startswith('application/x-ndjson')
    ev = events(r)
    assert [e['type'] for e in ev][-1] == 'done'
    assert ev[-1]['disclaimer'] == DISCLAIMER
    assert [e['type'] for e in ev[:-1]] == ['delta', 'clarify']
    assert 'chẩn đoán đái tháo đường chưa' in ev[0]['text'] and 'đo lúc nào' in ev[0]['text']


@pytest.mark.parametrize('body', [{'question': ' '}, {'question': 'x'}, {'question': 'a' * 1501},
                                  {'question': 'ok ok', 'history': [{'role': 'system', 'content': 'x'}]}])
def test_invalid_requests_rejected(body):
    assert client.post('/api/chat/stream', json=body).status_code == 422


def test_clarify_and_emergency_events_pass_through():
    use(FakeEngine([EngineEvent('emergency', text='Gọi 115'), EngineEvent('clarify', questions=['Đơn vị đo?']),
                    EngineEvent('done', trace=['SafetyGate'])]))
    ev = events(client.post('/api/chat/stream', json={'question': 'xin chào'}))
    assert ev[0] == {'type': 'emergency', 'text': 'Gọi 115'}
    assert ev[1] == {'type': 'clarify', 'questions': ['Đơn vị đo?']}
    assert ev[2]['trace'] == ['SafetyGate']


def test_engine_failure_yields_single_error_after_partial_output():
    use(FakeEngine([EngineEvent('delta', text='Một phần')], fail=True))
    ev = events(client.post('/api/chat/stream', json={'question': 'xin chào'}))
    assert ev == [{'type': 'delta', 'text': 'Một phần'}, {'type': 'error', 'message': STREAM_ERROR_MESSAGE}]


def test_engine_without_done_is_an_error():
    use(FakeEngine([EngineEvent('delta', text='a')]))
    ev = events(client.post('/api/chat/stream', json={'question': 'xin chào'}))
    assert ev[-1]['type'] == 'error'


def test_rate_limit_returns_429():
    for _ in range(limiter.max_requests):
        client.get('/api/health')
    r = client.get('/api/health')
    assert r.status_code == 429 and 'Retry-After' in r.headers


def test_risk_evaluate_valid_inputs_3y():
    body = {
        'inputs': {
            'age': 45,
            'sex': 'male',
            'bmi': 25.5,
            'fpg': {'value': 5.4, 'unit': 'mmol/L'},
            'sbp': 120,
            'dbp': 80,
            'smoking': 'never',
        }
    }
    r = client.post('/api/risk/evaluate', json=body)
    assert r.status_code == 200
    data = r.json()
    assert 0.0 <= data['value'] <= 1.0
    assert data['model'] in ('t2d_risk_3y_cn', 't2d_risk_5y')
    assert len(data['explanations']) > 0
    assert 'horizon_years' in data


def test_risk_evaluate_valid_inputs_with_hba1c_5y():
    body = {
        'inputs': {
            'age': 50,
            'sex': 'female',
            'bmi': 27.0,
            'fpg': {'value': 95, 'unit': 'mg/dL'},
            'hba1c': {'value': 5.8, 'unit': '%'},
        }
    }
    r = client.post('/api/risk/evaluate', json=body)
    assert r.status_code == 200
    data = r.json()
    assert data['model'] == 't2d_risk_5y'
    assert data['horizon_years'] == 5.0


def test_risk_evaluate_diagnostic_range_rejected():
    body = {
        'inputs': {
            'age': 45,
            'sex': 'male',
            'bmi': 26.0,
            'fpg': {'value': 130, 'unit': 'mg/dL'},
        }
    }
    r = client.post('/api/risk/evaluate', json=body)
    assert r.status_code == 400
    assert 'errors' in r.json()['detail']


def test_cgm_upload_endpoint():
    demo = client.post('/api/patients/demo').json()
    pid = demo['id']
    csv_bytes = b"Timestamp,Glucose\n2026-11-23 10:00:00,120\n2026-11-23 10:15:00,135\n"
    r = client.post(f'/api/patients/{pid}/cgm/upload', files={'file': ('test.csv', csv_bytes, 'text/csv')})
    assert r.status_code == 200
    data = r.json()
    assert data['count'] == 2
    assert data['metrics']['n'] == 2
    assert data['metrics']['mean'] == 127.5

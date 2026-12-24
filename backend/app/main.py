import logging
import functools
import json
import os
import time
import math
import re
from pathlib import Path
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Callable, Iterator, Literal
import joblib
import numpy as np
import pandas as pd
import torch
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import iterate_in_threadpool
from langgraph.graph import StateGraph, START, END
from pydantic import BaseModel, Field, field_validator
from ml.train import Network, SYMPTOMS, BRFSS
from ml.train_nhanes import FEATURES as NHANES_FEATURES
from backend.app import rag, history, daily_plan, key_facts, personal_info, nhanes15, knowledge_graph, number_guard, tools, planner, prediction
from backend.app import learning as learning_agent
from backend.app.attribution import AttributionFixer
from backend.app.voice import Voice, already_said, asks_number
from backend.app.audience import split_by_audience
from backend.app.about import AboutService
from backend.app import admin, knowledge_admin
from backend.app.library import Library, library_folder
from backend.app.publishers import PUBLISHERS
from backend.app.agents import RuleAgent, CoordinatorState, conversational_reply
from backend.app.brand import APP_NAME
from backend.app.limiter import limiter

log = logging.getLogger(__name__)



def knowledge_changed() -> None:
    """Kho vừa đổi: từ điển khôi phục dấu và số liệu trang Dữ liệu phải đọc lại, không cần khởi động lại API."""
    rag.DIACRITIC_RESTORER.reset()
    ABOUT.invalidate()


LIBRARY = Library(library_folder(), on_change=knowledge_changed, loaded_sha=knowledge_admin.loaded_title,
                  remove=knowledge_admin.delete_added)


@asynccontextmanager
async def lifespan(_: FastAPI):
    LIBRARY.start()
    yield


app = FastAPI(title=f'{APP_NAME}: hệ đa agent hỏi đáp về bệnh tiểu đường', version='1.0.0', lifespan=lifespan)
app.include_router(admin.build_router(LIBRARY))

# CORS support for local dev, docker web, and Cloudflare tunnel
app.add_middleware(
    CORSMiddleware,
    allow_origins=['http://localhost:5173', 'http://localhost:8080', 'https://diabetes.handq2212.site'],
    allow_origin_regex=r'https?://(localhost|127\.0\.0\.1|.*\.handq2212\.site)(:[0-9]+)?',
    allow_credentials=True,
    allow_methods=['GET', 'POST', 'OPTIONS'],
    allow_headers=['*'],
)

# Security headers middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    # Enforce in-memory rate limiting on API endpoints
    # /api/admin cần đăng nhập và tự giới hạn số lần thử mật khẩu; trang quản lý hỏi tiến độ mỗi giây nên không đếm ở đây.
    if request.url.path.startswith('/api/') and not request.url.path.startswith('/api/admin/'):
        try:
            limiter.check(request)
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={'detail': exc.detail}, headers={'Retry-After': str(limiter.window_seconds)})
        
    start_time = time.time()
    response: Response = await call_next(request)
    process_time = time.time() - start_time
    
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-Process-Time'] = f"{process_time:.4f}s"
    return response

ROOT = Path(os.getenv('ARTIFACTS_DIR', 'artifacts'))
DISCLAIMER = 'Công cụ học thuật nghiên cứu hệ multi agent, không chẩn đoán hoặc thay thế tư vấn của nhân viên y tế.'

class PredictionRequest(BaseModel):
    kind: Literal['symptoms', 'brfss', 'nhanes_research', 'nhanes15_research']
    features: dict[str, str | float | int]

class ChatMessage(BaseModel):
    role: Literal['user', 'assistant']
    content: str = Field(min_length=1, max_length=1500)

class SessionMemory(BaseModel):
    """Bộ nhớ phiên do trình duyệt giữ và gửi lại mỗi lượt (máy chủ không lưu): chỉ số đã nêu, chủ đề đã tìm hiểu."""
    values: dict[str, float] = Field(default_factory=dict)
    topics: list[int] = Field(default_factory=list, max_length=4)

    @field_validator('values')
    @classmethod
    def known_values(cls, values: dict[str, float]):
        for key, value in values.items():
            if key not in tools.BOUNDS or not math.isfinite(value) or not tools.BOUNDS[key][0] <= value <= tools.BOUNDS[key][1]:
                raise ValueError(f'Giá trị bộ nhớ không hợp lệ: {key}')
        return values

    @field_validator('topics')
    @classmethod
    def known_topics(cls, topics: list[int]):
        if any(t not in range(len(learning_agent.TOPICS)) for t in topics):
            raise ValueError('Chủ đề không hợp lệ.')
        return sorted(set(topics))


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1500)
    history: list[ChatMessage] = Field(default_factory=list, max_length=10)
    memory: SessionMemory = Field(default_factory=SessionMemory)
    # Chỉ /api/chat/stream: xin thêm sự kiện `stage` (Agent nào vừa xong, Agent nào chạy kế). Mặc định tắt: schema v1.
    stages: bool = False

    @field_validator('question')
    @classmethod
    def no_blank(cls, value: str):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError('Câu hỏi không được để trống.')
        return cleaned

class RLRequest(BaseModel):
    needs: list[Literal[0, 1]] = Field(min_length=4, max_length=4)

def validate_features(kind: str, raw: dict):
    if kind == 'nhanes15_research':
        if set(raw) != set(nhanes15.FEATURES):
            raise ValueError('Cần nhập đủ 15 chỉ số của ví dụ nghiên cứu.')
        result = {}
        for key, (low, high) in nhanes15.BOUNDS.items():
            try:
                value = float(raw[key])
            except (TypeError, ValueError):
                raise ValueError(f'{key} phải là số hợp lệ.')
            if not math.isfinite(value) or not low <= value <= high or (key == 'RIAGENDR' and value not in (1, 2)):
                raise ValueError(f'{key} phải nằm trong khoảng {low}–{high}.')
            result[key] = value
        return result
    if kind == 'nhanes_research':
        if set(raw) != set(NHANES_FEATURES):
            raise ValueError('Cần nhập đủ bốn chỉ số của ví dụ nghiên cứu.')
        bounds = {'RIDAGEYR': (18, 80), 'BMXBMI': (10, 100), 'LBXGLU': (40, 500), 'LBXGH': (3, 20)}
        result = {}
        for key, (low, high) in bounds.items():
            try:
                value = float(raw[key])
            except (TypeError, ValueError):
                raise ValueError(f'{key} phải là số hợp lệ.')
            if not math.isfinite(value) or not low <= value <= high:
                raise ValueError(f'{key} phải nằm trong khoảng {low}–{high}.')
            result[key] = value
        return result
    expected = SYMPTOMS if kind == 'symptoms' else BRFSS
    if set(raw) != set(expected):
        raise ValueError('Cần nhập đầy đủ và chính xác tất cả các trường dữ liệu của biểu mẫu.')
    d = dict(raw)
    if kind == 'symptoms':
        try:
            age = float(d['age'])
        except (ValueError, TypeError):
            raise ValueError('Tuổi phải là số hợp lệ.')
        if not 1 <= age <= 120:
            raise ValueError('Tuổi phải nằm trong khoảng từ 1 đến 120.')
        d['age'] = age
        for col in SYMPTOMS[1:]:
            d[col] = str(d[col]).lower().strip()
            valid_vals = ['male', 'female'] if col == 'gender' else ['yes', 'no']
            if d[col] not in valid_vals:
                raise ValueError(f'Giá trị không hợp lệ cho trường: {col} (chọn {valid_vals})')
    else:
        allowed = {
            '_AGEG5YR': range(1, 14),
            'SEXVAR': [1, 2],
            '_SMOKER3': [1, 2, 3, 4],
            '_TOTINDA': [1, 2]
        }
        for col, values in allowed.items():
            value = str(d[col]).strip()
            if value not in [str(i) for i in values]:
                raise ValueError(f'Giá trị không hợp lệ cho trường {col}.')
            d[col] = value
        try:
            bmi = float(d['_BMI5'])
        except (ValueError, TypeError):
            raise ValueError('Chỉ số BMI phải là số hợp lệ.')
        if not 10 <= bmi <= 100:
            raise ValueError('Chỉ số BMI phải nằm trong khoảng hợp lý từ 10 đến 100.')
        d['_BMI5'] = bmi
    return d

def model_availability() -> dict[str, bool]:
    """Mô hình nào đủ file để /api/predict chạy (dùng chung cho /api/health và /api/about)."""
    return {
        'symptoms': (ROOT / 'symptoms' / 'model.pt').exists(),
        'brfss': (ROOT / 'brfss' / 'model.pt').exists(),
        'nhanes_research': prediction.available('nhanes_research', ROOT),
        'nhanes15_research': prediction.available('nhanes15_research', ROOT),
    }

@app.get('/api/health')
def health():
    """Live health check with granular dependency status."""
    # Check Neo4j connectivity
    neo4j_ok = False
    try:
        with rag.driver() as db:
            db.verify_connectivity()
            neo4j_ok = True
    except Exception:
        neo4j_ok = False

    # Check Ollama connectivity
    ollama_ok = False
    try:
        import httpx
        r = httpx.get(f"{rag.OLLAMA}/api/tags", timeout=3.0)
        ollama_ok = (r.status_code == 200)
    except Exception:
        ollama_ok = False

    return {
        'status': 'ok',
        'models': model_availability(),
        'rl': (ROOT / 'rl' / 'education_policy.zip').exists(),
        'services': {
            'neo4j': neo4j_ok,
            'ollama': ollama_ok
        }
    }

@app.post('/api/predict')
def predict(req: PredictionRequest):
    """Predict diabetes risk score using PyTorch MLP."""
    try:
        features = validate_features(req.kind, req.features)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc

    if req.kind in prediction.MODELS:
        try:
            result = prediction.score(req.kind, features, ROOT)
        except Exception as exc:
            log.exception('NHANES inference failed')
            raise HTTPException(503, 'Chưa thể tải mô hình NHANES và bộ tiền xử lý tương ứng.') from exc
        return {
            'model': req.kind, 'score': result['score'], 'classification': result['classification'],
            'threshold': result['threshold'],
            'trace': ['Coordinator', 'Kiểm tra dữ liệu đầu vào', f"Prediction Agent ({result['model_label']})",
                      'Thông báo giới hạn học thuật'],
            'disclaimer': DISCLAIMER, 'meaning': prediction.MEANING,
        }
    path = ROOT / req.kind
    preprocessor = 'preprocessor.joblib'
    if not (path / 'model.pt').exists() or not (path / preprocessor).exists():
        raise HTTPException(503, 'Chưa có mô hình đã huấn luyện. Vui lòng chạy pipeline huấn luyện.')

    try:
        pre = joblib.load(path / preprocessor)
        x = pre.transform(pd.DataFrame([features])).astype('float32')
        weights = torch.load(path / 'model.pt', map_location='cpu', weights_only=True)
        model = Network(weights['input_size'])
        model.load_state_dict(weights['state_dict'])
        model.eval()
        with torch.no_grad():
            score = float(torch.sigmoid(model(torch.from_numpy(x)))[0])
    except Exception as exc:
        log.exception(f"Prediction inference failure: {exc}")
        raise HTTPException(503, 'Không thể tải mô hình hoặc bộ tiền xử lý. Hãy kiểm tra artifacts.') from exc

    trace = [
        'Coordinator',
        'Kiểm tra dữ liệu đầu vào',
        f"Prediction Agent ({req.kind.upper()} PyTorch MLP)",
        'Thông báo giới hạn học thuật'
    ]
    return {
        'model': req.kind,
        'score': score,
        'classification': int(score >= 0.5),
        'threshold': 0.5,
        'trace': trace,
        'disclaimer': DISCLAIMER,
        'meaning': 'Điểm phân loại của mô hình trên tập dữ liệu nghiên cứu; không phản ánh xác suất chẩn đoán thực tế.'
    }

# LangGraph Multi-Agent Nodes
def rules_node(state: CoordinatorState) -> CoordinatorState:
    asked = [m['content'] for m in state.get('history') or [] if m['role'] == 'user']
    eval_result = RuleAgent.evaluate(state['question'], asked[-1] if asked else '')
    if not eval_result.passed:
        return {
            'safety_passed': False,
            'safety_category': eval_result.category,
            'safety_response': eval_result.response,
            'trace': ['Coordinator', 'Rule Agent', f"Rule Agent (Blocked: {eval_result.category})"]
        }
    return {
        'safety_passed': True,
        'trace': ['Coordinator', 'Rule Agent', 'Rule Agent (Approved)']
    }

def blocked_node(state: CoordinatorState) -> CoordinatorState:
    return {
        'answer': state.get('safety_response', 'Yêu cầu không thể thực hiện vì lý do an toàn y tế.'),
        'sources': [],
        'trace': state.get('trace', []) + ['Response Agent (Safety Directive)']
    }

def conversation_node(state: CoordinatorState) -> CoordinatorState:
    return {
        'answer': conversational_reply(state['question']),
        'sources': [],
        'trace': state.get('trace', []) + ['Conversation Agent'],
    }

RETRIEVE_TOP_K = 3
TOOL_REVIEW_STATUS = 'tool_result'

def planner_node(state: CoordinatorState) -> CoordinatorState:
    """Planner Agent: đọc chỉ số trong câu (bộ phân tích tất định), gộp bộ nhớ phiên, chọn tool."""
    parsed = tools.parse_measurements(state['question'])
    values = parsed.merged_into(state.get('values') or {})
    before = '. '.join(m['content'] for m in state.get('history', []) if m.get('role') == 'user')
    plan = planner.make_plan(state['question'], parsed, values, before)
    asked = [m['content'] for m in state.get('history', []) if m.get('role') == 'user']
    daily = daily_plan.find(state['question'], asked, parsed)
    fact = daily or key_facts.find(key_facts.table_topic(state['question'], asked), asked[-1] if asked else '')
    fact = fact or key_facts.find_followup_table(state['question'], asked)
    # "HbA1c 6% là bình thường phải không?": câu soạn sẵn trả lời đúng/sai trước, hợp hơn câu đọc chỉ số.
    reading = None if fact and fact.verdict and (daily or parsed.low is None) else (
        tools.warning_signs(state['question']) or tools.read_levels(state['question'], parsed, before)
        or (None if fact else tools.recall_levels(state['question'], values, before)))
    reading = tools.fit_weight(reading, values) if reading else None
    fact = None if reading else fact
    curated = bool(fact and (fact.whole or key_facts.answers_all(state['question'])))
    lead = [reading.text] if reading else [fact.text] + [f'\n\n{fact.next}'] * curated if fact else []
    return {'plan': plan.steps, 'step': 0, 'values': values, 'measure_notes': parsed.notes,
            'tool_sources': [{**_tool_source('levels', 'Đối chiếu chỉ số với ngưỡng', f'{reading.text} {reading.next}'), 'said': reading.text, 'next': reading.next}] if reading else
            [{**_tool_source('facts', 'Con số đã soạn sẵn từ tài liệu', f'{fact.text} {fact.next}'), 'said': fact.text, 'next': fact.next}] if fact else [],
            'notices': lead, 'fact_sources': list(fact.source_ids) if fact else [], 'complete': curated or bool(reading and reading.complete), 'sources': [], 'prediction': None,
            'diagnostic_level': bool(reading and reading.diagnostic),
            'trace': state.get('trace', []) + [plan.trace()]
            + ([f'Máy tính y khoa (đối chiếu {reading.count} chỉ số)'] if reading else [])
            + ([f'Công cụ lập kế hoạch ({daily.id})'] if fact and daily else [f'Planner Agent (Key fact: {fact.id})'] if fact else [])}


def _advance(state: CoordinatorState, **update) -> CoordinatorState:
    return {'step': state.get('step', 0) + 1, **update}


def _tool_source(kind: str, title: str, text: str) -> dict:
    """Kết quả tool đóng gói như một nguồn: Response Agent trích dẫn được, Number Guard kiểm được số."""
    return {'id': f'tool:{kind}', 'title': title, 'url': f'tool://{kind}', 'topic': 'Kết quả công cụ',
            'text': text, 'review_status': TOOL_REVIEW_STATUS}


def calculator_node(state: CoordinatorState) -> CoordinatorState:
    derived, lines = tools.calculator(state['question'], state['values'])
    lines = [n for n in state.get('measure_notes', []) if '≈' in n] + lines
    values = {**state['values'], **derived}
    if not lines:
        return _advance(state, values=values, trace=state['trace'] + ['Máy tính y khoa (không có phép tính)'])
    source = _tool_source('calculator', f'Máy tính y khoa của {APP_NAME}', ' '.join(f'{l}.' for l in lines))
    meaning = tools.explain_conversion(state['question'])
    # Câu đọc chỉ số đã nói cả hai đơn vị thì không đọc lại phép đổi.
    said = [n for n in lines if not (state['notices'] and n in state.get('measure_notes', []))]
    return _advance(state, values=values, tool_sources=state['tool_sources'] + [source], complete=bool(meaning) or state.get('complete', False),
                    notices=state['notices'] + tools.spoken(derived, said) + ([meaning] if meaning else []),
                    trace=state['trace'] + [f'Máy tính y khoa ({len(lines)} phép tính)'])


SPOKEN_GROUP = {
    True: 'Các chỉ số bạn đưa giống với nhóm người đã được chẩn đoán tiểu đường trong dữ liệu khảo sát, nên bạn đừng bỏ qua.',
    False: 'Nhìn chung, các chỉ số của bạn chưa giống nhóm người đã được chẩn đoán tiểu đường trong dữ liệu khảo sát.',
}
# Mạng nơ-ron và gradient boosting kết luận khác nhau: nói thật là chưa chắc, không chọn bên nào.
SPOKEN_UNSURE = ('Tôi so hồ sơ của bạn với dữ liệu khảo sát bằng hai cách và chúng cho kết quả khác nhau, '
                 'nên phần so sánh này chưa chắc.')


def _join_vn(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ', '.join(items[:-1]) + ' và ' + items[-1]


def prediction_node(state: CoordinatorState) -> CoordinatorState:
    """Prediction Agent làm tool: cần tuổi, BMI và một xét nghiệm; thiếu thì hỏi lại đúng chỉ số còn thiếu.

    Mạng nơ-ron (học sâu) kết luận, gradient boosting (học máy) là ý kiến thứ hai. Hai bên khác nhau thì nói là chưa chắc."""
    inputs, missing = tools.prediction_inputs(state['values'])
    if missing:
        notice = f"Bạn cho tôi biết thêm {_join_vn(missing)} nhé, có đủ tôi mới đánh giá sát được."
        return _advance(state, notices=state['notices'] + [notice],
                        trace=state['trace'] + [f"Prediction Agent (thiếu: {', '.join(missing)})"])
    if not prediction.available('nhanes_research', ROOT):
        return _advance(state, trace=state['trace'] + ['Prediction Agent (chưa có mô hình)'])
    try:
        result = prediction.score('nhanes_research', inputs, ROOT)
    except Exception:
        log.exception('Prediction tool failed')
        return _advance(state, trace=state['trace'] + ['Prediction Agent (lỗi mô hình, bỏ qua)'])
    v, second = state['values'], result['second']
    lacking = [tools.LABELS[k] for k in tools.LAB_TESTS if k not in v]
    shown = ', '.join([f"tuổi {tools.vn(v['age'], 0)}", f"BMI {tools.vn(v['bmi'])} kg/m²"]
                      + ([f"glucose lúc đói {tools.vn(v['glucose'], 0)} mg/dL"] if 'glucose' in v else [])
                      + ([f"HbA1c {tools.vn(v['hba1c'])}%"] if 'hba1c' in v else []))
    positive, agree = bool(result['classification']), result['agree']
    group = {True: 'GIỐNG nhóm người đã được chẩn đoán tiểu đường',
             False: 'chưa giống nhóm người đã được chẩn đoán tiểu đường'}[positive]
    verdict = f'hồ sơ {group}' if agree else 'hai mô hình KHÁC nhau, chưa kết luận được hồ sơ giống nhóm nào'
    text = (f"Mô hình {result['model_label']} nhận đầu vào {shown}{f' (chưa có {lacking[0]})' if lacking else ''}. "
            f"Điểm mô hình {tools.vn(result['score'], 2)} so với ngưỡng {tools.vn(result['threshold'], 2)}; "
            f"ý kiến thứ hai (gradient boosting) {tools.vn(second['score'], 2)} so với ngưỡng {tools.vn(second['threshold'], 2)}: "
            f"{verdict} trong dữ liệu NHANES Hoa Kỳ. "
            'Đây là phân loại thống kê cho học tập, không phải chẩn đoán; chẩn đoán dựa vào xét nghiệm lặp lại do bác sĩ chỉ định.')
    source = _tool_source('prediction', 'Prediction Agent: mô hình học sâu và ý kiến thứ hai', text)
    # Đã có chỉ số ở mức chẩn đoán thì không nói "chưa giống nhóm bệnh" hay "chưa chắc": ngưỡng xét nghiệm mạnh hơn mô hình.
    if state.get('diagnostic_level') and not (positive and agree):
        spoken = []
    else:
        spoken = [SPOKEN_GROUP[positive] if agree else SPOKEN_UNSURE]
    if spoken and lacking:
        spoken.append(f'Tôi chưa có {lacking[0]} của bạn, có thêm thì đánh giá sát hơn.')
    if spoken and not agree and not any('xét nghiệm lại' in n for n in state['notices']):
        spoken.append('Bạn nên xét nghiệm lại để rõ hơn.')
    return _advance(state, prediction=result, tool_sources=state['tool_sources'] + [source],
                    notices=state['notices'] + spoken,
                    trace=state['trace'] + [f"Prediction Agent ({result['architecture']}, điểm {result['score']:.2f}, "
                                            f"ngưỡng {result['threshold']:.2f}; gradient boosting {second['score']:.2f}, "
                                            f"ngưỡng {second['threshold']:.2f}: {'đồng ý' if agree else 'khác nhau'})"])


def knowledge_node(state: CoordinatorState) -> CoordinatorState:
    question = state['question']
    search_question = rag.standalone_question(question, state.get('history', []))
    sources = rag.retrieve(search_question, top_k=RETRIEVE_TOP_K, context=_user_context(state),
                           age=(state.get('values') or {}).get('age'))
    return _advance(state, sources=sources, search_question=search_question,
                    trace=state['trace'] + [f"Knowledge Agent (Retrieved {len(sources)} sources)"])


def _user_context(state: CoordinatorState) -> str:
    """Câu hỏi hiện tại và ba câu trước: người dùng đã nói mình mang thai thì câu nối tiếp vẫn dùng nguồn thai kỳ."""
    prior = [m['content'] for m in state.get('history', []) if m.get('role') == 'user'][-3:]
    return ' '.join([*prior, state['question']])


def graph_node(state: CoordinatorState) -> CoordinatorState:
    # Knowledge Graph Agent: bổ sung quan hệ có cấu trúc (thực thể -> quan hệ -> thực thể) từ Neo4j.
    # Cổng liên quan: chỉ tra đồ thị khi RAG đã thấy ≥1 nguồn vượt ngưỡng. Khớp tên thực thể không chứng tỏ
    # câu hỏi thuộc miền ("Giá vé xem phim tăng huyết áp không?"), nên đồ thị không được lách ngưỡng RAG.
    sources = state.get('sources', [])
    if not sources:
        return _advance(state, trace=state['trace'] + ['Knowledge Graph Agent (Skipped: no relevant source)'])
    graph_source = knowledge_graph.lookup(state.get('search_question') or state['question'])
    if not graph_source:
        return _advance(state, trace=state['trace'] + ['Knowledge Graph Agent (No matching entity)'])
    linked, _ = split_by_audience(graph_source.get('documents', []), _user_context(state),
                                  (state.get('values') or {}).get('age'))
    merged = knowledge_graph.merge_sources(sources, {**graph_source, 'documents': linked})
    return _advance(state, sources=merged, trace=state['trace'] + [
        f"Knowledge Graph Agent ({len(graph_source['facts'])} facts, +{len(merged) - len(sources) - 1} linked docs)"])


def learning_node(state: CoordinatorState) -> CoordinatorState:
    covered = set(state.get('topics') or []) | learning_agent.topics_in(state['question'])
    if tools.PREGNANT.search(tools._fold(_user_context(state))):     # bốn chủ đề viết cho người thường, không hợp với thai phụ
        return _advance(state, topics=sorted(covered), suggestion=None, trace=state['trace'] + ['Learning Agent (bỏ qua: đang mang thai)'])
    suggestion, line = learning_agent.suggest(covered, ROOT / 'rl' / 'education_policy.zip',
                                                tools.level_of(state.get('values') or {}))
    return _advance(state, topics=sorted(covered), suggestion=suggestion, trace=state['trace'] + [line])


_ASKS_DIAGNOSIS = re.compile(r'có phải (?:là )?(?:bị|mắc)|(?:bị|mắc) (?:bệnh )?(?:tiểu đường|đái tháo đường) (?:không|chưa|à)|dấu hiệu|triệu chứng|'
                             r'xét nghiệm|nguy cơ|chẩn đoán|tầm soát|sàng lọc', re.IGNORECASE)


def asks_diagnosis(question: str) -> bool:
    return bool(_ASKS_DIAGNOSIS.search(question))


@functools.lru_cache
def _basics() -> dict:
    """Đoạn ngưỡng bình thường/tiền đái tháo đường/chẩn đoán của kho tri thức. Câu hỏi "tôi có bị không?" luôn cần nó,
    kể cả khi tìm kiếm chỉ ra đoạn về triệu chứng."""
    docs = json.loads((Path(__file__).resolve().parents[2] / 'knowledge' / 'sources_v2.json').read_text(encoding='utf-8'))
    return {**next(d for d in docs if d['id'] == 'kb2-duong-huyet-binh-thuong'), 'review_status': None}


def finish_node(state: CoordinatorState) -> CoordinatorState:
    """Ghép kết quả tool vào cuối danh sách nguồn (sau tài liệu và đồ thị) để Response Agent trích dẫn."""
    sources = state.get('sources', [])
    if not state.get('notices') and (topic := rag.uncovered_topic(state['question'], sources)):
        return {'sources': [], 'notices': [rag.uncovered_reply(topic)], 'complete': True, 'uncovered': True, 'suggestion': None}
    # Đã đọc chỉ số mà tìm kiếm chỉ ra trang web chưa duyệt (hoặc không ra gì): vẫn cần đoạn ngưỡng để LLM có chỗ dựa.
    bare = (any(s['url'] == 'tool://levels' for s in state.get('tool_sources', []))
            and all(s.get('review_status') == 'unreviewed_web' for s in sources))
    if (bare or sources and asks_diagnosis(state['question'])) and not any('126 mg/dL' in s.get('text', '') for s in sources):
        sources = sources + [_basics()]
    have = {s.get('id') for s in sources}
    sources = sources + [key_facts.documents()[i] for i in state.get('fact_sources') or [] if i not in have]
    return {'sources': sources + state.get('tool_sources', [])}


def next_step(state: CoordinatorState) -> str:
    """Router của vòng Planner: bước kế tiếp trong kế hoạch, hết kế hoạch thì sang finish."""
    plan, step = state.get('plan', []), state.get('step', 0)
    return plan[step] if step < len(plan) else 'finish'


def number_check_trace(answer_text) -> list[str]:
    """Dòng trace cho hậu kiểm số (câu trả lời đi qua rag.guard_answer hoặc stream theo câu).

    'filtered' (chỉ stream tạo) ghi "filtered k/n sentences": k câu bị lược trên n câu nội dung. Chuỗi này
    không chứa chữ "blocked" để frontend (isBlockedTrace) không coi câu trả lời là bị chặn.
    """
    check = getattr(answer_text, 'check', None)
    if not check or check['status'] == 'skipped':
        return []
    status, unsupported = check['status'], ', '.join(check.get('numbers') or [])
    if status == 'passed':
        detail = 'passed'
    elif status == 'filtered':
        detail = f"filtered {check.get('removed', 0)}/{check.get('total', 0)} sentences, unsupported: {unsupported}"
    elif status in ('regenerated', 'blocked'):
        detail = f'{status}, unsupported: {unsupported}'
    else:
        raise ValueError(f'Unknown number check status: {status!r}')
    lines = [f'Response Agent (Number check: {detail})']
    if check.get('relabeled'):
        lines.append(f"Response Agent (Attribution check: relabeled {check['relabeled']})")
    return lines


CALCULATED = 'Response Agent (Calculated)'   # câu đổi đơn vị, hạ đường huyết: code trả lời trọn, không cần LLM
READY_ANSWER = 'Response Agent (Curated answer)'  # câu có sẵn đáp án trong key_facts.json


def ready_made(state: dict) -> str:
    if state.get('uncovered'):
        return 'Response Agent (No source)'
    return READY_ANSWER if state.get('fact_sources') else CALCULATED


def response_kind(sources: list[dict]) -> str:
    links_only = bool(sources) and all(s.get('review_status') == 'unreviewed_web' for s in sources)
    return ('Response Agent (No source)' if not sources else
            'Response Agent (Links to unreviewed sources)' if links_only else 'Response Agent (Cited Generation)')


def response_node(state: CoordinatorState) -> CoordinatorState:
    """Response Agent: câu do code tính (notices) đứng trước, LLM nói tiếp phần giải thích và việc nên làm."""
    sources = state.get('sources', [])
    if state.get('complete'):
        return {'answer': ' '.join(state['notices']), 'trace': state.get('trace', []) + [ready_made(state)]}
    answer_text = rag.answer(state['question'], sources, state.get('history', []))
    trace = state.get('trace', []) + [response_kind(sources)] + number_check_trace(answer_text)
    said = ' '.join(state.get('notices', []))
    return {'answer': f'{said}\n\n{answer_text}' if said else answer_text, 'trace': trace}


def route_after_rules(state: CoordinatorState) -> str:
    if not state.get('safety_passed', True):
        return 'blocked'
    return 'conversation' if conversational_reply(state['question']) else 'planner'


def build_graph(include_response: bool):
    """Đồ thị LangGraph của Coordinator. Không có nút response: dùng cho stream (Response Agent phát theo câu)."""
    g = StateGraph(CoordinatorState)
    nodes = {'rules': rules_node, 'blocked': blocked_node, 'conversation': conversation_node, 'planner': planner_node,
             'calculator': calculator_node, 'prediction': prediction_node, 'knowledge': knowledge_node,
             'graph': graph_node, 'learning': learning_node, 'finish': finish_node}
    for name, node in nodes.items():
        g.add_node(name, node)
    g.add_edge(START, 'rules')
    g.add_conditional_edges('rules', route_after_rules, ['blocked', 'conversation', 'planner'])
    routes = [*planner.TOOLS, 'finish']
    for name in ('planner', *planner.TOOLS):
        g.add_conditional_edges(name, next_step, routes)
    if include_response:
        g.add_node('response', response_node)
        g.add_edge('finish', 'response')
        g.add_edge('response', END)
    else:
        g.add_edge('finish', END)
    g.add_edge('blocked', END)
    g.add_edge('conversation', END)
    return g.compile()


coordinator = build_graph(include_response=True)   # /api/chat
agent_graph = build_graph(include_response=False)  # /api/chat/stream: Response Agent chạy theo câu sau đồ thị

CURATED = 'curated'


def source_summary(source: dict) -> dict:
    """Nguồn trả cho client (/api/chat, /api/chat/stream) – REQ-DA-04 B-1/B-2/B-3.

    B-1: tài liệu đã duyệt (review_status null) → 'curated'; 'unreviewed_web', 'curated_graph' giữ nguyên.
    B-2: publisher tra theo id Document từ knowledge/sources*.json (None với web chưa duyệt và nguồn đồ thị).
    B-3: nguồn bộ ba đồ thị kèm facts[{from, type, to, threshold?}].
    """
    status = source.get('review_status') or CURATED
    summary = {'title': source.get('title'), 'url': source.get('url'), 'topic': source.get('topic', 'Y tế'),
               'review_status': status, 'fetched_at': source.get('fetched_at'),
               'publisher': PUBLISHERS.get(source.get('id')) if status == CURATED else None}
    if status == TOOL_REVIEW_STATUS:
        summary['text'] = source.get('text')
    if status == knowledge_graph.GRAPH_REVIEW_STATUS:
        # Bộ ba thiếu đầu/cuối/loại thì bỏ, không làm hỏng cả câu trả lời.
        summary['facts'] = [{'from': f['from_name'], 'type': f['type'], 'to': f['to_name'],
                             **({'threshold': f['threshold']} if f.get('threshold') else {})}
                            for f in source.get('facts') or []
                            if f.get('from_name') and f.get('type') and f.get('to_name')]
    return summary


def from_user_site(request: Request) -> bool:
    """Chỉ đếm lượt hỏi từ trang người dùng (nginx của trang đó đặt header này), không đếm hỏi thử và kiểm thử."""
    return request.headers.get('x-site') == 'nguoi-dung'


@app.post('/api/chat')
def chat(req: ChatRequest, request: Request):
    """Multi-Agent Chat endpoint with LangGraph coordination."""
    started = time.monotonic()
    try:
        result = coordinator.invoke(initial_state(req))
    except Exception as exc:
        log.exception(f"Chat pipeline error: {exc}")
        raise HTTPException(
            503,
            'Không thể truy xuất tài liệu hoặc kết nối dịch vụ Ollama/Neo4j. '
            'Vui lòng kiểm tra Docker container và dịch vụ Ollama.'
        ) from exc

    if from_user_site(request):
        history.record(history.outcome(result.get('trace', [])), time.monotonic() - started)
    sources_summary = [source_summary(s) for s in result.get('sources', [])]
    return {
        'answer': result['answer'],
        'sources': sources_summary,
        'trace': result.get('trace', ['Coordinator']),
        'disclaimer': DISCLAIMER,
        'memory': memory_out(result),
        'suggestion': result.get('suggestion'),
    }


def clean_history(messages: list) -> list[dict]:
    """Bỏ lượt có họ tên, số điện thoại, mã bệnh án (và câu nhắc đi kèm) để LLM không đọc lại ở câu sau."""
    kept, skipping = [], False
    for m in messages:
        skipping = bool(personal_info.find(m.content)) if m.role == 'user' else skipping
        if not skipping:
            kept.append(m.model_dump())
    return kept


def initial_state(req: ChatRequest) -> dict:
    return {'question': req.question, 'history': clean_history(req.history),
            'values': dict(req.memory.values), 'topics': list(req.memory.topics)}


def memory_out(state: dict) -> dict:
    """Bộ nhớ trả lại trình duyệt: chỉ các chỉ số trong miền hợp lệ (cả giá trị calculator tính, vd BMI)."""
    values = {k: round(v, 2) for k, v in (state.get('values') or {}).items()
              if k in tools.BOUNDS and tools.BOUNDS[k][0] <= v <= tools.BOUNDS[k][1]}
    return {'values': values, 'topics': list(state.get('topics') or [])}

@dataclass(frozen=True)
class StreamDeps:
    """Các cộng tác viên của T1 (REQ-DA-03) mà stream theo câu cần; test thay bằng fake qua dependency_overrides.

    Interface chốt ở docs/luu_tru/reqs/REQ-DA-03/design-data.md §3. Stream chỉ ghép luồng; mọi luật về số và biên câu
    thuộc guard/splitter để /api/chat và stream cho cùng phán quyết.
    """
    answer_parts: Callable[..., Iterator[str]]                 # rag.answer_parts(q, sources, history, include_tail=)
    context_for_turn: Callable[[str, list, list], object]      # GuardContext.for_turn -> ctx | None (bỏ kiểm)
    guard: object                                              # .check(text, ctx) -> verdict(.ok, .unsupported)
    splitter_factory: Callable[[], object]                     # -> .feed(token) / .flush(), mỗi request một cái
    removed_note: str                                          # number_guard.REMOVED_NOTE
    safe_fallback: Callable[[list], str]                       # rag.safe_fallback(sources)
    checked_answer: Callable[..., str]                         # rag.CheckedAnswer(text, status, numbers, removed, total)

    @classmethod
    def from_t1(cls) -> 'StreamDeps':
        # Import trễ: chỉ đường đi qua RAG mới cần T1, nên Rule/Conversation vẫn chạy nếu T1 hỏng.
        from backend.app.number_guard import GuardContext, NumberGuard, REMOVED_NOTE
        from backend.app.sentence_split import SentenceSplitter
        return cls(answer_parts=rag.answer_parts, context_for_turn=GuardContext.for_turn, guard=NumberGuard(),
                   splitter_factory=SentenceSplitter, removed_note=REMOVED_NOTE, safe_fallback=rag.safe_fallback,
                   checked_answer=rag.CheckedAnswer)


def stream_deps_provider() -> Callable[[], StreamDeps]:
    """FastAPI dependency: trả hàm dựng StreamDeps (gọi trễ). Test ghi đè qua app.dependency_overrides."""
    return StreamDeps.from_t1


STREAM_ERROR_MESSAGE = 'Không thể hoàn tất câu trả lời. Vui lòng kiểm tra Ollama và Neo4j rồi thử lại.'


@app.post('/api/chat/stream')
def chat_stream(req: ChatRequest, request: Request, make_deps: Callable[[], StreamDeps] = Depends(stream_deps_provider)):
    """Stream câu trả lời theo câu: mỗi câu qua hậu kiểm số trước khi phát (REQ-DA-03 §5)."""
    state = initial_state(req)
    return StreamingResponse(_closing(stream_events(state, make_deps, req.stages, from_user_site(request))), media_type='application/x-ndjson',
                             headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


def _event(kind: str, **payload) -> str:
    return json.dumps({'type': kind, **payload}, ensure_ascii=False) + '\n'


def next_node(node: str, state: dict) -> str | None:
    """Nút sẽ chạy sau `node`, theo đúng các cạnh của agent_graph; None = câu trả lời đã có sẵn."""
    if node in ('blocked', 'conversation'):
        return None
    if node == 'finish':
        return 'response'
    return route_after_rules(state) if node == 'rules' else next_step(state)


def _run_agents(state: dict, stages: bool) -> Iterator[str]:
    """Chạy agent_graph và trả state cuối (qua `yield from`). `stages`: phát một sự kiện khi mỗi nút chạy XONG."""
    if not stages:
        return agent_graph.invoke(state)
    yield _event('stage', done=None, next='rules', trace=[])
    node = None
    for mode, chunk in agent_graph.stream(state, stream_mode=['updates', 'values']):
        if mode == 'updates':
            node = next(iter(chunk))
        elif node:   # bản 'values' đầu tiên là state đầu vào, chưa nút nào chạy
            state = chunk
            yield _event('stage', done=node, next=next_node(node, state), trace=state.get('trace', []))
    return state


def stream_events(state: dict, make_deps: Callable[[], StreamDeps], stages: bool = False,
                  counted: bool = False) -> Iterator[str]:
    """Các dòng NDJSON: delta × 0..n rồi đúng 1 done hoặc 1 error (schema v1, AC-9); `stages` thêm sự kiện stage ở đầu.

    Client ngắt kết nối → GeneratorExit (không phải Exception) đi qua, không record history, không yield thêm.
    """
    started = time.monotonic()
    try:
        # Coordinator: cùng đồ thị LangGraph với /api/chat, trừ nút response (phát theo câu ở dưới).
        state = yield from _run_agents(state, stages)
        if 'plan' not in state:          # nhánh chặn hoặc hội thoại: câu trả lời đã có sẵn
            yield _event('delta', text=state['answer'])
        else:
            if state.get('notices'):
                yield _event('delta', text=' '.join(state['notices']) + ('' if state.get('complete') else '\n\n'))
            if state.get('complete'):
                state['trace'] = state['trace'] + [ready_made(state)]
            else:
                checked = yield from _sentence_events(state, make_deps())
                state['trace'] = state['trace'] + [response_kind(state['sources'])] + number_check_trace(checked)
        if counted:
            history.record(history.outcome(state['trace']), time.monotonic() - started)
        summary = [source_summary(s) for s in state.get('sources', [])]
        yield _event('done', sources=summary, trace=state['trace'], disclaimer=DISCLAIMER,
                     memory=memory_out(state), suggestion=state.get('suggestion'))
    except Exception:
        log.exception('Streaming chat pipeline error')
        if counted:
            history.record('error', time.monotonic() - started)
        yield _event('error', message=STREAM_ERROR_MESSAGE)


POINTS_BACK = re.compile(r'\b(?:mức|ngưỡng|con số|chỉ số|kết quả|khoảng|giới hạn|số)\s+(?:này|đó|trên)\b', re.IGNORECASE)


def _sentence_events(state: dict, deps: StreamDeps) -> Iterator[str]:
    """Các dòng delta theo câu; giá trị trả về (qua `yield from`) là CheckedAnswer, hoặc None khi bỏ kiểm.

    - ctx None (không có nguồn đã duyệt): phát theo câu, không kiểm, như v1 (không có dòng Number check).
    - Có ctx: câu vi phạm bị lược và log (chỉ số câu + số vi phạm, không log nội dung); cuối luồng thêm
      REMOVED_NOTE (filtered) hoặc thay bằng safe_fallback nếu không câu nào phát được (blocked).
    - Không sinh lại khi stream (ADR-REQ-DA-03-01). Lỗi giữa chừng: câu dở trong splitter bị bỏ, không flush.
    """
    question, sources, turns = state['question'], state['sources'], state['history']
    ctx = deps.context_for_turn(question, sources, turns)
    checking = ctx is not None
    parts = deps.answer_parts(question, sources, turns)
    splitter = deps.splitter_factory()
    fixer, voice = AttributionFixer(sources), Voice(question, already_said(sources))
    dropped_before = False
    emitted, unsupported = [], []
    removed = total = 0
    pending = ''   # câu không có chữ/số (khoảng trắng, ký hiệu) được gộp vào câu kế, không đếm

    def delta(text: str) -> str:
        emitted.append(text)
        return _event('delta', text=text)

    def sentences():
        for token in parts:
            yield from splitter.feed(token)
        yield from splitter.flush()

    try:
        for sentence in sentences():
            sentence, pending = pending + sentence, ''
            if not any(ch.isalnum() for ch in sentence):
                pending = sentence
                continue
            if not emitted:
                sentence = sentence.lstrip()
            if checking:
                total += 1
                verdict = deps.guard.check(sentence, ctx)
                if not verdict.ok:
                    removed += 1
                    dropped_before = True
                    unsupported.extend(n for n in verdict.unsupported if n not in unsupported)
                    log.warning('Number check: removed sentence %d, unsupported %s', total, list(verdict.unsupported))
                    continue
            if dropped_before and POINTS_BACK.search(sentence):
                continue   # câu này nhắc "mức này" của câu vừa bị lược, để lại sẽ thành câu cụt
            dropped_before = False
            sentence = voice.speak(fixer.fix(sentence))
            if sentence:
                yield delta(sentence)
    finally:
        close = getattr(parts, 'close', None)
        if close:
            close()   # đóng httpx.stream tới Ollama khi client ngắt hoặc lỗi (EC-17)

    if pending.strip() and emitted:
        yield delta(pending)   # phần đuôi chỉ có ký hiệu: không có chữ số nên không cần kiểm
    if checking and not emitted and not removed and (rest := rag.advice(sources) or ('' if state.get('notices') else rag.UNSURE_REPLY)):
        yield delta(rest)   # phần giọng nói bỏ hết các câu LLM viết: không để câu trả lời cụt
    if not checking:
        return None
    if removed == 0:
        status = 'passed'
    elif emitted:
        status = 'filtered'
        # Code đã nói mức của chỉ số, hoặc người hỏi kể bệnh lâu năm chứ không hỏi con số, thì không cần câu này.
        told = bool(already_said(sources))
        if asks_number(question) and not told and not any(ch.isdigit() for text in emitted for ch in text):
            yield delta('\n\n' + deps.removed_note)
    else:
        status = 'blocked'
        yield delta(deps.safe_fallback(sources))
    return deps.checked_answer(''.join(emitted), status, unsupported, removed, total, relabeled=fixer.fixed)


async def _closing(lines: Iterator[str]):
    """Phát generator đồng bộ qua threadpool và LUÔN đóng nó khi response kết thúc hoặc client ngắt.

    Starlette (1.10) không gọi close() cho iterator đồng bộ khi client ngắt, chỉ chờ GC. Đóng tường minh để
    finally của _sentence_deltas đóng kết nối Ollama ngay (EC-17). to_thread.run_sync không huỷ giữa chừng,
    nên lúc tới finally generator không còn đang chạy.
    """
    try:
        async for line in iterate_in_threadpool(lines):
            yield line
    finally:
        lines.close()

ABOUT = AboutService(
    artifacts=lambda: ROOT, availability=model_availability, llm=rag.MODEL, embedding=rag.EMBED,
    top_k=RETRIEVE_TOP_K, min_cosine=rag.RAG_THRESHOLD,
    number_guard='v2' if hasattr(number_guard, 'GuardContext') else 'v1', publisher_of=PUBLISHERS.get)


@app.get('/api/about')
def about():
    """Mô hình, dữ liệu, trợ lý và quy mô kho tri thức cho trang "Dữ liệu và mô hình" (REQ-DA-04, design 6c).

    Luôn 200: report thiếu → metrics null; Neo4j lỗi → kb null. Cache ngắn trong AboutService.
    """
    return ABOUT.get()

@app.post('/api/learning')
def learning(req: RLRequest):
    """Reinforcement Learning recommendation for educational modules."""
    path = ROOT / 'rl' / 'education_policy.zip'
    from ml.rl import TOPICS

    # Handle all-zeros state: user has completed all modules
    if sum(req.needs) == 0:
        return {
            'topic': 'Tất cả các chủ đề đã hoàn thành',
            'action': -1,
            'trace': ['Coordinator', 'Learning Agent (All modules completed)'],
            'disclaimer': 'Mô phỏng giáo dục; không phải chỉ định điều trị y khoa.',
            'status': 'completed',
            'message': 'Người dùng giả lập đã hoàn thành tất cả 4 chủ đề giáo dục hiện có. Không cần gợi ý thêm.'
        }

    if not path.exists():
        raise HTTPException(503, 'Chưa có mô hình RL đã huấn luyện. Vui lòng huấn luyện môi trường mô phỏng.')

    try:
        from stable_baselines3 import DQN
        model = DQN.load(path)
        action, _ = model.predict(np.array(req.needs, dtype=np.int8), deterministic=True)
        chosen_action = int(action)

        # Invariant: never recommend an already completed topic if unlearned topics exist
        overridden = req.needs[chosen_action] == 0
        if overridden:
            unlearned = [i for i, v in enumerate(req.needs) if v == 1]
            if unlearned:
                chosen_action = unlearned[0]

        return {
            'topic': TOPICS[chosen_action],
            'action': chosen_action,
            'trace': ['Coordinator', 'Learning Agent (DQN Policy)' + (' → quy tắc chọn chủ đề chưa học' if overridden else '')],
            'policy_overridden': overridden,
            'disclaimer': 'Mô phỏng giáo dục; không phải chỉ định điều trị y khoa.',
            'status': 'active'
        }
    except Exception as exc:
        log.exception(f"RL policy inference failure: {exc}")
        raise HTTPException(503, 'Lỗi khi thực thi mô hình học tăng cường.') from exc

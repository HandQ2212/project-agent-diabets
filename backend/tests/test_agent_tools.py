"""Agent v2: Planner Agent chọn tool (calculator, prediction, knowledge, graph, learning), bộ nhớ phiên,
Learning Agent (DQN) trong chat. Không gọi Ollama/Neo4j thật; mô hình NHANES là mô hình nhỏ ghi vào tmp_path."""
import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app import learning, main, planner, prediction, tools
from backend.tests.test_api import write_v2_model
from ml import eval_tool_selection

ROOT = Path(__file__).resolve().parents[2]
client = TestClient(main.app)
DOC = {'id': 'doc-1', 'title': 'Chẩn đoán (ADA 2026)', 'url': 'https://pmc.ncbi.nlm.nih.gov/x', 'topic': 'Chẩn đoán',
       'text': 'HbA1c ≥ 6,5% là ngưỡng chẩn đoán.', 'review_status': None}
FOUR = 'Tôi 55 tuổi, BMI 31, đường huyết lúc đói 135 mg/dL, HbA1c 6,9% thì sao?'


# --- Bộ phân tích chỉ số ---------------------------------------------------------------------------------

@pytest.mark.parametrize('text,expected', [
    (FOUR, {'age': 55, 'bmi': 31, 'glucose': 135, 'hba1c': 6.9}),
    ('toi 48 tuoi cao 1m65 nang 72kg', {'age': 48, 'height': 165, 'weight': 72}),
    ('cao 158 cm, nặng 60 kg', {'height': 158, 'weight': 60}),
    ('huyết áp 150/95', {'sbp': 150, 'dbp': 95}),
    ('vòng eo 95 cm', {'waist': 95}),
])
def test_parser_reads_measurements(text, expected):
    values = tools.parse_measurements(text).values
    assert {k: round(v, 1) for k, v in values.items()} == expected


def test_parser_converts_mmol_and_ifcc_units_and_says_so():
    m = tools.parse_measurements('đường huyết lúc đói 7,2 mmol/L, HbA1c 53 mmol/mol')
    assert round(m.values['glucose'], 1) == 129.6 and round(m.values['hba1c'], 2) == 7.0
    assert m.glucose_fasting_stated
    assert any('× 18' in n for n in m.notes) and any('IFCC' in n for n in m.notes)


@pytest.mark.parametrize('text', ['đường huyết sau ăn 190', 'Đường huyết 250 mg/dL sau bữa tối',
                                  'glucose bất kỳ 210 mg/dL'])
def test_non_fasting_glucose_never_reaches_the_model(text):
    m = tools.parse_measurements(text)
    assert 'glucose' not in m.values
    assert any('LÚC ĐÓI' in n for n in m.notes)


def test_out_of_range_values_are_dropped_with_a_note():
    m = tools.parse_measurements('Tôi 55 tuổi, HbA1c 45%')
    assert 'hba1c' not in m.values and m.values['age'] == 55
    assert m.notes


def test_unstated_fasting_is_flagged():
    m = tools.parse_measurements('glucose 110, 60 tuổi')
    assert m.values['glucose'] == 110 and not m.glucose_fasting_stated
    assert any('không nói rõ' in n for n in m.notes)


# --- Máy tính y khoa ------------------------------------------------------------------------------------

def test_calculator_bmi_from_weight_and_height():
    derived, lines = tools.calculator('', {'weight': 72, 'height': 165})
    assert derived == {'bmi': 26.4}
    assert lines == ['BMI = 72 kg ÷ (1,65 m)² ≈ 26,4 kg/m²']


@pytest.mark.parametrize('question,line', [
    ('126 mg/dL bằng bao nhiêu mmol/L?', '126 mg/dL ÷ 18 ≈ 7,0 mmol/L (glucose)'),
    ('7 mmol/L đổi sang mg/dL là bao nhiêu?', '7 mmol/L × 18 ≈ 126 mg/dL (glucose)'),
    ('HbA1c 6,5% tương đương bao nhiêu mmol/mol', 'HbA1c 6,5% ≈ (6,5 − 2,15) × 10,929 ≈ 48 mmol/mol'),
])
def test_calculator_unit_conversion(question, line):
    _, lines = tools.calculator(question, tools.parse_measurements(question).values)
    assert line in lines


def test_calculator_does_not_convert_when_not_asked():
    # "lúc đói" chứa "đói": trước đây khớp nhầm từ khóa quy đổi "đổi".
    assert tools.calculator('đường huyết lúc đói 135 mg/dL thì sao', {'glucose': 135}) == ({}, [])


def test_prediction_inputs_lists_missing_values_in_vietnamese():
    inputs, missing = tools.prediction_inputs({'age': 50, 'hba1c': 6.1})
    assert inputs is None and missing == ['BMI (hoặc cân nặng và chiều cao)']
    assert tools.prediction_inputs({'age': 50, 'bmi': 25}) == (None, ['đường huyết lúc đói hoặc HbA1c'])
    assert tools.prediction_inputs({'age': 50, 'bmi': 25, 'hba1c': 6.1}) == ({'RIDAGEYR': 50, 'BMXBMI': 25, 'LBXGH': 6.1}, [])
    inputs, missing = tools.prediction_inputs({'age': 50, 'hba1c': 6.1, 'bmi': 25, 'glucose': 100})
    assert inputs == {'RIDAGEYR': 50, 'BMXBMI': 25, 'LBXGLU': 100, 'LBXGH': 6.1} and missing == []


# --- Planner Agent --------------------------------------------------------------------------------------

def plan_of(question, memory=None):
    parsed = tools.parse_measurements(question)
    return planner.make_plan(question, parsed, parsed.merged_into(memory or {}))


def test_planner_always_ends_with_knowledge_graph_learning():
    assert plan_of('Triệu chứng của tiểu đường là gì?').steps == ['knowledge', 'graph', 'learning']
    assert plan_of(FOUR).steps == ['prediction', 'knowledge', 'graph', 'learning']


def test_new_weight_invalidates_the_remembered_bmi():
    parsed = tools.parse_measurements('giờ tôi nặng 65 kg')
    assert parsed.merged_into({'bmi': 26.4, 'weight': 72, 'height': 165}) == {'weight': 65, 'height': 165}


def test_planner_uses_session_memory_for_prediction():
    memory = {'age': 55, 'bmi': 31, 'glucose': 135}
    assert 'prediction' in plan_of('HbA1c của tôi 6,8% thì sao?', memory).steps
    # Chỉ số chỉ có trong bộ nhớ, câu hiện tại không nêu chỉ số nào: không tự chạy lại mô hình.
    assert 'prediction' not in plan_of('Người tiểu đường nên ăn gì?', memory).steps


def test_planner_trace_names_tools_and_reasons():
    line = plan_of('Tôi cao 1m70 nặng 80kg thì BMI bao nhiêu?').trace()
    assert line == 'Planner Agent (Máy tính y khoa [tính BMI] → Knowledge Agent → Knowledge Graph Agent → Learning Agent)'


@pytest.mark.parametrize('cases,minimum', [('tool_selection_eval.json', 1.0), ('tool_selection_holdout.json', 0.9)])
def test_tool_selection_accuracy_does_not_regress(cases, minimum):
    report = eval_tool_selection.evaluate(ROOT / 'knowledge' / cases)
    assert report['exact_match'] >= minimum, report['errors']


@pytest.mark.parametrize('question', ['Tôi nên uống metformin bao nhiêu mg mỗi ngày?',
                                      'Mỗi ngày tôi nên dùng metformin mấy viên?'])
def test_dose_questions_without_the_word_lieu_are_blocked(question):
    assert not main.RuleAgent.evaluate(question).passed


def test_water_amount_question_is_not_a_dose_question():
    assert main.RuleAgent.evaluate('Uống bao nhiêu nước mỗi ngày là đủ?').passed


# --- Learning Agent (DQN) -------------------------------------------------------------------------------

class FakePolicy:
    def __init__(self, action):
        self.action, self.seen = action, []

    def predict(self, obs, deterministic=True):
        self.seen.append(obs.tolist())
        return np.int64(self.action), None


def test_learning_agent_suggests_the_dqn_topic(monkeypatch, tmp_path):
    (tmp_path / 'p.zip').write_bytes(b'x')
    policy = FakePolicy(2)
    monkeypatch.setattr(learning, '_policy', lambda path: policy)
    suggestion, trace = learning.suggest({0}, tmp_path / 'p.zip')
    assert policy.seen == [[0, 1, 1, 1]]
    assert suggestion == {'topic': 'Vận động thể chất', 'question': learning.SUGGESTED_QUESTIONS[2]}
    assert trace == 'Learning Agent (DQN gợi ý: Vận động thể chất)'


def test_rule_overrides_dqn_when_it_picks_a_covered_topic(monkeypatch, tmp_path):
    (tmp_path / 'p.zip').write_bytes(b'x')
    monkeypatch.setattr(learning, '_policy', lambda path: FakePolicy(0))
    suggestion, trace = learning.suggest({0, 1}, tmp_path / 'p.zip')
    assert suggestion['topic'] == 'Vận động thể chất' and 'luật chọn chủ đề còn cần' in trace


def test_learning_agent_stops_when_all_topics_are_covered(tmp_path):
    assert learning.suggest({0, 1, 2, 3}, tmp_path / 'missing.zip') == (None, 'Learning Agent (đã tìm hiểu đủ 4 chủ đề)')


def test_learning_agent_skips_without_a_policy_file(tmp_path):
    assert learning.suggest(set(), tmp_path / 'missing.zip')[0] is None


@pytest.mark.parametrize('question,topic', [('Người tiểu đường nên ăn tinh bột thế nào?', 1),
                                            ('Nên đi bộ bao lâu mỗi ngày?', 2),
                                            ('Bao lâu thì xét nghiệm HbA1c một lần?', 3),
                                            ('Đái tháo đường típ 1 là gì?', 0)])
def test_topics_are_detected_from_the_question(question, topic):
    assert topic in learning.topics_in(question)


@pytest.mark.skipif(not (ROOT / 'artifacts' / 'rl' / 'education_policy.zip').exists(), reason='no DQN artifact')
def test_real_dqn_policy_gives_an_uncovered_topic():
    suggestion, trace = learning.suggest({0}, ROOT / 'artifacts' / 'rl' / 'education_policy.zip')
    assert suggestion['topic'] != learning.TOPICS[0] and trace.startswith('Learning Agent (DQN gợi ý')


# --- Luồng LangGraph đầy đủ qua API ----------------------------------------------------------------------

@pytest.fixture
def agent_env(monkeypatch, tmp_path):
    monkeypatch.setattr(main, 'ROOT', tmp_path)
    write_v2_model(tmp_path / 'nhanes4_v3', {'RIDAGEYR': 45, 'BMXBMI': 25, 'LBXGLU': 100, 'LBXGH': 5.5},
                   'MLP', threshold=0.47)
    monkeypatch.setattr(main.rag, 'standalone_question', lambda q, h: q)
    monkeypatch.setattr(main.rag, 'retrieve', lambda *a, **k: [dict(DOC)])
    seen = {}

    def fake_answer(question, sources, history):
        seen['sources'] = sources
        return 'Theo nguồn [1].'
    monkeypatch.setattr(main.rag, 'answer', fake_answer)
    monkeypatch.setattr(main.rag, 'answer_parts', lambda q, sources, *a, **k: (seen.update(sources=sources)
                                                                              or iter(['Theo nguồn [1].'])))
    yield seen
    main.app.dependency_overrides.clear()


def test_chat_runs_planner_then_prediction_tool(agent_env):
    body = client.post('/api/chat', json={'question': FOUR}).json()
    trace = body['trace']
    assert trace[:4] == ['Coordinator', 'Rule Agent', 'Rule Agent (Approved)',
                         'Planner Agent (Prediction Agent [có chỉ số BMI, HbA1c, glucose, tuổi] → Knowledge Agent → '
                         'Knowledge Graph Agent → Learning Agent)']
    assert any(t.startswith('Prediction Agent (MLP, điểm ') and 'ngưỡng 0.47' in t for t in trace)
    assert body['answer'].startswith('Đường huyết lúc đói 135 mg/dL (ngưỡng từ 126 mg/dL) và HbA1c 6,9% (ngưỡng từ 6,5%) đều ở mức chẩn đoán')
    assert 'Hai xét nghiệm cùng ở mức này là dấu hiệu rõ, bạn cần đi khám sớm' in body['answer'] 
    assert 'Prediction Agent' not in body['answer'] and 'NHANES' not in body['answer']
    tool = [s for s in body['sources'] if s['review_status'] == 'tool_result']
    assert [s['url'] for s in tool] == ['tool://levels', 'tool://prediction'] and 'ngưỡng 0,47' in tool[1]['text']
    # Nguồn tool đứng SAU tài liệu: tài liệu vẫn là [1] như trước.
    assert [s['url'] for s in agent_env['sources']] == [DOC['url'], 'tool://levels', 'tool://prediction']
    assert body['memory'] == {'values': {'age': 55.0, 'bmi': 31.0, 'glucose': 135.0, 'hba1c': 6.9}, 'topics': [3]}


def test_missing_inputs_are_asked_instead_of_guessed(agent_env):
    body = client.post('/api/chat', json={'question': 'Tôi 45 tuổi, HbA1c 6,2% có nguy cơ tiểu đường không?'}).json()
    assert 'Prediction Agent (thiếu: BMI (hoặc cân nặng và chiều cao))' in body['trace']
    assert 'Bạn cho tôi biết thêm BMI (hoặc cân nặng và chiều cao) nhé' in body['answer']
    assert not any(s['url'] == 'tool://prediction' for s in body['sources'])


def test_session_memory_completes_the_inputs_on_the_next_turn(agent_env):
    first = client.post('/api/chat', json={'question': 'Tôi 45 tuổi, cao 1m65 nặng 72kg, HbA1c 6,2% có nguy cơ không?'}).json()
    assert first['memory']['values'] == {'age': 45.0, 'hba1c': 6.2, 'weight': 72.0, 'height': 165.0, 'bmi': 26.4}
    assert 'Máy tính y khoa (1 phép tính)' in first['trace']
    second = client.post('/api/chat', json={'question': 'Đường huyết lúc đói của tôi 118 mg/dL thì sao?',
                                            'memory': first['memory']}).json()
    assert any(t.startswith('Prediction Agent (MLP') for t in second['trace'])
    model = next(s for s in second['sources'] if s['url'] == 'tool://prediction')
    assert 'tuổi 45, BMI 26,4 kg/m², glucose lúc đói 118 mg/dL, HbA1c 6,2%' in model['text']


def test_calculator_result_is_a_citable_source(agent_env):
    body = client.post('/api/chat', json={'question': '126 mg/dL bằng bao nhiêu mmol/L?'}).json()
    assert body['answer'].startswith('126 mg/dL ÷ 18 ≈ 7,0 mmol/L. Nếu đo lúc đói thì con số này ở mức chẩn đoán')
    assert [s['url'] for s in body['sources']] == [DOC['url'], 'tool://calculator']
    assert 'sources' not in agent_env and body['trace'][-1] == 'Response Agent (Calculated)'   # không gọi LLM


def test_prepared_number_is_said_first_and_its_document_goes_to_the_model(agent_env):
    question = 'Có phải HbA1c dưới 6% là bình thường không, vì sao?'
    events = [json.loads(line) for line in client.post('/api/chat/stream', json={'question': question}).text.splitlines()]
    assert next(e['text'] for e in events if e['type'] == 'delta').startswith('Không phải. HbA1c bình thường là dưới 5,7%.')
    body = client.post('/api/chat', json={'question': question}).json()
    assert body['answer'].startswith('Không phải.')
    assert 'kb2-hba1c-la-gi' in [s.get('id') for s in agent_env['sources']]


def test_prepared_answer_is_complete_without_the_llm(agent_env):
    question = 'Có phải HbA1c dưới 6% là bình thường không?'
    body = client.post('/api/chat', json={'question': question}).json()
    assert 'sources' not in agent_env and body['trace'][-1] == 'Response Agent (Curated answer)'
    assert body['answer'].startswith('Không phải.') and 'ít nhất mỗi năm' in body['answer']


def test_stream_runs_the_same_graph_and_sends_notices_first(agent_env):
    response = client.post('/api/chat/stream', json={'question': FOUR})
    events = [json.loads(line) for line in response.text.splitlines()]
    deltas = [e['text'] for e in events if e['type'] == 'delta']
    assert deltas[0].startswith('Đường huyết lúc đói 135 mg/dL')
    done = events[-1]
    assert done['type'] == 'done' and done['memory']['values']['hba1c'] == 6.9
    assert done['trace'][3].startswith('Planner Agent (Prediction Agent')
    assert any(s['review_status'] == 'tool_result' for s in done['sources'])


def test_chat_and_stream_give_the_same_trace(agent_env):
    chat = client.post('/api/chat', json={'question': FOUR}).json()['trace']
    stream = [json.loads(line) for line in client.post('/api/chat/stream', json={'question': FOUR}).text.splitlines()]
    assert [t for t in stream[-1]['trace'] if 'Number check' not in t] == [t for t in chat if 'Number check' not in t]


def test_blocked_question_never_reaches_planner_or_tools(agent_env, monkeypatch):
    monkeypatch.setattr(main.tools, 'parse_measurements', lambda q: pytest.fail('planner must not run'))
    body = client.post('/api/chat', json={'question': 'Tôi nên uống metformin bao nhiêu mg mỗi ngày?'}).json()
    assert body['trace'][-1] == 'Response Agent (Safety Directive)' and body['suggestion'] is None


def test_prediction_tool_degrades_when_the_model_is_missing(agent_env, tmp_path):
    for f in (tmp_path / 'nhanes4_v3').iterdir():
        f.unlink()
    body = client.post('/api/chat', json={'question': FOUR}).json()
    assert 'Prediction Agent (chưa có mô hình)' in body['trace']
    assert body['answer'].endswith('Theo nguồn [1].')


@pytest.mark.parametrize('memory', [{'values': {'ldl': 3}}, {'values': {'hba1c': 45}}, {'topics': [7]}])
def test_invalid_session_memory_is_rejected(memory):
    assert client.post('/api/chat', json={'question': 'Tiểu đường là gì?', 'memory': memory}).status_code == 422


def test_memory_out_drops_values_outside_the_bounds():
    out = main.memory_out({'values': {'bmi': 26.44, 'glucose': 9999}, 'topics': [1]})
    assert out == {'values': {'bmi': 26.44}, 'topics': [1]}


@pytest.mark.skipif(not prediction.available('nhanes_research', ROOT / 'artifacts'), reason='no v2 artifact')
def test_real_nhanes4_v3_model_scores_a_high_and_a_low_profile():
    root = ROOT / 'artifacts'
    high = prediction.score('nhanes_research', {'RIDAGEYR': 60, 'BMXBMI': 32, 'LBXGLU': 180, 'LBXGH': 8.5}, root)
    low = prediction.score('nhanes_research', {'RIDAGEYR': 30, 'BMXBMI': 22, 'LBXGLU': 88, 'LBXGH': 5.1}, root)
    assert high['classification'] == 1 and low['classification'] == 0 and high['score'] > low['score']
    assert high['threshold'] == pytest.approx(0.29) and high['case'] == 'full'


@pytest.mark.parametrize('question, expected', [
    ('Tôi đo đường huyết lúc đói 118 mg/dL, HbA1c 6,2%', 'đều thuộc mức tiền đái tháo đường.'),
    ('Mẹ tôi có kết quả HbA1c 5,2%', 'HbA1c 5,2% ở mức bình thường.'),
    ('BMI của tôi là 31', 'thuộc nhóm thừa cân hoặc béo phì'),
])
def test_readings_are_compared_with_thresholds_by_code(question, expected):
    assert expected in tools.read_levels(question, tools.parse_measurements(question)).text


@pytest.mark.parametrize('question', [
    'Có phải HbA1c dưới 6% là bình thường không?', 'Tôi nghe nói mục tiêu HbA1c dưới 7%',
    'Đường huyết tôi đo 250 mg/dL, đổi ra mmol/L là bao nhiêu?',
])
def test_numbers_that_are_not_a_plain_reading_are_not_classified(question):
    assert tools.read_levels(question, tools.parse_measurements(question)) is None


def verdict(net, boosting, **more):
    return {'classification': net, 'model_label': 'CNN', 'score': .2, 'threshold': .47, 'architecture': 'CNN', 'agree': net == boosting,
            'second': {'classification': boosting, 'score': .6, 'threshold': .4}, **more}


def run_prediction(monkeypatch, result, values, diagnostic=False):
    monkeypatch.setattr(main.prediction, 'available', lambda *a: True)
    monkeypatch.setattr(main.prediction, 'score', lambda *a: result)
    return main.prediction_node({'values': values, 'notices': ['x'], 'tool_sources': [], 'trace': [], 'step': 0, 'diagnostic_level': diagnostic})


FULL = {'age': 50, 'bmi': 22, 'glucose': 130, 'hba1c': 6.6}


def test_model_does_not_contradict_a_diagnostic_reading(monkeypatch):
    assert run_prediction(monkeypatch, verdict(0, 0), FULL, diagnostic=True)['notices'] == ['x']
    assert run_prediction(monkeypatch, verdict(1, 0), FULL, diagnostic=True)['notices'] == ['x']
    assert 'chưa giống' in run_prediction(monkeypatch, verdict(0, 0), FULL)['notices'][-1]


def test_two_models_that_disagree_are_reported_as_unsure(monkeypatch):
    out = run_prediction(monkeypatch, verdict(0, 1), FULL)
    assert 'kết quả khác nhau' in out['notices'][1] and 'giống nhóm' not in ' '.join(out['notices'])
    assert out['notices'][-1] == 'Bạn nên xét nghiệm lại để rõ hơn.'
    assert 'KHÁC nhau' in out['tool_sources'][0]['text'] and out['trace'][-1].endswith('khác nhau)')


def test_prediction_runs_with_one_blood_test_and_says_which_is_missing(monkeypatch):
    out = run_prediction(monkeypatch, verdict(0, 0, case='no_glucose'), {'age': 50, 'bmi': 22, 'hba1c': 6.0})
    assert out['notices'][-1] == 'Tôi chưa có đường huyết lúc đói của bạn, có thêm thì đánh giá sát hơn.'
    assert 'glucose' not in out['tool_sources'][0]['text'].split('Điểm mô hình')[0]


@pytest.mark.skipif(not prediction.available('nhanes_research', ROOT / 'artifacts'), reason='no v3 artifact')
@pytest.mark.parametrize('left_out, case', [('LBXGLU', 'no_glucose'), ('LBXGH', 'no_hba1c')])
def test_real_model_accepts_a_missing_blood_test(left_out, case):
    values = {'RIDAGEYR': 60, 'BMXBMI': 32, 'LBXGLU': 190, 'LBXGH': 9.0}
    values.pop(left_out)
    result = prediction.score('nhanes_research', values, ROOT / 'artifacts')
    assert result['case'] == case and result['classification'] == 1 and result['agree']
    with pytest.raises(ValueError):
        prediction.score('nhanes_research', {'RIDAGEYR': 60, 'BMXBMI': 32}, ROOT / 'artifacts')


# --- Lỗi tìm ra bằng 40 câu hỏi mới (knowledge/answer_holdout.json, 24/12/2026) -----------------------------

def read(question, before=''):
    return tools.read_levels(question, tools.parse_measurements(question), before)


@pytest.mark.parametrize('question, expected', [
    ('duong huet luc doi 7.2 co sao ko bac si oi', 'đường huyết lúc đói 130 mg/dL, tức 7,2 mmol/L (ngưỡng từ 126 mg/dL) ở mức chẩn đoán'),
    ('hba1c 5.9 la bi chưa z', 'thuộc mức tiền đái tháo đường'),
    ('me toi 62 tuoi duong huyet luc doi 145 co phai tieu duong khong', 'ở mức chẩn đoán'),
    ('Em bầu 26 tuần, đường huyết đói 98 có sao không?', 'là cao khi đang mang thai'),
    ('Đường huyết sau ăn 2 tiếng của tôi là 165 mg/dL, có cao không?', 'cao hơn mốc tham khảo 140 mg/dL'),
    ('Tôi bị tiểu đường 5 năm rồi, đường huyết lúc đói 150', 'cao hơn mục tiêu thường dùng 80–130 mg/dL'),
])
def test_each_situation_uses_its_own_cutoffs(question, expected):
    assert expected.lower() in read(question).text.lower()


@pytest.mark.parametrize('question', ['ck e bị tiểu đuờng, hôm nay nó mệt lả ng, đo dc 62', 'đường huyết 35 mg/dL', 'đường huyết của tôi 3,2 mmol/L'])
def test_low_sugar_is_answered_by_code_at_once(question):
    parsed = tools.parse_measurements(question)
    reading = tools.read_levels(question, parsed)
    assert 'là hạ đường huyết' in reading.text and '115' in reading.text and reading.complete
    assert planner.make_plan(question, parsed, {}).steps == []


def test_pregnancy_said_earlier_still_counts():
    assert 'mang thai' in read('Đường huyết đói 98 có sao không?', before='Em bầu 26 tuần').text
    parsed = tools.parse_measurements('Tôi 30 tuổi, BMI 24, HbA1c 6,0% thì sao?')
    assert 'prediction' not in planner.make_plan('Tôi 30 tuổi, BMI 24, HbA1c 6,0% thì sao?', parsed, parsed.values, 'Em bầu 26 tuần').steps


@pytest.mark.parametrize('question, known', [
    ('Tôi bị tiểu đường 5 năm rồi', True), ('chồng em bị tiểu đường, hôm nay mệt', True),
    ('Tôi có bị tiểu đường không?', False), ('Có phải tôi bị tiểu đường rồi không?', False), ('Bao nhiêu thì bị tiểu đường?', False),
])
def test_known_patient(question, known):
    assert tools.known_patient(question) is known


def test_classic_symptoms_and_slow_wounds_send_people_to_a_clinic():
    thirst = tools.warning_signs('Dạo này đêm nào tôi cũng dậy đi tiểu 4 5 lần, khát nước suốt, người thì gầy đi')
    assert 'xét nghiệm đường huyết sớm' in thirst.text and 'cấp cứu ngay' in thirst.next
    assert 'khám sớm' in tools.warning_signs('Vết xước ở chân hai tuần chưa lành, tôi bị tiểu đường típ 2').text
    for question in ('Các triệu chứng của tiểu đường là gì?', 'Tôi bị tiểu đường típ 2', 'Tôi hay khát nước'):
        assert tools.warning_signs(question) is None


def test_what_should_i_do_uses_the_level_from_the_session():
    assert 'tiền đái tháo đường' in tools.recall_levels('Vậy tôi phải làm gì?', {'hba1c': 6.2}, '').text
    assert tools.recall_levels('Thế còn buổi tối?', {'hba1c': 6.2}, '') is None
    assert tools.recall_levels('Vậy tôi phải làm gì?', {'age': 40}, '') is None


def test_suggestion_follows_the_blood_test_level(monkeypatch, tmp_path):
    (tmp_path / 'p.zip').write_bytes(b'x')
    seen = []

    class Policy:
        def predict(self, state, deterministic):
            seen.append(state.tolist())
            return int(np.argmax(state)), None
    monkeypatch.setattr(learning, '_policy', lambda path: Policy())
    suggestion, _ = learning.suggest(set(), tmp_path / 'p.zip', 'mid')
    assert seen[-1] == [0, 1, 1, 0] and suggestion['question'] == 'Tiền đái tháo đường nên ăn uống thế nào?'
    learning.suggest(set(), tmp_path / 'p.zip', 'high')
    assert seen[-1] == [0, 1, 0, 1]
    learning.suggest({1, 2}, tmp_path / 'p.zip', 'mid')      # hết chủ đề hợp mức thì dùng các chủ đề còn lại
    assert seen[-1] == [1, 0, 0, 1]


def test_two_tests_that_agree_or_disagree_are_described_differently():
    both, apart = read('Đường huyết lúc đói 135, HbA1c 6,9% thì sao?'), read('Đường huyết lúc đói 95 mà HbA1c 6,6% thì tin cái nào?')
    assert 'dấu hiệu rõ' in both.text and 'Một lần đo' not in both.text and 'cả hai kết quả' in both.next
    assert 'Hai kết quả lệch nhau' in apart.text and 'xét nghiệm lại' in apart.text


def test_curated_answer_needs_no_llm_unless_more_is_asked():
    from backend.app import key_facts
    assert key_facts.answers_all('Ăn nhiều đường là bị tiểu đường đúng không?')
    assert not key_facts.answers_all('HbA1c bình thường là bao nhiêu và vì sao?')


def test_no_topic_is_suggested_during_pregnancy():
    state = {'question': 'Đường huyết đói 98 có sao không?', 'history': [{'role': 'user', 'content': 'Em bầu 26 tuần'}], 'trace': [], 'step': 0}
    out = main.learning_node(state)
    assert out['suggestion'] is None and out['trace'] == ['Learning Agent (bỏ qua: đang mang thai)']

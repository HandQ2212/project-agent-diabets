"""ClinicalEngine (Bước 4): đồ thị LangGraph cài giao diện `ChatEngine`.

    SafetyGateEngine (luật, Bước 3 — có thể dừng luồng)
      └─ ClinicalEngine
           extract ──► understand ──► orchestrate ──► (Composer stream)
           (parser       (LLM: ý định,    (chính sách tất định + Clinical
            tất định,     cấp cứu lớp 2)   Interview: hỏi gì / gọi mô hình /
            trí nhớ hỏi)                   trả lời)

Đồ thị chỉ chạy phần "suy nghĩ" (nhanh, có kết quả `ClinicalState` đầy đủ để audit); phần viết câu trả lời được stream
sau đó để người dùng thấy chữ ngay. `ClinicalState` của mỗi lượt được giữ ở `last_state` (Bước 9 sẽ lưu vào DB).
"""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from backend.app.engine import ChatTurn, EngineEvent
from backend.clinical.composer import POSSIBLE_EMERGENCY_REPLIES, compose
from backend.clinical.extract.parser import Facts, parse_conversation, user_messages
from backend.clinical.agents import activate
from backend.clinical.interview import Memory, memory_from
from backend.clinical.memory.link import history_summary, linked_patient, merge_profile, save_turn
from backend.clinical.knowledge.graph import get_graph
from backend.clinical.llm import LLM, get_llm
from backend.clinical.orchestrator import Plan, plan
from backend.clinical.safety.extract import GlucoseReading
from backend.clinical.safety.triage import RANK, get_triage_engine
from backend.clinical.state import ClinicalState, PatientContext
from backend.clinical.understand import Understanding, understand
from backend.clinical.verifier import check_answer


class GraphState(TypedDict, total=False):
    turn: ChatTurn
    facts: Facts
    n_current: int
    memory: Memory
    understanding: Understanding
    plan: Plan
    clinical: ClinicalState
    trace: list[str]


def turn_facts(turn: ChatTurn) -> tuple[Facts, int, list[str]]:
    """Dữ kiện từ hội thoại, bổ sung bằng hồ sơ nếu người dùng đồng ý (Bước 9)."""
    facts, n_current = parse_conversation(user_messages(turn.question, turn.history))
    notes: list[str] = []
    patient = linked_patient(turn.patient_id)
    if patient is not None:
        notes = merge_profile(facts, patient)
        facts.history = history_summary(patient.id)
    return facts, n_current, notes


def conversation_context(turn: ChatTurn) -> tuple[PatientContext | None, list[GlucoseReading]]:
    """Cho Safety Gate: hồ sơ suy ra từ hội thoại (+ hồ sơ đã lưu) + lần đo của lượt trước đã rõ đơn vị."""
    facts, n_current, _ = turn_facts(turn)
    return facts.context(), facts.resolved_previous_glucose(n_current)


class ClinicalEngine:
    name = 'clinical'

    def __init__(self, llm: LLM | None = None, retriever=None):
        self.llm = llm or get_llm()
        self.retriever = retriever          # None → get_retriever() khi cần (lần đầu trả lời kiến thức)
        self.triage = get_triage_engine()
        self.last_state: ClinicalState | None = None
        g = StateGraph(GraphState)
        g.add_node('extract', self._extract)
        g.add_node('understand', self._understand)
        g.add_node('orchestrate', self._orchestrate)
        g.add_edge(START, 'extract')
        g.add_edge('extract', 'understand')
        g.add_edge('understand', 'orchestrate')
        g.add_edge('orchestrate', END)
        self.graph = g.compile()

    def ready(self) -> bool:
        return True          # phần tất định luôn chạy; LLM lỗi thì rơi về từ khoá (ghi trong trace)

    # ---- các nút ----------------------------------------------------------------------------------------------------
    def _extract(self, s: GraphState) -> dict[str, Any]:
        turn = s['turn']
        facts, n_current, profile_notes = turn_facts(turn)
        triage = self.triage.assess(turn.question, facts.context(), facts.resolved_previous_glucose(n_current))
        clinical = ClinicalState(patient_context=facts.context(), observations=facts.observations(),
                                 triage=triage.to_state())
        trace = [f'Trích xuất: {len(clinical.observations)} chỉ số, trạng thái {facts.diabetes_status}'
                 + (f' ({facts.status_source})' if facts.status_source else '')] + facts.notes + profile_notes
        return {'facts': facts, 'n_current': n_current, 'clinical': clinical, 'trace': trace,
                'memory': memory_from(turn.question, turn.history)}

    def _understand(self, s: GraphState) -> dict[str, Any]:
        turn = s['turn']
        u = understand(self.llm, turn.question, turn.history, s['facts'], s['n_current'])
        trace = [*s['trace'], f'Hiểu câu hỏi ({u.source}{"/" + self.llm.name if u.source == "llm" else ""}): '
                              f'intent={u.intent}, phạm vi={"có" if u.in_scope else "không"}']
        if u.error:
            trace.append(f'LLM không dùng được, dùng từ khoá: {u.error[:120]}')
        if u.rejected_evidence:
            trace.append(f'LLM báo cấp cứu nhưng bằng chứng không có trong tin nhắn → bỏ: "{u.rejected_evidence[:80]}"')
        clinical = s['clinical'].model_copy(update={
            'intent': u.intent, 'scope': 'diabetes' if u.in_scope else 'out_of_scope'})
        return {'understanding': u, 'clinical': clinical, 'trace': trace}

    def _orchestrate(self, s: GraphState) -> dict[str, Any]:
        p = plan(s['understanding'], s['facts'], s['memory'], s['turn'].question)
        specialists: list[str] = []
        agent_trace: list[str] = []
        if p.kind == 'knowledge':
            act = activate(s['understanding'].intent, s['turn'].question, s['facts'], get_graph(),
                           s['understanding'].medication_change)
            p.data['activation'] = act
            specialists = act.all
            agent_trace = [f'Agent: {", ".join(act.all) or "không (RAG chung)"}'
                           + (f' — {"; ".join(act.reasons)}' if act.reasons else '')]
        elif p.kind in ('risk_result', 'diagnostic_range', 'risk_incomplete', 'risk_not_applicable'):
            specialists = ['diagnosis']                 # Diagnosis Agent: công cụ mô hình nguy cơ
        clinical = s['clinical'].model_copy(update={
            'next_action': p.next_action, 'missing_information': p.missing, 'required_specialists': specialists,
            'predictions': [p.prediction] if p.prediction else []})
        trace = [*s['trace'], f'Orchestrator: {p.next_action} ({p.kind})'
                              + (f', thiếu: {", ".join(p.missing)}' if p.missing else ''), *p.trace, *agent_trace]
        return {'plan': p, 'clinical': clinical, 'trace': trace}

    # ---- stream -----------------------------------------------------------------------------------------------------
    def stream(self, turn: ChatTurn) -> Iterator[EngineEvent]:
        out = self.graph.invoke({'turn': turn})
        p, u, facts, trace = out['plan'], out['understanding'], out['facts'], list(out['trace'])
        clinical: ClinicalState = out['clinical']

        # Lớp an toàn thứ hai: chỉ NÂNG mức, không dừng luồng.
        if u.llm_emergency and RANK.get(clinical.triage.level, 0) < RANK['emergency']:
            kind, evidence = u.llm_emergency
            yield EngineEvent('emergency', text=f'Có thể là tình huống cấp cứu ({kind}: "{evidence}"). Nếu đúng như '
                                                f'vậy, hãy gọi 115 hoặc đến cơ sở cấp cứu gần nhất ngay.')
            trace.append(f'Lớp an toàn LLM nâng cảnh báo: {kind} — "{evidence}"')
            clinical = clinical.model_copy(update={'triage': clinical.triage.model_copy(
                update={'red_flags': [*clinical.triage.red_flags, f'LLM:{kind}']})})
            if p.kind in ('knowledge', 'out_of_scope', 'greeting'):
                # Không trả lời kiến thức chung cho một tình huống có thể là cấp cứu.
                p = Plan('answer', 'possible_emergency', data={'kind': kind}, replies=POSSIBLE_EMERGENCY_REPLIES)
                trace.append('Thay câu trả lời kiến thức bằng hướng dẫn an toàn')

        evidence: list[str] = []
        texts: list[str] = []
        for text in compose(p, facts, self.llm, turn.question, turn.history, trace, self.retriever, evidence):
            texts.append(text)
            yield EngineEvent('delta', text=text)
        if p.replies:
            yield EngineEvent('clarify', questions=p.replies)
        # Clinical Verifier mức câu trả lời (dự đoán đúng intended_use, độ tin cậy, không gọi là chẩn đoán).
        findings = check_answer(clinical, ''.join(texts))
        for f in findings:
            trace.append(f'Verifier [{f.rule}]: {f.detail}')
        trace.append('Verifier: ' + ('đạt' if not findings else f'{len(findings)} vấn đề mức câu trả lời'))
        self.last_state = clinical.model_copy(update={'trace': trace, 'evidence': evidence,
                                                      'safety_verified': not findings})
        if turn.patient_id and linked_patient(turn.patient_id) is not None:
            save_turn(turn.patient_id, facts, out['n_current'], self.last_state, trace)
            self.last_state = self.last_state.model_copy(update={'trace': trace})
        yield EngineEvent('done', trace=trace)

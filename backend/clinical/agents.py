"""4 agent chuyên môn + Data Agent (Bước 7) — VAI TRÒ LOGIC, không phải 5 lần gọi model.

Thiết kế (docs/design/01_AGENT_DCIS.md §2): một LLM, khác quy tắc + công cụ; Orchestrator chỉ kích hoạt agent cần thiết.
Mỗi agent được kích hoạt đóng góp vào MỘT lần sinh câu trả lời:
- truy xuất tri thức lọc theo chuyên khoa của nó (`Retriever.search(specialties=…)`),
- quy tắc riêng thêm vào system prompt,
- ghi chú tất định từ công cụ (Data Agent: các lần đo; Complication/Diagnosis: quan hệ trong Knowledge Graph),
- Treatment Agent: nhận ra yêu cầu đổi/ngừng/liều thuốc → câu mở đầu cố định "không tư vấn liều", LLM chỉ giải thích.

Kích hoạt TẤT ĐỊNH (dễ kiểm thử, giải thích được): ý định từ bước Hiểu câu hỏi + từ khoá + loại thực thể KG trong câu.
Tối đa 2 agent chuyên môn / lượt (thêm Data Agent khi có ≥ 2 lần đo hoặc hỏi về xu hướng).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend.clinical.extract.parser import Facts
from backend.clinical.knowledge.graph import KnowledgeGraph
from backend.clinical.safety.text import Text, find_terms, fold

AGENTS = ('diagnosis', 'treatment', 'lifestyle', 'complication')
SPECIALTIES = {
    'diagnosis': {'general', 'classification', 'symptoms', 'screening_diagnosis', 'lab_interpretation', 'pregnancy'},
    'treatment': {'medications', 'glycemic_targets', 'monitoring', 'hypoglycemia'},
    'lifestyle': {'nutrition', 'physical_activity', 'lifestyle', 'mental_health', 'risk_prevention'},
    'complication': {'complications', 'acute_complications'},
}
INTENT_AGENT = {'diagnosis_question': 'diagnosis', 'risk_assessment': 'diagnosis', 'medication': 'treatment',
                'lifestyle': 'lifestyle', 'complication': 'complication'}
KEYWORDS = {
    'treatment': ['mục tiêu', 'thuốc', 'insulin', 'metformin', 'glucophage', 'gliclazide', 'diamicron', 'glimepiride', 'sitagliptin',
                  'empagliflozin', 'dapagliflozin', 'jardiance', 'forxiga', 'semaglutide', 'ozempic', 'liraglutide',
                  'liều', 'tiêm', 'chích', 'bút tiêm', 'uống thuốc', 'tác dụng phụ', 'mục tiêu hba1c', 'mục tiêu đường huyết',
                  'đo đường huyết tại nhà', 'máy đo', 'hạ đường huyết'],
    'lifestyle': ['ăn uống', 'nên ăn', 'ăn gì', 'được ăn', 'ăn được', 'kiêng', 'ăn kiêng', 'món', 'uống rượu', 'rượu', 'bia', 'thực đơn', 'chế độ ăn', 'tinh bột', 'cơm', 'trái cây', 'đường ăn',
                  'tập', 'thể dục', 'vận động', 'đi bộ', 'giảm cân', 'cân nặng', 'ngủ', 'căng thẳng', 'stress', 'hút thuốc',
                  'thuốc lá', 'phòng ngừa', 'phòng bệnh'],
    'complication': ['biến chứng', 'thận', 'mắt', 'võng mạc', 'thần kinh', 'tê bì', 'bàn chân', 'loét', 'tim mạch',
                     'đột quỵ', 'ceton', 'nhiễm toan', 'khám mắt', 'đạm niệu', 'albumin', 'phù', 'nước tiểu có bọt',
                     'ngày ốm', 'bị ốm', 'sốt', 'nôn', 'tiêu chảy', 'cảm cúm'],
    'diagnosis': ['chẩn đoán', 'xét nghiệm', 'triệu chứng', 'dấu hiệu', 'có bị', 'hba1c là', 'tiêu chuẩn', 'sàng lọc',
                  'tiền tiểu đường', 'típ 1', 'típ 2', 'type 1', 'type 2', 'khác nhau', 'thai kỳ', 'nghiệm pháp',
                  'là gì', 'loại nào', 'những loại', 'đổi sang', 'quy đổi', 'mmol', 'mg/dl', 'mỡ máu', 'cholesterol'],
}
# Loại thực thể KG → agent (thực thể "đái tháo đường" quá chung, đã bỏ trong KnowledgeGraph.docs_for/link ở đây).
ENTITY_AGENT = {'Complication': 'complication', 'Symptom': 'diagnosis', 'Test': 'diagnosis', 'Prevention': 'lifestyle',
                'RiskFactor': 'lifestyle'}
PRIORITY = {'treatment': 0, 'complication': 1, 'diagnosis': 2, 'lifestyle': 3}   # an toàn thuốc / biến chứng trước

INSTRUCTIONS = {
    'diagnosis': 'Vai trò chẩn đoán: giải thích tiêu chuẩn và xét nghiệm; luôn nói kết quả cần bác sĩ xác nhận, triệu '
                 'chứng không đủ để chẩn đoán; phân biệt nguy cơ với chẩn đoán.',
    'treatment': 'Vai trò điều trị: chỉ GIẢI THÍCH thuốc (tác dụng, tác dụng phụ, lưu ý). Tuyệt đối không nêu liều, số '
                 'viên, số đơn vị; không khuyên bắt đầu, ngừng, đổi hay tăng giảm thuốc — việc đó do bác sĩ điều trị quyết '
                 'định.',
    'lifestyle': 'Vai trò lối sống: lời khuyên ăn uống, vận động, giấc ngủ, rượu bia, thuốc lá cụ thể, thực hiện được; '
                 'không hứa chữa khỏi.',
    'complication': 'Vai trò biến chứng: nêu dấu hiệu cần đi khám và lịch khám tầm soát theo tài liệu; dấu hiệu nặng thì '
                    'khuyên đi khám ngay.',
    'data': 'Có dữ liệu đo của người dùng ở mục DỮ LIỆU NGƯỜI DÙNG: chỉ mô tả, không suy ra chẩn đoán từ vài lần đo.',
}

# Yêu cầu về liều / ngừng / đổi thuốc (trên chữ bỏ dấu). Động từ bỏ dấu mơ hồ — 'dung' (dừng/dùng/dụng), 'bo' (bỏ/bố/bộ)
# — chỉ tính khi người dùng gõ hoàn toàn không dấu; có dấu thì kiểm bằng DOSE_ACCENTED.
def _dose_rx(verbs: str) -> re.Pattern:
    return re.compile(
        rf'(?:\b(?:{verbs})\s+(?:\w+\s+){{0,2}}?'
        r'(?:lieu|thuoc|insulin|tiem|chich|uong|metformin|vien)\b'
        r'|\bbao nhieu\s+(?:vien|don vi|ui|mg|lieu|ong|but|lan)\b'
        r'|\b(?:uong|tiem|chich)\s+(?:them|bot|may|bao nhieu|gap doi|nhieu hon|it hon)\b'
        r'|\bco nen\s+(?:\w+\s+){0,2}?(?:ngung|bo|dung|uong|tiem|chich|doi|tang|giam)\b'
        r'|\blieu\s+(?:dung|luong|bao nhieu|the nao|nhu the nao|cua)\b|\bmay\s+(?:vien|don vi)\b'
        r'|\b(?:tu|tu y)\s+(?:dieu chinh|chinh)\b)')


DOSE_REQUEST = _dose_rx('tang|giam|doi|ngung|thoi|nghi|cat|tu bo|tu ngung|bo|dung')     # tin nhắn không dấu
DOSE_REQUEST_SAFE = _dose_rx('tang|giam|doi|ngung|thoi|nghi|cat')                     # tin nhắn có dấu
DOSE_ACCENTED = re.compile(r'\b(?:dừng|bỏ|tự bỏ)\s+(?:\w+\s+){0,2}?(?:liều|thuốc|insulin|tiêm|chích|uống|metformin|viên)\b')
DOSE_REPLY = ('Mình không thể tư vấn liều dùng hay việc bắt đầu, ngừng, đổi hoặc tăng giảm thuốc — việc này cần bác sĩ '
              'điều trị quyết định dựa trên tình trạng cụ thể của bạn. Nếu cần gấp (quên liều, uống nhầm, tác dụng phụ), '
              'hãy hỏi bác sĩ hoặc dược sĩ, hoặc đọc tờ hướng dẫn trong hộp thuốc. Dưới đây là thông tin chung để bạn '
              'trao đổi với bác sĩ:')
MY_DATA_WORDS = ['của tôi', 'của mình', 'của em', 'hồ sơ', 'nhật ký', 'chỉ số của', 'kết quả của', 'tình hình']
TREND_WORDS = ['xu hướng', 'các lần đo', 'mấy lần đo', 'gần đây', 'tuần này', 'mấy hôm', 'dạo này', 'lên xuống', 'dao động']


@dataclass
class Activation:
    agents: list[str]                          # chuyên môn, theo thứ tự ưu tiên
    data: bool = False                         # Data Agent
    dose: bool = False                         # yêu cầu liều/ngừng/đổi thuốc (luật hoặc LLM)
    reasons: list[str] = field(default_factory=list)

    @property
    def all(self) -> list[str]:
        return self.agents + (['data'] if self.data else [])


def activate(intent: str, question: str, facts: Facts, graph: KnowledgeGraph | None = None,
             llm_medication_change: bool = False) -> Activation:
    t = Text.of(question)
    votes: dict[str, list[str]] = {}
    if intent in INTENT_AGENT:
        votes.setdefault(INTENT_AGENT[intent], []).append(f'ý định {intent}')
    for agent, words in KEYWORDS.items():
        found = find_terms(t, words, negatable=False)
        if found:
            votes.setdefault(agent, []).append('từ khoá "' + t.t[found[0].start:found[0].end] + '"')
    if graph is not None:
        for eid in graph.link(question):
            agent = ENTITY_AGENT.get(graph.entities[eid]['label'])
            if agent and eid != 'dtd':
                votes.setdefault(agent, []).append(f'thực thể {eid}')
    dose = dose_request(question)
    if dose or llm_medication_change:
        votes.setdefault('treatment', []).append('yêu cầu về liều/ngừng/đổi thuốc ('
                                                 + ('luật' if dose else 'LLM') + ')')
    if not votes and intent == 'general_knowledge':
        votes['diagnosis'] = ['câu hỏi kiến thức chung (định nghĩa, phân loại, xét nghiệm)']
    # Ý định đứng đầu; còn lại theo số lý do rồi theo ưu tiên an toàn.
    ranked = sorted(votes, key=lambda a: (INTENT_AGENT.get(intent) != a, -len(votes[a]), PRIORITY[a]))[:2]
    real = [g for g in facts.glucose if not g.hypothetical]
    data = len(real) >= 2 or (bool(real) and bool(t.has(TREND_WORDS))) or \
        (bool(facts.history) and bool(t.has(TREND_WORDS + MY_DATA_WORDS)))
    reasons = [f'{a}: {", ".join(votes[a][:3])}' for a in ranked]
    if data:
        reasons.append(f'data: {len(real)} lần đo trong hội thoại')
    return Activation(agents=ranked, data=data, dose=dose or llm_medication_change, reasons=reasons)


# Thuốc (tên gốc + biệt dược hay gặp ở Việt Nam) — trên chữ bỏ dấu.
MEDICINE = re.compile(
    r'\b(?:thuoc|vien|mui|but tiem|insulin|metformin|glucophage|panfor|gliclazide|diamicron|glimepiride|amaryl|'
    r'glibenclamide|sitagliptin|januvia|vildagliptin|galvus|linagliptin|trajenta|empagliflozin|jardiance|dapagliflozin|'
    r'forxiga|canagliflozin|liraglutide|victoza|semaglutide|ozempic|rybelsus|dulaglutide|trulicity|lantus|toujeo|'
    r'levemir|tresiba|novorapid|humalog|apidra|mixtard|novomix|ryzodeg|actrapid|insulatard|scilin|acarbose|glucobay|'
    r'pioglitazone|sglt2|glp-?1|dpp-?4|sulfonylure\w*|30/70|70/30)\b')
# Động từ thay đổi: có dấu thì phải đúng dấu ("thay" ≠ "thấy", "đổi" ≠ "đói", "chuyển" ≠ "chuyện", "giảm" ≠ "giám").
CHANGE_ACCENTED = re.compile(
    r'\b(?:(?:tăng|giảm)(?!\s+(?:cân|nguy|đường|huyết|mỡ|cholesterol|men|cảm giác))|đổi|chuyển|'
    r'thay(?!\s+(?:ống|kim))|bỏ|ngưng|ngừng|dừng|thôi|nghỉ|cắt|gộp|tách|bớt|thêm|nửa|giữ nguyên|tự ý|tự)\b'
    r'|\buống\s+(?:1|một|ít|nhiều|nửa)\b|\btiêm\s+(?:1|một|ít|nhiều|nửa)\b')
CHANGE_FOLDED = re.compile(
    r'\b(?:(?:tang|giam)(?!\s+(?:can|nguy|duong|huyet|mo|cholesterol|men|cam giac))|doi|chuyen|'
    r'thay(?!\s+(?:ong|kim))|bo|ngung|dung|thoi|nghi|cat|gop|tach|bot|them|nua|giu nguyen|tu y|tu)\b'
    r'|\buong\s+(?:1|mot|it|nhieu|nua)\b|\btiem\s+(?:1|mot|it|nhieu|nua)\b')
QUANTITY = re.compile(r'\b(?:bao nhieu|bn|lieu|so don vi|may (?:vien|don vi|mui|mg|lan)|tuong duong|bat dau voi)\b')
QUESTION = re.compile(r'\?|\b(?:khong|ko|k|hok|khg|dc ko|duoc khong|ok ko|ok khong|the nao|nhu the nao|ntn|vay|a|nhi|'
                      r'co dung khong|dung khong|co sao khong|duoc chua|chua|di|nhe|sao)\s*[?.!]*\s*$')


def dose_request(question: str) -> bool:
    """Hỏi liều / bắt đầu / ngừng / đổi thuốc. Hai cách: mẫu cụm từ (DOSE_REQUEST*), hoặc trong CÙNG một câu hỏi có tên
    thuốc + (động từ thay đổi hoặc câu hỏi về lượng)."""
    t = ' '.join(Text.of(question).t.split())
    f = fold(t)
    accented = f != t
    if DOSE_REQUEST_SAFE.search(f) or (DOSE_ACCENTED.search(t) if accented else DOSE_REQUEST.search(f)):
        return True
    for sent_t in re.split(r'(?<=[?!.])\s+', t):
        sent_f = fold(sent_t)
        if not MEDICINE.search(sent_f):
            continue
        if QUANTITY.search(sent_f):              # "bao nhiêu", "liều bn" — tự nó đã là câu hỏi
            return True
        change = CHANGE_ACCENTED.search(sent_t) if accented else CHANGE_FOLDED.search(sent_f)
        if change and QUESTION.search(sent_f):
            return True
    return False


def data_summary(facts: Facts) -> str:
    """Data Agent: các lần đo người dùng đã nói trong hội thoại (chưa có Patient Memory — Bước 9 sẽ đọc từ DB)."""
    from backend.clinical.composer import TIMING_LABEL, vn
    rows = [(g, t) for g, t in zip(facts.glucose, facts.timings) if not g.hypothetical and g.certainty != 'ambiguous']
    if not rows:
        return facts.history
    items = [f'{vn(g.mgdl[0], 0)} mg/dL ({TIMING_LABEL[t]})' for g, t in rows]
    vals = [g.mgdl[0] for g, _ in rows]
    s = f'Các lần đo người dùng đã nói trong cuộc trò chuyện ({len(rows)}): ' + '; '.join(items) + '.'
    if len(rows) >= 2:
        s += f' Thấp nhất {vn(min(vals), 0)}, cao nhất {vn(max(vals), 0)} mg/dL.'
    if facts.hba1c_pct is not None:
        s += f' HbA1c {vn(facts.hba1c_pct)}%.'
    return (s + (' ' + facts.history if facts.history else '')).strip()


def graph_notes(agents: list[str], question: str, graph: KnowledgeGraph | None) -> list[str]:
    """Quan hệ KG liên quan (cho Diagnosis/Complication): 'tê bì — triệu chứng của biến chứng thần kinh'."""
    if graph is None:
        return []
    notes = []
    names = {eid: e['name'] for eid, e in graph.entities.items()}
    for eid in graph.link(question):
        if eid == 'dtd':
            continue
        label = graph.entities[eid]['label']
        if 'complication' in agents and label in ('Complication', 'Symptom'):
            for rel, other in graph.neighbors(eid):
                if rel in ('HAS_SYMPTOM', 'CAN_CAUSE', 'MONITORED_BY', 'DIAGNOSES') and other != 'dtd':
                    notes.append(f'{names[eid]} — {REL_VI.get(rel, rel)} — {names[other]}')
        if 'diagnosis' in agents and label in ('Symptom', 'Test'):
            for rel, other in graph.neighbors(eid):
                if rel in ('HAS_SYMPTOM', 'DIAGNOSES'):
                    notes.append(f'{names[eid]} — {REL_VI.get(rel, rel)} — {names[other]}')
    return list(dict.fromkeys(notes))[:6]


REL_VI = {'HAS_SYMPTOM': 'liên quan triệu chứng', 'CAN_CAUSE': 'có thể gây', 'MONITORED_BY': 'theo dõi bằng',
          'DIAGNOSES': 'dùng để chẩn đoán', 'INCREASES_RISK_OF': 'làm tăng nguy cơ', 'REDUCES_RISK_OF': 'làm giảm nguy cơ'}

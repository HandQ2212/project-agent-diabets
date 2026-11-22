"""Clinical Interview (Bước 5): hỏi gì, theo thứ tự nào, khi nào thôi hỏi.

Ba nguyên tắc (đều tất định, kiểm thử được):

1. **Bảng thông tin bắt buộc** theo ý định và theo **feature của mô hình sẽ gọi** (`missing_inputs` của công cụ, không
   chép tay danh sách biến). Mỗi thông tin là một `Slot`: câu hỏi, nút trả lời, cách nhận ra đã có.
2. **Giá trị thông tin**: chỉ hỏi khi câu trả lời CÓ THỂ đổi kết luận. Với một chỉ số đường huyết, thử mọi câu trả lời có
   thể (trạng thái bệnh × thời điểm đo) qua đúng hàm phân loại sẽ dùng để trả lời; slot nào mọi câu trả lời cho cùng một
   kết luận thì không hỏi (vd. 210 mg/dL ở người đã chẩn đoán: cao hơn mọi mục tiêu → không hỏi thời điểm). Slot đổi được
   nhiều kết luận nhất hỏi trước; bằng nhau thì câu dễ trả lời (có nút) trước. Với mô hình nguy cơ, mọi biến của biến thể
   tối thiểu đều chặn; đường huyết lúc đói hỏi trước vì nó có thể kết thúc phỏng vấn (ngưỡng chẩn đoán → không cần mô
   hình; người dùng chưa từng đo → không ước tính được, khỏi hỏi tiếp tuổi/cân nặng).
3. **Không hỏi lại**: thông tin đã có (parser đọc mọi tin nhắn) không bao giờ được hỏi; thông tin người dùng nói "không
   biết/không nhớ" hoặc lờ đi hai lần cũng thôi hỏi — trả lời với phần đã có và nói rõ phần thiếu.

Câu hỏi tùy chọn (HbA1c để dùng mô hình 5 năm) chỉ được hỏi KÈM câu bắt buộc, không bao giờ tốn riêng một lượt.
API không lưu phiên: "đã hỏi gì" được suy ra từ các tin nhắn trợ lý trong `history` (câu hỏi là câu cố định, có `marker`).
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from backend.clinical.extract.parser import Facts, parse_conversation
from backend.clinical.safety.text import Text, find_terms
from backend.clinical.state import MONITORING_STATUSES
from backend.clinical.tools.glycemia import HYPO_LEVEL1, classify_reading, screening_category

STATUS_REPLIES = ['Chưa được chẩn đoán đái tháo đường', 'Đã bị tiểu đường type 2', 'Đã bị tiểu đường type 1']
TIMING_REPLIES = ['Đo lúc đói', 'Đo sau ăn 2 giờ', 'Đo trước bữa ăn', 'Đo ngẫu nhiên']
UNIT_REPLIES = ['Đơn vị là mg/dL', 'Đơn vị là mmol/L']
SEX_REPLIES = ['Giới tính: nam', 'Giới tính: nữ']

# Người dùng nói không biết / chưa từng đo. Áp cho slot có từ khoá cùng vế câu; không có từ khoá nào thì áp cho các câu
# vừa hỏi mà vẫn chưa có câu trả lời.
DECLINE = ['không biết', 'không nhớ', 'không rõ', 'chưa đo', 'chưa làm', 'chưa xét nghiệm', 'chưa từng đo',
           'chưa từng xét nghiệm', 'chưa đi xét nghiệm', 'chưa thử', 'quên rồi', 'chịu', 'không có số', 'không đo']
CLAUSE = re.compile(r'[^,.;!?\n]+')


@dataclass(frozen=True)
class Slot:
    name: str
    question: str | Callable[[Facts], str]
    marker: str                      # chuỗi cố định trong câu hỏi → nhận ra câu đã hỏi trong history
    filled: Callable[[Facts], bool]
    replies: tuple[str, ...] = ()
    cost: int = 2                    # 1: bấm nút; 2: con số người dùng thường nhớ; 3: cần kết quả xét nghiệm
    keywords: tuple[str, ...] = ()   # để gán câu "không biết …" cho đúng slot
    optional: bool = False

    def text(self, facts: Facts) -> str:
        return self.question(facts) if callable(self.question) else self.question


def _last(facts: Facts):
    return facts.last_glucose


def _fasting_known(f: Facts) -> bool:
    return any(t == 'fasting' and not g.hypothetical for g, t in zip(f.glucose, f.timings))


def _fpg_pending(f: Facts):
    """Lần đo gần nhất chưa rõ thời điểm → có thể chính là đường huyết lúc đói, chỉ cần hỏi thời điểm."""
    last = f.last_glucose
    return last if last is not None and last[1] == 'unknown' else None


def _fmt(v: float) -> str:
    return f'{v:g}'.replace('.', ',')


SLOTS: dict[str, Slot] = {s.name: s for s in [
    Slot('glucose_value', 'Bạn đo được đường huyết bao nhiêu, đơn vị mg/dL hay mmol/L?', 'Bạn đo được đường huyết bao nhiêu',
         lambda f: f.last_glucose is not None, cost=2, keywords=('đường huyết', 'chỉ số', 'số đo')),
    Slot('glucose_unit', lambda f: f'Chỉ số {_fmt(_last(f)[0].value)} là mg/dL hay mmol/L?', ' là mg/dL hay mmol/L?',
         lambda f: f.last_glucose is None or f.last_glucose[0].certainty != 'ambiguous', tuple(UNIT_REPLIES), 1,
         ('đơn vị',)),
    Slot('diabetes_status', 'Bạn (hoặc người được đo) đã được bác sĩ chẩn đoán đái tháo đường chưa?',
         'đã được bác sĩ chẩn đoán đái tháo đường chưa', lambda f: f.diabetes_status != 'unknown',
         tuple(STATUS_REPLIES), 1, ('chẩn đoán', 'bị tiểu đường', 'bị bệnh', 'mắc')),
    Slot('glucose_timing', 'Chỉ số này đo lúc nào: lúc đói, trước bữa ăn hay sau ăn 2 giờ?', 'Chỉ số này đo lúc nào',
         lambda f: f.last_glucose is None or f.last_glucose[1] != 'unknown', tuple(TIMING_REPLIES), 1,
         ('lúc nào', 'khi nào', 'thời điểm', 'mấy giờ', 'đo lúc')),
    Slot('age', 'Bao nhiêu tuổi?', 'Bao nhiêu tuổi?', lambda f: f.age is not None, cost=2,
         keywords=('tuổi', 'năm sinh')),
    Slot('sex', 'Giới tính nam hay nữ?', 'Giới tính nam hay nữ?', lambda f: f.sex is not None,
         tuple(SEX_REPLIES), 1, ('giới',)),
    # Thiếu cả hai → gộp một câu để 4 biến bắt buộc của mô hình vừa trong một lượt hỏi (tối đa 3 câu/lượt).
    Slot('age_sex', 'Tuổi và giới tính (nam/nữ)?', 'Tuổi và giới tính (nam/nữ)?',
         lambda f: f.age is not None and f.sex is not None, cost=2, keywords=('tuổi', 'giới')),
    Slot('bmi', 'Cân nặng và chiều cao (hoặc BMI)?', 'Cân nặng và chiều cao (hoặc BMI)?',
         lambda f: f.bmi is not None or (f.weight_kg is not None and f.height_cm is not None), cost=2,
         keywords=('cân', 'nặng', 'chiều cao', 'bmi')),
    Slot('height', 'Chiều cao bao nhiêu cm?', 'Chiều cao bao nhiêu cm?', lambda f: f.bmi is not None or f.height_cm is not None,
         cost=2, keywords=('cao',)),
    Slot('weight', 'Cân nặng bao nhiêu kg?', 'Cân nặng bao nhiêu kg?', lambda f: f.bmi is not None or f.weight_kg is not None,
         cost=2, keywords=('cân', 'nặng')),
    Slot('fpg_timing', lambda f: f'Chỉ số {_fmt(_fpg_pending(f)[0].value)} có phải đo lúc đói (nhịn ăn ít nhất 8 giờ) '
                                 f'không, hay đo lúc khác?', 'có phải đo lúc đói (nhịn ăn ít nhất 8 giờ)',
         lambda f: _fasting_known(f) or _fpg_pending(f) is None, tuple(TIMING_REPLIES), 1,
         ('lúc nào', 'khi nào', 'thời điểm', 'đo lúc')),
    Slot('fpg_unit', lambda f: f'Đường huyết lúc đói {_fmt(f.risk_inputs()["fpg"]["value"])} tính theo mg/dL hay mmol/L?',
         'tính theo mg/dL hay mmol/L?', lambda f: (f.risk_inputs().get('fpg') or {}).get('unit') is not None,
         tuple(UNIT_REPLIES), 1, ('đơn vị',)),
    Slot('fpg_value', 'Đường huyết lúc đói gần nhất là bao nhiêu (kèm đơn vị)?',
         'Đường huyết lúc đói gần nhất là bao nhiêu', _fasting_known, cost=3,
         keywords=('lúc đói', 'đường huyết đói', 'đường huyết', 'xét nghiệm máu')),
    Slot('hba1c', 'Nếu đã từng xét nghiệm HbA1c, kết quả là bao nhiêu %? (không bắt buộc)', 'Nếu đã từng xét nghiệm HbA1c',
         lambda f: f.hba1c_pct is not None, cost=3, keywords=('hba1c', 'a1c'), optional=True),
]}


# ---- trí nhớ phỏng vấn (suy ra từ history) --------------------------------------------------------------------------
@dataclass
class Memory:
    asked: Counter = field(default_factory=Counter)     # slot → số lần đã hỏi
    declined: set[str] = field(default_factory=set)     # người dùng nói không biết / lờ đi 2 lần
    notes: list[str] = field(default_factory=list)

    def can_ask(self, slot: str) -> bool:
        s = SLOTS[slot]
        return slot not in self.declined and not (s.optional and self.asked[slot])


def asked_in(text: str) -> list[str]:
    return [s.name for s in SLOTS.values() if s.marker in text]


def declined_in(message: str, asked_unfilled: list[str]) -> set[str]:
    """Slot người dùng nói là không biết trong tin nhắn này. Câu hỏi ("có biết … không?") không tính."""
    out: set[str] = set()
    generic = False
    for m in CLAUSE.finditer(message):
        clause = Text.of(m.group())
        if not find_terms(clause, DECLINE, negatable=False):
            continue
        named = [n for n, s in SLOTS.items() if s.keywords and find_terms(clause, list(s.keywords), negatable=False)]
        # Ưu tiên slot đang được hỏi: "không nhớ đo lúc nào" → glucose_timing (hoặc fpg_timing nếu đó là câu vừa hỏi).
        hit = [n for n in named if n in asked_unfilled] or named
        if hit:
            out |= set(hit)
        else:
            generic = True
    if generic:
        out |= set(asked_unfilled)
    return out


def _snapshot(f: Facts) -> dict:
    d = dict(vars(f))
    d.pop('notes', None)
    return d


def memory_from(question: str, history: list[dict]) -> Memory:
    """Duyệt hội thoại: mỗi lượt trợ lý đã hỏi gì, lượt người dùng kế tiếp trả lời được gì / nói không biết gì."""
    mem = Memory()
    users: list[str] = []
    pending: list[str] = []          # slot hỏi ở lượt trợ lý gần nhất
    turns = [(m.get('role'), m.get('content', '')) for m in history] + [('user', question)]
    ignored: Counter = Counter()
    for role, content in turns:
        if role == 'assistant':
            pending = asked_in(content)
            mem.asked.update(pending)
            continue
        if role != 'user':
            continue
        before, _ = parse_conversation(users) if users else (Facts(), 0)
        users.append(content)
        after, _ = parse_conversation(users)
        if pending:
            unfilled = [s for s in pending if not SLOTS[s].filled(after)]
            dec = declined_in(content, unfilled)
            if not dec and _snapshot(before) == _snapshot(after):     # không thêm thông tin nào: lờ câu hỏi đi
                ignored.update(unfilled)
            mem.declined |= dec
        else:
            # Tin mở đầu cũng có thể nói trước "không biết đo lúc nào".
            mem.declined |= declined_in(content, [])
        pending = []
    for slot, n in ignored.items():
        if n >= 2:
            mem.declined.add(slot)
            mem.notes.append(f'Người dùng không trả lời "{slot}" sau 2 lần hỏi → thôi hỏi')
    if mem.declined:
        mem.notes.append(f'Người dùng không biết: {", ".join(sorted(mem.declined))}')
    return mem


# ---- giá trị thông tin cho một chỉ số đường huyết -------------------------------------------------------------------
STATUS_OPTIONS = ('no_diabetes', 'type2', 'type1')
TIMING_OPTIONS = ('fasting', 'pre_meal', 'post_meal_2h', 'random')


def glucose_conclusion(mgdl: float, status: str, timing: str) -> str:
    """Kết luận mà Composer sẽ đưa ra — cùng hàm phân loại với câu trả lời thật (tools/glycemia.py)."""
    if mgdl < HYPO_LEVEL1:
        return 'hypo'                                         # hạ đường huyết: xử lý như nhau, không cần hỏi thêm
    if status in MONITORING_STATUSES:
        a = classify_reading(mgdl, timing, type1=status == 'type1')
        return f'monitor:{a.category}:{a.check_ketones}'
    if timing == 'fasting':
        return 'screen:fpg:' + screening_category('fpg', mgdl)
    if timing == 'ogtt_2h':
        return 'screen:ogtt:' + screening_category('ogtt_2h', mgdl)
    return 'screen:high' if mgdl >= 200 else 'screen:indeterminate'


def outcome_spread(mgdl: float, status: str | None, timing: str | None) -> dict[str, int]:
    """Với mỗi slot chưa biết: số kết luận khác nhau tối đa khi chỉ slot đó thay đổi (các slot chưa biết khác cố định
    ở mọi tổ hợp). 1 = hỏi cũng không đổi gì."""
    unknown = {'diabetes_status': STATUS_OPTIONS if status is None else (status,),
               'glucose_timing': TIMING_OPTIONS if timing is None else (timing,)}
    spread: dict[str, int] = {}
    for slot, options in unknown.items():
        if len(options) == 1:
            continue
        other = 'glucose_timing' if slot == 'diabetes_status' else 'diabetes_status'
        best = 1
        for o in unknown[other]:
            outs = {glucose_conclusion(mgdl, *((v, o) if slot == 'diabetes_status' else (o, v))) for v in options}
            best = max(best, len(outs))
        spread[slot] = best
    return spread


# ---- chọn câu hỏi ---------------------------------------------------------------------------------------------------
@dataclass
class Questions:
    slots: list[str]
    texts: list[str]
    replies: list[str]
    trace: list[str]


MAX_QUESTIONS = 3


def choose(candidates: list[tuple[str, int]], facts: Facts, mem: Memory, trace: list[str]) -> Questions:
    """candidates: (slot, giá trị — càng lớn càng nên hỏi trước). Bỏ slot đã có / không hỏi được; tối đa 3 câu, câu tùy
    chọn chỉ đi kèm câu bắt buộc; nút trả lời nhanh của câu có nút xếp cao nhất."""
    picked = []
    for name, value in candidates:
        s = SLOTS[name]
        if s.filled(facts) or not mem.can_ask(name) or name in [p for p, _ in picked]:
            continue
        picked.append((name, value))
    required = [p for p in picked if not SLOTS[p[0]].optional]
    if not required:
        return Questions([], [], [], trace)
    picked.sort(key=lambda p: (SLOTS[p[0]].optional, -p[1], SLOTS[p[0]].cost))
    picked = picked[:MAX_QUESTIONS]
    names = [n for n, _ in picked]
    replies = next((list(SLOTS[n].replies) for n in names if SLOTS[n].replies), [])
    return Questions(names, [SLOTS[n].text(facts) for n in names], replies, trace)

"""Trích xuất tất định từ hội thoại (Bước 4): chỉ số + đơn vị + thời điểm, thông tin hồ sơ, trạng thái bệnh.

Nguồn DUY NHẤT của con số đưa vào công cụ/mô hình. LLM không được thêm số hay đơn vị (đã thấy qwen3 tự điền "mg/dL"
cho câu "đường huyết 240" — người dùng không hề nói).

Nhiều lượt: đọc mọi tin nhắn người dùng theo thứ tự; giá trị sau ghi đè giá trị trước. Câu trả lời ngắn không có số
("Đơn vị là mmol/L", "Đo lúc đói") được gắn vào lần đo gần nhất còn thiếu thông tin đó.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Literal

from backend.clinical.safety.extract import GlucoseReading, extract
from backend.clinical.safety.text import Text, find_terms
from backend.clinical.safety.triage import get_triage_engine
from backend.clinical.state import (DiabetesStatus, GlucoseTiming, Observation, PatientContext, StatusSource)
from backend.clinical.tools.units import glucose_to_mgdl

TIMING_PATTERNS: list[tuple[GlucoseTiming, list[str]]] = [
    ('ogtt_2h', ['nghiệm pháp', 'ogtt', 'uống 75', 'dung nạp glucose']),
    ('post_meal_2h', ['sau ăn', 'sau bữa', 'sau khi ăn', 'ăn xong', 'ăn … xong', 'xong bữa', 'ăn được … tiếng']),
    ('bedtime', ['trước khi ngủ', 'trước ngủ', 'trước lúc ngủ', 'trước khi đi ngủ', 'lúc đi ngủ', 'trước lúc đi ngủ']),
    ('pre_meal', ['trước ăn', 'trước bữa', 'trước khi ăn']),
    ('fasting', ['lúc đói', 'khi đói', 'bụng đói', 'chưa ăn', 'nhịn ăn', 'sáng sớm', 'ngủ dậy', 'buổi sáng chưa',
                 'đói', 'fpg', 'fbg', 'fbs']),
    ('random', ['ngẫu nhiên', 'bất kỳ', 'bất kì']),
]
UNIT_ANSWER = re.compile(r'(?<![\w])(mg\s*/\s*dl|mgdl|mg|mmol\s*/\s*l|mmol|mm/l)(?![\w])')
SYMPTOMS_NONE = ['không có triệu chứng', 'không triệu chứng', 'không thấy gì', 'không sao', 'bình thường', 'vẫn khỏe',
                 'không mệt', 'không thấy mệt']
NO_DIABETES = [f'{neg} {d}' for neg in ('chưa bị', 'không bị', 'chưa mắc', 'không mắc', 'chưa từng bị', 'chưa bị bệnh',
                                         'không bị bệnh', 'chưa khám')
               for d in ('tiểu đường', 'đái tháo đường', 'đtđ')] + [
    'chưa được chẩn đoán', 'chưa mắc', 'chưa từng được chẩn đoán', 'chưa từng bị chẩn đoán', 'chưa bị chẩn đoán',
    'không bị chẩn đoán', 'chưa bao giờ bị chẩn đoán']
# Vế câu chứa các cụm này là lo lắng / hỏi / nguy cơ, không phải khai đã mắc ("hay lo mình bị tiểu đường", "vậy là em bị
# tiểu đường rồi phải không?", "có nguy cơ tiểu đường ko").
UNSURE = ['nguy cơ', 'lo', 'sợ', 'nghi', 'liệu', 'có phải', 'phải không', 'đúng không', 'hay không', 'làm sao biết',
          'không biết', 'có bị', 'có khi', 'hình như', 'chắc là', 'khả năng']
# Giới tính của người được hỏi qua quan hệ, chỉ khi có tuổi ngay sau ("Mẹ tôi 58 tuổi", "vợ tôi 45 tuổi") — để "mẹ tôi
# bị tiểu đường" (tiền sử gia đình) không gán giới cho người dùng. Chỉ nhận chữ CÓ dấu ('me', 'ba' bỏ dấu mơ hồ).
KIN_FEMALE = 'mẹ|má|bà|vợ|chị gái|em gái|con gái|chị|cô|dì|bà nội|bà ngoại'
KIN_MALE = 'bố|ba|cha|ông|chồng|anh trai|em trai|con trai|anh|chú|ông nội|ông ngoại'
KIN_AGE = re.compile(rf'(?:^|[\s,.;])({KIN_FEMALE}|{KIN_MALE})\s+(?:tôi|em|mình|con|tui|tớ|t)?\s*,?\s*(?:năm nay\s*)?'
                     r'\d{1,3}\s*(?:tuổi|t)\b')
SELF_AGE = re.compile(r'(?:^|[\s,.;])(?:tôi|mình|em|tui|tớ|toi|minh)\s+(?:năm nay\s+|nam nay\s+)?\d{1,3}\s*(?:tuổi|tuoi|t)\b')
KIN_OWNED = re.compile(rf'(?:^|[\s,.;])(?:{KIN_FEMALE}|{KIN_MALE}|bố mẹ|ba mẹ|anh chị|ông bà)\s+(?:tôi|em|mình|tui|tớ)\b')
FAMILY_WORDS = ['gia đình', 'tiền sử', 'di truyền', 'nhà tôi có', 'nhà mình có', 'người nhà']
SELF_SEX = re.compile(r'(?:^|[\s,.;])(?:tôi|mình|em|tui|tớ)\s+(?:là\s+)?(nam|nữ)(?=\s*[,.;]|\s*$|\s+\d)')
TYPE2 = ['type 2', 'tuýp 2', 'típ 2', 'týp 2', 'loại 2', 't2d', 'typ 2']
GESTATIONAL = ['tiểu đường thai kỳ', 'đái tháo đường thai kỳ']
# Giới tính của NGƯỜI ĐƯỢC HỎI: chỉ nhận cách nói rõ ràng. Không dùng 'anh/chị' (xưng hô) hay 'con trai' (người khác);
# 'nam' đứng một mình dễ nhầm 'Việt Nam'/'năm' → chỉ nhận cạnh tuổi ("45 tuổi, nam") hoặc nút trả lời "Giới tính: nam".
MALE = ['giới tính nam', 'giới tính: nam', 'là nam', 'tôi nam', 'đàn ông', 'nam giới']
FEMALE = ['giới tính nữ', 'giới tính: nữ', 'là nữ', 'tôi nữ', 'phụ nữ', 'nữ giới', 'mang thai', 'có bầu']
SEX_NEAR_AGE = re.compile(r'(?:\d{1,3}\s*(?:tuoi|t)\s*,?\s*(nam|nu)\b|(?<!viet )\b(nam|nu)\s*,?\s*\d{1,3}\s*(?:tuoi|t)\b)')
# "…, nữ, …" / "Nam." — giới tính đứng riêng một vế (trên chữ CÓ dấu: 'năm', 'nữa' không khớp).
SEX_ALONE = re.compile(r'(?:^|[,;:.(])\s*(nam|nữ)\s*(?=[,;:.)]|$)')
# Tuổi: "45 tuổi", "tuổi 45", "41t," (hai chữ số + 't' rồi hết vế — không nhầm "2t" = 2 tiếng), "sinh năm 1975".
AGE_PATTERNS = [r'(?<![\d.,])(\d{1,3})\s*tuoi\b', r'\btuoi\s*(?:la|:)?\s*(\d{1,3})\b',
                r'(?<![\d.,/])([1-9]\d)\s*t\b\s*(?=[,;.]|$)']
BIRTH_YEAR = re.compile(r'\b(?:sinh nam|nam sinh|sinh)\s*(?:la|:)?\s*((?:19|20)\d{2})\b')


@dataclass
class Measure:
    value: float
    unit: str | None            # đơn vị người dùng nói, None nếu không nói


@dataclass
class Facts:
    glucose: list[GlucoseReading] = field(default_factory=list)     # theo thứ tự xuất hiện qua các lượt
    timings: list[GlucoseTiming] = field(default_factory=list)      # song song với glucose
    hba1c_pct: float | None = None
    ketone_blood: float | None = None
    age: float | None = None
    sex: Literal['male', 'female'] | None = None
    bmi: float | None = None
    weight_kg: float | None = None
    height_cm: float | None = None
    sbp: float | None = None
    dbp: float | None = None
    tc: Measure | None = None
    tg: Measure | None = None
    hdl: Measure | None = None
    alt: float | None = None
    diabetes_status: DiabetesStatus = 'unknown'
    status_source: StatusSource | None = None
    pregnant: bool | None = None
    symptoms_none: bool = False       # người dùng nói rõ không có triệu chứng (lượt cuối có nói về triệu chứng)
    last_reading: Literal['glucose', 'hba1c'] | None = None    # chỉ số người dùng nói gần nhất (để biết đang hỏi về gì)
    history: str = ''                 # tóm tắt lịch sử đo đã lưu trong hồ sơ (Bước 9, chỉ khi có đồng ý)
    conflicts: list[str] = field(default_factory=list)   # dữ kiện mâu thuẫn (Bước 11) — Orchestrator hỏi lại
    notes: list[str] = field(default_factory=list)

    # ---- tiện ích ------------------------------------------------------------------------------------------------
    @property
    def last_glucose(self) -> tuple[GlucoseReading, GlucoseTiming] | None:
        real = [(g, t) for g, t in zip(self.glucose, self.timings) if not g.hypothetical]
        return real[-1] if real else None

    def context(self) -> PatientContext:
        return PatientContext(diabetes_status=self.diabetes_status, status_source=self.status_source,
                              age=int(self.age) if self.age is not None and 0 <= self.age <= 120 else None,
                              sex=self.sex, pregnant=self.pregnant)

    def resolved_previous_glucose(self, n_current: int) -> list[GlucoseReading]:
        """Lần đo của lượt trước (không tính `n_current` lần đo của lượt hiện tại) đã có đơn vị chắc chắn."""
        prev = self.glucose[:len(self.glucose) - n_current] if n_current else self.glucose
        return [g for g in prev if g.certainty in ('stated', 'certain', 'likely', 'meter_flag') and not g.hypothetical]

    def risk_inputs(self) -> dict:
        """Đầu vào cho `pick_risk_tool` — chỉ những gì người dùng đã nói; đơn vị thiếu để công cụ báo lỗi và hỏi lại."""
        out: dict = {}
        if self.age is not None:
            out['age'] = self.age
        if self.sex:
            out['sex'] = self.sex
        if self.bmi is not None:
            out['bmi'] = self.bmi
        elif self.weight_kg and self.height_cm:
            out['weight_kg'], out['height_cm'] = self.weight_kg, self.height_cm
        fasting = [g for g, t in zip(self.glucose, self.timings) if t == 'fasting' and not g.hypothetical]
        if fasting:
            g = fasting[-1]
            out['fpg'] = {'value': g.value, 'unit': g.unit if g.certainty in ('stated', 'certain', 'likely') else None}
        if self.hba1c_pct is not None:
            out['hba1c'] = {'value': self.hba1c_pct, 'unit': '%'}
        for key in ('tc', 'tg', 'hdl'):
            m: Measure | None = getattr(self, key)
            if m is not None:
                out[key] = {'value': m.value, 'unit': m.unit}
        for key in ('sbp', 'dbp', 'alt'):
            if getattr(self, key) is not None:
                out[key] = getattr(self, key)
        return out

    def observations(self) -> list[Observation]:
        obs = [Observation(type='blood_glucose', value=g.value, unit=g.unit if g.certainty == 'stated' else None,
                           timing=t) for g, t in zip(self.glucose, self.timings) if not g.hypothetical]
        if self.hba1c_pct is not None:
            obs.append(Observation(type='hba1c', value=self.hba1c_pct, unit='%'))
        for typ, val, unit in (('bmi', self.bmi, 'kg/m2'), ('weight', self.weight_kg, 'kg'),
                               ('height', self.height_cm, 'cm'), ('blood_pressure_systolic', self.sbp, 'mmHg'),
                               ('blood_pressure_diastolic', self.dbp, 'mmHg'), ('ketone', self.ketone_blood, 'mmol/L')):
            if val is not None:
                obs.append(Observation(type=typ, value=val, unit=unit))
        return obs


def _num(s: str) -> float:
    return float(s.replace(',', '.'))


def _has(text: Text, terms: list[str]) -> bool:
    return bool(find_terms(text, terms))


def _timing(text: Text, pos: int | None = None) -> GlucoseTiming | None:
    a, b = text.sentence(pos) if pos is not None else (0, len(text.f))
    sub = Text.of(text.t[a:b])
    for timing, terms in TIMING_PATTERNS:
        if _has(sub, terms):
            return timing
    return None


def _unsure(text: Text, pos: int) -> bool:
    """Vế câu (giữa hai dấu , . ; ? !) chứa `pos` là lo lắng / câu hỏi / nói về nguy cơ."""
    a = max((m.end() for m in re.finditer(r'[,.;?!]', text.f[:pos])), default=0)
    m = re.compile(r'[,.;?!]').search(text.f, pos)
    b = m.start() if m else len(text.f)
    clause = Text.of(text.t[a:b])
    return bool(find_terms(clause, UNSURE, negatable=False)) or bool(m and m.group() == '?' and re.search(
        r'\b(?:khong|ko|k|chua|a|ha|hả|nhỉ|nhi)\s*$', text.f[a:b].strip()))


def _family_history(text: Text, pos: int) -> bool:
    """'Tôi 45 tuổi, mẹ tôi bị tiểu đường': bệnh của người thân, người được hỏi là người dùng."""
    a = max((m.end() for m in re.finditer(r'[,.;?!]', text.f[:pos])), default=0)
    m = re.compile(r'[,.;?!]').search(text.f, pos)
    clause = Text.of(text.t[a:m.start() if m else len(text.f)])
    if find_terms(clause, FAMILY_WORDS, negatable=False):
        return True
    return bool(KIN_OWNED.search(' ' + clause.t)) and bool(SELF_AGE.search(' ' + text.t))


def _first(rx: str, s: str) -> re.Match | None:
    return re.search(rx, s)


def parse_message(text: str, facts: Facts) -> int:
    """Cập nhật `facts` từ một tin nhắn người dùng. Trả số lần đo glucose mới thêm."""
    t = Text.of(text)
    f = t.f
    ex = extract(t)
    lex = get_triage_engine().lexicon

    for g in ex.glucose:
        facts.glucose.append(g)
        facts.timings.append(_timing(t, g.start) or 'unknown')
    if ex.of('hba1c_pct'):
        facts.hba1c_pct = ex.of('hba1c_pct')[-1].value
    if any(not g.hypothetical for g in ex.glucose):
        facts.last_reading = 'glucose'
    elif any(not v.hypothetical for v in ex.of('hba1c_pct')):
        facts.last_reading = 'hba1c'
    if ex.of('ketone_blood_mmoll'):
        facts.ketone_blood = ex.of('ketone_blood_mmoll')[-1].value

    # Câu trả lời ngắn không có số: gắn vào lần đo gần nhất còn thiếu.
    if not ex.glucose and facts.glucose:
        i = len(facts.glucose) - 1
        unit_m = UNIT_ANSWER.search(f)
        g = facts.glucose[i]
        if unit_m and g.certainty != 'stated':
            unit = 'mmol/L' if unit_m.group(1).replace(' ', '').startswith(('mmol', 'mm/')) else 'mg/dL'
            facts.glucose[i] = replace(g, unit=unit, certainty='stated', mgdl=(glucose_to_mgdl(g.value, unit),))
            facts.notes.append(f'Đơn vị lần đo {g.value:g} được người dùng xác nhận: {unit}')
        timing = _timing(t)
        if timing and facts.timings[i] == 'unknown':
            facts.timings[i] = timing

    for rx in AGE_PATTERNS:
        if m := _first(rx, f):
            facts.age = float(m.group(1))
            break
    else:
        if (m := BIRTH_YEAR.search(f)) and 0 < date.today().year - int(m.group(1)) <= 120:
            facts.age = float(date.today().year - int(m.group(1)))
            facts.notes.append(f'Tuổi tính từ năm sinh {m.group(1)}: {facts.age:g}')
    if m := _first(r'\bbmi\s*(?:la|=|:|khoang)?\s*(\d{2}(?:[.,]\d{1,2})?)', f):
        facts.bmi = _num(m.group(1))
    if m := _first(r'(?:\bnang|\bcan nang|\bcan)\s*(?:la|:)?\s*(\d{2,3}(?:[.,]\d)?)\s*(?:kg|ky|ki lo|can)?\b', f) or \
            _first(r'(?<![\d.,/])(\d{2,3}(?:[.,]\d)?)\s*(?:kg|kgs|ky|ki lo)\b', f):
        facts.weight_kg = _num(m.group(1))
    # "cao 1m58", "1m6", "1 mét 58", "cao 1,6": một chữ số sau mét là hàng chục cm.
    if m := _first(r'(?:\bcao\s*(?:la|:)?\s*)?(?<![\d.,])1\s*(?:m|met)\s*(\d{1,2})\b|\bcao\s*(?:la|:)?\s*1[.,](\d{1,2})(?!\d)', f):
        d = m.group(1) or m.group(2)
        facts.height_cm = 100 + float(d) * (10 if len(d) == 1 else 1)
    elif m := _first(r'(?:\bcao\s*(?:la|:)?\s*)?(?<![\d.,])(1\d{2})\s*cm\b|\bcao\s*(?:la|:)?\s*(1\d{2})\b', f):
        facts.height_cm = float(m.group(1) or m.group(2))
    if m := _first(r'(?<![\d.,])(\d{2,3})\s*/\s*(\d{2,3})(?:\s*mmhg)?', f):
        sbp, dbp = float(m.group(1)), float(m.group(2))
        if 70 <= sbp <= 260 and 40 <= dbp <= 160 and sbp > dbp:
            facts.sbp, facts.dbp = sbp, dbp

    def lipid(kw: str) -> Measure | None:
        m = _first(kw + r'[^\d]{0,15}?(\d{1,3}(?:[.,]\d{1,2})?)\s*(mg\s*/\s*dl|mg|mmol\s*/\s*l|mmol)?', f)
        if not m:
            return None
        unit = None
        if m.group(2):
            unit = 'mmol/L' if m.group(2).startswith('mmol') else 'mg/dL'
        return Measure(_num(m.group(1)), unit)
    facts.tc = lipid(r'\b(?:cholesterol|cholesteron|cholesterol toan phan|mo mau toan phan|\btc\b)') or facts.tc
    facts.tg = lipid(r'\b(?:triglycerid|triglyceride|trigliceride|\btg\b)') or facts.tg
    facts.hdl = lipid(r'\bhdl(?:-c)?\b') or facts.hdl
    if m := _first(r'\b(?:alt|sgpt|gpt)\s*(?:la|:)?\s*(\d{1,4}(?:[.,]\d)?)', f):
        facts.alt = _num(m.group(1))

    near = SEX_NEAR_AGE.search(f)
    if near:
        g = 1 if near.group(1) else 2
        word = t.t[near.start(g):near.end(g)]
        if word in ('nam', 'nữ', 'nu'):                      # 'năm' (có dấu) không phải giới tính
            facts.sex = 'male' if word == 'nam' else 'female'
    elif alone := (SEX_ALONE.search(t.t) or SELF_SEX.search(t.t)):
        facts.sex = 'male' if alone.group(1) == 'nam' else 'female'
    elif kin := KIN_AGE.search(t.t):
        facts.sex = 'female' if re.fullmatch(KIN_FEMALE, kin.group(1)) else 'male'
    if _has(t, FEMALE):
        facts.sex = 'female'
    elif _has(t, MALE):
        facts.sex = 'male'

    if _has(t, lex['pregnancy_cue']):
        facts.pregnant = True

    # Trạng thái bệnh: người dùng tự khai → self_reported. Không đủ cụ thể ("bị tiểu đường") → type2, nguồn 'inferred'.
    status: tuple[DiabetesStatus, StatusSource] | None = None
    if _has(t, GESTATIONAL):
        status = ('gestational', 'self_reported')
    elif _has(t, lex['type1_cue']):
        status = ('type1', 'self_reported')
    elif _has(t, TYPE2):
        status = ('type2', 'self_reported')
    elif _has(t, lex['prediabetes_cue']):
        status = ('prediabetes', 'self_reported')
    elif find_terms(t, NO_DIABETES, negatable=False):
        status = ('no_diabetes', 'self_reported')
    elif any(not t.is_yes_no_question(m.start) and not m.hypothetical and not _unsure(t, m.start)
             and not _family_history(t, m.start)
             for m in find_terms(t, lex['diagnosed_cue'])):
        status = ('type2', 'inferred')
        facts.notes.append('Người dùng nói đã có đái tháo đường nhưng chưa nói típ — tạm xếp luồng theo dõi (inferred)')
    # Mâu thuẫn trạng thái: "chưa bị tiểu đường" nhưng "đang tiêm insulin / uống metformin" (cùng tin hoặc qua các lượt).
    said_no = bool(find_terms(t, NO_DIABETES, negatable=False))
    said_treated = any(not t.is_yes_no_question(m.start) and not m.hypothetical and not _unsure(t, m.start)
                       and not _family_history(t, m.start) for m in find_terms(t, lex['diagnosed_cue']))
    prior = facts.diabetes_status
    if (said_no and said_treated) or (said_no and prior in ('type1', 'type2', 'gestational')) \
            or (said_treated and prior == 'no_diabetes'):
        if 'diabetes_status' not in facts.conflicts:
            facts.conflicts.append('diabetes_status')
            facts.notes.append('Mâu thuẫn: vừa nói chưa mắc đái tháo đường vừa nói đang điều trị → hỏi lại')
        facts.diabetes_status, facts.status_source = 'unknown', None
        status = None
    if status and not (facts.status_source == 'self_reported' and status[1] == 'inferred'):
        facts.diabetes_status, facts.status_source = status
        if status[1] == 'self_reported' and 'diabetes_status' in facts.conflicts and not (said_no and said_treated):
            facts.conflicts.remove('diabetes_status')       # người dùng đã nói rõ lại

    facts.symptoms_none = _has(t, SYMPTOMS_NONE) or (facts.symptoms_none and not ex.glucose)
    return len(ex.glucose)


def parse_conversation(user_messages: list[str]) -> tuple[Facts, int]:
    """Trả (facts gộp, số lần đo glucose thuộc tin nhắn CUỐI)."""
    facts = Facts()
    n_last = 0
    for msg in user_messages:
        n_last = parse_message(msg, facts)
    return facts, n_last


def user_messages(question: str, history: list[dict]) -> list[str]:
    return [m['content'] for m in history if m.get('role') == 'user'] + [question]

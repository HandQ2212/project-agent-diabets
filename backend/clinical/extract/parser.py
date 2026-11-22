"""Trích xuất tất định từ hội thoại (Bước 4): chỉ số + đơn vị + thời điểm, thông tin hồ sơ, trạng thái bệnh.

Nguồn DUY NHẤT của con số đưa vào công cụ/mô hình. LLM không được thêm số hay đơn vị (đã thấy qwen3 tự điền "mg/dL"
cho câu "đường huyết 240" — người dùng không hề nói).

Nhiều lượt: đọc mọi tin nhắn người dùng theo thứ tự; giá trị sau ghi đè giá trị trước. Câu trả lời ngắn không có số
("Đơn vị là mmol/L", "Đo lúc đói") được gắn vào lần đo gần nhất còn thiếu thông tin đó.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Literal

from backend.clinical.safety.extract import GlucoseReading, extract
from backend.clinical.safety.text import Text, find_terms
from backend.clinical.safety.triage import get_triage_engine
from backend.clinical.state import (DiabetesStatus, GlucoseTiming, Observation, PatientContext, StatusSource)
from backend.clinical.tools.units import glucose_to_mgdl

TIMING_PATTERNS: list[tuple[GlucoseTiming, list[str]]] = [
    ('ogtt_2h', ['nghiệm pháp', 'ogtt', 'uống 75', 'dung nạp glucose']),
    ('post_meal_2h', ['sau ăn', 'sau bữa', 'sau khi ăn']),
    ('bedtime', ['trước khi ngủ', 'trước ngủ', 'trước lúc ngủ']),
    ('pre_meal', ['trước ăn', 'trước bữa', 'trước khi ăn']),
    ('fasting', ['lúc đói', 'khi đói', 'bụng đói', 'chưa ăn', 'nhịn ăn', 'sáng sớm', 'ngủ dậy', 'buổi sáng chưa',
                 'đói']),
    ('random', ['ngẫu nhiên', 'bất kỳ', 'bất kì']),
]
UNIT_ANSWER = re.compile(r'(?<![\w])(mg\s*/\s*dl|mgdl|mg|mmol\s*/\s*l|mmol|mm/l)(?![\w])')
SYMPTOMS_NONE = ['không có triệu chứng', 'không triệu chứng', 'không thấy gì', 'không sao', 'bình thường', 'vẫn khỏe',
                 'không mệt', 'không thấy mệt']
NO_DIABETES = ['chưa bị tiểu đường', 'chưa bị đái tháo đường', 'chưa được chẩn đoán', 'không bị tiểu đường',
               'không bị đái tháo đường', 'chưa mắc tiểu đường', 'chưa mắc', 'chưa bị bệnh tiểu đường',
               'chưa khám tiểu đường', 'chưa từng bị tiểu đường']
TYPE2 = ['type 2', 'tuýp 2', 'típ 2', 'týp 2', 'loại 2', 't2d', 'typ 2']
GESTATIONAL = ['tiểu đường thai kỳ', 'đái tháo đường thai kỳ']
# Giới tính của NGƯỜI ĐƯỢC HỎI: chỉ nhận cách nói rõ ràng. Không dùng 'anh/chị' (xưng hô) hay 'con trai' (người khác);
# 'nam' đứng một mình dễ nhầm 'Việt Nam'/'năm' → chỉ nhận cạnh tuổi ("45 tuổi, nam") hoặc nút trả lời "Giới tính: nam".
MALE = ['giới tính nam', 'giới tính: nam', 'là nam', 'tôi nam', 'đàn ông', 'nam giới']
FEMALE = ['giới tính nữ', 'giới tính: nữ', 'là nữ', 'tôi nữ', 'phụ nữ', 'nữ giới', 'mang thai', 'có bầu']
SEX_NEAR_AGE = re.compile(r'(?:\d{1,3}\s*tuoi\s*,?\s*(nam|nu)\b|(?<!viet )\b(nam|nu)\s*,?\s*\d{1,3}\s*tuoi)')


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

    if (m := _first(r'(?<![\d.,])(\d{1,3})\s*tuoi\b', f)) or (m := _first(r'\btuoi\s*(?:la|:)?\s*(\d{1,3})\b', f)):
        facts.age = float(m.group(1))
    if m := _first(r'\bbmi\s*(?:la|=|:|khoang)?\s*(\d{2}(?:[.,]\d{1,2})?)', f):
        facts.bmi = _num(m.group(1))
    if m := _first(r'(?:\bnang|\bcan nang|\bcan)\s*(?:la|:)?\s*(\d{2,3}(?:[.,]\d)?)\s*(?:kg|ky|ki lo|can)?\b', f) or \
            _first(r'(?<![\d.,/])(\d{2,3}(?:[.,]\d)?)\s*(?:kg|kgs|ky|ki lo)\b', f):
        facts.weight_kg = _num(m.group(1))
    if m := _first(r'\bcao\s*(?:la|:)?\s*1\s*m\s*(\d{2})\b|\bcao\s*(?:la|:)?\s*1[.,](\d{2})\b', f):
        facts.height_cm = 100 + float(m.group(1) or m.group(2))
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
    elif any(not t.is_yes_no_question(m.start) and not m.hypothetical for m in find_terms(t, lex['diagnosed_cue'])):
        status = ('type2', 'inferred')
        facts.notes.append('Người dùng nói đã có đái tháo đường nhưng chưa nói típ — tạm xếp luồng theo dõi (inferred)')
    if status and not (facts.status_source == 'self_reported' and status[1] == 'inferred'):
        facts.diabetes_status, facts.status_source = status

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

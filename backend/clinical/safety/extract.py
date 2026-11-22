"""Trích chỉ số số học tối thiểu cho Safety Gate: đường huyết, HbA1c, ceton máu/niệu, máy đo báo HI/LO.

Đây KHÔNG phải bộ trích xuất đầy đủ (Bước 4); chỉ đủ để luật an toàn chạy trên văn bản thô trước mọi bước khác.
Quy tắc gán một con số cho glucose:
- có đơn vị glucose ngay sau (mg/dL, mmol/L, mg, mmol) → glucose (trừ khi gần từ khoá ceton hơn → ceton máu);
- không đơn vị: phải có từ khoá glucose phía trước trong cùng câu (≤ 40 ký tự) và không có đơn vị khác sau số
  (năm, tuổi, kg, đơn vị insulin, mmHg...); số sau "type/tuýp/loại" bị bỏ qua.
Không có đơn vị → `infer_glucose_unit`: > 60 chắc là mg/dL, < 20 có lẽ là mmol/L, 20–60 MƠ HỒ (luật xử lý riêng).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from backend.clinical.safety.text import HYPOTHETICAL_WORDS, NOW_WORDS, PAST_WORDS, PERSONAL_WORDS, Text
from backend.clinical.tools.units import (glucose_to_mgdl, hba1c_mmolmol_to_percent, infer_glucose_unit)

NUMBER = re.compile(r'(?<![\w.,])(\d{1,4}(?:[.,]\d{1,2})?)(?![\d])')

GLUCOSE_UNIT = re.compile(r'\s*(mg\s*/\s*dl|mg\s*/\s*100\s*ml|mgdl|mg%|mg|mmol\s*/\s*l|mmol/l|mmol|mmoll|mm/l)(?![\w])')
# Đơn vị khác glucose. Bản bỏ dấu chỉ gồm từ không nhầm được; từ nhầm khi bỏ dấu ("nam" = năm/nằm, "gio" = giờ/giờ đây,
# "ngay" = ngày/ngay, "can" = cân/cần, "goi" = gói/gọi) chỉ nhận khi gõ có dấu — gõ không dấu thì vẫn coi là glucose.
# 't' sau số: "2t" = 2 tiếng, "41t" = 41 tuổi; 'tr' = triệu.
OTHER_UNIT = re.compile(
    r'\s*(%|h|p|t|tr|mmhg|kgs?|cm|tuoi|tuan|phut|vien|don vi|dv|ui|iu|ml|gr|gram|lit|kcal|cal|do c|°c?|nghin|ngan|trieu|vnd|'
    r'bpm|nhip|mmol\s*/\s*mol|tieng|ly|coc|muong|thia|chai|lan)(?![\w])')
OTHER_UNIT_ACCENTED = re.compile(
    r'\s*(năm|tháng|ngày|giờ|cân|ký|ki lô|đồng|lần|gói|cái|người|bữa|g|tuổi|tuần|tiếng)(?![\w])')
GLUCOSE_KW = re.compile(
    r'(?:duong huyet|duong mau|\bfpg\b|\bfbg\b|\bfbs\b|duong trong mau|glucose|glucoza|glu\b|chi so duong|muc duong|do duong|thu duong|'
    r'(?<!tieu )(?<!thao )(?<!an )(?<!uong )(?<!banh )(?<!nuoc )(?<!keo )\bduong\b|\bdh\b|\bdg\b|may do|'
    r'may bao|may hien|\bdo (?:duoc|dc|dk|ra)\b|\bdo(?=\s*$)|\bdo (?:luc|khi|sau|truoc|vao|buoi|sang|toi|chieu)\b[^,.;!?\d]{0,20}(?=$))')
# "đo 180", "đo lúc đói 150": 'đo' ngay trước số hoặc cách bởi cụm thời điểm (before kết thúc tại số)
# Xét nghiệm khác cũng dùng mmol/L hoặc mg/dL: số gần các từ này hơn từ khoá glucose thì không phải glucose.
LAB_KW = re.compile(r'(?:cholesterol|cholesteron|triglycerid|trigliceride|\btg\b|\bhdl|\bldl|mo mau|\bure\b|urea|'
                    r'creatinin|axit uric|acid uric|\bkali|natri|canxi|\bck\b|lactat)')
# Chỉ số khác: số gần các từ này hơn từ khoá glucose thì không phải glucose ("đo được huyết áp 140").
# Ranh giới từ: 'tien' (tiền) không được khớp trong 'tieng' (tiếng) — "sau ăn 2 tiếng của mình 165".
OTHER_MEASURE_KW = re.compile(r'\b(?:huyet ap|ha|can nang|nang|nhiet do|sot|nhip tim|mach|chieu cao|cao|vong eo|'
                              r'spo2|oxy|tuoi|ngay|thang|nam|gia|tien|so dien thoai|sdt)\b')
KETONE_KW = re.compile(r'(?:ceton|xeton|keton|ketone|beta[ -]?hydroxy|bhb|the ceton|the xeton)')
URINE_KW = re.compile(r'(?:nieu|nuoc tieu|que thu|que nhung)')
HBA1C_KW = re.compile(r'(?:hba1c|hb a1c|a1c|hemoglobin a1c|hba1|duong huyet trung binh 3 thang)')
TYPE_BEFORE = re.compile(r'\b(?:type|typ|tuyp|tip|loai|t)\s*$')
FASTING_KW = re.compile(r'(?:luc doi|khi doi|bung doi|\bdoi\b|chua an|truoc an sang|truoc khi an sang|nhin an|'
                        r'sang som|fasting|ngay khi ngu day|vua ngu day|\bfpg\b|\bfbg\b|\bfbs\b)')
METER_FLAG = re.compile(r'(?:may|man hinh|may do|que)\b[^.!?;]{0,25}?\b(hi|high|lo|low)\b')
URINE_PLUS = re.compile(r'(\d)\s*\+|(\+{1,4})')

GLUCOSE_MGDL_RANGE = (10.0, 2000.0)
GLUCOSE_MMOLL_RANGE = (0.5, 110.0)


@dataclass(frozen=True)
class GlucoseReading:
    value: float                          # số người dùng viết
    unit: str | None                      # 'mg/dL' | 'mmol/L' | None (chưa rõ)
    certainty: Literal['stated', 'certain', 'likely', 'ambiguous', 'meter_flag']
    mgdl: tuple[float, ...]               # các cách hiểu (một giá trị, hoặc hai khi mơ hồ)
    fasting: bool
    hypothetical: bool
    start: int


@dataclass(frozen=True)
class Value:
    kind: Literal['hba1c_pct', 'ketone_blood_mmoll', 'ketone_urine_plus']
    value: float
    hypothetical: bool
    start: int


@dataclass
class Extracted:
    glucose: list[GlucoseReading]
    values: list[Value]

    def of(self, kind: str) -> list[Value]:
        return [v for v in self.values if v.kind == kind]


def _num(s: str) -> float:
    return float(s.replace(',', '.'))


def _nearest(rx: re.Pattern, s: str) -> int | None:
    """Khoảng cách (ký tự) từ cuối `s` tới lần khớp gần nhất của rx trong `s`."""
    ends = [m.end() for m in rx.finditer(s)]
    return len(s) - ends[-1] if ends else None


CONVERSION = re.compile(r'\b(?:la bao nhieu|doi ra|quy doi|bang bao nhieu|tuong duong|tuong ung)\b')


def _hypothetical_number(text: Text, start: int) -> bool:
    """Số không phải lần đo hiện tại: sự kiện đã qua, câu hỏi quy đổi, hoặc đi sau từ so sánh ('dưới 54', 'trên 300')
    trong câu không có chủ thể. Một con số cụ thể trong câu hỏi ('Đường huyết 240 có nguy hiểm không?') vẫn là lần đo."""
    a, b = text.sentence(start)
    if text.has(NOW_WORDS, a, b):
        return False
    if text.has_past(a, b) or text.has(HYPOTHETICAL_WORDS, a, b):
        return True
    comparator = re.search(r'(?:duoi|tren|hon|qua|vuot|tu|den|<|>|=|≤|≥)\s*$', text.f[max(a, start - 15):start])
    return bool(comparator or CONVERSION.search(text.f[a:b])) and not text.has(PERSONAL_WORDS, a, b)


def extract(text: Text) -> Extracted:
    f = text.f
    glucose: list[GlucoseReading] = []
    values: list[Value] = []

    for m in NUMBER.finditer(f):
        raw, start, end = m.group(1), m.start(1), m.end(1)
        value = _num(raw)
        a, _ = text.sentence(start)
        before = f[max(a, start - 40):start]
        after = f[end:end + 14]
        if TYPE_BEFORE.search(before) and value in (1, 2):      # "type 2", "t2" — không phải "của t 185" (t = tôi)
            continue
        hyp = _hypothetical_number(text, start)
        d_glu, d_ket, d_a1c = _nearest(GLUCOSE_KW, before), _nearest(KETONE_KW, before), _nearest(HBA1C_KW, before)

        def closest(*ds):   # từ khoá nào gần số hơn
            return min((d for d in ds if d is not None), default=None)

        # Ceton niệu dạng "2+", "+++"
        if d_ket is not None and URINE_KW.search(f[max(a, start - 40):end + 10]):
            pm = re.match(r'\s*\+', after)
            if pm and 0 < value <= 4:
                values.append(Value('ketone_urine_plus', value, hyp, start))
                continue

        d_lab = _nearest(LAB_KW, before)
        if d_lab is not None and (d_glu is None or d_lab < d_glu):
            continue
        unit_m = GLUCOSE_UNIT.match(after)
        if unit_m and _drug_amount(text, start, before, after, d_glu):
            continue
        if unit_m:
            u = unit_m.group(1).replace(' ', '')
            is_mmol = u.startswith('mmol') or u == 'mm/l'
            if d_ket is not None and is_mmol and (d_glu is None or d_ket <= d_glu):
                values.append(Value('ketone_blood_mmoll', value, hyp, start))
                continue
            if d_a1c is not None and is_mmol and re.match(r'\s*mmol\s*/\s*mol', after):
                values.append(Value('hba1c_pct', hba1c_mmolmol_to_percent(value), hyp, start))
                continue
            unit = 'mmol/L' if is_mmol else 'mg/dL'
            if _plausible(value, unit):
                glucose.append(GlucoseReading(value, unit, 'stated', (glucose_to_mgdl(value, unit),),
                                              _fasting(text, start), hyp, start))
            continue

        if re.match(r'\s*%', after):
            if d_a1c is not None:
                values.append(Value('hba1c_pct', value, hyp, start))
            continue
        if d_a1c is not None and d_a1c == closest(d_glu, d_ket, d_a1c) and 3 <= value <= 20:
            if re.match(r'\s*mmol\s*/\s*mol', after):
                continue
            values.append(Value('hba1c_pct', value, hyp, start))
            continue
        if OTHER_UNIT.match(after) or OTHER_UNIT_ACCENTED.match(text.t[end:end + 14]):
            continue
        if d_ket is not None and d_ket == closest(d_glu, d_ket, d_a1c):
            if 0 <= value <= 15:
                values.append(Value('ketone_blood_mmoll', value, hyp, start))
            continue
        if d_glu is None:
            continue
        d_other = _nearest(OTHER_MEASURE_KW, before)
        if d_other is not None and d_other < d_glu:
            continue
        if value <= 0:
            continue
        unit, certainty = infer_glucose_unit(value)
        if certainty == 'ambiguous':
            mgdl = (value, glucose_to_mgdl(value, 'mmol/L'))
        else:
            if not _plausible(value, unit):
                continue
            mgdl = (glucose_to_mgdl(value, unit),)
        glucose.append(GlucoseReading(value, unit, certainty, mgdl, _fasting(text, start), hyp, start))

    for m in METER_FLAG.finditer(f):
        flag = m.group(1)
        high = flag in ('hi', 'high')
        # Máy đo đường huyết thường báo HI khi > ~600 mg/dL và LO khi < ~20 mg/dL (giới hạn đo của máy).
        glucose.append(GlucoseReading(600.0 if high else 19.0, 'mg/dL', 'meter_flag', (600.0 if high else 19.0,),
                                      False, text.is_generic(m.start()), m.start()))
    return Extracted(glucose, values)


# Liều thuốc: "metformin 500mg", "tăng lên 1000mg" (khi câu có nhắc thuốc). Chỉ áp cho "mg" trơn — "mg/dL" luôn là glucose.
DRUG_KW = re.compile(r'\b(?:thuoc|metformin|glucophage|gliclazide|diamicron|glimepiride|sitagliptin|januvia|galvus|'
                     r'empagliflozin|jardiance|dapagliflozin|forxiga|semaglutide|ozempic|liraglutide|victoza|insulin|'
                     r'vien|lieu|acarbose|pioglitazone)\b')


def _drug_amount(text: Text, start: int, before: str, after: str, d_glu: int | None) -> bool:
    if re.match(r'\s*mg\s*/', after) or not re.match(r'\s*mg\b', after):
        return False
    d_drug = _nearest(DRUG_KW, before)
    if d_drug is not None and (d_glu is None or d_drug < d_glu):
        return True
    a, b = text.sentence(start)
    change_before = re.search(r'\b(?:tang len|giam xuong|len|xuong|tang|giam)\s*$', before)
    return bool(change_before and DRUG_KW.search(text.f[a:b]))


def _plausible(value: float, unit: str) -> bool:
    lo, hi = GLUCOSE_MGDL_RANGE if unit == 'mg/dL' else GLUCOSE_MMOLL_RANGE
    return lo <= value <= hi


def _fasting(text: Text, start: int) -> bool:
    a, b = text.sentence(start)
    return bool(FASTING_KW.search(text.f[a:b]))

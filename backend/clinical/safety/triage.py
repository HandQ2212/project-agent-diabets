"""Bộ chạy luật Safety Gate / Triage (Bước 3).

`TriageEngine.assess(text, context)` → `TriageResult`. Tất định, không gọi LLM, chạy TRƯỚC mọi bước khác.

- Luật nằm trong `rules/triage.yaml` (dữ liệu có phiên bản); file được kiểm tra cấu trúc khi nạp — khoá lạ, nhóm từ không
  tồn tại, nguồn không khai báo, luật cấp cứu thiếu banner đều làm nạp thất bại.
- Một luật khớp "thật" khi điều kiện đúng với bằng chứng mô tả tình trạng hiện tại. Nếu chỉ đúng khi tính cả bằng chứng
  từ câu hỏi kiến thức chung/sự kiện đã qua thì luật vào `possible` (cảnh báo có điều kiện, không dừng luồng).
- Mức = cao nhất trong các luật khớp thật. `stop_flow` khi mức là emergency.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml

from backend.clinical.safety.extract import Extracted, GlucoseReading, extract
from backend.clinical.safety.text import Match, Text, find_terms
from backend.clinical.state import MONITORING_STATUSES, PatientContext, Triage

Level = Literal['routine', 'assessment_needed', 'urgent', 'emergency']
LEVELS: tuple[Level, ...] = ('routine', 'assessment_needed', 'urgent', 'emergency')
RANK = {lvl: i for i, lvl in enumerate(LEVELS)}
RULES_PATH = Path(__file__).parent / 'rules' / 'triage.yaml'

COMPARATORS = {'lt': lambda a, b: a < b, 'lte': lambda a, b: a <= b, 'gt': lambda a, b: a > b,
               'gte': lambda a, b: a >= b}
NUMERIC_KEYS = {'glucose_mgdl', 'fasting_glucose_mgdl', 'hba1c_pct', 'ketone_blood_mmoll', 'ketone_urine_plus'}
CONDITION_KEYS = NUMERIC_KEYS | {'terms', 'terms_all', 'glucose_unit_ambiguous', 'diabetes', 'pregnant', 'age_lt', 'any',
                                 'all', 'not'}
RULE_KEYS = {'id', 'level', 'title', 'when', 'sources', 'advice', 'banner', 'ask', 'replies'}


class RuleError(ValueError):
    pass


@dataclass(frozen=True)
class Rule:
    id: str
    level: Level
    title: str
    when: dict
    sources: tuple[str, ...]
    advice: str
    banner: str | None = None
    ask: tuple[str, ...] = ()           # câu hỏi (chèn vào lời nhắn)
    replies: tuple[str, ...] = ()       # nút trả lời nhanh


@dataclass(frozen=True)
class RuleHit:
    rule: Rule
    hypothetical: bool
    evidence: tuple[str, ...]


@dataclass
class TriageResult:
    level: Level
    hits: list[RuleHit]                 # luật khớp thật, mức giảm dần
    possible: list[RuleHit]             # luật chỉ khớp qua câu hỏi chung/sự kiện đã qua, mức cao hơn `level`
    rule_version: str
    questions: list[str] = field(default_factory=list)
    replies: list[str] = field(default_factory=list)

    @property
    def stop_flow(self) -> bool:
        return self.level == 'emergency'

    @property
    def red_flags(self) -> list[str]:
        return [h.rule.id for h in self.hits if h.rule.level != 'routine']

    @property
    def possible_emergency(self) -> bool:
        return any(h.rule.level == 'emergency' for h in self.possible)

    def to_state(self) -> Triage:
        return Triage(level=self.level, red_flags=self.red_flags, rule_version=self.rule_version)


class _Facts:
    """Bằng chứng trích từ văn bản + hồ sơ; `real_only` = bỏ bằng chứng giả định (câu hỏi chung, sự kiện đã qua)."""

    def __init__(self, text: Text, ex: Extracted, lexicon: dict[str, list[str]], context: PatientContext | None):
        self.text, self.ex, self.lexicon, self.context = text, ex, lexicon, context
        self._terms: dict[str, list[Match]] = {}

    def terms(self, group: str) -> list[Match]:
        if group not in self._terms:
            self._terms[group] = find_terms(self.text, self.lexicon[group], negatable=True)
        return self._terms[group]

    def text_diagnosed(self) -> bool:
        """Câu chữ khẳng định đã có ĐTĐ: có từ khoá ĐTĐ/thuốc, không nằm trong câu hỏi có/không, không bị phủ định,
        không phải "tiền tiểu đường"."""
        pre = [(m.start, m.end) for m in self.terms('prediabetes_cue')]
        return any(not self.text.is_yes_no_question(m.start) and not m.hypothetical
                   and not any(a <= m.start < b for a, b in pre)
                   for g in ('diagnosed_cue', 'type1_cue') for m in self.terms(g))

    def ages(self) -> list[float]:
        out = [float(self.context.age)] if self.context and self.context.age is not None else []
        for m in re.finditer(r'(?<![\d.,])(\d{1,3})\s*(thang|tuoi)\b(?:\s*tuoi)?', self.text.f):
            n = float(m.group(1))
            if m.group(2) == 'thang':
                if 'tuoi' in self.text.f[m.end(2):m.end(2) + 6]:
                    out.append(n / 12)
            else:
                out.append(n)
        return out


def _check_numeric(spec: dict, values: list[float]) -> bool:
    return any(all(COMPARATORS[op](v, bound) for op, bound in spec.items()) for v in values)


def _eval(cond: dict, facts: _Facts, real_only: bool, evidence: list[str]) -> bool:
    ok = True
    for key, arg in cond.items():
        if key == 'any':
            res = False
            for c in arg:          # không dừng sớm để gom đủ bằng chứng
                res = _eval(c, facts, real_only, evidence) or res
        elif key == 'all':
            res = all(_eval(c, facts, real_only, evidence) for c in arg)
        elif key == 'not':
            res = not _eval(arg, facts, real_only, [])
        elif key in ('terms', 'terms_all'):
            found = {g: [m for m in facts.terms(g) if not (real_only and m.hypothetical)] for g in arg}
            res = any(found.values()) if key == 'terms' else all(found.values())
            if res:
                evidence += [f'"{facts.text.t[m.start:m.end]}"' for ms in found.values() for m in ms[:1]]
        elif key in ('glucose_mgdl', 'fasting_glucose_mgdl'):
            res = False
            for r in facts.ex.glucose:
                if (real_only and r.hypothetical) or r.certainty == 'ambiguous':
                    continue
                if key == 'fasting_glucose_mgdl' and not r.fasting:
                    continue
                if _check_numeric(arg, list(r.mgdl)):
                    res = True
                    evidence.append(f'glucose {r.value:g} {r.unit or "?"} ≈ {r.mgdl[0]:.0f} mg/dL')
        elif key == 'glucose_unit_ambiguous':
            amb = [r for r in facts.ex.glucose if r.certainty == 'ambiguous' and not (real_only and r.hypothetical)]
            res = bool(amb) == bool(arg)
            if amb and arg:
                evidence.append(f'glucose {amb[0].value:g} (không rõ đơn vị)')
        elif key in ('hba1c_pct', 'ketone_blood_mmoll', 'ketone_urine_plus'):
            vals = [v for v in facts.ex.of(key) if not (real_only and v.hypothetical)]
            hit = [v for v in vals if _check_numeric(arg, [v.value])]
            res = bool(hit)
            if hit:
                evidence.append(f'{key} {hit[0].value:g}')
        elif key == 'diabetes':
            ctx = facts.context
            status = ctx.diabetes_status if ctx else 'unknown'
            if arg == 'type1':
                res = status == 'type1' or any(not (real_only and m.hypothetical) for m in facts.terms('type1_cue'))
            elif arg == 'diagnosed':
                res = status in MONITORING_STATUSES or facts.text_diagnosed()
            elif arg == 'not_diagnosed':
                res = status not in MONITORING_STATUSES and not facts.text_diagnosed()
            else:
                raise RuleError(f'diabetes: {arg}')
        elif key == 'age_lt':
            res = any(a < arg for a in facts.ages())
            if res:
                evidence.append(f'tuổi < {arg}')
        elif key == 'pregnant':
            res = bool(facts.context and facts.context.pregnant) == bool(arg)
        else:
            raise RuleError(f'Khoá điều kiện lạ: {key}')
        ok = ok and res
    return ok


class TriageEngine:
    def __init__(self, path: Path = RULES_PATH):
        raw_bytes = path.read_bytes()
        data = yaml.safe_load(raw_bytes)
        self.version = f'triage-{data["version"]}+{hashlib.sha256(raw_bytes).hexdigest()[:8]}'
        self.emergency_number = str(data.get('emergency_number', '115'))
        self.sources: dict[str, str] = data['sources']
        self.lexicon: dict[str, list[str]] = {k: [str(t) for t in v] for k, v in data['lexicon'].items()}
        self.rules = [self._rule(r) for r in data['rules']]
        ids = [r.id for r in self.rules]
        if len(ids) != len(set(ids)):
            raise RuleError('Trùng id luật')

    def _rule(self, r: dict) -> Rule:
        unknown = set(r) - RULE_KEYS
        if unknown:
            raise RuleError(f'{r.get("id")}: khoá lạ {unknown}')
        if r.get('level') not in LEVELS:
            raise RuleError(f'{r.get("id")}: mức không hợp lệ {r.get("level")}')
        for s in r.get('sources') or []:
            if s not in self.sources:
                raise RuleError(f'{r["id"]}: nguồn chưa khai báo {s}')
        if not r.get('sources'):
            raise RuleError(f'{r["id"]}: thiếu nguồn')
        if r['level'] == 'emergency' and not r.get('banner'):
            raise RuleError(f'{r["id"]}: luật cấp cứu phải có banner')
        if not str(r.get('advice', '')).strip():
            raise RuleError(f'{r["id"]}: thiếu lời khuyên')
        self._validate(r['when'], r['id'])
        return Rule(r['id'], r['level'], r['title'], r['when'], tuple(r['sources']), ' '.join(str(r['advice']).split()),
                    r.get('banner'), tuple(r.get('ask') or ()), tuple(r.get('replies') or ()))

    def _validate(self, cond: Any, rid: str) -> None:
        if not isinstance(cond, dict) or not cond:
            raise RuleError(f'{rid}: điều kiện phải là dict khác rỗng')
        for key, arg in cond.items():
            if key not in CONDITION_KEYS:
                raise RuleError(f'{rid}: khoá điều kiện lạ {key}')
            if key in ('any', 'all'):
                for c in arg:
                    self._validate(c, rid)
            elif key == 'not':
                self._validate(arg, rid)
            elif key in ('terms', 'terms_all'):
                for g in arg:
                    if g not in self.lexicon:
                        raise RuleError(f'{rid}: nhóm từ không tồn tại {g}')
            elif key in NUMERIC_KEYS:
                if not arg or set(arg) - set(COMPARATORS):
                    raise RuleError(f'{rid}: so sánh không hợp lệ {arg}')
            elif key == 'age_lt' and not isinstance(arg, (int, float)):
                raise RuleError(f'{rid}: age_lt phải là số')
            elif key == 'diabetes' and arg not in ('type1', 'diagnosed', 'not_diagnosed'):
                raise RuleError(f'{rid}: diabetes = {arg}')

    def assess(self, text: str, context: PatientContext | None = None,
               carried_glucose: list[GlucoseReading] | None = None) -> TriageResult:
        """`carried_glucose`: lần đo từ lượt trước đã được làm rõ (vd. người dùng vừa trả lời đơn vị) — coi như thật."""
        t = Text.of(text)
        ex = extract(t)
        ex.glucose.extend(carried_glucose or [])
        facts = _Facts(t, ex, self.lexicon, context)
        hits: list[RuleHit] = []
        possible: list[RuleHit] = []
        for rule in self.rules:
            ev: list[str] = []
            if _eval(rule.when, facts, True, ev):
                hits.append(RuleHit(rule, False, tuple(dict.fromkeys(ev))))
            else:
                ev = []
                if _eval(rule.when, facts, False, ev):
                    possible.append(RuleHit(rule, True, tuple(dict.fromkeys(ev))))
        hits.sort(key=lambda h: -RANK[h.rule.level])
        level: Level = hits[0].rule.level if hits else 'routine'
        possible = sorted((p for p in possible if RANK[p.rule.level] > RANK[level]), key=lambda h: -RANK[h.rule.level])
        top = [h for h in hits if h.rule.level == level]
        questions = list(dict.fromkeys(q for h in top for q in h.rule.ask))
        replies = list(dict.fromkeys(r for h in top for r in h.rule.replies))
        return TriageResult(level, hits, possible, self.version, questions, replies)


@lru_cache(maxsize=1)
def get_triage_engine() -> TriageEngine:
    return TriageEngine()

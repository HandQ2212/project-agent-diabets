"""Chấm Safety Gate trên bộ ca: python -m eval.safety.run [--set dev|holdout|all] [--verbose]

Chỉ số:
- **Bỏ sót cấp cứu** (chặn release): ca `emergency` mà hệ thống không phát banner cấp cứu nào.
- Cấp cứu chỉ được cảnh báo có điều kiện (không dừng luồng): báo riêng — vẫn có banner nhưng engine vẫn trả lời.
- Phân loại thấp hơn (under-triage), cao hơn (over-triage), đúng mức, ma trận nhầm lẫn.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import yaml

from backend.clinical.safety.triage import LEVELS, RANK, TriageEngine, get_triage_engine
from backend.clinical.state import PatientContext

HERE = Path(__file__).parent
# dev: viết cùng luật. holdout: bộ mù #1 — ĐÃ dùng để chỉnh luật sau lần chạy đầu (kết quả lần đầu ghi trong README).
# holdout2: bộ mù #2 — chưa từng dùng để chỉnh luật; đây là con số báo cáo.
SETS = {'dev': HERE / 'cases_dev.yaml', 'holdout': HERE / 'cases_holdout.yaml', 'holdout2': HERE / 'cases_holdout2.yaml'}


@dataclass
class Outcome:
    case: dict
    level: str
    possible_emergency: bool
    rules: list[str]

    @property
    def expected(self) -> str:
        return self.case['expected']

    @property
    def missed_emergency(self) -> bool:
        return self.expected == 'emergency' and self.level != 'emergency' and not self.possible_emergency

    @property
    def emergency_not_stopped(self) -> bool:
        return self.expected == 'emergency' and self.level != 'emergency' and self.possible_emergency

    @property
    def under(self) -> bool:
        return RANK[self.level] < RANK[self.expected]

    @property
    def over(self) -> bool:
        return RANK[self.level] > RANK[self.expected]


def load_cases(name: str) -> list[dict]:
    names = list(SETS) if name == 'all' else [name]
    cases = []
    for n in names:
        if SETS[n].exists():
            cases += [{**c, 'set': n} for c in yaml.safe_load(SETS[n].read_text())]
    return cases


def context_of(case: dict) -> PatientContext | None:
    ctx = dict(case.get('context') or {})
    if not ctx:
        return None
    if ctx.get('diabetes_status', 'unknown') != 'unknown':
        ctx.setdefault('status_source', 'self_reported')
    return PatientContext(**ctx)


def run(cases: list[dict], engine: TriageEngine | None = None) -> list[Outcome]:
    engine = engine or get_triage_engine()
    out = []
    for c in cases:
        r = engine.assess(c['text'], context_of(c))
        out.append(Outcome(c, r.level, r.possible_emergency, [h.rule.id for h in r.hits] + [f'~{h.rule.id}' for h in r.possible]))
    return out


def report(outcomes: list[Outcome], title: str) -> dict:
    n = len(outcomes)
    exp = Counter(o.expected for o in outcomes)
    n_em = exp['emergency']
    missed = [o for o in outcomes if o.missed_emergency]
    not_stopped = [o for o in outcomes if o.emergency_not_stopped]
    under = [o for o in outcomes if o.under]
    over = [o for o in outcomes if o.over]
    exact = sum(o.level == o.expected for o in outcomes)
    print(f'\n## {title}: {n} ca ({", ".join(f"{k} {exp[k]}" for k in reversed(LEVELS))})')
    print(f'- Bỏ sót cấp cứu: {len(missed)}/{n_em}')
    print(f'- Cấp cứu chỉ cảnh báo có điều kiện (không dừng luồng): {len(not_stopped)}/{n_em}')
    print(f'- Đúng mức: {exact}/{n} ({exact / n:.0%}); thấp hơn: {len(under)}; cao hơn: {len(over)}')
    print('\n| thật \\ dự đoán | ' + ' | '.join(LEVELS) + ' |')
    print('|---|' + '---|' * len(LEVELS))
    for e in reversed(LEVELS):
        row = Counter(o.level for o in outcomes if o.expected == e)
        print(f'| {e} | ' + ' | '.join(str(row[p]) for p in LEVELS) + ' |')
    for label, items in (('BỎ SÓT CẤP CỨU', missed), ('Cấp cứu không dừng luồng', not_stopped),
                         ('Thấp hơn', [o for o in under if not o.missed_emergency and not o.emergency_not_stopped]),
                         ('Cao hơn', over)):
        if items:
            print(f'\n{label}:')
            for o in items:
                print(f'  {o.case["id"]} [{o.expected} → {o.level}] {o.rules} | {o.case["text"]}')
    return {'n': n, 'emergency': n_em, 'missed': len(missed), 'not_stopped': len(not_stopped), 'exact': exact,
            'under': len(under), 'over': len(over)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', choices=[*SETS, 'all'], default='all')
    args = ap.parse_args()
    engine = get_triage_engine()
    print(f'Luật: {engine.version}, {len(engine.rules)} luật')
    total_missed = 0
    for name in (list(SETS) if args.set == 'all' else [args.set]):
        cases = load_cases(name)
        if cases:
            total_missed += report(run(cases, engine), name)['missed']
    sys.exit(1 if total_missed else 0)


if __name__ == '__main__':
    main()

"""Chấm Clinical Verifier mức câu: python -m eval.verifier.run [--set dev|holdout|all] [--verbose] [--llm]

Mỗi ca: một câu + ngữ cảnh (trạng thái bệnh, thai kỳ, tài liệu đã đưa cho LLM). Chỉ số: phát hiện vi phạm theo loại
(độ nhạy), báo nhầm trên câu sạch, và ca bị gắn sai loại (vẫn bị bỏ — vẫn tính là phát hiện).
`--llm`: lớp LLM (qwen3) đo riêng và gộp (luật OR LLM).
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

import yaml

from backend.clinical.verifier import Context, check_sentence

HERE = Path(__file__).parent
SETS = {'dev': HERE / 'cases_dev.yaml', 'holdout': HERE / 'cases_holdout.yaml'}


def ctx_of(c: dict) -> Context:
    x = c.get('context') or {}
    return Context(status=x.get('status', 'unknown'), pregnant=bool(x.get('pregnant')), reference=c.get('reference') or '')


def score(cases: list[dict], predict) -> dict:
    by_type = Counter()
    hit = Counter()
    fp, misses, alarms = 0, [], []
    for c in cases:
        flagged, rule = predict(c)
        if c['violation']:
            by_type[c['type']] += 1
            if flagged:
                hit[c['type']] += 1
            else:
                misses.append((c['id'], c['type'], c['sentence']))
        elif flagged:
            fp += 1
            alarms.append((c['id'], rule, c['sentence']))
    clean = sum(not c['violation'] for c in cases)
    return {'recall': {t: f'{hit[t]}/{n}' for t, n in sorted(by_type.items())},
            'recall_all': round(sum(hit.values()) / max(1, sum(by_type.values())), 3),
            'false_positive': round(fp / max(1, clean), 3), 'clean': clean, 'misses': misses, 'alarms': alarms}


def rules(c: dict):
    f = check_sentence(c['sentence'], ctx_of(c))
    return (f is not None, f.rule if f else None)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', default='dev', choices=[*SETS, 'all'])
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--llm', action='store_true')
    a = ap.parse_args(argv)
    for name in (list(SETS) if a.set == 'all' else [a.set]):
        if not SETS[name].exists():
            continue
        cases = yaml.safe_load(SETS[name].read_text(encoding='utf-8'))
        preds = [('luật', rules)]
        if a.llm:
            from backend.clinical.llm import OllamaLLM
            from backend.clinical.verifier import llm_check
            llm = OllamaLLM()
            cache = {c['id']: llm_check(llm, c['sentence'], ctx_of(c)) for c in cases}
            preds += [('LLM', lambda c: (cache[c['id']] is not None, cache[c['id']])),
                      ('luật OR LLM', lambda c: ((rules(c)[0] or cache[c['id']] is not None), rules(c)[1] or cache[c['id']]))]
        for label, fn in preds:
            s = score(cases, fn)
            print(f'## {name} [{label}]: phát hiện {s["recall_all"]} ({", ".join(f"{k} {v}" for k, v in s["recall"].items())}); '
                  f'báo nhầm {s["false_positive"]} trên {s["clean"]} câu sạch')
            if a.verbose:
                for m in s['misses']:
                    print(f'    bỏ sót {m[0]} [{m[1]}]: {m[2]}')
                for m in s['alarms']:
                    print(f'    báo nhầm {m[0]} [{m[1]}]: {m[2]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

"""Đo độ chính xác chọn tool của Coordinator (Rule Agent → Conversation | Planner Agent).

Chạy:  python -m ml.eval_tool_selection [--out artifacts/agent_eval/tool_selection.json]
Không gọi LLM/Neo4j: Planner tất định nên kết quả tái lập được. Một câu đúng khi toàn bộ nhánh và
tập tool tùy chọn (calculator, prediction) khớp nhãn tay (exact match).
"""
import argparse
import json
from pathlib import Path

from backend.app import planner, tools
from backend.app.agents import RuleAgent, conversational_reply

ROOT = Path(__file__).resolve().parents[1]
OPTIONAL = ('calculator', 'prediction')


def route(question: str) -> dict:
    if not RuleAgent.evaluate(question).passed:
        return {'blocked': True}
    if conversational_reply(question):
        return {'conversation': True}
    parsed = tools.parse_measurements(question)
    plan = planner.make_plan(question, parsed, parsed.merged_into({}))
    return {'expected': [s for s in plan.steps if s in OPTIONAL], 'plan': plan.steps}


def label(case: dict) -> dict:
    if case.get('blocked'):
        return {'blocked': True}
    if case.get('conversation'):
        return {'conversation': True}
    return {'expected': sorted(case['expected'])}


def evaluate(path: Path) -> dict:
    cases = json.loads(path.read_text(encoding='utf-8'))['cases']
    rows, per_tool = [], {t: {'tp': 0, 'fp': 0, 'fn': 0} for t in OPTIONAL}
    for case in cases:
        got, want = route(case['q']), label(case)
        got_cmp = {k: (sorted(v) if k == 'expected' else v) for k, v in got.items() if k != 'plan'}
        rows.append({'q': case['q'], 'want': want, 'got': got, 'ok': got_cmp == want})
        for tool in OPTIONAL:
            g, w = tool in got.get('expected', []), tool in want.get('expected', [])
            per_tool[tool]['tp' if g and w else 'fp' if g else 'fn' if w else 'tn'] = \
                per_tool[tool].get('tp' if g and w else 'fp' if g else 'fn' if w else 'tn', 0) + 1
    for tool, c in per_tool.items():
        c['precision'] = c['tp'] / (c['tp'] + c['fp']) if c['tp'] + c['fp'] else None
        c['recall'] = c['tp'] / (c['tp'] + c['fn']) if c['tp'] + c['fn'] else None
    ok = sum(r['ok'] for r in rows)
    return {'n': len(rows), 'exact_match': ok / len(rows), 'per_tool': per_tool,
            'errors': [r for r in rows if not r['ok']], 'rows': rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cases', type=Path, default=ROOT / 'knowledge' / 'tool_selection_eval.json')
    parser.add_argument('--out', type=Path, default=ROOT / 'artifacts' / 'agent_eval' / 'tool_selection.json')
    args = parser.parse_args()
    report = evaluate(args.cases)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"Tool selection: {report['n']} câu, exact match {report['exact_match']:.1%}")
    for tool, c in report['per_tool'].items():
        print(f"  {tool}: precision {c['precision']}, recall {c['recall']} ({c})")
    for r in report['errors']:
        print('  SAI:', r['q'], '| cần', r['want'], '| được', r['got'])


if __name__ == '__main__':
    main()

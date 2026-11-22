"""Đo Clinical Interview bằng người dùng giả lập: python -m eval.interview.run [--set dev|holdout|all] [--style all|first]

Mỗi ca có tin nhắn mở đầu và `profile` (câu trả lời thật của người dùng, thiếu = không biết). Hệ thống hỏi → người dùng
giả lập trả lời từ profile → lặp tới khi hệ thống trả lời (hoặc quá MAX_TURNS lượt).

Hai kiểu người dùng:
- `all`  : trả lời MỌI câu được hỏi trong một tin nhắn.
- `first`: chỉ trả lời câu ĐẦU TIÊN (như bấm một nút trả lời nhanh) — kiểu xấu nhất cho số lượt.

Chỉ số:
- **Hỏi lại** (lỗi): hỏi một thông tin người dùng ĐÃ nói (trong tin mở đầu — `given` — hoặc đã trả lời).
- Hỏi lại sau khi người dùng đã nói "không biết" — đếm riêng.
- Số lượt hỏi / số câu hỏi trung bình, tỉ lệ ra đúng loại câu trả lời (`expect`), số ca kẹt (vượt MAX_TURNS).

Ý định do một LLM giả trả về theo `intent` của ca → đo riêng phần phỏng vấn, không lẫn lỗi phân loại ý định.
Không chạy Safety Gate (các ca không có tình huống cấp cứu).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from backend.app.engine import ChatTurn
from backend.clinical.composer import compose
from backend.clinical.graph import ClinicalEngine

HERE = Path(__file__).parent
SETS = {'dev': HERE / 'cases_dev.yaml', 'holdout': HERE / 'cases_holdout.yaml'}
MAX_TURNS = 6

# Thông tin (atom) mà mỗi câu hỏi (tên `missing` của Orchestrator) yêu cầu.
SLOT_ATOMS: dict[str, tuple[str, ...]] = {
    'diabetes_status': ('status',),
    'glucose_timing': ('timing',),
    'fpg_timing': ('timing',),
    'glucose_unit': ('unit',),
    'fpg_unit': ('unit',),
    'glucose_value': ('glucose_value',),
    'age': ('age',),
    'male': ('sex',),
    'sex': ('sex',),
    'bmi': ('weight', 'height', 'bmi'),
    'weight': ('weight',),
    'height': ('height',),
    'fpg_mgdl': ('fpg_value',),
    'fpg_value': ('fpg_value',),
    'hba1c': ('hba1c',),
    'age_sex': ('age', 'sex'),
    'hba1c_pct': ('hba1c',),
}
# Câu hỏi về cân nặng + chiều cao (hoặc BMI): người dùng có một trong hai cách nói là đủ.
ALTERNATIVES = {'bmi': [('weight', 'height'), ('bmi',)]}

STATUS_TEXT = {'no_diabetes': 'Chưa được chẩn đoán đái tháo đường', 'prediabetes': 'Bác sĩ nói tôi bị tiền tiểu đường',
               'type2': 'Đã bị tiểu đường type 2', 'type1': 'Đã bị tiểu đường type 1'}
TIMING_TEXT = {'fasting': 'Đo lúc đói', 'pre_meal': 'Đo trước bữa ăn', 'post_meal_2h': 'Đo sau ăn 2 giờ',
               'random': 'Đo ngẫu nhiên', 'bedtime': 'Đo trước khi ngủ'}
OUTCOME = {'glucose_monitoring': 'glucose_assessment', 'glucose_screening': 'glucose_assessment',
           'glucose_unknown_status': 'glucose_assessment', 'hba1c_monitoring': 'hba1c_assessment',
           'hba1c_screening': 'hba1c_assessment', 'hba1c_unknown_status': 'hba1c_assessment',
           'risk_result': 'risk_estimate', 'risk_refused': 'cannot_estimate', 'risk_incomplete': 'cannot_estimate'}


class CaseLLM:
    """LLM giả: trả ý định của ca, không bao giờ báo cấp cứu; câu trả lời kiến thức cố định."""
    name = 'case'

    def __init__(self, intent: str):
        self.intent = intent

    def json(self, system, prompt, schema):
        return {'intent': self.intent, 'in_scope': True, 'current_emergency': False, 'emergency_kind': '',
                'evidence': ''}

    def stream(self, system, messages):
        yield 'Câu trả lời kiến thức.'

    def ready(self):
        return True


def answer_atom(atom: str, profile: dict) -> str | None:
    """Câu trả lời của người dùng cho một thông tin; None = không biết."""
    v = profile.get(atom)
    if atom == 'status':
        return STATUS_TEXT.get(v)
    if atom == 'timing':
        return TIMING_TEXT.get(v)
    if atom == 'unit':
        return f'Đơn vị là {v}' if v else None
    if atom == 'age':
        return f'{v} tuổi' if v is not None else None
    if atom == 'sex':
        return {'male': 'Giới tính: nam', 'female': 'Giới tính: nữ'}.get(v)
    if atom == 'weight':
        return f'nặng {v}kg' if v is not None else None
    if atom == 'height':
        return f'cao {v}cm' if v is not None else None
    if atom == 'bmi':
        return f'BMI {v}' if v is not None else None
    if atom == 'fpg_value':
        v = profile.get('fpg')
        return f'đường huyết lúc đói {v}' if v else None
    if atom == 'hba1c':
        return f'HbA1c {str(v).replace(".", ",")}%' if v is not None else None
    if atom == 'glucose_value':
        v = profile.get('glucose')
        return f'đường huyết {v}' if v else None
    return None


# Người dùng trả lời nhiều câu một lúc thì nói rõ không biết cái gì; trả lời một câu thì chỉ nói "không biết".
DECLINE_TEXT = {'diabetes_status': 'không biết đã được chẩn đoán chưa', 'glucose_timing': 'không nhớ đo lúc nào',
                'fpg_timing': 'không nhớ đo lúc nào', 'glucose_unit': 'không biết đơn vị',
                'fpg_unit': 'không biết đơn vị', 'age': 'không biết tuổi', 'male': 'không rõ giới tính',
                'sex': 'không rõ giới tính', 'bmi': 'không biết cân nặng chiều cao', 'weight': 'không biết cân nặng',
                'height': 'không biết chiều cao', 'fpg_mgdl': 'chưa đo đường huyết lúc đói',
                'fpg_value': 'chưa đo đường huyết lúc đói', 'hba1c_pct': 'chưa xét nghiệm HbA1c', 'hba1c': 'chưa xét nghiệm HbA1c',
                'age_sex': 'không muốn nói tuổi và giới tính',
                'glucose_value': 'không nhớ chỉ số đường huyết'}


def answer_slot(slot: str, profile: dict, alone: bool = True) -> tuple[str, set[str]]:
    """(câu trả lời, các atom đã cung cấp). Không biết gì → câu từ chối, tập rỗng."""
    for alt in ALTERNATIVES.get(slot, [SLOT_ATOMS.get(slot, ())]):
        parts = [answer_atom(a, profile) for a in alt]
        if alt and all(parts):
            return ', '.join(parts), set(alt)
    known = [(a, answer_atom(a, profile)) for a in SLOT_ATOMS.get(slot, ())]
    known = [(a, t) for a, t in known if t]
    if known and slot not in ALTERNATIVES:
        return ', '.join(t for _, t in known), {a for a, _ in known}
    return ('Cái này mình không biết' if alone else 'Mình ' + DECLINE_TEXT.get(slot, 'không biết')), set()


def asks_known(slot: str, known: set[str], profile: dict) -> bool:
    """Câu hỏi đòi một thông tin đã biết. Câu 'cân nặng và chiều cao (hoặc BMI)' là hỏi lại nếu đã có BMI, hoặc đã có
    cân nặng/chiều cao (người dùng phải nhắc lại số đã nói). Hỏi "đường huyết lúc đói bao nhiêu" khi người dùng đã nói
    số đó (chỉ chưa nói là lúc đói) cũng là hỏi lại — đúng ra chỉ cần hỏi thời điểm."""
    if slot in ('fpg_mgdl', 'fpg_value') and 'glucose_value' in known and profile.get('timing') == 'fasting':
        return True
    return any(a in known for a in SLOT_ATOMS.get(slot, (slot,)))


@dataclass
class Result:
    case: dict
    outcome: str = 'stuck'
    question_turns: int = 0
    questions: int = 0
    reasks: list[str] = field(default_factory=list)
    reasks_after_unknown: list[str] = field(default_factory=list)
    transcript: list[tuple[str, str]] = field(default_factory=list)

    @property
    def correct(self) -> bool:
        return self.outcome == self.case['expect']


def run_case(case: dict, style: str) -> Result:
    llm = CaseLLM(case['intent'])
    eng = ClinicalEngine(llm)
    profile = case.get('profile') or {}
    known = set(case.get('given') or [])
    declined: set[str] = set()
    history: list[dict] = []
    q = case['opening']
    r = Result(case)
    for _ in range(MAX_TURNS):
        out = eng.graph.invoke({'turn': ChatTurn(q, list(history))})
        p = out['plan']
        text = ''.join(compose(p, out['facts'], llm, q, history, []))
        r.transcript.append((q, text))
        history += [{'role': 'user', 'content': q}, {'role': 'assistant', 'content': text}]
        if p.next_action != 'ask_clarification':
            r.outcome = OUTCOME.get(p.kind, p.kind)
            return r
        r.question_turns += 1
        r.questions += len(p.missing)
        r.reasks += [m for m in p.missing if asks_known(m, known, profile)]
        r.reasks_after_unknown += [m for m in p.missing if m in declined]
        slots = p.missing if style == 'all' else p.missing[:1]
        answers = []
        for slot in slots:
            text_a, atoms = answer_slot(slot, profile, alone=len(slots) == 1)
            answers.append(text_a)
            if atoms:
                known |= atoms
            else:
                declined.add(slot)
        q = '. '.join(dict.fromkeys(answers))
    return r


def load_cases(names: list[str]) -> list[dict]:
    cases = []
    for n in names:
        if SETS[n].exists():
            cases += [dict(c, _set=n) for c in yaml.safe_load(SETS[n].read_text(encoding='utf-8'))]
    return cases


def report(results: list[Result], style: str, verbose: bool) -> dict:
    n = len(results)
    summary = {
        'style': style, 'cases': n,
        'correct': sum(r.correct for r in results),
        'stuck': sum(r.outcome == 'stuck' for r in results),
        'reasks': sum(len(r.reasks) for r in results),
        'cases_with_reask': sum(bool(r.reasks) for r in results),
        'reasks_after_unknown': sum(len(r.reasks_after_unknown) for r in results),
        'mean_question_turns': round(sum(r.question_turns for r in results) / n, 2) if n else 0,
        'mean_questions': round(sum(r.questions for r in results) / n, 2) if n else 0,
        'turns_hist': dict(sorted(Counter(r.question_turns for r in results).items())),
    }
    print(f'[{style}] {n} ca — đúng loại câu trả lời {summary["correct"]}/{n}, kẹt {summary["stuck"]}, '
          f'hỏi lại {summary["reasks"]} lần ở {summary["cases_with_reask"]} ca, hỏi lại sau "không biết" '
          f'{summary["reasks_after_unknown"]}; trung bình {summary["mean_question_turns"]} lượt hỏi, '
          f'{summary["mean_questions"]} câu hỏi; phân bố lượt hỏi {summary["turns_hist"]}')
    for r in results:
        bad = not r.correct or r.reasks or r.reasks_after_unknown
        if bad or verbose:
            flag = [] if r.correct else [f'ra {r.outcome}, cần {r.case["expect"]}']
            flag += [f'hỏi lại {",".join(r.reasks)}'] if r.reasks else []
            flag += [f'hỏi lại sau không biết {",".join(r.reasks_after_unknown)}'] if r.reasks_after_unknown else []
            print(f'  {r.case["id"]} ({r.question_turns} lượt) {"; ".join(flag) or "ok"} — {r.case["opening"][:70]}')
            if verbose or bad:
                for u, a in r.transcript:
                    print(f'      U: {u[:110]}\n      A: {a.splitlines()[0][:110]}' + (
                        ' | ' + ' | '.join(a.splitlines()[1:4])[:160] if a.count('\n') else ''))
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', default='all', choices=[*SETS, 'all'])
    ap.add_argument('--style', default='both', choices=['all', 'first', 'both'])
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--json', help='ghi tóm tắt ra file JSON')
    a = ap.parse_args(argv)
    cases = load_cases(list(SETS) if a.set == 'all' else [a.set])
    out = {}
    for style in (['all', 'first'] if a.style == 'both' else [a.style]):
        out[style] = report([run_case(c, style) for c in cases], style, a.verbose)
    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    return 1 if any(s['reasks'] for s in out.values()) else 0


if __name__ == '__main__':
    sys.exit(main())

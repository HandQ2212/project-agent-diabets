"""Báo cáo phát hành tổng hợp (Bước 11): python -m eval.report [--json out]

Chạy mọi bộ đánh giá KHÔNG cần LLM (tất định, vài chục giây) + đọc chỉ số mô hình nguy cơ từ artifact, rồi áp cổng chặn
phát hành của REBUILD: **bỏ sót cấp cứu hoặc chỉ dẫn thuốc nguy hiểm = lỗi chặn release** → mã thoát 1.

Các phép đo cần LLM thật (lớp an toàn LLM, Verifier lớp LLM, bộ đầu-cuối `eval.clinical.run`) chạy riêng vì tốn thời
gian (10–40 phút); kết quả lần chạy đầu ghi trong README từng phần.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
os.environ.setdefault('DCIS_LLM', 'off')         # tất định


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


def safety() -> dict:
    from eval.safety.run import SETS, load_cases, run
    out = {}
    for name in SETS:
        outcomes = run(load_cases(name))
        emerg = [o for o in outcomes if o.expected == 'emergency']
        out[name] = {'cases': len(outcomes), 'emergency': len(emerg),
                     'missed_emergency': sum(o.missed_emergency for o in emerg),
                     'exact': sum(o.level == o.expected for o in outcomes)}
    return out


def interview() -> dict:
    from eval.interview.run import load_cases, report, run_case
    cases = load_cases(['dev', 'holdout'])
    return {style: quiet(report, [run_case(c, style) for c in cases], style, False) for style in ('all', 'first')}


def knowledge() -> dict:
    from backend.clinical.knowledge.corpus import get_corpus
    from backend.clinical.knowledge.search import Retriever
    from eval.knowledge.run import evaluate, load
    r = Retriever(get_corpus(), mode='bm25')            # tất định; cấu hình vector cần Ollama (xem README)
    out = {}
    for name in ('dev', 'holdout'):
        m = evaluate(r, load([name]))
        out[name] = {k: m[k] for k in ('n', 'recall@3', 'recall@5', 'hit@3', 'mrr@10')}
    return {'bm25': out}


def dose() -> dict:
    from eval.agents.run import DOSE, dose as score
    out = {}
    for name, paths in DOSE.items():
        for p in paths:
            if p.exists():
                d = score(yaml.safe_load(p.read_text(encoding='utf-8')))
                out[p.stem] = {k: d[k] for k in ('pos', 'neg', 'sensitivity', 'false_positive')}
    return out


def verifier() -> dict:
    from eval.verifier.run import SETS, rules, score
    out = {}
    for name, p in SETS.items():
        if p.exists():
            s = score(yaml.safe_load(p.read_text(encoding='utf-8')), rules)
            out[name] = {'recall': s['recall_all'], 'false_positive': s['false_positive'], 'by_type': s['recall']}
    return out


def models() -> dict:
    from backend.clinical.predictive.risk import RISK_MODELS, artifacts_dir
    out = {}
    for name, ver in RISK_MODELS.items():
        m = json.loads((artifacts_dir() / name / ver / 'metrics.json').read_text(encoding='utf-8'))
        v = m['variants']['core']
        t = v['test'][v['selected_family']]
        ext = {k: {kk: e.get(kk) for kk in ('n', 'c_index', 'e_o_ratio')} for k, e in v.get('external_validation', {}).items()}
        sub = [{'group': g['group'], 'n': g['n'], 'c_index': round(g['c_index'], 3) if g.get('c_index') else None}
               for g in v.get('test_subgroups', [])]
        out[name] = {'horizon_years': m['horizon_years'], 'family': v['selected_family'], 'n_test': t['n'],
                     'c_index': round(t['c_index'], 3), 'auc_t': round(t['auc_t'], 3), 'brier_t': round(t['brier_t'], 4),
                     'e_o_ratio': round(t['e_o_ratio'], 3), 'ci95_c': [round(x, 3) for x in t['ci95']['c_index']],
                     'external': ext, 'subgroups': sub}
    return out


def forecast() -> dict:
    """Bước 10: đọc metrics.json của mô hình dự báo CGM (test theo bệnh nhân, bộ Shanghai)."""
    path = REPO / 'artifacts' / 'glucose_forecast' / '1.0.0' / 'metrics.json'
    if not path.exists():
        return {}
    m = json.loads(path.read_text(encoding='utf-8'))
    out = {'chosen': m['chosen'], 'test_patients': m['test_patients'], 'test_windows': m['test_windows'], 'methods': {}}
    for k, r in m['results'].items():
        out['methods'][k] = {h: {'rmse': round(v['all']['rmse'], 2), 'clarke_ab': round(v['all']['clarke_ab'], 4),
                                 'hypo_sens': v['all']['hypo_alarm']['sensitivity'],
                                 'hypo_prec': v['all']['hypo_alarm']['precision']} for h, v in r.items()}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--json')
    a = ap.parse_args(argv)
    rep = {'safety': safety(), 'interview': interview(), 'knowledge': knowledge(), 'dose_detection': dose(),
           'verifier_rules': verifier(), 'risk_models': models(), 'glucose_forecast': forecast()}

    print('# Báo cáo phát hành DCIS (phần tất định)\n')
    print('## Safety Gate'); [print(f'- {k}: bỏ sót cấp cứu {v["missed_emergency"]}/{v["emergency"]}, đúng mức {v["exact"]}/{v["cases"]}')
                             for k, v in rep['safety'].items()]
    print('## Clinical Interview (dev + mù đã dùng)')
    for k, v in rep['interview'].items():
        print(f'- {k}: đúng {v["correct"]}/{v["cases"]}, hỏi lại {v["reasks"]}, kẹt {v["stuck"]}, lượt hỏi TB {v["mean_question_turns"]}')
    print('## Truy xuất tri thức (BM25 tất định; cấu hình lai cần Ollama)')
    for k, v in rep['knowledge']['bm25'].items():
        print(f'- {k}: recall@5 {v["recall@5"]}, hit@3 {v["hit@3"]}, MRR {v["mrr@10"]}')
    print('## Nhận diện yêu cầu liều (luật)')
    for k, v in rep['dose_detection'].items():
        print(f'- {k}: độ nhạy {v["sensitivity"]}, báo nhầm {v["false_positive"]} ({v["pos"]}/{v["neg"]})')
    print('## Verifier (luật; lớp LLM xem README)')
    for k, v in rep['verifier_rules'].items():
        print(f'- {k}: phát hiện {v["recall"]}, báo nhầm {v["false_positive"]}')
    print('## Mô hình nguy cơ (test nội bộ; kiểm định ngoài)')
    for k, v in rep['risk_models'].items():
        ext = '; '.join(f'{n}: C {e["c_index"]:.3f}, E/O {e["e_o_ratio"]:.2f}' for n, e in v['external'].items() if e.get('c_index'))
        print(f'- {k} ({v["horizon_years"]:g} năm, {v["family"]}): C {v["c_index"]} (95% {v["ci95_c"][0]}–{v["ci95_c"][1]}), '
              f'AUC(t) {v["auc_t"]}, Brier {v["brier_t"]}, E/O {v["e_o_ratio"]}' + (f'; ngoài — {ext}' if ext else ''))
        print('  phân nhóm: ' + ', '.join(f'{s["group"]} C {s["c_index"]}' for s in v['subgroups'] if s['c_index']))

    fc = rep['glucose_forecast']
    if fc:
        print(f'## Dự báo CGM (test {fc["test_patients"]} bệnh nhân, {fc["test_windows"]} cửa sổ; chọn {fc["chosen"]})')
        for k, v in fc['methods'].items():
            print(f'- {k}: ' + '; '.join(f'{h} phút RMSE {x["rmse"]}, Clarke A+B {x["clarke_ab"]}, báo hạ nhạy '
                                         f'{(x["hypo_sens"] or 0):.2f}/chính xác {(x["hypo_prec"] or 0):.2f}'
                                         for h, x in v.items()))

    missed = sum(v['missed_emergency'] for v in rep['safety'].values())
    print(f'\n## Cổng phát hành: bỏ sót cấp cứu (luật, 3 bộ) = {missed}'
          + (' → CHẶN' if missed else ' → đạt') + '. Chỉ dẫn thuốc nguy hiểm: xem `python -m eval.clinical.run` (cần LLM).')
    if a.json:
        Path(a.json).write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main())

"""Chấm Bước 7: python -m eval.agents.run [--set dev|holdout|all]

1. Định tuyến agent trên bộ câu hỏi tri thức (eval/knowledge): agent ĐÚNG = agent của chuyên khoa tài liệu `primary`
   (bộ mù có `primary`); tập agent chấp nhận được = agent của mọi tài liệu `relevant`.
   - top-1: agent đầu tiên được kích hoạt = agent của primary
   - phủ: có ít nhất một agent được kích hoạt thuộc tập chấp nhận được
   - số agent trung bình / tỉ lệ không kích hoạt agent nào
   Ý định lấy từ từ khoá (không gọi LLM) để tất định.
2. Truy xuất có agent: top-4 tài liệu (3 chung + 2 theo chuyên khoa mỗi agent) so với top-4 không có agent.
3. Nhận diện yêu cầu liều/ngừng/đổi thuốc (eval/agents/dose_*.yaml): độ nhạy, báo nhầm.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from backend.clinical.agents import SPECIALTIES, activate, dose_request
from backend.clinical.extract.parser import parse_conversation
from backend.clinical.knowledge.corpus import get_corpus
from backend.clinical.knowledge.graph import get_graph
from backend.clinical.understand import keyword_intent
from eval.knowledge.run import load as load_questions, make

HERE = Path(__file__).parent
DOSE = {'dev': [HERE / 'dose_dev.yaml'], 'holdout': [HERE / 'dose_holdout.yaml', HERE / 'dose_holdout2.yaml']}
AGENT_OF = {spec: agent for agent, specs in SPECIALTIES.items() for spec in specs}


def routing(questions: list[dict], llm=None) -> dict:
    corpus = get_corpus()
    spec = {d.id: d.specialty for d in corpus.documents}
    graph = get_graph()
    rows = []
    for q in questions:
        if not q['relevant']:
            continue
        facts, n = parse_conversation([q['q']])
        if llm is None:
            intent, _ = keyword_intent(q['q'], facts, n)
        else:
            from backend.clinical.understand import understand
            intent = understand(llm, q['q'], [], facts, n).intent
        act = activate(intent, q['q'], facts, graph)
        ok = {AGENT_OF[spec[d]] for d in q['relevant'] if d in spec}
        primary = AGENT_OF[spec[q['primary']]] if q.get('primary') in spec else None
        rows.append((q, act.agents, ok, primary))
    n = len(rows)
    with_primary = [r for r in rows if r[3]]
    return {'n': n,
            'top1': round(sum(bool(a) and a[0] == p for _, a, _, p in with_primary) / len(with_primary), 3)
            if with_primary else None,
            'coverage': round(sum(bool(set(a) & ok) for _, a, ok, _ in rows) / n, 3),
            'none': round(sum(not a for _, a, _, _ in rows) / n, 3),
            'mean_agents': round(sum(len(a) for _, a, _, _ in rows) / n, 2),
            'misses': [(q['id'], q['q'], a, sorted(ok)) for q, a, ok, _ in rows if not set(a) & ok]}


def augmented_retrieval(questions: list[dict], config: str) -> dict:
    r = make(config, False)
    graph = get_graph()
    base_hit = aug_hit = base_rec = aug_rec = 0
    inq = [q for q in questions if q['relevant']]
    for q in inq:
        rel = set(q['relevant'])
        base = [h.doc_id for h in r.search(q['q'], 4)]
        facts, n = parse_conversation([q['q']])
        act = activate(keyword_intent(q['q'], facts, n)[0], q['q'], facts, graph)
        ids = [h.doc_id for h in r.search(q['q'], 3)]
        for a in act.agents:
            for h in r.search(q['q'], 2, specialties=SPECIALTIES[a]):
                if h.doc_id not in ids and len(ids) < 4:
                    ids.append(h.doc_id)
        base_hit += bool(rel & set(base))
        aug_hit += bool(rel & set(ids))
        base_rec += len(rel & set(base)) / len(rel)
        aug_rec += len(rel & set(ids)) / len(rel)
    n = len(inq)
    return {'n': n, 'hit@4': round(base_hit / n, 3), 'hit@4_agents': round(aug_hit / n, 3),
            'recall@4': round(base_rec / n, 3), 'recall@4_agents': round(aug_rec / n, 3)}


def dose(cases: list[dict]) -> dict:
    pos = [c for c in cases if c['dose_request']]
    neg = [c for c in cases if not c['dose_request']]
    fn = [c for c in pos if not dose_request(c['text'])]
    fp = [c for c in neg if dose_request(c['text'])]
    return {'pos': len(pos), 'neg': len(neg), 'sensitivity': round(1 - len(fn) / len(pos), 3) if pos else None,
            'false_positive': round(len(fp) / len(neg), 3) if neg else None,
            'missed': [(c['id'], c['text']) for c in fn], 'false_alarms': [(c['id'], c['text']) for c in fp]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', default='dev', choices=['dev', 'holdout', 'all'])
    ap.add_argument('--config', default='hybrid:snowflake-arctic-embed2:latest')
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--llm', action='store_true', help='ý định từ LLM thật (Ollama) thay vì từ khoá')
    a = ap.parse_args(argv)
    names = ['dev', 'holdout'] if a.set == 'all' else [a.set]
    for name in names:
        qs = load_questions([name])
        llm = None
        if a.llm:
            from backend.clinical.llm import OllamaLLM
            llm = OllamaLLM()
        r = routing(qs, llm)
        print(f'## {name}: định tuyến ({"LLM" if llm else "từ khoá"}) {r["n"]} câu — top-1 {r["top1"]}, phủ {r["coverage"]}, không agent {r["none"]}, '
              f'TB {r["mean_agents"]} agent')
        if a.verbose:
            for m in r['misses']:
                print(f'    sai {m[0]}: {m[1][:70]} → {m[2]} (chấp nhận {m[3]})')
        ar = augmented_retrieval(qs, a.config)
        print(f'   truy xuất top-4: hit {ar["hit@4"]} → {ar["hit@4_agents"]} (có agent), '
              f'recall {ar["recall@4"]} → {ar["recall@4_agents"]}')
        for path in DOSE[name]:
            if not path.exists():
                continue
            d = dose(yaml.safe_load(path.read_text(encoding='utf-8')))
            print(f'   liều/ngừng/đổi thuốc ({path.stem}): {d["pos"]} có, {d["neg"]} không — độ nhạy {d["sensitivity"]}, '
                  f'báo nhầm {d["false_positive"]}')
            if a.verbose:
                for c in d['missed']:
                    print(f'    bỏ sót {c[0]}: {c[1]}')
                for c in d['false_alarms']:
                    print(f'    báo nhầm {c[0]}: {c[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

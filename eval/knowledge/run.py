"""Chấm truy xuất tri thức: python -m eval.knowledge.run [--set dev|holdout|all] [--config hybrid:bge-m3 ...] [--db]

Chỉ số (mức TÀI LIỆU — đoạn được gộp theo tài liệu):
- recall@k : trung bình |liên quan ∩ top-k| / |liên quan|   (chỉ số "xong khi" của Bước 6)
- hit@k    : có ít nhất một tài liệu liên quan trong top-k
- MRR@10   : 1 / thứ hạng tài liệu liên quan đầu tiên
- Ngoài phạm vi: cosine top-1 của câu ngoài phạm vi so với câu trong phạm vi → ngưỡng từ chối (chỉ cho cấu hình có vector)
Câu có `status` (bộ mù) được chạy thêm với lọc nhóm bệnh nhân.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import yaml

from backend.clinical.knowledge.corpus import get_corpus
from backend.clinical.knowledge.search import OllamaEmbedder, PgVectorStore, Retriever, load_index

HERE = Path(__file__).parent
SETS = {'dev': HERE / 'questions_dev.yaml', 'holdout': HERE / 'questions_holdout.yaml'}
MODELS = ['bge-m3', 'qwen3-embedding:0.6b', 'snowflake-arctic-embed2:latest', 'granite-embedding:278m',
          'nomic-embed-text:latest']
DEFAULT_CONFIGS = ['bm25'] + [f'dense:{m}' for m in MODELS] + [f'hybrid:{m}' for m in MODELS[:3]]
KS = (1, 3, 5)


def make(config: str, db: bool) -> Retriever:
    corpus = get_corpus()
    graph = None
    if config.startswith('kg+'):
        from backend.clinical.knowledge.graph import get_graph
        graph, config = get_graph(), config[3:]
    if config == 'bm25':
        return Retriever(corpus, mode='bm25', graph=graph)
    mode, model = config.split(':', 1)
    if db:
        from backend.clinical.knowledge.ingest import LOCAL_DSN
        import os
        store = PgVectorStore(os.environ.get('DATABASE_URL', LOCAL_DSN), model)
    else:
        store = load_index(corpus, model)
        if store is None:
            raise SystemExit(f'Chưa có chỉ mục cho {model}: chạy python -m backend.clinical.knowledge.ingest --model {model}')
    return Retriever(corpus, store, OllamaEmbedder(model), mode, graph)


def evaluate(r: Retriever, questions: list[dict], use_status: bool = False) -> dict:
    inq = [q for q in questions if q['relevant']]
    ood = [q for q in questions if not q['relevant']]
    rec = {k: [] for k in KS}
    hit = {k: [] for k in KS}
    rr, top_in, top_ood, misses = [], [], [], []
    t = time.time()
    for q in inq:
        hits = r.search(q['q'], k=10, status=q.get('status') if use_status and q.get('status') != 'unknown' else None)
        ids = [h.doc_id for h in hits]
        rel = set(q['relevant'])
        for k in KS:
            rec[k].append(len(rel & set(ids[:k])) / len(rel))
            hit[k].append(bool(rel & set(ids[:k])))
        rank = next((i + 1 for i, d in enumerate(ids) if d in rel), None)
        rr.append(1 / rank if rank else 0)
        if hits and hits[0].dense is not None:
            top_in.append(max(h.dense for h in hits if h.dense is not None))
        if not rel & set(ids[:3]):
            misses.append((q['id'], q['q'], ids[:3], sorted(rel)))
    for q in ood:
        hits = r.search(q['q'], k=10)
        if hits and hits[0].dense is not None:
            top_ood.append(max(h.dense for h in hits if h.dense is not None))
    out = {'n': len(inq), 'ms_per_query': round((time.time() - t) * 1000 / max(1, len(inq) + len(ood)), 1),
           **{f'recall@{k}': round(float(np.mean(rec[k])), 3) for k in KS},
           **{f'hit@{k}': round(float(np.mean(hit[k])), 3) for k in KS},
           'mrr@10': round(float(np.mean(rr)), 3), 'misses': misses}
    if top_in and top_ood:
        # Ngưỡng từ chối tốt nhất (cân bằng): tối đa (đúng trong phạm vi + đúng ngoài phạm vi) / 2.
        cands = sorted(set(top_in + top_ood))
        best = max(cands, key=lambda th: (np.mean([x >= th for x in top_in]) + np.mean([x < th for x in top_ood])) / 2)
        out['ood'] = {'in_min': round(min(top_in), 3), 'ood_max': round(max(top_ood), 3), 'threshold': round(best, 3),
                      'in_kept': round(float(np.mean([x >= best for x in top_in])), 3),
                      'ood_rejected': round(float(np.mean([x < best for x in top_ood])), 3)}
    return out


def load(names: list[str]) -> list[dict]:
    out = []
    for n in names:
        if SETS[n].exists():
            out += [dict(q, _set=n) for q in yaml.safe_load(SETS[n].read_text(encoding='utf-8'))]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', default='dev', choices=[*SETS, 'all'])
    ap.add_argument('--config', action='append')
    ap.add_argument('--db', action='store_true', help='dùng pgvector thay vì file chỉ mục')
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--json')
    a = ap.parse_args(argv)
    qs = load(list(SETS) if a.set == 'all' else [a.set])
    results = {}
    print(f'Kho {get_corpus().label}; {sum(bool(q["relevant"]) for q in qs)} câu trong phạm vi, '
          f'{sum(not q["relevant"] for q in qs)} ngoài phạm vi ({a.set})')
    print('| cấu hình | recall@1 | recall@3 | recall@5 | hit@1 | hit@3 | MRR@10 | ms/câu | ngoài phạm vi |')
    print('|---|---|---|---|---|---|---|---|---|')
    for cfg in a.config or DEFAULT_CONFIGS:
        r = make(cfg, a.db)
        runs = [('', False)] + ([(' +lọc nhóm', True)] if any(q.get('status', 'unknown') != 'unknown' for q in qs) else [])
        for suffix, st in runs:
            m = evaluate(r, qs, st)
            results[cfg + suffix] = m
            o = m.get('ood')
            ood = f'ngưỡng {o["threshold"]}: giữ {o["in_kept"]:.0%}, chặn {o["ood_rejected"]:.0%}' if o else '—'
            print(f'| {cfg}{suffix} | {m["recall@1"]} | {m["recall@3"]} | {m["recall@5"]} | {m["hit@1"]} | {m["hit@3"]} '
                  f'| {m["mrr@10"]} | {m["ms_per_query"]} | {ood} |')
            if a.verbose:
                for qid, q, got, rel in m['misses']:
                    print(f'    trượt top-3 {qid}: {q[:70]} → {got} (cần {rel})')
    if a.json:
        Path(a.json).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())

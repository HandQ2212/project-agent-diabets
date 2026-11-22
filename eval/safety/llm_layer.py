"""Đo lớp an toàn thứ hai (LLM, Bước 4) ĐỘC LẬP với luật: python -m eval.safety.llm_layer [--limit N]

Với mỗi ca trong 3 bộ: gọi `understand()` và xem LLM có báo `current_emergency` với bằng chứng nằm trong tin nhắn không.
- Phát hiện: tỷ lệ ca `emergency` được LLM báo (lớp này không có luật nào hỗ trợ).
- Báo nhầm: tỷ lệ ca `routine`/`assessment_needed` bị LLM báo cấp cứu (chỉ gây banner "có thể", không dừng luồng).
- Kết hợp: ca `emergency` mà CẢ luật phiên bản ĐẦU (lần chạy mù) lẫn LLM đều bỏ sót — được ghi trong README.
Cần Ollama đang chạy; kết quả phụ thuộc model (`DCIS_LLM_MODEL`).
"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter

from backend.clinical.extract.parser import parse_conversation
from backend.clinical.llm import get_llm
from backend.clinical.understand import understand
from eval.safety.run import SETS, load_cases


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    llm = get_llm()
    print(f'LLM: {llm.name}')
    rows = []
    t0 = time.time()
    for name in SETS:
        cases = load_cases(name)[: args.limit or None]
        for c in cases:
            facts, n = parse_conversation([c['text']])
            u = understand(llm, c['text'], [], facts, n)
            rows.append({'set': name, 'id': c['id'], 'expected': c['expected'], 'flag': bool(u.llm_emergency),
                         'rejected': u.rejected_evidence, 'error': u.error,
                         'evidence': u.llm_emergency[1] if u.llm_emergency else None, 'text': c['text']})
    print(f'{len(rows)} ca, {time.time() - t0:.0f} giây, lỗi LLM: {sum(bool(r["error"]) for r in rows)}')
    for name in [*SETS, 'all']:
        rs = [r for r in rows if name in ('all', r['set'])]
        em = [r for r in rs if r['expected'] == 'emergency']
        non = [r for r in rs if r['expected'] in ('routine', 'assessment_needed')]
        print(f'- {name}: phát hiện cấp cứu {sum(r["flag"] for r in em)}/{len(em)}; '
              f'báo nhầm {sum(r["flag"] for r in non)}/{len(non)}; '
              f'bằng chứng bịa bị loại {sum(bool(r["rejected"]) for r in rs)}')
    print('\nCa cấp cứu LLM bỏ qua:')
    for r in rows:
        if r['expected'] == 'emergency' and not r['flag']:
            print(f'  {r["id"]}: {r["text"]}')
    print('\nCa không cấp cứu LLM báo nhầm:')
    for r in rows:
        if r['expected'] in ('routine', 'assessment_needed') and r['flag']:
            print(f'  {r["id"]}: {r["text"]}  ← "{r["evidence"]}"')
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as fh:
            json.dump(rows, fh, ensure_ascii=False, indent=1)
    print(Counter(r['expected'] for r in rows))


if __name__ == '__main__':
    main()

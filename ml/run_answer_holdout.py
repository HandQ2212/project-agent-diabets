"""Hỏi bộ câu mới (knowledge/answer_holdout.json) trên bản đang chạy và ghi lại nguyên văn để chấm bằng mắt.

    python -m ml.run_answer_holdout tim_loi    --out artifacts/agent_eval/cau_hoi_moi_truoc.json
    python -m ml.run_answer_holdout niem_phong --out artifacts/agent_eval/cau_hoi_niem_phong.json

Khác ml/run_answer_regression.py: ở đây không có luật chấm tự động, vì câu mới cần người đọc xem có đúng ý, có lạc đề,
có bịa hay không. Câu nhiều lượt gửi lại lịch sử và bộ nhớ phiên như trình duyệt.
"""
import argparse
import json
import time
from pathlib import Path

import httpx


def ask(base: str, turns: list[str]) -> list[dict]:
    history, memory, out = [], {'values': {}, 'topics': []}, []
    for q in turns:
        while True:
            t0 = time.monotonic()
            r = httpx.post(f'{base}/api/chat/stream', json={'question': q, 'history': history[-10:], 'memory': memory}, timeout=180)
            if r.status_code != 429:
                break
            time.sleep(5)      # API giới hạn 60 lượt mỗi phút: chờ rồi hỏi lại, thời gian chờ không tính vào kết quả
        r.raise_for_status()
        events = [json.loads(line) for line in r.text.splitlines() if line]
        answer = ''.join(e['text'] for e in events if e['type'] == 'delta')
        end = events[-1]
        out.append({'q': q, 'answer': answer, 'trace': end.get('trace', []), 'suggestion': end.get('suggestion'),
                    'sources': [s['title'] for s in end.get('sources', [])], 'seconds': round(time.monotonic() - t0, 1)})
        history += [{'role': 'user', 'content': q}, {'role': 'assistant', 'content': answer[:1500] or '(trống)'}]
        memory = end.get('memory', memory)
    return out


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('part', choices=['tim_loi', 'niem_phong'])
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--base-url', default='http://127.0.0.1:8001')
    p.add_argument('--case', nargs='*')
    a = p.parse_args()
    cases = json.loads(Path('knowledge/answer_holdout.json').read_text(encoding='utf-8'))[a.part]
    done = []
    for c in cases:
        if a.case and c['id'] not in a.case:
            continue
        done.append({**c, 'result': ask(a.base_url, c['turns'])})
        a.out.write_text(json.dumps(done, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(c['id'], flush=True)

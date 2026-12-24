"""Cập nhật knowledge/knowledge_graph.cypher tại chỗ khi không có Neo4j đang chạy.

    python -m ml.update_snapshot [--snapshot knowledge/knowledge_graph.cypher] [--pdf-dir data/raw/pdf]

Thay toàn bộ đoạn PDF bằng kết quả của ml.ingest_pdf, thay nội dung các tài liệu đã đổi chữ trong
knowledge/sources*.json, nhúng lại đúng các đoạn đó bằng Ollama. Mọi node và quan hệ khác giữ nguyên từng dòng. Kết quả
nạp được vào Neo4j rỗng như bản do ml.export_graph xuất; test_export_graph và test_ingest_pdf đối chiếu lại.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from backend.app.brand import APP_NAME
from ml.export_graph import VN, Node, Rel, node_statement, rel_statement
from ml.ingest_pdf import build_records, extract_pages, fetch_pdf, known_words, load_config, sha256_of, trusted_texts

DOC = re.compile(r'^MERGE \(n:`Document` \{`id`: "([^"]+)"\}\) SET n \+= \{')
KEY = re.compile(r'`(\w+)`: ')
SOURCE_FIELDS = ('title', 'text', 'publisher', 'url', 'license', 'date')


def document_props(line: str) -> dict:
    """Đọc lại property của một dòng Document (mọi giá trị do cypher_value ghi ra đều là JSON hợp lệ)."""
    decoder, at, props = json.JSONDecoder(), DOC.match(line).end(), {}
    while m := KEY.match(line, at):
        props[m[1]], at = decoder.raw_decode(line, m.end())
        at += 2  # ", "
    return props


def embed_all(records: list[dict]) -> None:
    from backend.app.rag import EMBED, embed
    with ThreadPoolExecutor(4) as pool:
        for record, vector in zip(records, pool.map(lambda r: embed(r['text']), records)):
            record.update(embedding=vector, embedding_model=EMBED)


def update(snapshot: Path, config: str, pdf_dir: Path) -> dict:
    lines = snapshot.read_text(encoding='utf-8').splitlines()
    docs, rels, changed = {}, [], []
    sources = {d['id']: d for name in ('sources', 'sources_v2')
               for d in json.loads(Path(f'knowledge/{name}.json').read_text(encoding='utf-8'))}
    pdf_ids = tuple(f'"pdf:{s.id}:' for s in load_config(config))
    keep = [x for x in lines if not any(f'`id`: {p}' in x[:120] for p in pdf_ids)]
    out = []
    for line in keep:
        m = DOC.match(line)
        if m and m[1] in sources:
            props, new = document_props(line), sources[m[1]]
            fresh = {k: new[k] for k in SOURCE_FIELDS if k in props and k in new and props[k] != new[k]}
            if fresh:
                props.update(fresh, id=m[1])
                changed.append(props)
                line = props
        out.append(line)
    vocab, records = known_words(trusted_texts()), []
    for source in load_config(config):
        path = fetch_pdf(source, pdf_dir, download=False)
        for r in build_records(source, extract_pages(path), sha256_of(path), vocab):
            records.append({**r, 'source_type': 'pdf'})
    embed_all(changed + records)
    for r in records:
        topic = Node('t', ('Topic',), {'name': r['topic']})
        node = Node('d', ('Document',), r)
        docs[r['id']] = node_statement(node)
        rels.append(rel_statement(Rel('ABOUT', 'd', 't', {}), {'d': node, 't': topic}))
    out = [node_statement(Node('d', ('Document',), x)) if isinstance(x, dict) else x for x in out]
    # Chèn đúng thứ tự của export_graph: Document theo id, quan hệ ABOUT theo id tài liệu
    nodes_at = [i for i, x in enumerate(out) if DOC.match(x)]
    merged = sorted([(DOC.match(out[i])[1], out[i]) for i in nodes_at] + list(docs.items()))
    out[nodes_at[0]:nodes_at[-1] + 1] = [x for _, x in merged]
    about = [i for i, x in enumerate(out) if x.startswith('MATCH (a:`Document`') and '-[r:`ABOUT`]->' in x]
    start_id = lambda x: re.search(r'`id`: "([^"]+)"', x)[1]
    out[about[0]:about[-1] + 1] = sorted([out[i] for i in about] + rels, key=start_id)
    text = '\n'.join(_header(out)) + '\n'
    tmp = snapshot.with_suffix('.cypher.tmp')
    tmp.write_text(text, encoding='utf-8')
    tmp.replace(snapshot)
    return {'pdf_chunks': len(records), 'changed_documents': [d['id'] for d in changed], 'documents': len(merged)}


def _header(lines: list[str]) -> list[str]:
    body = [x for x in lines if not x.startswith('//')]
    labels, types = Counter(), Counter()
    for x in body:
        if x.startswith('MERGE (n:'):
            extra = re.findall(r'(?:SET |, )n:`(\w+)`', x.split('n += ')[0])
            labels[':'.join(sorted([re.match(r'MERGE \(n:`(\w+)`', x)[1], *extra]))] += 1
        elif x.startswith('MATCH (a:'):
            types[re.search(r'\)-\[r:`(\w+)`\]->\(|MERGE \(a\)-\[r:`(\w+)`', x).group(2) or ''] += 1
    old = [x for x in lines if x.startswith('//')]
    version = re.search(r' · Neo4j .*$', old[1])
    documents = labels['Document']
    return [
        f'// Neo4j knowledge graph snapshot ({APP_NAME}), tạo bởi ml/export_graph.py, cập nhật bởi ml/update_snapshot.py.',
        f"// Xuất lúc: {datetime.now(VN).isoformat(timespec='seconds')}{version[0] if version else ''}",
        f'// Node: {sum(labels.values())}; quan hệ: {sum(types.values())}.',
        '// Node theo nhãn: ' + ', '.join(f'{k} {v}' for k, v in sorted(labels.items())),
        '// Quan hệ theo loại: ' + ', '.join(f'{k} {v}' for k, v in sorted(types.items())),
        f'// Embedding: bge-m3 1024 chiều: {documents}',
        *old[6:], *body]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--snapshot', default='knowledge/knowledge_graph.cypher')
    ap.add_argument('--config', default='knowledge/pdf_sources.json')
    ap.add_argument('--pdf-dir', default='data/raw/pdf')
    args = ap.parse_args()
    print(json.dumps(update(Path(args.snapshot), args.config, Path(args.pdf_dir)), ensure_ascii=False))


if __name__ == '__main__':
    main()

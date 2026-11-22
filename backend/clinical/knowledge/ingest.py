"""Nạp kho tri thức: python -m backend.clinical.knowledge.ingest [--model <tên model Ollama>] [--no-db]

corpus.yaml → kiểm tra metadata → chia đoạn → embedding (Ollama; mỗi đoạn một bản có dấu + một bản bỏ dấu) →
  - file chỉ mục `index/<model>.npz` (luôn ghi; dùng khi không có Postgres, và cho test/CI)
  - bảng pgvector `kb_<model>` nếu có `DATABASE_URL` (mặc định trỏ vào service `db` của docker-compose)
Chạy lại khi sửa corpus.yaml: nhãn kho (`kb-<version>+<sha8>`) đổi → chỉ mục cũ bị bỏ qua.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from backend.clinical.knowledge.corpus import load_corpus
from backend.clinical.knowledge.search import (DEFAULT_EMBED_MODEL, OllamaEmbedder, PgVectorStore, index_texts,
                                               save_index)

LOCAL_DSN = 'postgresql://dcis:dcis_dev_only@127.0.0.1:5433/dcis'     # service db của compose, cổng trên máy host


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', action='append', help='model embedding Ollama (lặp lại được); mặc định DEFAULT_EMBED_MODEL')
    ap.add_argument('--no-db', action='store_true', help='chỉ ghi file chỉ mục')
    a = ap.parse_args(argv)
    corpus = load_corpus()
    print(f'Kho {corpus.label}: {len(corpus.documents)} tài liệu, {len(corpus.chunks)} đoạn')
    dsn = None if a.no_db else os.environ.get('DATABASE_URL', LOCAL_DSN)
    for model in a.model or [DEFAULT_EMBED_MODEL]:
        t = time.time()
        vectors = OllamaEmbedder(model, timeout=300).embed(index_texts(corpus)[1])
        path = save_index(corpus, model, vectors)
        msg = f'  {model}: {vectors.shape[1]} chiều, {time.time() - t:.1f}s → {path.name}'
        if dsn:
            try:
                store = PgVectorStore(dsn, model)
                store.replace_all(corpus, vectors)
                msg += f' + pgvector {store.table}'
            except Exception as e:
                msg += f' (không ghi được pgvector: {str(e)[:120]})'
        print(msg)
    return 0


if __name__ == '__main__':
    sys.exit(main())

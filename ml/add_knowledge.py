"""Nạp MỘT tài liệu do người quản lý thêm (PDF hoặc đoạn viết tay) vào Neo4j, báo tiến độ từng bước.

    python -m ml.add_knowledge '{"kind": "pdf", "id": "them-...", "title": "...", "path": "....pdf", "date": "2026-12-24"}'

Trang quản lý gọi lệnh này ở tiến trình riêng (backend/app/library.py) để việc đọc PDF nặng không làm chậm hỏi đáp.
Mỗi dòng in ra là một JSON: {"step": "chunk", "done": 12, "total": 40, "note": "..."}; dòng cuối là
{"result": {...}} hoặc {"error": "..."}. Các bước (STEPS) cũng là những gì trang quản lý vẽ ra:

  read   đọc chữ từng trang (pypdf, giữ bố cục để bảng không rời tiêu đề; trang bị dính chữ thì đọc kiểu thường)
  chunk  chia theo mục thành đoạn tối đa 1000 ký tự, mỗi đoạn giữ tên mục và số trang (ml/ingest_pdf.py)
  embed  mỗi đoạn thành một vector 1024 số bằng bge-m3
  write  ghi Document, nối với Topic và với các khái niệm được nhắc tới, trong một giao dịch duy nhất
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

from ml.ingest_pdf import PdfSource, build_records, extract_pages, known_words, sha256_of, trusted_texts

STEPS = ('read', 'chunk', 'embed', 'write')
PUBLISHER = 'Tài liệu thêm'
LICENSE = 'Do người quản lý thêm vào; chưa ghi giấy phép.'
# Kho chỉ nói về đái tháo đường. Tài liệu không nhắc tới chủ đề này gần như chắc chắn là chọn nhầm file.
ON_TOPIC = re.compile(r'đái tháo đường|tiểu đường|đường huyết|đường máu|insulin|hba1c|glucose|diabet', re.IGNORECASE)
MIN_TEXT_CHARS = 200


class Rejected(ValueError):
    """Tài liệu không nạp được vì chính nó (không phải vì dịch vụ hỏng): thử lại cũng vô ích."""


def say(**event) -> None:
    print(json.dumps(event, ensure_ascii=False), flush=True)


def pdf_url(source_id: str) -> str:
    return f'/api/admin/pdf/{source_id}'


def glued(text: str) -> float:
    """Tỉ lệ chữ nằm trong "từ" dài bất thường. Âm tiết tiếng Việt dài tối đa 7 chữ, từ tiếng Anh hiếm khi quá 14."""
    words = re.findall(r'[^\W\d_]+', unicodedata.normalize('NFC', text))
    return sum(len(w) for w in words if len(w) > 14) / max(1, sum(map(len, words)))


def page_text(page) -> str:
    """Ưu tiên chế độ layout (bảng không rời tên cột). Trang căn đều hai lề có thể mất khoảng trắng: khi đó đọc kiểu thường."""
    try:
        layout = page.extract_text(extraction_mode='layout') or ''
    except Exception:                             # vài font lạ làm chế độ layout lỗi
        return page.extract_text() or ''
    if glued(layout) <= 0.05:
        return layout
    plain = page.extract_text() or ''
    return plain if glued(plain) < glued(layout) else layout


def read_pdf(path: Path) -> list[str]:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted and not reader.decrypt(''):
            raise Rejected('PDF có mật khẩu. Hãy bỏ mật khẩu rồi thêm lại.')
        total = len(reader.pages)
        pages = []
        for i, page in enumerate(reader.pages, start=1):
            pages.append(page_text(page))
            say(step='read', done=i, total=total)
    except Rejected:
        raise
    except (PyPdfError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise Rejected('Không đọc được file. File có thể hỏng hoặc không phải PDF thật.') from exc
    text = unicodedata.normalize('NFC', ' '.join(pages))
    if len(re.sub(r'\s', '', text)) < MIN_TEXT_CHARS:
        raise Rejected('PDF không có chữ, có thể là bản chụp ảnh (scan). Cần chuyển sang PDF có chữ rồi thêm lại.')
    if not ON_TOPIC.search(text):
        raise Rejected('Tài liệu không nhắc tới đái tháo đường hay đường huyết, nên không đưa vào kho.')
    return pages


def pdf_records(spec: dict) -> list[dict]:
    path = Path(spec['path'])
    pages = read_pdf(path)
    say(step='chunk', done=0, total=1)
    source = PdfSource(id=spec['id'], url=pdf_url(spec['id']), title=spec['title'], publisher=PUBLISHER,
                       topic=spec['title'], license=LICENSE, date=spec['date'])
    records = build_records(source, pages, sha256_of(path), known_words(trusted_texts()))
    if not records:
        raise Rejected('Đọc được file nhưng không tách được đoạn văn nào.')
    say(step='chunk', done=len(records), total=len(records))
    return [r | {'source_type': 'pdf'} for r in records]


def note_records(spec: dict) -> list[dict]:
    say(step='read', done=1, total=1)
    say(step='chunk', done=1, total=1)
    return [{'id': f"note:{spec['id']}", 'title': spec['title'], 'url': spec.get('url') or f"note://{spec['id']}",
             'text': spec['text'], 'topic': spec['title'], 'publisher': PUBLISHER, 'license': LICENSE,
             'date': spec['date'], 'page': None, 'section': '', 'audience': '', 'pdf_source_id': spec['id'],
             'pdf_sha256': None, 'source_type': 'note'}]


def mentions(records: list[dict], entities: list[dict]) -> list[dict]:
    """Cạnh (Document)-[:MENTIONS]->(Entity): khái niệm nào của đồ thị được nhắc trong đoạn."""
    from backend.app.knowledge_graph import match_entities
    return [{'doc': r['id'], 'entity': e['id']} for r in records for e in match_entities(r['text'], entities)]


CREATE = '''
UNWIND $rows AS row
CREATE (d:Document {id: row.id})
SET d += row.props
MERGE (t:Topic {name: row.topic})
MERGE (d)-[:ABOUT]->(t)
'''
LINK = '''
UNWIND $rows AS row
MATCH (d:Document {id: row.doc}) MATCH (e:Entity {id: row.entity})
MERGE (d)-[:MENTIONS]->(e)
'''
DELETE = '''
MATCH (d:Document {pdf_source_id: $sid})
OPTIONAL MATCH (d)-[:ABOUT]->(t:Topic)
WITH collect(DISTINCT d) AS docs, collect(DISTINCT t) AS topics
FOREACH (d IN docs | DETACH DELETE d)
WITH topics UNWIND topics AS t
WITH t WHERE NOT EXISTS { (t)<-[:ABOUT]-() }
DETACH DELETE t
'''


def write(db, source_id: str, records: list[dict], links: list[dict], model: str) -> None:
    """Thay toàn bộ đoạn cũ của tài liệu này trong một giao dịch: hỏi đáp không bao giờ thấy kho dở dang."""
    rows = [{'id': r['id'], 'topic': r['topic'],
             'props': {k: v for k, v in r.items() if k not in ('id', 'topic') and v is not None}
             | {'topic': r['topic'], 'embedding_model': model}} for r in records]

    def work(tx):
        tx.run(DELETE, sid=source_id).consume()
        tx.run(CREATE, rows=rows).consume()
        tx.run(LINK, rows=links).consume()
    with db.session(database='neo4j') as session:
        session.execute_write(work)


def add(spec: dict) -> dict:
    from backend.app.knowledge_graph import ENTITY_QUERY
    from backend.app.rag import EMBED, driver, embed
    records = pdf_records(spec) if spec['kind'] == 'pdf' else note_records(spec)
    for i, record in enumerate(records, start=1):
        record['embedding'] = embed(record['text'])
        say(step='embed', done=i, total=len(records))
    say(step='write', done=0, total=1)
    with driver() as db:
        entities = [dict(r) | {'aliases': list(r['aliases'] or [])}
                    for r in db.execute_query(ENTITY_QUERY, database_='neo4j').records]
        links = mentions(records, entities)
        write(db, spec['id'], records, links, EMBED)
    say(step='write', done=1, total=1)
    names = {e['id']: e['name'] for e in entities}
    counts: dict[str, int] = {}
    for link in links:
        counts[link['entity']] = counts.get(link['entity'], 0) + 1
    top = sorted(counts, key=lambda i: (-counts[i], names[i]))
    return {'chunks': len(records), 'pages': len({r['page'] for r in records if r['page']}),
            'dim': len(records[0]['embedding']), 'links': len(links), 'entities': [names[i] for i in top]}


def main(argv: list[str] | None = None) -> int:
    spec = json.loads((argv or sys.argv[1:])[0])
    try:
        say(result=add(spec))
        return 0
    except Rejected as exc:
        say(error=str(exc), retry=False)
    except Exception as exc:
        import httpx
        import logging
        logging.getLogger(__name__).exception('add_knowledge failed')
        service = 'Ollama (tạo vector)' if isinstance(exc, httpx.HTTPError) else 'Neo4j' if type(exc).__module__.startswith('neo4j') else ''
        say(error=f'Không kết nối được {service}. Bật lên rồi bấm Thử lại.' if service
            else 'Có lỗi khi nạp. Bấm Thử lại, nếu vẫn lỗi thì xem log của API.', retry=True)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())

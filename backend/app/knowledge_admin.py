"""Các câu Cypher của trang quản lý: đọc kho, tắt/bật và xoá tài liệu đã thêm, sửa đồ thị, thử tìm.

Bộ gốc (đã đối chiếu từng con số với bản chính thức) chỉ đọc. Mọi thao tác ghi đều giới hạn ở phần do người quản lý
thêm: tài liệu có pdf_source_id bắt đầu bằng "them-", khái niệm và quan hệ có added = true.
"""
from __future__ import annotations

from backend.app import rag
from backend.app.knowledge_graph import RELATION_TEXT, match_entities
from backend.app.library import LibraryError, source_id

KINDS = {'Disease': 'Bệnh', 'Symptom': 'Triệu chứng', 'RiskFactor': 'Yếu tố nguy cơ', 'Test': 'Xét nghiệm, chỉ số',
         'Complication': 'Biến chứng', 'Prevention': 'Phòng ngừa', 'Medication': 'Nhóm thuốc'}
SERVICES_DOWN = 'Không kết nối được Neo4j hoặc Ollama. Bật lên rồi thử lại.'


def _run(query: str, db=None, **params) -> list[dict]:
    if db is not None:
        return [r.data() for r in db.execute_query(query, database_='neo4j', **params).records]
    with rag.driver() as conn:
        return _run(query, conn, **params)


# --- tài liệu

def loaded_title(sha256: str) -> str | None:
    """Tên tài liệu đã nạp từ đúng file này (kể cả bộ gốc), để không nạp hai lần."""
    rows = _run('MATCH (d:Document {pdf_sha256: $sha}) RETURN d.title AS title LIMIT 1', sha=sha256)
    return rows[0]['title'].rsplit(', trang ', 1)[0] if rows else None


def added_state() -> dict[str, dict]:
    """Tài liệu đã thêm đang thật sự nằm trong Neo4j: {mã: {chunks, enabled}}."""
    rows = _run('''MATCH (d:Document) WHERE d.pdf_source_id STARTS WITH 'them-'
                   RETURN d.pdf_source_id AS id, count(d) AS chunks, NOT any(x IN collect(coalesce(d.disabled, false)) WHERE x) AS enabled''')
    return {r['id']: r for r in rows}


def core_documents() -> list[dict]:
    """Bộ gốc gộp theo nhóm: đoạn tóm tắt, PDF Bộ Y tế, trang web."""
    return _run('''MATCH (d:Document) WHERE NOT coalesce(d.pdf_source_id, '') STARTS WITH 'them-'
                   RETURN CASE WHEN d.web_source_id IS NOT NULL THEN 'web' WHEN d.source_type = 'pdf' THEN 'pdf' ELSE 'summary' END AS kind,
                          count(d) AS chunks, count(DISTINCT split(d.url, '#')[0]) AS sources''')


def chunks(sid: str) -> list[dict]:
    return _run('''MATCH (d:Document {pdf_source_id: $sid})
                   OPTIONAL MATCH (d)-[:MENTIONS]->(e:Entity)
                   WITH d, collect(e.name) AS entities
                   RETURN d.id AS id, d.page AS page, d.section AS section, d.text AS text, size(d.embedding) AS dim,
                          [x IN d.embedding[0..4] | round(x, 4)] AS vector, entities ORDER BY d.page, d.id''', sid=sid)


def delete_added(sid: str) -> None:
    from ml.add_knowledge import DELETE
    if not sid.startswith('them-'):
        raise LibraryError('Chỉ xoá được tài liệu do bạn thêm.', 403)
    _run(DELETE, sid=sid)


def set_enabled(sid: str, enabled: bool) -> int:
    if not sid.startswith('them-'):
        raise LibraryError('Chỉ tắt được tài liệu do bạn thêm.', 403)
    n = _run('MATCH (d:Document {pdf_source_id: $sid}) SET d.disabled = $off RETURN count(d) AS n', sid=sid, off=not enabled)[0]['n']
    if not n:
        raise LibraryError('Tài liệu này chưa có trong kho.', 404)
    return n


# --- thử tìm

PROBE = '''
MATCH (d:Document)-[:ABOUT]->(t:Topic)
WHERE d.embedding_model = $model AND size(d.embedding) = $dim AND d.web_source_id IS NULL
WITH d, 2 * vector.similarity.cosine(d.embedding, $vector) - 1 AS score
RETURN d.id AS id, d.title AS title, d.text AS text, d.page AS page, d.source_type AS source_type, score,
       coalesce(d.disabled, false) AS disabled ORDER BY score DESC LIMIT 10
'''


def probe(question: str) -> dict:
    """Làm lại phần tìm tài liệu của Knowledge Agent và giữ lại từng bước để người quản lý xem."""
    with rag.driver() as db:
        restored = rag.DIACRITIC_RESTORER.restore(question, db)
        vector = rag.embed(restored)
        rows = _run(PROBE, db, vector=vector, model=rag.EMBED, dim=len(vector))
        entities = _run('MATCH (e:Entity) RETURN e.id AS id, e.name AS name, coalesce(e.aliases, []) AS aliases', db)
    used = [r['id'] for r in rag.retrieve(question)]
    for row in rows:
        row['threshold'] = max(rag.RAG_THRESHOLD, rag.PDF_THRESHOLD) if row.pop('source_type') == 'pdf' else rag.RAG_THRESHOLD
        row['state'] = ('used' if row['id'] in used else 'off' if row['disabled'] else
                        'below' if row['score'] < row['threshold'] else 'spare')
        row['score'] = int(row['score'] * 1000) / 1000          # cắt bớt chứ không làm tròn: 0,5999 không được hiện thành 0,600
    return {'question': question, 'restored': restored, 'dim': len(vector), 'vector': [round(x, 4) for x in vector[:6]],
            'entities': [e['name'] for e in match_entities(restored, entities)], 'results': rows}


# --- đồ thị

def graph() -> dict:
    with rag.driver() as db:
        entities = _run('''MATCH (e:Entity) RETURN e.id AS id, e.name AS name, e.kind AS kind, coalesce(e.aliases, []) AS aliases,
                           coalesce(e.added, false) AS added ORDER BY e.name''', db)
        relations = _run('''MATCH (a:Entity)-[r]->(b:Entity) RETURN a.id AS `from`, type(r) AS type, b.id AS `to`, r.threshold AS threshold,
                            r.note AS note, r.source_url AS source_url, coalesce(r.added, false) AS added ORDER BY a.name, type, b.name''', db)
    return {'entities': entities, 'relations': relations, 'kinds': KINDS, 'relation_types': RELATION_TEXT}


def add_entity(name: str, kind: str, aliases: list[str]) -> dict:
    if kind not in KINDS:
        raise LibraryError('Loại khái niệm không hợp lệ.')
    with rag.driver() as db:
        names = {n.lower(): e['name'] for e in _run('MATCH (e:Entity) RETURN e.name AS name, coalesce(e.aliases, []) AS aliases', db)
                 for n in [e['name'], *e['aliases']]}
        if clash := next((names[n.lower()] for n in [name, *aliases] if n.lower() in names), None):
            raise LibraryError(f'Đã có khái niệm mang tên này: {clash}.', 409)
        eid = source_id(name)
        # `kind` đã kiểm trong KINDS nên ghép vào Cypher an toàn.
        _run(f'CREATE (e:Entity:{kind} {{id: $id, name: $name, aliases: $aliases, kind: $kind, added: true}}) RETURN e.id', db,
             id=eid, name=name, aliases=aliases, kind=kind)
    return {'id': eid, 'name': name}


def delete_entity(eid: str) -> None:
    rows = _run('''MATCH (e:Entity {id: $id}) RETURN coalesce(e.added, false) AS added, COUNT { (e)-[]-(:Entity) } AS links''', id=eid)
    if not rows:
        raise LibraryError('Không có khái niệm này.', 404)
    if not rows[0]['added']:
        raise LibraryError('Khái niệm của bộ gốc chỉ xem được.', 403)
    if rows[0]['links']:
        raise LibraryError('Khái niệm còn quan hệ. Hãy xoá các quan hệ của nó trước.', 409)
    _run('MATCH (e:Entity {id: $id, added: true}) DETACH DELETE e', id=eid)


def add_relation(start: str, kind: str, end: str, threshold: str | None, note: str | None, url: str | None) -> None:
    if kind not in RELATION_TEXT:
        raise LibraryError('Loại quan hệ không hợp lệ.')
    if start == end:
        raise LibraryError('Hãy chọn hai khái niệm khác nhau.')
    with rag.driver() as db:
        if _run(f'MATCH (:Entity {{id: $a}})-[r:{kind}]->(:Entity {{id: $b}}) RETURN count(r) AS n', db, a=start, b=end)[0]['n']:
            raise LibraryError('Quan hệ này đã có trong đồ thị.', 409)
        made = _run(f'''MATCH (a:Entity {{id: $a}}), (b:Entity {{id: $b}})
                        CREATE (a)-[r:{kind} {{added: true}}]->(b)
                        SET r.threshold = $threshold, r.note = $note, r.source_url = $url RETURN count(r) AS n''', db,
                    a=start, b=end, threshold=threshold, note=note, url=url)[0]['n']
        if not made:
            raise LibraryError('Không tìm thấy khái niệm đã chọn.', 404)


def delete_relation(start: str, kind: str, end: str) -> None:
    if kind not in RELATION_TEXT:
        raise LibraryError('Loại quan hệ không hợp lệ.')
    n = _run(f'MATCH (:Entity {{id: $a}})-[r:{kind} {{added: true}}]->(:Entity {{id: $b}}) DELETE r RETURN count(*) AS n', a=start, b=end)[0]['n']
    if not n:
        raise LibraryError('Chỉ xoá được quan hệ do bạn thêm.', 403)

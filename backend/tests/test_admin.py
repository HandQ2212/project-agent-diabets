"""Trang quản lý: đăng nhập, nhận PDF, hàng đợi nạp, và phần đếm lượt dùng. Không cần Neo4j hay Ollama."""
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import admin, history, knowledge_admin
from backend.app.library import EXPORT_TO, Library, source_id, title_of
from ml import add_knowledge

PDF = b'%PDF-1.4 noi dung'


class Runner:
    """Thay tiến trình con: ghi lại lệnh và phát các sự kiện đã định."""

    def __init__(self):
        self.calls, self.events, self.code = [], [{'step': 'read', 'done': 2, 'total': 2}, {'result': {'chunks': 3}}], 0

    def __call__(self, args, on_line):
        self.calls.append(args)
        if args[0] == 'ml.add_knowledge':
            for event in self.events:
                on_line(event)
        return self.code


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv('ADMIN_PASSWORD', 'mat-khau-thu')
    admin._failed.clear()
    monkeypatch.setattr(knowledge_admin, 'added_state', lambda: {})
    monkeypatch.setattr(knowledge_admin, 'core_documents', lambda: [])
    runner, removed, changes = Runner(), [], []
    library = Library(tmp_path / 'them', runner=runner, remove=removed.append, on_change=lambda: changes.append(1),
                      loaded_sha=lambda sha: None)
    app = FastAPI()
    app.include_router(admin.build_router(library))
    client = TestClient(app)
    client.library, client.runner, client.removed, client.changes = library, runner, removed, changes
    return client


@pytest.fixture
def signed_in(site):
    assert site.post('/api/admin/login', json={'password': 'mat-khau-thu'}).status_code == 200
    return site


def upload(client, name='Hướng dẫn ăn uống.pdf', body=PDF):
    return client.post('/api/admin/pdf', params={'name': name}, content=body)


# --- đăng nhập

ENDPOINTS = [('GET', '/knowledge'), ('POST', '/pdf?name=a.pdf'), ('POST', '/note'), ('GET', '/knowledge/x/chunks'), ('POST', '/knowledge/x/retry'),
             ('POST', '/knowledge/x/enabled'), ('DELETE', '/knowledge/x'), ('GET', '/pdf/x'), ('GET', '/cypher'), ('GET', '/probe?q=abc'),
             ('GET', '/graph'), ('POST', '/graph/entities'), ('DELETE', '/graph/entities/x'), ('POST', '/graph/relations'),
             ('DELETE', '/graph/relations?start=a&type=b&end=c'), ('GET', '/usage')]


@pytest.mark.parametrize('method,path', ENDPOINTS)
def test_every_endpoint_needs_a_session(site, method, path):
    assert site.request(method, '/api/admin' + path, json={}).status_code == 401


def test_the_endpoint_list_above_is_complete(site):
    listed = {(m, '/api/admin' + p.split('?')[0]) for m, p in ENDPOINTS}
    public = {'/api/admin/session', '/api/admin/login', '/api/admin/logout'}
    paths = site.get('/openapi.json').json()['paths']
    actual = {(m.upper(), p.replace('{sid}', 'x').replace('{eid}', 'x')) for p, methods in paths.items() for m in methods if p not in public}
    assert actual == listed


def test_wrong_password_is_refused_then_locked_for_a_while(site):
    for _ in range(admin.MAX_FAILED):
        assert site.post('/api/admin/login', json={'password': 'sai'}).status_code == 401
    assert site.post('/api/admin/login', json={'password': 'mat-khau-thu'}).status_code == 429


def test_without_a_password_the_site_stays_locked(site, monkeypatch):
    monkeypatch.setenv('ADMIN_PASSWORD', '')
    assert site.post('/api/admin/login', json={'password': ''}).status_code == 503
    assert not admin.valid_session(admin.make_session(''))


def test_session_expires_and_dies_with_the_password(site, monkeypatch):
    token = admin.make_session('mat-khau-thu', now=1000)
    assert admin.valid_session(token, now=1000 + admin.SESSION_S - 1)
    assert not admin.valid_session(token, now=1000 + admin.SESSION_S + 1)
    assert not admin.valid_session('9999999999.abc') and not admin.valid_session('²²²²²²²²²².x') and not admin.valid_session(None)
    monkeypatch.setenv('ADMIN_PASSWORD', 'mat-khau-moi')
    assert not admin.valid_session(token, now=1001)


def test_another_page_cannot_write_with_the_session(signed_in):
    headers = {'Origin': 'http://localhost:8090'}
    assert signed_in.post('/api/admin/pdf', params={'name': 'a.pdf'}, content=PDF, headers=headers).status_code == 403
    assert signed_in.post('/api/admin/pdf', params={'name': 'a.pdf'}, content=PDF, headers={'Origin': 'http://testserver'}).status_code == 202


# --- thêm PDF

def test_one_upload_goes_all_the_way_to_the_cypher_file(signed_in):
    item = upload(signed_in).json()
    assert item['status'] == 'queued' and item['title'] == 'Hướng dẫn ăn uống'
    signed_in.library.run_pending()
    got = signed_in.get('/api/admin/knowledge').json()
    assert got['items'][0]['status'] == 'done' and got['items'][0]['result'] == {'chunks': 3}
    assert got['cypher']['state'] == 'done' and signed_in.changes == [1]
    add, export = signed_in.runner.calls
    assert json.loads(add[1])['kind'] == 'pdf' and Path(json.loads(add[1])['path']).read_bytes() == PDF
    assert export == ['ml.export_graph', '--out', EXPORT_TO]


def test_not_a_pdf_empty_or_too_big(signed_in, monkeypatch):
    assert upload(signed_in, body=b'PK\x03\x04').status_code == 415
    assert upload(signed_in, body=b'').status_code == 400
    monkeypatch.setattr(admin, 'MAX_PDF_BYTES', 5)
    assert upload(signed_in).status_code == 413
    assert [p.name for p in signed_in.library.folder.iterdir()] == []        # không để lại file tạm


def test_same_file_twice_is_refused_but_same_name_replaces(signed_in):
    upload(signed_in)
    signed_in.library.run_pending()
    again = upload(signed_in, name='Tên khác.pdf')
    assert again.status_code == 409 and 'Hướng dẫn ăn uống' in again.json()['detail']
    assert upload(signed_in, body=PDF + b' ban moi').status_code == 202
    assert len(signed_in.library.items()) == 1


def test_file_already_in_the_original_library_is_refused(signed_in):
    signed_in.library._loaded_sha = lambda sha: 'QĐ 5481'
    assert 'QĐ 5481' in upload(signed_in).json()['detail']


def test_a_name_cannot_leave_the_folder(signed_in):
    item = upload(signed_in, name='../../etc/passwd.pdf').json()
    assert '/' not in item['id'] and '.' not in item['id']
    assert signed_in.library.path(item['id']).parent == signed_in.library.folder
    assert signed_in.get('/api/admin/pdf/..%2Flibrary').status_code == 404


def test_failure_is_kept_with_its_reason_and_can_be_retried(signed_in):
    signed_in.runner.events = [{'error': 'Không kết nối được Neo4j.', 'retry': True}]
    sid = upload(signed_in).json()['id']
    signed_in.library.run_pending()
    item = signed_in.library.items()[0]
    assert item['status'] == 'failed' and item['error'] == 'Không kết nối được Neo4j.' and signed_in.changes == []
    signed_in.runner.events = [{'result': {'chunks': 1}}]
    assert signed_in.post(f'/api/admin/knowledge/{sid}/retry').status_code == 202
    signed_in.library.run_pending()
    assert signed_in.library.items()[0]['status'] == 'done'


def test_a_crashed_child_process_is_a_failure_not_a_success(signed_in):
    signed_in.runner.events = [{'step': 'embed', 'done': 1, 'total': 9}]
    upload(signed_in)
    signed_in.library.run_pending()
    assert signed_in.library.items()[0]['status'] == 'failed'


def test_work_left_over_from_the_last_run_continues(signed_in):
    upload(signed_in)
    again = Library(signed_in.library.folder, runner=signed_in.runner)
    again._loop = lambda: None
    again.start()
    again.run_pending()
    assert again.items()[0]['status'] == 'done'


def test_delete_removes_neo4j_file_and_entry(signed_in):
    sid = upload(signed_in).json()['id']
    assert signed_in.delete(f'/api/admin/knowledge/{sid}').status_code == 409          # đang chờ nạp
    signed_in.library.run_pending()
    assert signed_in.delete(f'/api/admin/knowledge/{sid}').status_code == 200
    assert signed_in.removed == [sid] and signed_in.library.items() == [] and not (signed_in.library.folder / f'{sid}.pdf').exists()


def test_original_documents_cannot_be_deleted_or_switched_off():
    for call in (lambda: knowledge_admin.delete_added('bytvn-qd5481-2020'), lambda: knowledge_admin.set_enabled('bytvn-qd5481-2020', False)):
        with pytest.raises(ValueError):
            call()


def test_note_is_checked_and_queued(signed_in):
    ok = {'title': 'Mang giày', 'text': 'Người bệnh đái tháo đường nên kiểm tra bên trong giày trước khi mang.', 'url': ''}
    assert signed_in.post('/api/admin/note', json=ok).status_code == 202
    assert signed_in.post('/api/admin/note', json=ok | {'title': 'x', 'url': 'javascript:alert(1)'}).status_code == 422
    assert json.loads((signed_in.library.folder / 'library.json').read_text())[0]['url'] is None


def test_names():
    assert title_of('Che_do  an.PDF') == 'Che do an' and title_of('.pdf') == 'Tài liệu chưa đặt tên'
    assert source_id('Chế độ ăn') == source_id('Chế độ ăn') != source_id('Che do an')      # NFD của macOS và NFC là một


# --- đọc PDF

def pages(monkeypatch, *texts):
    pypdf = pytest.importorskip('pypdf')

    class Page:
        def __init__(self, text): self.text = text
        def extract_text(self, **kw): return self.text

    class Reader:
        is_encrypted = False
        def __init__(self, path): self.pages = [Page(t) for t in texts]
    monkeypatch.setattr(pypdf, 'PdfReader', Reader)


def test_scanned_and_unrelated_pdfs_are_rejected_with_a_reason(monkeypatch, tmp_path):
    pages(monkeypatch, '', ' ')
    with pytest.raises(add_knowledge.Rejected, match='scan'):
        add_knowledge.read_pdf(tmp_path / 'a.pdf')
    pages(monkeypatch, 'Hướng dẫn thay nhớt xe máy. ' * 20)
    with pytest.raises(add_knowledge.Rejected, match='không nhắc tới'):
        add_knowledge.read_pdf(tmp_path / 'a.pdf')


def test_a_page_with_glued_words_is_read_the_plain_way():
    class Page:
        def __init__(self, layout, plain): self.layout, self.plain = layout, plain
        def extract_text(self, extraction_mode='plain'): return self.layout if extraction_mode == 'layout' else self.plain
    good = 'Người bệnh nên để insulin trong hành lý xách tay'
    assert add_knowledge.page_text(Page(good.replace(' ', ''), good)) == good
    assert add_knowledge.page_text(Page(good, 'khác')) == good


def test_records_keep_page_and_link_to_entities(monkeypatch, tmp_path):
    (tmp_path / 'a.pdf').write_bytes(PDF)
    pages(monkeypatch, 'Người bệnh đái tháo đường nên đo HbA1c mỗi ba tháng khi mới điều trị. ' * 4)
    records = add_knowledge.pdf_records({'id': 'them-a-1', 'title': 'Tài liệu A', 'path': str(tmp_path / 'a.pdf'), 'date': '2026-12-24'})
    assert records[0]['page'] == 1 and records[0]['url'] == '/api/admin/pdf/them-a-1#page=1' and records[0]['pdf_source_id'] == 'them-a-1'
    links = add_knowledge.mentions(records[:1], [{'id': 'hba1c', 'name': 'HbA1c', 'aliases': []}, {'id': 'bmi', 'name': 'BMI', 'aliases': []}])
    assert links == [{'doc': records[0]['id'], 'entity': 'hba1c'}]


# --- đếm lượt dùng

@pytest.mark.parametrize('trace,kind', [
    (['Rule Agent (Blocked: EMERGENCY)'], 'blocked_emergency'), (['Conversation Agent'], 'conversation'),
    (['Response Agent (No source)'], 'no_source'), (['Response Agent (Cited Generation)'], 'answered')])
def test_outcome(trace, kind):
    assert history.outcome(['Coordinator', *trace]) == kind


def test_counting_can_be_switched_off(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'x')
    monkeypatch.setenv('USAGE_STATS', 'false')
    monkeypatch.setattr(history, '_writer', None)
    history.record('answered')

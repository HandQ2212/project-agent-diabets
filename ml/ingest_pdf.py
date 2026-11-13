"""Tạo tri thức từ PDF: trích chữ theo trang, làm sạch, chia đoạn, nhúng bge-m3 và nạp vào Neo4j.

    python -m ml.ingest_pdf [--config knowledge/pdf_sources.json] [--pdf-dir data/raw/pdf] [--download] [--dry-run]

Mỗi nguồn trong config là một PDF chính thức (ví dụ QĐ 5481/QĐ-BYT). Script:
  1. lấy file PDF (tải về khi có --download, kiểm SHA-256 nếu config ghi);
  2. trích chữ từng trang bằng pypdf, bỏ dòng số trang, ghép lại chữ bị pypdf tách đôi ("nghi ệm" -> "nghiệm");
  3. chia đoạn trong phạm vi một trang (để trích dẫn đúng #page=N);
  4. xoá các đoạn PDF cũ của nguồn đó rồi nạp lại (chạy lại nhiều lần cho cùng kết quả).

Đoạn PDF là nguyên văn văn bản chính thức nên không gắn nhãn 'unreviewed_web'; có thêm source_type='pdf',
page và pdf_sha256 để truy vết. Sau khi nạp cần khởi động lại API để từ điển khôi phục dấu cập nhật.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

log = logging.getLogger(__name__)

PAGE_NUMBER_LINE = re.compile(r'^\s*\d{1,3}\s*$')
WORD = re.compile(r'[^\W\d_]+', re.UNICODE)
# Mảnh chữ rơi ra khi pypdf tách: chỉ gồm chữ cái (có thể có dấu), không chứa số/ký hiệu.
FRAGMENT = re.compile(r'^[^\W\d_]+$', re.UNICODE)
DEFAULT_CHUNK_CHARS = 1000
MIN_CHUNK_CHARS = 120
USER_AGENT = 'DuongAnAcademicBot/1.0 (educational project)'


@dataclass(frozen=True)
class PdfSource:
    id: str
    url: str
    title: str
    publisher: str
    topic: str
    license: str
    date: str
    sha256: str | None = None
    pages: tuple[int, int] | None = None  # (đầu, cuối), đánh số trang PDF từ 1, bao gồm hai đầu

    @classmethod
    def from_dict(cls, d: dict) -> 'PdfSource':
        missing = [k for k in ('id', 'url', 'title', 'publisher', 'topic', 'license', 'date') if not d.get(k)]
        if missing:
            raise ValueError(f"pdf source {d.get('id', '?')}: thiếu trường {', '.join(missing)}")
        if not re.fullmatch(r'[a-z0-9-]+', d['id']):
            raise ValueError(f"pdf source id không hợp lệ: {d['id']!r}")
        if not d['url'].startswith('https://'):
            raise ValueError(f"pdf source {d['id']}: url phải là https")
        pages = d.get('pages')
        if pages is not None:
            if len(pages) != 2 or not all(isinstance(p, int) for p in pages) or not 1 <= pages[0] <= pages[1]:
                raise ValueError(f"pdf source {d['id']}: pages phải là [đầu, cuối] với 1 <= đầu <= cuối")
            pages = (pages[0], pages[1])
        return cls(id=d['id'], url=d['url'], title=d['title'], publisher=d['publisher'], topic=d['topic'],
                   license=d['license'], date=d['date'], sha256=d.get('sha256'), pages=pages)


def load_config(path: str | Path) -> list[PdfSource]:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    sources = [PdfSource.from_dict(d) for d in data]
    ids = [s.id for s in sources]
    if len(ids) != len(set(ids)):
        raise ValueError('pdf_sources.json có id trùng')
    return sources


def known_words(texts: Iterable[str]) -> frozenset[str]:
    """Tập âm tiết tiếng Việt đã biết (chữ thường, NFC), lấy từ văn bản tin cậy (KB đã duyệt, từ vựng nền)."""
    words = set()
    for text in texts:
        for w in WORD.findall(unicodedata.normalize('NFC', text or '').lower()):
            words.add(w)
    return frozenset(words)


def join_split_syllables(line: str, vocab: frozenset[str]) -> str:
    """Ghép hai mảnh liền nhau khi bản ghép là âm tiết đã biết còn ít nhất một mảnh thì không.

    "xét nghi ệm" -> "xét nghiệm" (nghiệm biết, ệm không); "tháng cuối" giữ nguyên (thángcuối không biết).
    Chỉ ghép mảnh toàn chữ cái, giữ hoa/thường gốc. Không có từ điển thì không đổi gì.
    """
    if not vocab:
        return line
    tokens = line.split(' ')
    out: list[str] = []
    i = 0
    while i < len(tokens):
        cur = tokens[i]
        if (i + 1 < len(tokens) and FRAGMENT.match(cur) and FRAGMENT.match(tokens[i + 1])):
            a, b = cur.lower(), tokens[i + 1].lower()
            joined = a + b
            if joined in vocab and (a not in vocab or b not in vocab):
                out.append(cur + tokens[i + 1])
                i += 2
                continue
        out.append(cur)
        i += 1
    return ' '.join(out)


def clean_page_text(raw: str, vocab: frozenset[str] = frozenset()) -> str:
    """NFC, bỏ dòng chỉ có số trang, gộp khoảng trắng, ghép âm tiết bị tách; giữ xuống dòng giữa các dòng."""
    text = unicodedata.normalize('NFC', raw or '').replace(' ', ' ')
    lines = []
    for line in text.splitlines():
        if PAGE_NUMBER_LINE.match(line):
            continue
        line = re.sub(r'[ \t]+', ' ', line).strip()
        if line:
            lines.append(join_split_syllables(line, vocab))
    return '\n'.join(lines)


def chunk_page(text: str, limit: int = DEFAULT_CHUNK_CHARS) -> list[str]:
    """Chia chữ một trang thành đoạn <= limit ký tự theo ranh giới dòng; dòng quá dài thì cắt theo khoảng trắng.

    Đoạn cuối quá ngắn (< MIN_CHUNK_CHARS) được gộp vào đoạn trước để không sinh đoạn vụn.
    """
    if limit < MIN_CHUNK_CHARS:
        raise ValueError('limit quá nhỏ')
    pieces: list[str] = []
    for line in text.split('\n'):
        while len(line) > limit:
            cut = line.rfind(' ', 0, limit)
            cut = cut if cut > 0 else limit
            pieces.append(line[:cut].strip())
            line = line[cut:].strip()
        if line:
            pieces.append(line)
    chunks: list[str] = []
    current = ''
    for piece in pieces:
        candidate = f'{current}\n{piece}' if current else piece
        if len(candidate) <= limit:
            current = candidate
        else:
            chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    if len(chunks) > 1 and len(chunks[-1]) < MIN_CHUNK_CHARS:
        tail = chunks.pop()
        chunks[-1] = f'{chunks[-1]}\n{tail}'
    return chunks


def page_heading(chunk: str, max_len: int = 80) -> str:
    first = chunk.split('\n', 1)[0].strip()
    return first if len(first) <= max_len else first[:max_len].rsplit(' ', 1)[0] + '…'


def build_records(source: PdfSource, pages: list[str], pdf_sha256: str, vocab: frozenset[str],
                  limit: int = DEFAULT_CHUNK_CHARS) -> list[dict]:
    """pages[i] là chữ thô của trang PDF i+1. Trả bản ghi Document (chưa có embedding), thứ tự tất định."""
    first, last = source.pages or (1, len(pages))
    records = []
    for page_no in range(first, min(last, len(pages)) + 1):
        text = clean_page_text(pages[page_no - 1], vocab)
        if len(text) < MIN_CHUNK_CHARS:
            continue
        for k, chunk in enumerate(chunk_page(text, limit), start=1):
            records.append({
                'id': f'pdf:{source.id}:p{page_no:03d}:{k}',
                'title': f'{source.title}, trang {page_no}: {page_heading(chunk)}',
                'url': f'{source.url}#page={page_no}',
                'text': chunk,
                'topic': source.topic,
                'publisher': source.publisher,
                'license': source.license,
                'date': source.date,
                'page': page_no,
                'pdf_source_id': source.id,
                'pdf_sha256': pdf_sha256,
            })
    return records


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def extract_pages(path: Path) -> list[str]:
    from pypdf import PdfReader  # import muộn: test hàm thuần không cần pypdf
    reader = PdfReader(str(path))
    return [page.extract_text() or '' for page in reader.pages]


def fetch_pdf(source: PdfSource, pdf_dir: Path, download: bool) -> Path:
    path = pdf_dir / f'{source.id}.pdf'
    if not path.exists():
        if not download:
            raise FileNotFoundError(f'{path} chưa có; chạy lại với --download hoặc đặt file vào đó')
        import httpx
        pdf_dir.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=120, follow_redirects=True, headers={'User-Agent': USER_AGENT}) as client:
            response = client.get(source.url)
            response.raise_for_status()
            if not response.content.startswith(b'%PDF'):
                raise ValueError(f'{source.url} không trả về PDF')
            tmp = path.with_suffix('.part')
            tmp.write_bytes(response.content)
            tmp.replace(path)
    digest = sha256_of(path)
    if source.sha256 and digest != source.sha256:
        raise ValueError(f'{path.name}: SHA-256 {digest} khác giá trị trong config {source.sha256}')
    return path


def trusted_texts() -> list[str]:
    """Văn bản tin cậy để dựng từ điển ghép âm tiết: KB đã duyệt + từ vựng nền của bộ khôi phục dấu."""
    from backend.app.diacritics import load_base_vocabulary
    texts = list(load_base_vocabulary().values())
    for name in ('knowledge/sources.json', 'knowledge/sources_v2.json'):
        texts += [d.get('text', '') + ' ' + d.get('title', '') for d in json.loads(Path(name).read_text(encoding='utf-8'))]
    return texts


UPSERT = '''
UNWIND $rows AS row
CREATE (d:Document {id: row.id})
SET d.title = row.title, d.url = row.url, d.text = row.text, d.topic = row.topic,
    d.publisher = row.publisher, d.license = row.license, d.date = row.date, d.page = row.page,
    d.source_type = 'pdf', d.pdf_source_id = row.pdf_source_id, d.pdf_sha256 = row.pdf_sha256,
    d.embedding = row.embedding, d.embedding_model = $model
MERGE (t:Topic {name: row.topic})
MERGE (d)-[:ABOUT]->(t)
'''


def ingest(config: str, pdf_dir: str, download: bool, dry_run: bool) -> dict:
    vocab = known_words(trusted_texts())
    summary = {}
    for source in load_config(config):
        path = fetch_pdf(source, Path(pdf_dir), download)
        digest = sha256_of(path)
        records = build_records(source, extract_pages(path), digest, vocab)
        summary[source.id] = {'chunks': len(records), 'pages': len({r['page'] for r in records}), 'sha256': digest}
        log.info('%s: %d đoạn từ %d trang', source.id, len(records), summary[source.id]['pages'])
        if dry_run:
            continue
        from backend.app.rag import EMBED, driver, embed
        for r in records:
            r['embedding'] = embed(r['text'])
        with driver() as db:
            def write(tx):
                tx.run('MATCH (d:Document {pdf_source_id: $sid}) DETACH DELETE d', sid=source.id).consume()
                tx.run(UPSERT, rows=records, model=EMBED).consume()
            with db.session(database='neo4j') as session:
                session.execute_write(write)
    return summary


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--config', default='knowledge/pdf_sources.json')
    ap.add_argument('--pdf-dir', default='data/raw/pdf')
    ap.add_argument('--download', action='store_true')
    ap.add_argument('--dry-run', action='store_true', help='chỉ trích và chia đoạn, không nhúng, không ghi Neo4j')
    args = ap.parse_args()
    print(json.dumps(ingest(args.config, args.pdf_dir, args.download, args.dry_run), ensure_ascii=False))


if __name__ == '__main__':
    main()

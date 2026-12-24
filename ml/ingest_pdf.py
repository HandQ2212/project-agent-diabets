"""Tạo tri thức từ PDF: trích chữ theo trang, làm sạch, chia đoạn, nhúng bge-m3 và nạp vào Neo4j.

    python -m ml.ingest_pdf [--config knowledge/pdf_sources.json] [--pdf-dir data/raw/pdf] [--download] [--dry-run]

Mỗi nguồn trong config là một PDF chính thức (ví dụ QĐ 5481/QĐ-BYT). Script:
  1. lấy file PDF (tải về khi có --download, kiểm SHA-256 nếu config ghi);
  2. trích chữ từng trang theo bố cục (pypdf layout) để bảng nằm đúng chỗ dưới tiêu đề, sửa chữ rơi do font;
  3. dựng cây mục (PHẦN > mục > Bảng), mục lục của chính PDF là chuẩn để nhận ra tiêu đề;
  4. chia đoạn trong phạm vi một trang (để trích dẫn đúng #page=N) và một mục; mỗi đoạn mở đầu bằng đường dẫn
     mục của nó, kèm đối tượng áp dụng (thai kỳ, cao tuổi, nội trú) – xem backend/app/audience.py;
  5. xoá các đoạn PDF cũ của nguồn đó rồi nạp lại (chạy lại nhiều lần cho cùng kết quả).

Vì sao có bước 2–4: chế độ trích mặc định đọc bảng của trang 54 sau cả chú thích cuối trang, nên đoạn "sau ăn 1 giờ
< 140 mg/dL" mất tiêu đề "Các mục tiêu đường huyết trong thai kỳ" và từng bị áp cho người 55 tuổi (22/12/2026).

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

from backend.app.brand import BOT_NAME
from backend.app.audience import LABELS as AUDIENCE_LABELS, audience_of_text

log = logging.getLogger(__name__)

PAGE_NUMBER_LINE = re.compile(r'^\s*\d{1,3}\s*$')
WORD = re.compile(r'[^\W\d_]+', re.UNICODE)
# Mảnh chữ rơi ra khi pypdf tách: chỉ gồm chữ cái (có thể có dấu), không chứa số/ký hiệu.
FRAGMENT = re.compile(r'^[^\W\d_]+$', re.UNICODE)
DEFAULT_CHUNK_CHARS = 1000
TABLE_CHUNK_CHARS = 1500  # bảng được giữ nguyên khối nếu có thể: cắt giữa bảng là mất tên cột
MIN_CHUNK_CHARS = 120
USER_AGENT = f'{BOT_NAME}/1.0 (educational project)'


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


# Font của QĐ 5481 rơi vài ký tự (ỡ, ằ, ẳ, ù, ố, Ă, Ộ) và dùng font Symbol cho mũi tên. Mỗi mẫu dưới đây đã đối chiếu
# với ảnh trang gốc (trang 47, 54, 67, 68, 75); chỉ sửa đúng các cụm này, không đoán chữ khác.
SYMBOLS = {'\uf061': 'α', '\uf067': 'γ', '\uf0ae': '→', '\uf0af': '↓', '\uf0ad': '↑', '\uf0b7': '-'}
GLYPH_REPAIRS = tuple((re.compile(pattern), repl) for pattern, repl in (
    (r'(?<!\w)([Dd])ư ng(?!\w)', r'\1ưỡng'),
    (r'(?<!\w)([Nn])gư ng(?!\w)', r'\1gưỡng'),
    (r'(?<!\w)b ng(?!\w)', 'bằng'),
    (r'(?<!\w)đ ng (?=trương|đường huyết)', 'đẳng '),
    (r'(?<!\w)d ng(?!\w)', 'dùng'),
    (r'(?<=mô )m(?=[ .,]|$)', 'mỡ'), (r'(?<=tế bào )m(?=[ .,]|$)', 'mỡ'), (r'(?<=thịt )m(?=[ .,]|$)', 'mỡ'),
    (r'(?<=, )m (?=cá|và gan)', 'mỡ '), (r'(?<=lớp )m (?=dưới)', 'mỡ '), (r'(?<=hơn )m (?=dưới)', 'mỡ '),
    (r'(?<=thay thế cho )m (?=động)', 'mỡ '), (r'(?<=chủ yếu là )m và m (?=tạng)', 'mỡ và mỡ '),
    (r'(?<!\w)T NG(?!\w)', 'TĂNG'), (r'(?<!\w)N I TR[ÖÚ]', 'NỘI TRÚ'), (r'(?<!\w)THU C(?!\w)', 'THUỐC'),
    (r'PHÕNG', 'PHÒNG'), (r'(?<!\w)duõi(?!\w)', 'duỗi'), (r'Tăng huyc tìn', 'Tăng huyết áp'),
))


def repair_glyphs(text: str) -> str:
    for symbol, repl in SYMBOLS.items():
        text = text.replace(symbol, repl)
    for pattern, repl in GLYPH_REPAIRS:
        text = pattern.sub(repl, text)
    return text


# ---------------------------------------------------------------- cây mục

PART = re.compile(r'^(PHẦN|PHỤ LỤC)\s*(\d+)\s*:?\s*(.*)$')
NUMBERED = re.compile(r'^(\d{1,2}(?:\.\s?\d{1,2})*)\.?\s+(\D.*)$')
CAPTION = re.compile(r'^(Bảng|Hình)\s*(\d{0,2})\s*[:.]\s*(\S.*)$')
TOC_LINE = re.compile(r'\.{5,}')
COLUMN_GAP = re.compile(r' {5,}|(?<=[\d%]) {3,}(?=[\d<>≥≤])')  # 2–4 dấu cách là chữ căn đều hai lề trong một ô
# Dòng mở đầu phần chữ sau bảng: gạch đầu dòng ở lề, mục a), đoạn KHUYẾN CÁO, chú thích.
AFTER_TABLE = re.compile(r'^(?:[-+•]\s|[a-h]\)\s|\d+(?:\.\d+)+\.\s|KHUYẾN CÁO|Chú thích|Ghi chú|Nếu các nhóm)')
TABLE_NOTE = re.compile(r'^(?:\*|\(\*\)|Chú thích|Ghi chú)')


@dataclass(frozen=True)
class Line:
    text: str       # đã gộp khoảng trắng; trong bảng, khoảng cách cột thành ' | '
    indent: int
    raw: str


@dataclass(frozen=True)
class Heading:
    level: int      # 0 = PHẦN/PHỤ LỤC, 1 = "1.", 2 = "1.2.", ...
    label: str


@dataclass
class Block:
    path: tuple[str, ...]
    lines: list[str]
    table: bool = False

    @property
    def size(self) -> int:
        return sum(len(x) + 1 for x in self.lines)


def _key(text: str) -> str:
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFC', text).lower())


def page_lines(raw: str, vocab: frozenset[str] = frozenset()) -> list[Line]:
    """Các dòng của một trang trích theo bố cục, còn giữ khoảng cách cột trong `raw`."""
    text = unicodedata.normalize('NFC', raw or '').replace('\u00a0', ' ')
    out = []
    for line in text.splitlines():
        if not line.strip() or PAGE_NUMBER_LINE.match(line):
            continue
        line = repair_glyphs(line.rstrip())
        flat = join_split_syllables(re.sub(r'[ \t]+', ' ', line).strip(), vocab)
        out.append(Line(repair_glyphs(flat), len(line) - len(line.lstrip()), line.strip()))
    return out


def is_toc_page(lines: list[Line]) -> bool:
    dotted = sum(1 for x in lines if TOC_LINE.search(x.text))
    return len(lines) >= 5 and dotted >= 0.4 * len(lines)


def toc_titles(pages: list[list[Line]]) -> dict[str, set[str]]:
    """Mục lục của PDF: số mục -> các tiêu đề (đã chuẩn hoá). Đây là chuẩn để phân biệt tiêu đề với ý đánh số."""
    titles: dict[str, set[str]] = {}
    for lines in pages:
        if not is_toc_page(lines):
            continue
        entry = ''
        for line in lines:
            text = TOC_LINE.split(line.text)[0].strip()
            starts = PART.match(text) or NUMBERED.match(text)
            entry = text if starts or not entry else f'{entry} {text}'
            part, numbered = PART.match(entry), NUMBERED.match(entry)
            if TOC_LINE.search(line.text) or re.search(r'\D\d{1,2}$', line.text):
                if part:
                    titles.setdefault(f'{part[1]} {int(part[2])}', set()).add(_key(part[3]))
                elif numbered:
                    titles.setdefault(numbered[1].replace(' ', ''), set()).add(_key(numbered[2]))
                entry = ''
    return titles


def heading_of(text: str, toc: dict[str, set[str]]) -> Heading | None:
    """Tiêu đề mục, hoặc None. Có mục lục thì phải khớp mục lục; không có thì dùng dạng chữ (≥ 2 cấp hoặc dòng ngắn)."""
    part = PART.match(text)
    if part:
        return Heading(0, text)
    numbered = NUMBERED.match(text)
    if not numbered:
        return None
    number = numbered[1].replace(' ', '')
    title = _key(numbered[2])
    if toc:
        listed = any(len(title) >= 4 and (t.startswith(title) or title.startswith(t)) for t in toc.get(number, ()))
        if not listed and not _is_caps(numbered[2]):
            return None
    elif number.count('.') == 0 and (len(text) > 70 or text.endswith((',', ';'))):
        return None
    return Heading(number.count('.') + 1, text)


def _table_line(line: Line) -> str:
    text = re.sub(r'^([-+•]) +', r'\1 ', line.raw)
    return re.sub(r' {2,}', ' ', COLUMN_GAP.sub(' | ', text))


def parse_blocks(lines: list[Line], path: list[tuple[int, str]], toc: dict[str, set[str]],
                 vocab: frozenset[str] = frozenset()) -> list[Block]:
    """Chia một trang thành khối chữ/khối bảng, mỗi khối mang đường dẫn mục. `path` được cập nhật tại chỗ."""
    blocks: list[Block] = []
    caption: str | None = None
    in_table = False
    bare = False     # mục hiện tại chưa có dòng nội dung nào
    k = 0

    def labels(extra: str | None = None) -> tuple[str, ...]:
        return tuple(label for _, label in path) + ((extra,) if extra else ())

    def add(text: str, table: bool, extra: str | None) -> None:
        where = labels(extra)
        if not blocks or blocks[-1].path != where or blocks[-1].table != table:
            blocks.append(Block(where, [], table))
        blocks[-1].lines.append(text)

    def body(text: str, table: bool, extra: str | None) -> None:
        nonlocal bare
        bare = False
        add(text, table, extra)

    while k < len(lines):
        line = lines[k]
        k += 1
        found = CAPTION.match(line.text)
        if found:
            caption = line.text
            # Tiêu đề bảng xuống dòng: dòng kế thụt sâu và chưa có cột
            while (k < len(lines) and lines[k].indent >= 12 and not COLUMN_GAP.search(lines[k].raw)
                   and len(lines[k].text) > 20 and not caption.endswith('.')):
                caption += ' ' + lines[k].text
                k += 1
            in_table = found[1] == 'Bảng'
            if not in_table:
                body(caption, False, None)
                caption = None
            continue
        heading = heading_of(line.text, toc) if not (in_table and COLUMN_GAP.search(line.raw)) else None
        if heading:
            label = heading.label
            if path and bare and heading.level <= path[-1][0]:   # mục trước chỉ có tiêu đề: giữ nó như một dòng chữ
                last = path.pop()[1]
                add(last, False, None)
            bare = True
            # Tiêu đề PHẦN/PHỤ LỤC viết hoa có thể kéo sang dòng sau
            while heading.level == 0 and k < len(lines) and _is_caps(lines[k].text):
                label += ' ' + lines[k].text
                k += 1
            # Tiêu đề mục dài kéo sang dòng sau: nối khi phần nối vẫn nằm trong tiêu đề ở mục lục
            while heading.level > 0 and k < len(lines) and _continues(label, lines[k].text, toc):
                label += ' ' + lines[k].text
                k += 1
            path[:] = [p for p in path if p[0] < heading.level] + [(heading.level, label)]
            caption, in_table = None, False
            continue
        if in_table and line.indent <= 6 and AFTER_TABLE.match(line.text) and not COLUMN_GAP.search(line.raw):
            in_table = False
            if not TABLE_NOTE.match(line.text):
                caption = None
        if in_table and TABLE_NOTE.match(line.text):
            in_table = False
        if in_table:
            body(join_split_syllables(_table_line(line), vocab), True, caption)
        else:
            body(line.text, False, f'Ghi chú của {caption}' if caption else None)
    return blocks


def _continues(label: str, next_line: str, toc: dict[str, set[str]]) -> bool:
    number, title = NUMBERED.match(label).groups()
    joined = _key(title) + _key(next_line)
    return len(_key(next_line)) >= 4 and any(t.startswith(joined) for t in toc.get(number.replace(' ', ''), ()))


def _is_caps(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return (len(letters) >= 6 and sum(c.isupper() for c in letters) >= 0.9 * len(letters)
            and not PART.match(text) and not NUMBERED.match(text) and not text.startswith('KHUYẾN CÁO'))


def _short(label: str, limit: int = 110) -> str:
    return label if len(label) <= limit else label[:limit].rsplit(' ', 1)[0] + '…'


def context_line(path: tuple[str, ...]) -> str:
    return 'Mục: ' + ' > '.join(_short(x.rstrip(' :.')) for x in path) if path else ''


NEW_ITEM = re.compile(r'^(?:[-+•*]\s|[a-h]\)\s|\d+(?:\.\d+)*\.\s)')


def _split(lines: list[str], limit: int) -> list[str]:
    """Cắt khối dài ở ranh giới câu/ý gần cuối nhất (từ 50% giới hạn trở đi); không có thì cắt theo dòng."""
    out: list[str] = []
    rest = [x for line in lines for x in (chunk_page(line, limit) if len(line) > limit else [line])]
    while sum(len(x) + 1 for x in rest) - 1 > limit:
        size, last, best = 0, 1, None
        for i, line in enumerate(rest):
            size += len(line) + 1
            if size - 1 > limit:
                break
            last = i + 1
            if size >= limit // 2 and i + 1 < len(rest) and (line.endswith(('.', ';')) or NEW_ITEM.match(rest[i + 1])):
                best = i + 1
        cut = best or last
        out.append('\n'.join(rest[:cut]))
        rest = rest[cut:]
    tail = '\n'.join(rest)
    if out and len(tail) < MIN_CHUNK_CHARS:
        out[-1] = f'{out[-1]}\n{tail}'
    elif tail:
        out.append(tail)
    return out


def page_chunks(blocks: list[Block], limit: int) -> list[tuple[tuple[str, ...], str]]:
    """Gộp các khối chữ liền nhau cùng PHẦN và cùng đối tượng; bảng luôn đứng riêng cùng tiêu đề của nó.

    Khối khác mục được gộp thì tên mục viết ngay trong chữ, nên đoạn không bao giờ mất tiêu đề.
    """
    out: list[tuple[tuple[str, ...], str]] = []
    group: list[Block] = []

    def flush() -> None:
        if not group:
            return
        common = group[0].path
        for block in group[1:]:
            n = 0
            while n < min(len(common), len(block.path)) and common[n] == block.path[n]:
                n += 1
            common = common[:n]
        body: list[str] = []
        for block in group:
            body += [x for x in block.path[len(common):]] + block.lines
        out.extend((common, piece) for piece in _split(body, limit))
        group.clear()

    for block in blocks:
        if block.table:
            flush()
            head = block.lines[0]
            pieces = _split(block.lines, TABLE_CHUNK_CHARS)
            out.extend((block.path, piece if i == 0 else f'{head}\n{piece}') for i, piece in enumerate(pieces))
            continue
        if group and (group[0].path[:1] != block.path[:1]
                      or audience_of_text(' '.join(group[0].path)) != audience_of_text(' '.join(block.path))
                      or sum(b.size for b in group) + block.size > limit):
            flush()
        group.append(block)
    flush()
    return out


def build_records(source: PdfSource, pages: list[str], pdf_sha256: str, vocab: frozenset[str],
                  limit: int = DEFAULT_CHUNK_CHARS) -> list[dict]:
    """pages[i] là chữ (trích theo bố cục) của trang PDF i+1. Trả bản ghi Document (chưa có embedding), tất định.

    `text` = dòng "Mục: ..." (đường dẫn tiêu đề) + dòng "Đối tượng áp dụng: ..." nếu có + nội dung.
    """
    first, last = source.pages or (1, len(pages))
    parsed = [page_lines(p, vocab) for p in pages]
    toc = toc_titles(parsed)
    path: list[tuple[int, str]] = []
    records = []
    for page_no in range(first, min(last, len(pages)) + 1):
        lines = parsed[page_no - 1]
        if is_toc_page(lines):
            continue
        blocks = parse_blocks(lines, path, toc, vocab)
        chunks = [(where, body) for where, body in page_chunks(blocks, limit) if len(body) >= 40 and re.search(r'\w{3}', body)]
        if sum(len(body) for _, body in chunks) < MIN_CHUNK_CHARS:
            continue
        for k, (where, body) in enumerate(chunks, start=1):
            audience = audience_of_text(' '.join(where))
            head = [context_line(where)] if where else []
            if audience:
                head.append(f'Đối tượng áp dụng: {AUDIENCE_LABELS[audience]}')
            title = _short(where[-1].rstrip(' :.')) if where else page_heading(body)
            records.append({
                'id': f'pdf:{source.id}:p{page_no:03d}:{k}',
                'title': f'{source.title}, trang {page_no}: {title}',
                'url': f'{source.url}#page={page_no}',
                'text': '\n'.join([*head, body]),
                'topic': source.topic,
                'publisher': source.publisher,
                'license': source.license,
                'date': source.date,
                'page': page_no,
                'section': ' > '.join(where),
                'audience': audience or '',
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
    # Chế độ layout: đọc theo vị trí trên trang nên bảng ở đúng chỗ dưới tiêu đề (chế độ thường đẩy bảng xuống cuối).
    return [page.extract_text(extraction_mode='layout') or '' for page in reader.pages]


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
    d.section = row.section, d.audience = row.audience,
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

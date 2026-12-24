"""Sửa tên cơ quan ghi sai: "Theo <cơ quan>" phải khớp với nguồn [n] mà câu trích.

Lỗi thật ngày 22/12/2026: ngưỡng của NIDDK được viết dưới tiêu đề "Theo Bộ Y tế Việt Nam (QĐ 5481):". Con số
đúng, trích dẫn [2] đúng, chỉ tên cơ quan sai, nên Number Guard không thấy. Ở đây so tên với chính nguồn được
trích và thay bằng tên đúng. Tất định, không LLM. Không có trích dẫn, hoặc trích đồ thị (nhiều cơ quan) hay công
cụ thì để nguyên.

Cùng chỗ này dọn trích dẫn hỏng (LLM 4B, thấy ngày 23/12/2026): số [n] vượt quá số nguồn, dòng chỉ gồm [n], và
mục "Tài liệu tham khảo" LLM tự thêm (giao diện đã liệt kê nguồn).

Và sửa câu xếp nhóm BMI: QĐ 5481 chỉ có một mốc BMI từ 23 cho "thừa cân hoặc béo phì". LLM hay rút gọn thành
"BMI 31 là thừa cân", tức là nói nhẹ đi so với nguồn, nên trả lại đúng cụm từ của nguồn.
"""
from __future__ import annotations

import re

AGENCIES: dict[str, re.Pattern] = {
    'Bộ Y tế Việt Nam': re.compile(r'bộ\s+y\s+tế|qđ\s*5481|\bbyt\b', re.IGNORECASE),
    'ADA': re.compile(r'\bada\b|hiệp\s+hội\s+đái\s+tháo\s+đường\s+(?:hoa\s+kỳ|mỹ)', re.IGNORECASE),
    'NIDDK': re.compile(r'\bniddk\b', re.IGNORECASE),
    'CDC': re.compile(r'\bcdc\b', re.IGNORECASE),
    'WHO': re.compile(r'\bwho\b|tổ\s+chức\s+y\s+tế\s+thế\s+giới', re.IGNORECASE),
}
HOSTS = (('benhviendakhoabaria.vn', 'Bộ Y tế Việt Nam'), ('pmc.ncbi.nlm.nih.gov', 'ADA'),
         ('niddk.nih.gov', 'NIDDK'), ('cdc.gov', 'CDC'), ('who.int', 'WHO'))
_CITATION = re.compile(r'\[(\d+)\]')
_SPACED_CITATION = re.compile(r'[ \t]*\[(\d+)\]')
_REFERENCES = re.compile(r'\W*(?:tài\s+liệu|nguồn)\s+(?:tham\s+khảo|trích\s+dẫn)\W*(?:\d+\W*)*', re.IGNORECASE)
_REFERENCE_LINE = re.compile(r'[\s*•-]*\[\d+\][^.!?]*')
_NAME = (r'(?:hướng\s+dẫn\s+(?:của\s+)?)?(?:Bộ\s+Y\s+tế(?:\s+Việt\s+Nam)?(?:\s*\(QĐ\s*5481[^)]*\))?|QĐ\s*5481(?:/QĐ-BYT)?|'
         r'ADA(?:\s*\(Hiệp[^)]*\))?(?:\s+20\d\d)?|NIDDK|CDC|WHO|Tổ\s+chức\s+Y\s+tế\s+Thế\s+giới)')
_CLAIM = re.compile(rf'(\btheo\s+)({_NAME})', re.IGNORECASE)
_BULLET = re.compile(r'^\s*(?:[-*•+]|\d{1,2}[.)])\s')

# "BMI của bạn là 31", "BMI = 26,4": một giá trị cụ thể, không phải ngưỡng ("BMI từ 25") hay khoảng ("BMI 25–29,9").
_BMI_VALUE = re.compile(r'\bBMI(?:\s+(?:của\s+(?:bạn|anh|chị)|hiện\s+tại|là|khoảng)|\s*[=≈:(])*\s*(\d{2}(?:[.,]\d+)?)(?![\d.,]*\d|\s*(?:[–-]|đến)\s*\d)',
                        re.IGNORECASE)
_OVERWEIGHT = re.compile(r'thừa\s+cân', re.IGNORECASE)


def fix_bmi_group(sentence: str) -> str:
    if re.search(r'béo\s+phì', sentence, re.IGNORECASE):
        return sentence
    if not any(float(v.replace(',', '.')) >= 23 for v in _BMI_VALUE.findall(sentence)):
        return sentence
    return _OVERWEIGHT.sub(lambda m: m.group(0) + ' hoặc béo phì', sentence, count=1)


def agencies_in(text: str) -> set[str]:
    return {name for name, pattern in AGENCIES.items() if pattern.search(text or '')}


def source_agencies(source: dict) -> set[str] | None:
    """Cơ quan mà nguồn đại diện (tên miền + tên nêu ở tiêu đề). None = không xét (đồ thị, công cụ, nguồn khác)."""
    if source.get('review_status') in ('curated_graph', 'tool_result'):
        return None
    url = source.get('url') or ''
    found = {name for host, name in HOSTS if host in url} | agencies_in(source.get('title') or '')
    return found or None


class AttributionFixer:
    """Nhận lần lượt từng câu của câu trả lời; nhớ tiêu đề "Theo X:" đang mở cho các gạch đầu dòng bên dưới."""

    def __init__(self, sources: list[dict]) -> None:
        self._agencies = [source_agencies(s) for s in sources]
        self._urls = [s.get('url') or '' for s in sources]
        self._scope: set[str] = set()
        self._line_start = True
        self._in_references = False
        self.fixed = 0

    def _cited(self, sentence: str) -> tuple[set[str], str] | None:
        """(các cơ quan hợp lệ, tên nên ghi); None nếu có trích dẫn không xét được."""
        allowed: set[str] = set()
        name = ''
        for n in map(int, _CITATION.findall(sentence)):
            if not 1 <= n <= len(self._agencies) or self._agencies[n - 1] is None:
                return None
            allowed |= self._agencies[n - 1]
            name = name or next((a for host, a in HOSTS if host in self._urls[n - 1]), '')
        return (allowed, name or sorted(allowed)[0]) if allowed else None

    def _clean_citations(self, sentence: str) -> str:
        """Bỏ [n] không trỏ tới nguồn nào; dòng chỉ có trích dẫn thì bỏ cả dòng."""
        lead = sentence[:len(sentence) - len(sentence.lstrip())]
        own_line = self._line_start or '\n' in lead
        self._line_start = sentence.endswith('\n')
        if own_line and _REFERENCES.fullmatch(sentence):
            self._in_references = self._line_start = True
            return ''
        if own_line and self._in_references:
            if not sentence.strip() or all(_REFERENCE_LINE.fullmatch(x) for x in sentence.splitlines() if x.strip()):
                self._line_start = True
                return ''
            self._in_references = False
        if own_line and _CITATION.search(sentence) and not re.search(r'\w', _CITATION.sub('', sentence)):
            self._line_start = True
            return ''
        return _SPACED_CITATION.sub(lambda m: m.group(0) if 1 <= int(m.group(1)) <= len(self._urls) else '', sentence)

    def fix(self, sentence: str) -> str:
        """Câu đã sửa; chuỗi rỗng nghĩa là bỏ (dòng chỉ gồm trích dẫn)."""
        sentence = fix_bmi_group(self._clean_citations(sentence))
        text = sentence.strip()
        claims = _CLAIM.findall(text)
        claimed = {a for _, name in claims for a in agencies_in(name)}
        cited = self._cited(sentence)
        if text.rstrip('*_ ').endswith(':') and not _CITATION.search(text):
            self._scope = claimed or (self._scope if _BULLET.match(sentence) else set())
            return sentence
        if not _BULLET.match(sentence) and '\n' in sentence and not claimed:
            pass  # câu cuối của một đoạn: phạm vi tiêu đề vẫn giữ cho gạch đầu dòng kế tiếp
        elif text and not _BULLET.match(sentence) and claimed:
            self._scope = set()
        if cited is None:
            return sentence
        allowed, name = cited
        if claimed:
            if claimed & allowed:
                return sentence
            self.fixed += 1
            return _CLAIM.sub(lambda m: m.group(1) + name, sentence)
        if self._scope and not self._scope & allowed:
            self.fixed += 1
            last = list(_CITATION.finditer(sentence))[-1].end()
            return f'{sentence[:last]} (nguồn: {name}){sentence[last:]}'
        return sentence


def fix_text(text: str, sources: list[dict]) -> tuple[str, int]:
    """Sửa cả câu trả lời (đường /api/chat không stream)."""
    from backend.app.sentence_split import SentenceSplitter
    splitter, fixer = SentenceSplitter(), AttributionFixer(sources)
    return ''.join(fixer.fix(s) for s in [*splitter.feed(text), *splitter.flush()]).rstrip(), fixer.fixed

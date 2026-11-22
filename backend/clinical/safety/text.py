"""So khớp cụm từ tiếng Việt cho Safety Gate: có dấu, không dấu, viết tắt, phủ định, câu hỏi kiến thức chung.

Nguyên tắc: Safety Gate ưu tiên KHÔNG BỎ SÓT. Mọi chỗ mơ hồ đều nghiêng về phía coi là có thật; chỉ hai trường hợp được
bỏ qua/giảm nhẹ và đều có test:
- phủ định đứng NGAY trước cụm từ ("không đau ngực", "ko bị khó thở") → bỏ qua cụm đó;
- câu hỏi kiến thức chung không có chủ thể/thời điểm ("đau ngực có phải biến chứng không?") → đánh dấu `hypothetical`
  (vẫn cảnh báo có điều kiện, chỉ không dừng luồng).

Văn bản được chuẩn hoá thành hai chuỗi CÙNG ĐỘ DÀI: `t` (chữ thường, có dấu) và `f` (bỏ dấu), để vị trí khớp trên `f`
dùng lại được trên `t`.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

# Biến thể viết tắt/teen-code của từng từ (sau khi bỏ dấu). Áp vào mẫu, không sửa văn bản (giữ vị trí).
WORD_VARIANTS: dict[str, str] = {
    'khong': r'(?:khong|ko|k|kh|hong|hok|hem|khg|kg)',
    'duoc': r'(?:duoc|dc|dk|đc)',
    'nguoi': r'(?:nguoi|ng)',
    'voi': r'(?:voi|vs)',
    'gi': r'(?:gi|j)',
    'roi': r'(?:roi|r)',
    'qua': r'(?:qua|wa)',
    'thuoc': r'(?:thuoc|thuc)',
    'duong': r'(?:duong|dg)',
    'huyet': r'(?:huyet|h)',
    'tiem': r'(?:tiem|chich)',          # 'chích' (miền Nam) = tiêm
}
GAP = '…'   # trong mẫu: cho phép chen tối đa 3 từ, vd "đau … ngực" khớp "đau tức ngực", "đau ở vùng ngực"

# Phủ định ngay trước cụm từ; cho phép chen các từ đệm ("chưa bị chẩn đoán tiểu đường", "không hề thấy đau ngực").
NEGATION = re.compile(
    r'(?:^|\s)(?:khong|ko|k|kh|hong|hok|khg|chua|chang|het|khong con)'
    r'(?:\s+(?:bi|co|thay|he|con|duoc|chan|doan|mac|phat|hien|tung|cam|them|kham|xet|nghiem|thu))*\s*$')

# Các nhóm từ dưới đây khớp CÓ PHÂN BIỆT DẤU (như cụm từ trong luật): "hôn mê" không bị hiểu là "mẹ", "còn" không là "con".
GENERIC_WORDS = ['là gì', 'là như thế nào', 'như thế nào là', 'thế nào là', 'dấu hiệu', 'triệu chứng', 'nguyên nhân',
                 'tại sao', 'vì sao', 'phòng ngừa', 'phòng tránh', 'nhận biết', 'có phải', 'biến chứng', 'khi nào',
                 'bao nhiêu thì', 'ngưỡng', 'như thế nào thì', 'là bao nhiêu', 'đổi ra', 'quy đổi', 'bằng bao nhiêu',
                 'nghĩa là', 'có nguy hiểm', 'nguy hiểm như thế nào', 'ở mức nào', 'thường gặp', 'sách nói', 'nghe nói',
                 'đọc thấy', 'đọc được', 'người ta nói', 'đúng không', 'có đúng', 'có thật', 'trên mạng']
# Câu giả định/tìm hiểu: luôn là giả định trừ khi có mốc thời gian hiện tại ('Nếu thấy người co giật thì làm gì').
HYPOTHETICAL_WORDS = ['nếu', 'giả sử', 'lỡ như', 'phòng khi', 'để phòng', 'muốn biết', 'tìm hiểu', 'trên mạng',
                      'sách nói', 'nghe nói', 'người ta nói', 'đọc thấy', 'đọc được']
PERSONAL_WORDS = ['tôi', 'tui', 'mình', 'em', 'con', 'cháu', 'bố', 'mẹ', 'ba', 'má', 'cha', 'ông', 'bà', 'vợ', 'chồng',
                  'anh', 'chị', 'bé', 'nó', 'người nhà', 'bệnh nhân', 'nhà tôi', 'nhà mình', 'cô ấy', 'thằng', 'đứa']
# Mốc thời gian hiện tại → luôn coi là tình trạng thật.
NOW_WORDS = ['đang', 'bây giờ', 'bh', 'hiện tại', 'hiện', 'vừa', 'lúc này', 'từ sáng', 'từ tối', 'từ chiều', 'từ hôm qua',
             'từ qua', 'hôm nay', 'đêm qua', 'sáng nay', 'tối nay', 'chiều nay', 'nay', 'tới giờ', 'đến giờ', 'mấy hôm',
             'giờ nằm', 'mới đây', 'phút trước']
# Yêu cầu hành động → câu hỏi kiến thức chung trở thành tình huống thật (trừ câu giả định 'nếu…').
ACTION_WORDS = ['làm sao', 'làm gì', 'phải làm', 'cứu', 'giúp', 'gọi', 'ngay', 'đi viện', 'cấp cứu']
# Sự kiện đã qua ('năm ngoái từng bị hôn mê'). "10 năm rồi" là thời gian mắc bệnh, không phải sự kiện đã qua;
# 'từng' đứng một mình không dùng: bỏ dấu trùng 'tung' trong 'lung tung', và 'từng cơn' nghĩa là 'mỗi cơn'.
PAST_WORDS = ['năm ngoái', 'năm trước', 'tháng trước', 'tuần trước', 'trước đây', 'hồi trước', 'ngày trước', 'từng bị',
              'đã từng', 'tôi từng', 'từng có', 'từng phải', 'lần trước', 'mấy năm trước', 'hồi nhỏ', 'ngày xưa', 'tiền sử']
SENTENCE_END = re.compile(r'[.!?;\n]+')


def fold_char(ch: str) -> str:
    if ch in 'đĐ':
        return 'd'
    base = unicodedata.normalize('NFD', ch)[0]
    return base.lower() if base.isascii() else ch.lower()


def fold(s: str) -> str:
    """Bỏ dấu, giữ nguyên độ dài (mỗi ký tự NFC → một ký tự)."""
    return ''.join(fold_char(c) for c in s)


@dataclass(frozen=True)
class Text:
    raw: str
    t: str          # chữ thường, NFC, gộp khoảng trắng
    f: str          # bỏ dấu, cùng độ dài với t

    @classmethod
    def of(cls, raw: str) -> 'Text':
        t = re.sub(r'\s+', ' ', unicodedata.normalize('NFC', raw).lower()).strip()
        f = fold(t)
        assert len(f) == len(t)
        return cls(raw, t, f)

    def sentence(self, pos: int) -> tuple[int, int]:
        start = 0
        for m in SENTENCE_END.finditer(self.f):
            if m.start() >= pos:
                return start, m.start()
            start = m.end()
        return start, len(self.f)

    def has(self, words: list[str], a: int = 0, b: int | None = None) -> bool:
        return bool(_spans(self, words, a, len(self.f) if b is None else b))

    def has_past(self, a: int = 0, b: int | None = None) -> bool:
        """Có mốc quá khứ thật — "chưa từng / không từng" (= chưa bao giờ) không tính."""
        b = len(self.f) if b is None else b
        return any(not re.search(r'\b(?:chua|khong|chang|cha|chua he)\s*$', self.f[max(0, s - 12):s])
                   or not self.f[s:e].startswith('tung')
                   for _, s, e in _spans(self, PAST_WORDS, a, b))

    def is_generic(self, pos: int) -> bool:
        """Câu chứa `pos` không mô tả tình trạng hiện tại: câu hỏi kiến thức chung (không chủ thể) hoặc sự kiện đã qua."""
        a, b = self.sentence(pos)
        if self.has(NOW_WORDS, a, b):
            return False
        if self.has_past(a, b) or self.has(HYPOTHETICAL_WORDS, a, b):
            return True
        return (self.has(GENERIC_WORDS, a, b) and not self.has(PERSONAL_WORDS, a, b)
                and not self.has(ACTION_WORDS, a, b))

    def is_yes_no_question(self, pos: int) -> bool:
        """'Tôi có bị tiểu đường không?' — hỏi, không phải khẳng định."""
        a, b = self.sentence(pos)
        # Xét tới hết vế chứa `pos`: "Tôi có bị tiểu đường không, nữ 36 tuổi, ..." vẫn là câu hỏi.
        comma = re.compile(r'[,;]').search(self.f, pos, b)
        s = self.f[a:comma.start() if comma else b]
        return bool(re.search(r'\bco (?:bi|mac|phai|the)\b.*\b(?:khong|ko|k|chua|ha|a)\s*$', s.strip()))


@dataclass(frozen=True)
class Match:
    term: str
    start: int
    end: int
    hypothetical: bool


def _word_regex(word: str) -> str:
    return WORD_VARIANTS.get(word, re.escape(word))


@lru_cache(maxsize=4096)
def compile_term(term: str) -> tuple[re.Pattern, tuple[str, ...], bool]:
    """Trả (regex trên chuỗi bỏ dấu, các từ có dấu của mẫu, chỉ khớp khi có dấu).

    Tiền tố '=' : chỉ nhận khi người dùng gõ CÓ DẤU đúng như mẫu (vd. '=xỉu' để không nhầm với 'xíu'/'xiu').
    """
    accent_required = term.startswith('=')
    term = term.lstrip('=').strip().lower()
    term = unicodedata.normalize('NFC', term)
    parts = []
    for chunk in term.split(GAP):
        words = fold(chunk).split()
        if words:
            parts.append(r'\s+'.join(_word_regex(w) for w in words))
    gap = r'(?:\s+\S+){0,3}?\s+'
    rx = re.compile(r'(?<![\w])' + gap.join(parts) + r'(?![\w])')
    return rx, tuple(term.replace(GAP, ' ').split()), accent_required


def _accent_consistent(span_t: str, pattern_words: tuple[str, ...], accent_required: bool) -> bool:
    """Từ nào người dùng gõ CÓ DẤU thì dấu phải đúng với mẫu ('ngắt' không khớp 'ngất'); từ không dấu thì nhận.

    Từ chen giữa (GAP) hoặc biến thể viết tắt không trùng từ nào của mẫu → bỏ qua."""
    folded_pattern = {fold(w): w for w in pattern_words}
    for w in span_t.split():
        fw = fold(w)
        if fw not in folded_pattern:
            continue
        expected = folded_pattern[fw]
        if w != fw and w != expected:
            return False
        if accent_required and w != expected:
            return False
    return True


def _spans(text: Text, terms: list[str], a: int, b: int) -> list[tuple[str, int, int]]:
    out = []
    for term in terms:
        rx, words, accent_required = compile_term(term)
        for m in rx.finditer(text.f, a, b):
            if _accent_consistent(text.t[m.start():m.end()], words, accent_required):
                out.append((term, m.start(), m.end()))
    return out


def find_terms(text: Text, terms: list[str], negatable: bool = True) -> list[Match]:
    out: list[Match] = []
    for term, start, end in _spans(text, terms, 0, len(text.f)):
        if negatable and NEGATION.search(text.f[max(0, start - 30):start]):
            continue
        out.append(Match(term, start, end, text.is_generic(start)))
    return out

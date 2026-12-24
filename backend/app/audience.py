"""Đối tượng áp dụng của một nguồn: con số trong hướng dẫn chỉ đúng cho nhóm người mà mục đó viết cho.

Number Guard kiểm một con số CÓ trong nguồn hay không; mô-đun này kiểm con số đó DÀNH CHO AI. Lỗi thật ngày
22/12/2026: mục tiêu đường huyết sau ăn của thai kỳ (QĐ 5481, Bảng 9) được đưa cho một người 55 tuổi.

Thuần quy tắc, không LLM, không I/O. Nhãn suy từ tiêu đề/đường dẫn mục, không suy từ nội dung, vì nội dung một
mục chung vẫn có thể nhắc tới thai kỳ.
"""
from __future__ import annotations

import re
import unicodedata

PREGNANCY, ELDERLY, INPATIENT = 'pregnancy', 'elderly', 'inpatient'
LABELS = {
    PREGNANCY: 'CHỈ phụ nữ mang thai (đái tháo đường thai kỳ hoặc có đái tháo đường từ trước khi mang thai)',
    ELDERLY: 'CHỈ người cao tuổi (từ 60 tuổi) mắc đái tháo đường',
    INPATIENT: 'CHỈ bệnh nhân nằm viện, do nhân viên y tế theo dõi',
}
ELDERLY_AGE = 60  # Luật Người cao tuổi 2009, Điều 2

_NOT_PREGNANT = re.compile(r'(?:không|chưa)\s+(?:có\s+thai|mang\s+thai)|non-?pregnant')
_PREGNANCY = re.compile(r'thai\s+kỳ|mang\s+thai|mang\s+bầu|có\s+bầu|bà\s+bầu|có\s+thai|thai\s+phụ|thai\s+nhi|đtđtk|sau\s+sinh|gestational|pregnan')
_ELDERLY = re.compile(r'(?:người|bệnh\s+nhân|bn)\s+(?:cao\s+tuổi|lớn\s+tuổi|già)|cao\s+tuổi|older\s+adult|elderly')
_INPATIENT = re.compile(r'nội\s+trú|nguy\s+kịch|hồi\s+sức|nằm\s+viện|nhập\s+viện|chu\s+phẫu|biến\s+chứng\s+cấp\s+tính|inpatient|hospitali[sz]ed')
# Câu hỏi gõ không dấu: chỉ dùng cụm không gây nhầm.
_PREGNANCY_PLAIN = re.compile(r'\b(thai ky|mang thai|mang bau|co bau|ba bau|thai phu)\b')
_ELDERLY_PLAIN = re.compile(r'\b(cao tuoi|nguoi gia|lon tuoi)\b')
_INPATIENT_PLAIN = re.compile(r'\b(noi tru|nguy kich|hoi suc|nam vien|nhap vien|toan ceton|toan ketone|toan lactic|ap luc tham thau|bien chung cap|cap cuu)\b')
_AGE = re.compile(r'(?<!\d)(\d{2,3})\s*tuổi|(?<!\d)(\d{2,3})\s*tuoi\b')


def _norm(text: str) -> str:
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', text or '').lower())


def _plain(text: str) -> str:
    text = unicodedata.normalize('NFD', _norm(text).replace('đ', 'd'))
    return ''.join(c for c in text if unicodedata.category(c) != 'Mn')


def audience_of_text(title: str) -> str | None:
    """Nhãn đối tượng của một tiêu đề hoặc đường dẫn mục; None = dùng chung cho người trưởng thành."""
    text = _NOT_PREGNANT.sub(' ', _norm(title))
    if _PREGNANCY.search(text):
        return PREGNANCY
    if _INPATIENT.search(text):
        return INPATIENT
    if _ELDERLY.search(text):
        return ELDERLY
    return None


def audience_of(source: dict) -> str | None:
    """Đoạn PDF có sẵn nhãn `audience`; tài liệu khác suy từ tiêu đề."""
    if source.get('audience') is not None:
        return source['audience'] or None
    return audience_of_text(str(source.get('title') or ''))


def age_in(question: str) -> int | None:
    m = _AGE.search(_norm(question))
    return int(m.group(1) or m.group(2)) if m else None


def applies(audience: str | None, question: str, age: float | None = None) -> bool:
    """Nguồn của `audience` có được dùng cho câu hỏi này không.

    Thai kỳ, nội trú: chỉ khi câu hỏi nhắc tới. Cao tuổi: khi câu hỏi nhắc tới, hoặc chưa biết tuổi (câu hỏi chung,
    nguồn đã ghi rõ đối tượng), hoặc tuổi từ 60.
    """
    if audience is None:
        return True
    text, plain = _norm(question), _plain(question)
    if audience == PREGNANCY:
        text = _NOT_PREGNANT.sub(' ', text)
        return bool(_PREGNANCY.search(text) or (text == plain and _PREGNANCY_PLAIN.search(plain)))
    if audience == INPATIENT:
        return bool(_INPATIENT.search(text) or _INPATIENT_PLAIN.search(plain))
    if _ELDERLY.search(text) or _ELDERLY_PLAIN.search(plain):
        return True
    years = age_in(question) if age is None else age
    return years is None or years >= ELDERLY_AGE


def split_by_audience(sources: list[dict], question: str, age: float | None = None) -> tuple[list[dict], list[dict]]:
    """(dùng được, bị loại vì viết cho nhóm khác), giữ thứ tự."""
    usable, other = [], []
    for s in sources:
        (usable if applies(audience_of(s), question, age) else other).append(s)
    return usable, other

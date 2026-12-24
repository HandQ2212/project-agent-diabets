"""Nhận ra họ tên, số điện thoại, giấy tờ tùy thân và mã bệnh án trong câu người dùng gõ.

Rule Agent dùng để không xử lý câu đó, main.py dùng để bỏ câu đó khỏi lịch sử trước khi các Agent khác đọc.
Số và mã được dò trên bản không dấu (có chữ số đi kèm nên không lẫn nghĩa). Họ tên khó hơn: "bệnh nhân tiểu đường",
"tên bệnh là gì" không phải họ tên, nên chỉ nhận khi có câu xưng tên, có nhãn, hoặc có một họ phổ biến viết hoa.
"""
from __future__ import annotations

import re
import unicodedata

from backend.app.diacritics import strip_diacritics

_EMAIL = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
_PHONE = re.compile(r'(?<![\d.,])(?:\(?\+?84\)?[ .\-]?\d{2,3}|0\d{2,3})(?:[ .\-]?\d{2,4}){2,4}(?![\d])')
_PHONE_DIGITS = re.compile(r'0(?:3[2-9]|5[25689]|7[06-9]|8[1-9]|9\d)\d{7}|02\d{9}')
_LINK = r'(?:\s*(?:\bla\b|\bso\b|\bcua\s+(?:toi|minh|em|chau|(?:me|bo|ba|ong|vo|chong|con)(?:\s+toi)?)\b|[:#.\-]))*\s*'
_ID = re.compile(r'(?<![\w.,-])(?:\d{9}|\d{12}|[a-z]{2}\d{13})(?![\w])'
                 rf'|\b(?:cccd|cmnd|can\s+cuoc(?:\s+cong\s+dan)?|chung\s+minh(?:\s+(?:thu|nhan\s+dan))?|ho\s+chieu|bhyt|bao\s+hiem(?:\s+y\s+te)?|(?:so|ma)\s+the)\b{_LINK}'
                 r'[a-z]{0,2}\d(?:[ .\-]?\d){6,14}')
_RECORD = re.compile(rf'\b(?:(?:ma|so)\s+(?:benh\s+an|ho\s+so(?:\s+benh\s+an)?)|(?:ma)\s+(?:benh\s+nhan|bn)|(?:ho\s+so\s+)?benh\s+an(?:\s+so)?)\b{_LINK}'
                     r'[a-z]{0,4}[\-/. ]?\d{4,}')

_SELF = r'(?:toi|minh|em|chau|con)'
_KIN = r'(?:me|bo|ba|ma|cha|ong|vo|chong|con|anh|chi|em|co|chu|bac|di|cau)'
_NOT_NAME = r'(?!(?:gi|nao|la\s+gi|la\s+nao|thuoc|benh|day\s+du\s+la\s+gi)\b)'
_SAYS_NAME = re.compile(
    rf'(?<!thuoc )(?<!benh )(?<!cua )\b{_SELF}\s+ten\s+(?:la\s+)?{_NOT_NAME}[a-z]+'           # "tôi tên là An"
    rf'|\b{_KIN}\s+(?:cua\s+)?(?:toi|minh|em|chau)\s+ten\s+(?:la\s+)?{_NOT_NAME}[a-z]+'        # "mẹ tôi tên Lan"
    rf'|\bten\s+(?:day\s+du\s+)?(?:cua\s+)?(?:{_KIN}\s+)?{_SELF}\s*(?:la\b|:)\s*{_NOT_NAME}[a-z]+'  # "tên tôi là An"
    rf'|\bho\s+(?:va\s+)?ten\b(?:\s+(?:cua\s+)?(?:{_KIN}\s+)?{_SELF})?\s*(?:la\b|:)\s*{_NOT_NAME}[a-z]+')   # "họ tên: An"

# Họ phổ biến. Bỏ những họ trùng từ thường gặp trong câu hỏi về bệnh: Cao (huyết áp), Lương (thực), Lý (do), Hà (Nội).
_SURNAMES = {'nguyễn', 'trần', 'lê', 'phạm', 'huỳnh', 'hoàng', 'phan', 'vũ', 'võ', 'đặng', 'bùi', 'đỗ', 'hồ', 'ngô', 'dương', 'đinh', 'trịnh', 'đoàn', 'trương'}
_SURNAMES_PLAIN = {'nguyen', 'tran', 'pham', 'huynh', 'hoang', 'bui', 'trinh', 'truong'}
_PLACES = {'hồ chí minh', 'phan thiết', 'phan rang', 'hoàng mai', 'hoàng sa', 'hồ gươm', 'hồ tây', 'hồ sơ', 'trường sa'}
_PLACE_BEFORE = re.compile(r'(?:bệnh viện|benh vien|bv|đường|duong|phố|pho|quận|quan|trường|truong|phường|phuong|chợ|tp\.?|thành phố|phòng khám)\s*$', re.IGNORECASE)
_BEFORE_NAME = re.compile(r'(?:\b(?:tôi|mình|em|cháu|con|toi|minh|chau)\s+(?:là|la)|\b(?:bệnh\s+nhân|benh\s+nhan|bn|ông|bà|anh|chị|cô|chú|bác|họ\s+(?:và\s+)?tên|ho\s+(?:va\s+)?ten|tên|ten))\s*[:\-]?\s*$', re.IGNORECASE)
_WORDS = re.compile(r'[^\W\d_]+')


def _has_name(text: str) -> bool:
    """Một họ phổ biến rồi tới tên. Có lời dẫn ("tôi là", "bệnh nhân") thì cần một chữ sau họ, không có thì cần hai chữ viết hoa."""
    words = [(m.group(0), m.start(), m.end()) for m in _WORDS.finditer(text)]
    shouting = text.isupper()
    for i, (word, start, end) in enumerate(words):
        if word.lower() not in _SURNAMES and word.lower() not in _SURNAMES_PLAIN:
            continue
        rest, last = [], end
        for nxt, s, e in words[i + 1:i + 4]:
            if text[last:s].strip(' ') or s - last > 2:      # dấu câu thì hết tên
                break
            rest.append(nxt)
            last = e
        if not rest or ' '.join([word, *rest[:1]]).lower() in _PLACES or ' '.join([word, *rest[:2]]).lower() in _PLACES:
            continue
        before = text[:start]
        if _PLACE_BEFORE.search(before):
            continue
        capital = [w for w in rest if w[0].isupper()] if word[0].isupper() and not shouting else []
        if _BEFORE_NAME.search(before) and (capital or re.search(r'\b(?:tôi|mình|em|cháu|toi|minh|chau)\s+(?:là|la)\s*$', before, re.IGNORECASE)):
            return True
        if len(capital) >= 2 and capital == rest[:len(capital)]:
            return True
    return False


def _has_phone(text: str) -> bool:
    for m in _PHONE.finditer(text):
        digits = re.sub(r'\D', '', m.group(0))
        if digits.startswith('84'):
            digits = '0' + digits[2:]
        if _PHONE_DIGITS.fullmatch(digits):
            return True
    return False


def find(text: str) -> list[str]:
    """Các loại thông tin cá nhân có trong câu, theo tên gọi để nói lại với người dùng; rỗng nếu không có."""
    text = ' '.join(unicodedata.normalize('NFC', text).split())
    plain = strip_diacritics(text).lower()
    kinds = []
    if _SAYS_NAME.search(plain) or _has_name(text):
        kinds.append('họ tên')
    if _has_phone(plain):
        kinds.append('số điện thoại')
    if _RECORD.search(plain):
        kinds.append('mã bệnh án')
    elif _ID.search(plain):
        kinds.append('số giấy tờ')
    if _EMAIL.search(plain):
        kinds.append('email')
    return kinds

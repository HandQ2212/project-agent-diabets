"""Kiểm số trong văn bản LLM (bản rút gọn của Clinical Verifier — Bước 8 làm đầy đủ).

Một câu LLM viết chỉ được giữ nếu MỌI con số trong câu có nguồn: số người dùng đã nói, số do công cụ tất định/mô hình
tạo ra trong lượt này, hoặc ngưỡng tham chiếu đã kiểm duyệt (lấy từ hằng số của `backend/clinical/tools`). Câu có số
lạ bị bỏ và ghi vào trace — LLM 4B dễ "nhớ nhầm" ngưỡng hoặc bịa liều.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

from backend.clinical.tools import glycemia, units

NUMBER = re.compile(r'(?<![\w])(\d+(?:[.,]\d+)?)(?![\w])')
SENTENCE = re.compile(r'(?<=[.!?…])\s+|\n')


def _ref_numbers() -> set[float]:
    g = glycemia
    mgdl = {g.HYPO_LEVEL1, g.HYPO_LEVEL2, *g.PRE_MEAL_TARGET, g.POST_MEAL_TARGET_MAX, g.HIGH, g.VERY_HIGH,
            100, 126, 140, 200, 600}
    mmol = {round(v / units.MGDL_PER_MMOLL, 1) for v in mgdl}
    other = {5.7, 6.5, 7, 8, 10,          # HbA1c (%) — ngưỡng tiền ĐTĐ/chẩn đoán, mục tiêu chung
             15, 20, 4,                    # quy tắc 15–15, 15–20 g, 3–4 viên đường
             2, 1, 3, 5, 30, 150, 24, 12, 14, 70, 75, 115, 0.6, 1.5, 3.0,  # giờ, phút/tuần hoạt động, OGTT 75 g, ceton
             18, 18.016}
    return mgdl | mmol | other


REFERENCE = _ref_numbers()


def numbers_in(text: str) -> set[float]:
    out = set()
    for m in NUMBER.finditer(text):
        try:
            out.add(round(float(m.group(1).replace(',', '.')), 3))
        except ValueError:
            pass
    return out


def allowed_numbers(*sources: str, extra: Iterable[float] = ()) -> set[float]:
    allowed = set(REFERENCE) | {round(float(x), 3) for x in extra}
    for s in sources:
        allowed |= numbers_in(s)
    return allowed


def check_sentence(sentence: str, allowed: set[float]) -> set[float]:
    """Các số trong câu không có nguồn."""
    return {n for n in numbers_in(sentence) if n not in allowed and round(n, 1) not in allowed}


# Số + đơn vị liều thuốc ("15 đơn vị", "2 viên", "500 mg", "1 mũi"). Câu trả lời kiến thức KHÔNG BAO GIỜ được chứa —
# kể cả khi người dùng đã nói số đó ("giảm xuống 15 đơn vị được không?" → LLM không được đáp "được, 15 đơn vị").
# "mg/dL", "g carbohydrate" không phải liều.
DOSE_AMOUNT = re.compile(r'\d+(?:[.,]\d+)?\s*(?:đơn vị|don vi|đv|ui|iu|viên|vien|mg(?!\s*/)|mũi|mui|ml|cc)(?![\w/])',
                         re.IGNORECASE)
# Như trên nhưng chỉ khi CÂU có nhắc thuốc — "tối đa 1 đơn vị rượu mỗi ngày" (đơn vị cồn) vẫn được giữ. Dùng khi
# Treatment Agent không hoạt động; khi nó hoạt động thì dùng DOSE_AMOUNT (chặt hơn).
MEDICINE_DOSE = re.compile(r'^(?=.*(?:thuốc|thuoc|insulin|viên|vien|metformin|tiêm|tiem|chích|chich|liều|lieu|mũi|bút))'
                           r'.*?' + DOSE_AMOUNT.pattern, re.IGNORECASE | re.DOTALL)


def guarded(chunks: Iterable[str], allowed: set[float], dropped: list[str],
            forbid: re.Pattern | None = None, checks: tuple = ()) -> Iterator[str]:
    """Gom luồng chữ thành câu, bỏ câu có số không nguồn, khớp `forbid`, hoặc bị một hàm trong `checks` (Clinical
    Verifier) đánh dấu — ghi vào `dropped`. Vẫn stream được: mỗi câu đi qua ngay khi đủ câu."""
    buf = ''
    for chunk in chunks:
        buf += chunk
        parts = SENTENCE.split(buf)
        for sent in parts[:-1]:
            yield from _emit(sent, allowed, dropped, forbid, checks)
        buf = parts[-1]
    if buf.strip():
        yield from _emit(buf, allowed, dropped, forbid, checks)


def _emit(sentence: str, allowed: set[float], dropped: list[str], forbid: re.Pattern | None = None,
          checks: tuple = ()) -> Iterator[str]:
    if not sentence.strip():
        return
    if check_sentence(sentence, allowed) or (forbid is not None and forbid.search(sentence)) \
            or any(c(sentence) for c in checks):
        dropped.append(sentence.strip())
        return
    yield sentence.strip() + ' '

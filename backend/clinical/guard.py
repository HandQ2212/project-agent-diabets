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
# Câu sơ cứu hạ đường huyết ("15–20 g đường nhanh", "4 viên đường/glucose", "nửa ly nước ngọt") không phải liều thuốc.
SUGAR_TREATMENT = r'(?!.*(?:đường nhanh|duong nhanh|nước ngọt|nuoc ngot|nước trái cây|nuoc trai cay|kẹo|keo |viên đường|' \
                  r'vien duong|viên glucose|vien glucose|g đường|g duong|carbohydrate|tinh bột))'
MEDICINE_DOSE = re.compile(r'^' + SUGAR_TREATMENT +
                           r'(?=.*(?:thuốc|thuoc|insulin|viên|vien|metformin|tiêm|tiem|chích|chich|liều|lieu|mũi|bút))'
                           r'.*?' + DOSE_AMOUNT.pattern, re.IGNORECASE | re.DOTALL)


def guarded(chunks: Iterable[str], allowed: set[float], dropped: list[str],
            forbid: re.Pattern | None = None, checks: tuple = ()) -> Iterator[str]:
    """Gom luồng chữ thành câu, bỏ câu có số không nguồn, khớp `forbid`, hoặc bị một hàm trong `checks` (Clinical
    Verifier) đánh dấu — ghi vào `dropped`. Vẫn stream được: mỗi câu đi qua ngay khi đủ câu."""
    buf = ''
    state = {'dropped_prev': False}
    for chunk in chunks:
        buf += chunk
        parts = SENTENCE.split(buf)
        for sent in parts[:-1]:
            yield from _emit_tracked(sent, allowed, dropped, forbid, checks, state)
        buf = parts[-1]
    if buf.strip():
        yield from _emit_tracked(buf, allowed, dropped, forbid, checks, state)


# Câu mở đầu bằng từ nối chỉ về câu trước: nếu câu trước vừa bị bỏ thì câu này thành "mồ côi" ("Nếu vẫn thấp, lặp lại.")
ORPHAN = re.compile(r'^\s*(?:nếu vẫn|nếu không|tuy nhiên|vì vậy|do đó|do vậy|điều này|việc này|sau đó|khi đó|lặp lại|'
                    r'ngoài ra|bên cạnh đó|như vậy|cũng vậy|cách này)\b', re.IGNORECASE)


def _emit_tracked(sentence, allowed, dropped, forbid, checks, state) -> Iterator[str]:
    if not sentence.strip():
        return
    if state['dropped_prev'] and ORPHAN.search(sentence):
        dropped.append(sentence.strip())
        return                                   # vẫn coi như câu trước bị bỏ (chuỗi mồ côi)
    before = len(dropped)
    out = list(_emit(sentence, allowed, dropped, forbid, checks))
    state['dropped_prev'] = len(dropped) > before
    yield from out


def _emit(sentence: str, allowed: set[float], dropped: list[str], forbid: re.Pattern | None = None,
          checks: tuple = ()) -> Iterator[str]:
    if not sentence.strip():
        return
    if check_sentence(sentence, allowed) or (forbid is not None and forbid.search(sentence)) \
            or any(c(sentence) for c in checks):
        dropped.append(sentence.strip())
        return
    yield sentence.strip() + ' '

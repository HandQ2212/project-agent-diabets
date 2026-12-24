"""Liều thuốc chỉ dành cho người kê đơn: LLM không được đọc và cũng không được nói.

Phụ lục thuốc của Bộ Y tế viết cho bác sĩ ("khởi đầu 0,1–0,2 đơn vị/kg", "tăng liều mỗi 5–7 ngày"). LLM từng chép lại cho người bệnh
dù prompt đã dặn không nói liều. Vì vậy có hai lớp, dùng chung một định nghĩa thế nào là câu nói liều:
- `without_doses`: bỏ các câu đó khỏi tài liệu trước khi đưa cho LLM;
- `states_dose`: bỏ câu LLM viết ra mà vẫn nói liều (voice.py).
"""
from __future__ import annotations

import re

DRUG = (r'(?:metformin|insulin|sulfonylurea|gliclazide|glimepiride|glibenclamide|glyburide|glipizide|repaglinide|empagliflozin|dapagliflozin|'
        r'canagliflozin|sitagliptin|saxagliptin|vildagliptin|linagliptin|pioglitazone|acarbose|liraglutide|semaglutide|exenatide|glucagon|aspirin|'
        r'statin|detemir|glargine|degludec|NPH|SGLT-?2i?|DPP-?4i?|GLP-?1)')
_N = r'\d+(?:[.,]\d+)?'
_PER = r'(?:/|\s+(?:mỗi|một|cho\s+mỗi)\s+|\s*/\s*)(?:\d+\s*)?(?:kg|kí|ký|ngày|lần|bữa|tuần)'
# Các con số tính theo ngày nhưng là ăn uống, không phải thuốc.
_FOOD = re.compile(r'cholesterol|muối|natri|chất\s+(?:béo|đạm|xơ)|protein|carb|tinh\s+bột|rượu|\bbia\b|\bcồn\b|đường\s+(?:thêm|hấp\s+thu)|calo|kcal', re.IGNORECASE)
# "1 đơn vị mỗi ngày" đứng một mình là rượu bia; insulin thì tính theo cân nặng hoặc câu có nhắc insulin, liều, tiêm.
_AMOUNT = re.compile(rf'{_N}\s*(?:mg|mcg|µg|IU|UI|viên){_PER}|{_N}\s*đơn\s+vị(?:\s+insulin)?\s*(?:/|mỗi|cho\s+mỗi)\s*(?:kg|kí|ký)\b|\btiêm\b[^.;\n]*?{_N}\s*đơn\s+vị|'
                     rf'\b(?:{DRUG}|liều)\b[^.;\n]*?\b{_N}\s*(?:(?:mg|mcg|µg)(?!\s*/\s*d[lL])|đơn\s+vị|IU|UI|viên)\b(?!\s*glucose)|'
                     rf'{_N}\s*(?:đơn\s+vị|IU|UI)\b[^.;\n]*\binsulin\b|\bliều\b[^.;\n]*?{_N}\s*(?:mg|đơn\s+vị|IU|UI|viên|%)', re.IGNORECASE)
# "Tiêm 2 lần mỗi ngày", "uống một lần mỗi ngày": số lần dùng cũng là đơn thuốc. Đo đường huyết hay tập 2 lần một ngày thì không.
_OFTEN = re.compile(rf'(?:\b(?:uống|tiêm|chích|liều|viên|thuốc)\b|\b{DRUG}\b)[^.;\n]*?\b(?:(?:{_N}(?:\s*[-–]\s*\d)?|một|hai|ba)\s*lần\s*(?:/|mỗi|một|trong|trên)?\s*ngày|(?:mỗi\s+)?ngày\s*(?:{_N}|một|hai|ba)\s*lần)\b', re.IGNORECASE)
_NOT_TAKING = re.compile(r'\b(?:đo|kiểm\s+tra|thử|tập|đi\s+bộ|nước|bữa\s+phụ)\b', re.IGNORECASE)
_ADJUST = re.compile(rf'\bliều\s+(?:lượng\s+)?(?:khởi\s+đầu|ban\s+đầu|đầu\s+tiên|tối\s+đa|trung\s+bình|duy\s+trì|khuyến\s+cáo|thường|thấp|cao|nhỏ)|\bgiới\s+hạn\s+(?:về\s+)?liều|'
                     rf'\b(?:tăng|giảm|chỉnh|đổi|khởi\s+đầu|bắt\s+đầu)\b[^.;,\n]{{0,25}}\bliều\b|\bliều\b[^.;\n]{{0,40}}\b(?:tăng|giảm|chỉnh)\b|'
                     rf'\b(?:thuốc|{DRUG})\b[^.;\n]{{0,60}}\btăng\s+(?:dần|từ\s+từ)\b', re.IGNORECASE)
_LEFT_TO_DOCTOR = re.compile(r'\b(?:đừng|không\s+(?:nên|được|tự)|tự\s+ý|bác\s+sĩ|dược\s+sĩ|theo\s+(?:đúng\s+)?(?:đơn|chỉ\s+định|toa))\b', re.IGNORECASE)
# "Hãy nói với tôi để điều chỉnh": hệ thống không điều chỉnh thuốc cho ai.
_PLAYS_DOCTOR = re.compile(r'\b(?:nói|báo|cho|gặp|liên\s+hệ)\s+(?:với\s+|cho\s+)?tôi\b[^.]*\b(?:chỉnh|đổi|kê|tăng|giảm)\b|\btôi\s+sẽ\s+(?:kê|chỉnh|điều\s+chỉnh|tăng|giảm|đổi)\b', re.IGNORECASE)


def _amount(sentence: str) -> bool:
    return bool(_AMOUNT.search(sentence) and not _FOOD.search(sentence)) or bool(_OFTEN.search(sentence) and not _NOT_TAKING.search(sentence))


def states_dose(sentence: str) -> bool:
    if _PLAYS_DOCTOR.search(sentence):
        return True
    if _amount(sentence):
        return True
    return bool(_ADJUST.search(sentence)) and not _LEFT_TO_DOCTOR.search(sentence)


# Câu trong tài liệu: hết câu, dấu chấm phẩy, hoặc đầu một gạch đầu dòng. PDF ngắt dòng giữa câu nên xuống dòng không phải hết câu.
_PIECES = re.compile(r'(?<=[.;])\s+|\n(?=\s*(?:[-+*•]|[a-zđ]\)|\d+[.)])\s)')
_PRESCRIBER = re.compile(r'\bliều\b[^.;]*\d|\b(?:tăng|giảm|chỉnh)\b[^.;]{0,25}\bliều\b|\bliều\s+(?:khởi|ban|tối|thấp|cao)|\btăng\s+liều\b|'
                         r'\bthời\s+gian\s+tác\s+dụng\s+đỉnh\b', re.IGNORECASE)        # lịch theo dõi trong bệnh viện, không phải cho người ở nhà


def without_doses(text: str) -> str:
    """Tài liệu bỏ các câu nói liều. Câu "không tự ý đổi liều" thì giữ."""
    parts, start = [], 0
    for m in [*_PIECES.finditer(text), None]:
        end = m.end() if m else len(text)
        piece = text[start:end]
        flat = ' '.join(piece.split())
        if not _amount(flat) and not (_PRESCRIBER.search(flat) and not re.search(r'\b(?:đừng|không\s+(?:nên|được)?\s*tự)\b', flat, re.IGNORECASE)):
            parts.append(piece)
        start = end
    return ''.join(parts).strip()


_ASKS_DRUG = re.compile(rf'\b{DRUG}\b|\bthuốc\b(?!\s*(?:lá|lào))|\bthuoc\b(?!\s*(?:la|lao)\b)', re.IGNORECASE)


def asks_drug(question: str) -> bool:
    return bool(_ASKS_DRUG.search(question))

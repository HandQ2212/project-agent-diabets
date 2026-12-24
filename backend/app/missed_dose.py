"""Quên thuốc, lỡ dùng hai lần, dùng chung thuốc nam: câu trả lời soạn sẵn, không để LLM viết.

Kho tri thức không có đoạn nào nói phải làm gì khi quên thuốc, nên LLM từng tự nghĩ ra "uống ngay khi nhớ, trễ hơn 30 phút
vẫn uống" và "không có triệu chứng thì không cần tiêm bù". Có uống bù hay không tùy từng thuốc và đã trễ bao lâu, nên ở đây
chỉ nói điều đúng với mọi thuốc: không dùng gấp đôi, hỏi bác sĩ hoặc dược sĩ, và dấu hiệu phải đi cấp cứu.
"""
from __future__ import annotations

import re
import unicodedata

from backend.app.diacritics import has_diacritics

_NAMES = (r'insulin|metformin|glucophage|gliclazide?|diamicron|glimepiride?|amaryl|januvia|sitagliptin|jardiance|empagliflozin|'
          r'forxiga|dapagliflozin|acarbose|pioglitazone|lantus|novorapid|mixtard|ozempic|semaglutide?|liraglutide?')
_MED = rf'(?:thuốc(?!\s*(?:lá|lào|trừ|nhuộm|tẩy))|liều|{_NAMES})'
_TAKE = r'(?:uống|tiêm|chích|dùng)'
# "Quên ăn sau khi tiêm insulin", "quên đo đường huyết trước khi uống thuốc" là việc khác.
_GAP = r'(?:(?!\b(?:ăn|đo|thử|kiểm|sau|trước|nước)\b)[^.?!\n]){0,25}?'
_RECENT = r'(?:hôm\s*nay|hôm\s*qua|sáng\s*nay|trưa\s*nay|chiều\s*nay|tối\s*nay|tối\s*qua|đêm\s*qua|(?:một|1|hai|2|mấy|vài)\s*(?:ngày|hôm|bữa|cữ|lần|buổi))'
_NOT_VACCINE = r'(?!\s*(?:phòng|chủng|vắc|vac|ngừa))'

MISSED = [
    rf'\bquên\b{_GAP}\b{_TAKE}\b[^.?!\n]{{0,25}}\b{_MED}',                    # quên uống thuốc, quên không tiêm insulin
    rf'\bquên\b\s*(?:mất\s*)?(?:(?:một|1|hai|2|vài|mấy)\s*)?(?:(?:cữ|lần|viên|mũi|bữa)\s*)?{_MED}',          # quên thuốc, quên 1 mũi insulin
    rf'\bquên\b\s*(?:mất\s*|không\s*|chưa\s*)*(?:tiêm|chích)\b{_NOT_VACCINE}',                               # quên tiêm
    rf'\b{_MED}\b[^.?!\n]{{0,30}}\bquên\s*(?:mất\s*|không\s*|chưa\s*)*(?:{_TAKE}\b|thì\b|rồi\b|mất\b)',      # metformin sáng nay quên uống
    r'\b(?:uống|tiêm|chích|dùng)\s*bù\b(?!\s*(?:nước|điện|dịch|oresol|khoáng))',
    rf'\bbù\s*(?:(?:một|1|cữ|mũi)\s*)*{_MED}',
    rf'\b{_TAKE}\b[^.?!\n]{{0,20}}\b{_MED}\b[^.?!\n]{{0,15}}\b(?:trễ|muộn)\b(?!\s*nhất)',                    # uống thuốc trễ 3 tiếng
    rf'\b(?:trễ|lỡ|nhỡ|sót|bỏ|bỏ\s*lỡ|bỏ\s*sót|quá)\s*(?:mất\s*)?(?:(?:một|1|hai|2|vài|mấy)\s*)?(?:giờ|cữ|mũi|viên|lần|bữa)\s*(?:{_TAKE}\s*)?{_MED}',
    rf'\b(?:trễ|quá)\s*giờ\s*{_TAKE}\s*{_MED}',
    rf'\b(?:chưa|không)\s*(?:kịp\s*|được\s*)?{_TAKE}\b[^.?!\n]{{0,12}}\b{_MED}\b[^.?!\n]{{0,15}}\b{_RECENT}',
    rf'\b{_RECENT}\b[^.?!\n]{{0,15}}\b(?:chưa|không)\s*(?:kịp\s*|được\s*)?{_TAKE}\b[^.?!\n]{{0,12}}\b{_MED}',
    rf'\b{_TAKE}\b[^.?!\n]{{0,15}}\bgấp\s*đôi\b[^.?!\n]{{0,15}}\b{_MED}|\b{_TAKE}\b[^.?!\n]{{0,15}}\b{_MED}\b[^.?!\n]{{0,10}}\bgấp\s*đôi\b',
]


def fold(text: str) -> str:
    text = unicodedata.normalize('NFD', text.lower()).replace('đ', 'd')
    return ''.join(c for c in text if not unicodedata.combining(c))


# Gõ không dấu: cùng các mẫu trên bỏ dấu. "quen" còn có thể là "quen", nhưng ở đây thà nhắc nhầm còn hơn để LLM tự khuyên uống bù.
MISSED_UNACCENTED = [fold(p) for p in MISSED]

_INSULIN = re.compile(r'\b(?:insulin|lantus|novorapid|mixtard|tiêm|chích|tiem|chich)\b')
_SPEAKS_OF_MEDICINE = re.compile(rf'\b(?:{_MED}|{fold(_MED)}|tiêm|chích)\b')
_FORGOT = re.compile(r'\bquên\b')
# Hỏi tiếp sau câu quên thuốc: "trễ 3 tiếng rồi thì sao?", "vậy tối uống luôn 2 viên nhé?"
_FOLLOW_UP = re.compile(r'\b(?:trễ|muộn|bù|gấp\s*đôi|quên|tre\s*\d|muon\s*\d|gap\s*doi|\d+\s*(?:tiếng|tieng|giờ|gio|viên|vien|mũi|mui))\b|'
                        r'\b(?:uống|tiêm|chích|uong|tiem|chich)\b(?!\s*(?:nước|nuoc|trà|tra|cà|ca|sữa|sua|rượu|ruou|bia))')

ANSWER_INSULIN = (
    'Bạn đừng tự tiêm bù và tuyệt đối không tiêm gấp đôi ở lần sau. Hãy gọi ngay cho bác sĩ hoặc phòng khám của bạn, nói rõ loại '
    'insulin và đã trễ bao lâu, để được hướng dẫn đúng. Đừng chờ có triệu chứng mới gọi: thiếu insulin làm đường huyết tăng và có '
    'thể dẫn tới nhiễm toan ceton.\n\n'
    'Trong lúc chờ, bạn đo đường huyết và đo lại vài giờ một lần. Đi cấp cứu ngay nếu đường huyết cao mãi không xuống, nôn, đau bụng, '
    'thở nhanh, hơi thở có mùi trái cây hoặc lơ mơ.'
)
ANSWER_PILL = (
    'Bạn đừng uống gấp đôi để bù. Có nên uống lại cữ đã quên hay không còn tùy loại thuốc và bạn đã trễ bao lâu, vì có thuốc uống '
    'sai lúc sẽ gây hạ đường huyết. Bạn xem mục "quên thuốc" trong tờ hướng dẫn ở hộp thuốc, hoặc gọi bác sĩ hay dược sĩ, đọc tên '
    'thuốc và giờ bạn phải uống để được hướng dẫn đúng.\n\n'
    'Trong lúc chờ, nếu có máy thì bạn đo đường huyết. Đi khám ngay nếu đường huyết cao mãi không xuống, nôn, thở nhanh hoặc lơ mơ. '
    'Nếu hay quên, bạn đặt chuông báo hoặc dùng hộp chia thuốc theo ngày.'
)
ANSWER_DOUBLE = (
    'Bạn gọi ngay cho bác sĩ hoặc dược sĩ, đọc tên thuốc và giờ đã dùng để được hướng dẫn, kể cả khi chưa thấy gì. Dùng thừa insulin hoặc '
    'thuốc như gliclazide, glimepiride có thể làm đường huyết tụt thấp trong nhiều giờ.\n\n'
    'Trong lúc chờ, bạn đo đường huyết ngay rồi đo lại thường xuyên, ăn uống bình thường, không ở một mình và không lái xe. Nếu dưới 70 mg/dL '
    '(3,9 mmol/L), hoặc run tay, vã mồ hôi, đói cồn cào, thì ăn hoặc uống 15 g đường hấp thu nhanh, 15 phút sau đo lại. Lơ mơ, co giật hoặc không '
    'nuốt được thì gọi 115, đừng cho ăn uống gì. Cữ thuốc tiếp theo dùng thế nào thì làm theo lời bác sĩ, đừng tự bỏ hay tự uống.'
)
ANSWER_HERBAL = (
    'Bạn đừng tự thay thuốc bác sĩ kê bằng thuốc nam, lá cây hay thực phẩm chức năng, và cũng đừng tự uống chung. Một số loại có thể làm đường huyết '
    'tụt thêm hoặc hại gan, thận, và tôi không có đủ thông tin để nói loại nào an toàn.\n\n'
    'Bạn mang gói thuốc hoặc chụp nhãn cho bác sĩ hay dược sĩ xem trước khi dùng. Nếu đã uống rồi thì đừng ngừng thuốc đang điều trị, đo đường huyết '
    'thường xuyên hơn và báo cho bác sĩ. Mệt lả, vàng da, nôn hoặc run tay, vã mồ hôi thì đi khám ngay.'
)
LOW_SUGAR = (
    'Run tay, vã mồ hôi hay chóng mặt có thể là hạ đường huyết. Bạn đo đường huyết ngay; nếu dưới 70 mg/dL (3,9 mmol/L) hoặc không '
    'có máy đo thì ăn hoặc uống 15 g đường hấp thu nhanh, 15 phút sau kiểm tra lại.\n\n'
)
_LOW_SIGNS = re.compile(r'\b(?:run\s*(?:tay|rẩy|chân)|vã\s*mồ\s*hôi|chóng\s*mặt|đói\s*cồn\s*cào|run\s*(?:ray|chan)|va\s*mo\s*hoi|chong\s*mat)\b')


_TWICE = r'(?:hai|2|ba|3)\s*(?:lần|lan|viên|vien|cữ|cu|mũi|mui)'
_DOUBLE = re.compile(rf'\b(?:lỡ|nhỡ|lo|nho|nhầm|nham|trót|quên|quen|vừa|vua)\b[^.?!\n]{{0,25}}\b(?:uống|tiêm|chích|dùng|uong|tiem|chich|dung)\b[^.?!\n]{{0,30}}\b(?:{_TWICE}|gấp\s*đôi|gap\s*doi|quá\s*liều|qua\s*lieu)\b|'
                     r'\b(?:uống|tiêm|uong|tiem)\s*(?:nhầm|quá\s*liều|nham|qua\s*lieu)\b')
_HERBAL = re.compile(r'\b(?:uống|chữa|trị|dùng)\b[^.?!\n]{0,25}(?<!thuốc )\b(?:lá\s+\w+|khổ\s*qua|mướp\s*đắng|(?:dây\s*)?thìa\s*canh)\b|\buong\s+(?:nuoc\s+|tra\s+|la\s+)?(?:kho\s*qua|muop\s*dang|day\s*thia\s*canh)\b|'
                     r'\b(?:thuốc\s*(?:nam|bắc|đông\s*y|gia\s*truyền)|đông\s*y|thảo\s*(?:dược|mộc)|thực\s*phẩm\s*chức\s*năng|lá\s*cây|thuoc\s*(?:nam|bac|dong y)|dong\s*y|thao\s*duoc|thuc\s*pham\s*chuc\s*nang)\b')


def _missed(text: str) -> bool:
    patterns = MISSED if has_diacritics(text) else MISSED_UNACCENTED
    return any(re.search(p, text) for p in patterns)


def find(question: str, before: str = '') -> str | None:
    """Câu trả lời khi người dùng hỏi về quên thuốc; None nếu là chuyện khác. `before`: câu ngay trước của người dùng."""
    q = unicodedata.normalize('NFC', question).lower().strip()
    b = unicodedata.normalize('NFC', before).lower().strip()
    if _DOUBLE.search(q) and _SPEAKS_OF_MEDICINE.search(q):
        return ANSWER_DOUBLE
    if _HERBAL.search(q):
        return ANSWER_HERBAL
    if not _missed(q):
        after_missed = _missed(b) and _FOLLOW_UP.search(q)
        forgot_that = _FORGOT.search(q) and len(q.split()) <= 8 and not re.search(r'\bhay\s+quên\b|\bquên\s+(?:ăn|đo|hỏi|nói)', q) \
            and _SPEAKS_OF_MEDICINE.search(b)
        if not (after_missed or forgot_that):
            return None
        q = f'{b} {q}'
    return (LOW_SUGAR if _LOW_SIGNS.search(q) else '') + (ANSWER_INSULIN if _INSULIN.search(q) else ANSWER_PILL)


# Lớp chặn thứ hai: câu do LLM viết mà khuyên uống bù, tiêm bù, dù người dùng hỏi chuyện khác.
_CATCH_UP = re.compile(rf'\b(?:quên|lỡ|trễ|bỏ\s*lỡ)\b[^.]*\b(?:{_TAKE}\s*(?:ngay|luôn|lại|tiếp)|ngay\s*khi\s*nhớ|vẫn\s*{_TAKE}|bỏ\s*qua)\b|'
                       rf'\b(?:uống|tiêm|chích)\s*bù\b(?!\s*(?:nước|điện|dịch))', re.IGNORECASE)
_REFUSES = re.compile(r'\b(?:đừng|không\s*(?:nên|được|tự)|tuyệt\s*đối\s*không|hỏi\s*(?:ý\s*kiến\s*)?(?:bác|dược)\s*sĩ|gọi\s*(?:bác|dược)\s*sĩ)\b', re.IGNORECASE)


def advises_catch_up(sentence: str) -> bool:
    return bool(_CATCH_UP.search(sentence)) and not _REFUSES.search(sentence)

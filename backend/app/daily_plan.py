"""Công cụ lập kế hoạch hằng ngày: thực đơn mẫu, lịch tập mẫu, và "đường huyết thế này có nên tập không".

LLM từng hứa "kế hoạch 7 ngày" rồi chỉ nhắc lại phương pháp đĩa ăn, gợi ý cá cho người ăn chay, và bảo người có đường huyết
15 mmol/L cứ tập. Ghép món theo ngày, bỏ món phải kiêng, tránh bài hại khớp gối đều là việc của code: đúng và lặp lại được.
Món ăn nằm ở knowledge/daily_plan.json; lịch tập theo mức vận động trong tài liệu (150 phút mỗi tuần, 2–3 buổi kháng lực xen kẽ).
"""
from __future__ import annotations

import functools
import json
import re

from backend.app.key_facts import KNOWLEDGE, KeyFact, render_table
from backend.app.tools import PREGNANT, Measurements, _fold, vn

_PLAN_WORD = r'(?:thuc don|menu|ke hoach an(?: uong)?|lich an(?: uong)?|bang mon an)'
_MENU = re.compile(rf'\b{_PLAN_WORD}\b|\bgoi y\b.{{0,15}}\b(?:mon|bua|do an|an gi)\b|\ban(?: uong)? (?:nhung )?(?:gi|the nao|nhu the nao|sao)\b.{{0,12}}\b(?:trong|moi|ca|hang|mot) ngay\b|'
                   r'\b(?:trong|moi|ca|hang|mot) ngay\b.{0,25}\ban(?: uong)? (?:nhung )?(?:gi|the nao|nhu the nao)\b')
_MEAL = re.compile(r'\b(?:bua|buoi|an) (sang|trua|toi|phu)\b.{0,20}\b(?:an gi|gi|mon nao|the nao|nhu the nao)\b|\b(sang|trua) (?:nay )?(?:nen |thi )?an gi\b|\bgoi y\b.{0,10}\bbua (sang|trua|toi|phu)\b')
_AVOIDS = re.compile(r'\bkieng (?:an )?(?:gi|nhung)\b|\bnen (?:kieng|tranh)\b|\bkhong (?:nen|duoc) an\b|\btranh (?:an )?(?:gi|nhung)\b|\bvi sao\b|\btai sao\b')
_WORKOUT = r'(?:tap|van dong|the duc|the thao|di bo)'
_SCHEDULE = re.compile(rf'\b(?:lich|ke hoach|bang|giao an|chuong trinh|thoi khoa bieu|thoi gian bieu)\b.{{0,25}}\b{_WORKOUT}\b|'
                       rf'\b{_WORKOUT}\b.{{0,20}}\b(?:7 ngay|bay ngay|trong tuan|ca tuan|tung ngay)\b|\btap (?:the duc |the thao )?(?:mon |bai )?(?:gi|nao)\b')
_MAY_WORK_OUT = re.compile(rf'\b{_WORKOUT}\b')
# Bỏ dấu thì "tối" và "tôi" thành một chữ, nên bữa tối phải nhận từ câu còn dấu.
_DINNER = re.compile(r'\btối (?:nay )?(?:nên |thì )?ăn gì\b')
_EATING = re.compile(r'\b(?:an uong|an gi|an nhu|an the|che do an|nen an|kieng)\b')
_NUMBER = {'mot': 1, 'hai': 2, 'ba': 3, 'bon': 4, 'nam': 5, 'sau': 6, 'bay': 7}
_DAYS = re.compile(r'\b(\d{1,2}|mot|hai|ba|bon|nam|sau|bay) (?:ngay|hom)\b')
_CHANGE = re.compile(r'\b(?:mon (?:nao )?khac|doi mon|thuc don khac|goi y khac|cai khac|khac di|lich khac)\b')

_KIDNEY = re.compile(r'\b(?:suy than|benh than|(?<!nguoi )than yeu|chay than|loc mau|suy gan|xo gan|bien chung than)\b')
_CHILD = re.compile(r'\b(?:con|chau|be)\b.{0,15}\b(\d{1,2}) tuoi\b')
_VEGETARIAN = re.compile(r'\b(?:an chay|chay truong|thuan chay|mon chay|do chay|thuc don chay)\b(?! bo)')
_VEGAN = re.compile(r'\bthuan chay\b')
_CANNOT = r'(?:di ung|khong (?:an|uong)(?: duoc)?|kieng|khong thich|tranh)\b(?: voi| cac loai| mon| do)?(?:\s+\w+){0,3}?\s+'
_INGREDIENTS = {'ca': r'(?:hai san|ca)\b(?! chua| phao| phe| ngay| dem| hai| nha)', 'haisan': r'(?:hai san|tom)\b', 'thit': r'thit\b', 'trung': r'trung\b(?! binh)', 'sua': r'sua\b(?! dau)',
                'daunanh': r'(?:dau nanh|dau phu|dau hu|sua dau nanh)\b'}
_INGREDIENT_NAMES = {'ca': 'cá', 'haisan': 'tôm cua', 'thit': 'thịt', 'trung': 'trứng', 'sua': 'sữa', 'daunanh': 'đậu nành'}
_LOW_RISK_DRUG = re.compile(r'\b(?:insulin|sulfonylurea|gliclazid\w*|glimepirid\w*|diamicron|amaryl|tiem)\b')

_KNEE = re.compile(r'\b(?:(?:dau|khop|sung|moi|thay|mo) (?:dau )?goi|khop|thoai hoa|goi (?:bi |toi |hay )?(?:dau|yeu|sung))\b')
_FOOT = re.compile(r'\b(?:te (?:ban )?(?:chan|bi)|te bi|ban chan|than kinh ngoai bien|mat cam giac)\b')
_STOP = re.compile(r'\b(?:loet|vet thuong|hoai tu|dau nguc|dau that nguc|nhoi mau|mach vanh|suy tim|benh tim|vong mac|xuat huyet|dot quy|tai bien|dau lung|thoat vi|chan thuong|gay xuong|moi mo)\b')
_AGE = re.compile(r'\b(\d{2}) tuoi\b')
_SOMEONE = re.compile(r'\b(?:toi|minh|em|con|chau|me|ma|bo|ba|ong|vo|chong|nguoi nha)\b')
_OLD = re.compile(r'\b(?:lon tuoi|cao tuoi|nguoi gia|ong toi|ong noi|ba noi|ong ngoai|ba ngoai)\b')


@functools.lru_cache
def data() -> dict:
    return json.loads((KNOWLEDGE / 'daily_plan.json').read_text(encoding='utf-8'))


def source_ids() -> set[str]:
    return {i for ids in data()['nguon'].values() for i in ids}


def _days(q: str) -> int:
    if m := _DAYS.search(q):
        n = int(m.group(1)) if m.group(1).isdigit() else _NUMBER[m.group(1)]
        return min(max(n, 1), 7)
    return 7 if re.search(r'\btuan\b', q) else 1


def excluded(q: str) -> set[str]:
    """Nhóm thực phẩm phải bỏ khỏi thực đơn, đọc từ câu đã bỏ dấu."""
    out = {'thit', 'ca', 'haisan'} if _VEGETARIAN.search(q) else set()
    if _VEGAN.search(q):
        out |= {'trung', 'sua'}
    return out | {tag for tag, words in _INGREDIENTS.items() if re.search(rf'\b{_CANNOT}{words}', q)}


def dishes(meal: str, without: set[str], count: int, offset: int = 0) -> list[str]:
    options = [d['mon'] for d in data()['thuc_don'][meal] if not without & set(d['co'])]
    return [options[(offset + i) % len(options)] for i in range(count)]


_CARE_PLAN = 'Đây là gợi ý chung. Lượng cơm và số bữa hợp với bạn còn tùy cân nặng và thuốc đang dùng, nên bạn đưa thực đơn này cho bác sĩ hoặc chuyên gia dinh dưỡng chỉnh lại.'
_DRINKS = 'Uống nước lọc hoặc trà không đường. Nêm nhạt, ít dầu. Tráng miệng thì ăn vài miếng ổi, táo hoặc cam, đừng ép lấy nước.'
_REGULAR = 'Bạn đang dùng thuốc có thể gây hạ đường huyết, nên ăn đúng giờ, không bỏ bữa, và hỏi bác sĩ có cần thêm bữa phụ không.'


def _refer_diet(q: str) -> str | None:
    if _KIDNEY.search(q):
        return ('Khi có bệnh thận hoặc bệnh gan thì không nên theo thực đơn chung cho người tiểu đường. Lượng đạm, muối và bữa phụ phải tính theo '
                'giai đoạn bệnh, ăn thừa hay ăn thiếu đều có hại.\n\nBạn đưa kết quả xét nghiệm gần nhất cho bác sĩ đang điều trị hoặc chuyên gia dinh dưỡng để '
                'có thực đơn riêng. Trong lúc chờ: ăn nhạt, tránh mì tôm, dưa muối, xúc xích và nội tạng, không uống nước ngọt, và đừng tự cắt hẳn thịt cá.')
    if PREGNANT.search(q):
        return ('Khi mang thai, thực đơn phải đủ chất cho cả mẹ và bé, nên không dùng thực đơn chung cho người tiểu đường và không tự ăn kiêng để giảm cân. '
                'Bạn hỏi bác sĩ sản khoa hoặc chuyên gia dinh dưỡng để có thực đơn riêng.\n\nTrong lúc chờ: chia đều tinh bột giữa các bữa, thêm rau, chọn đạm nạc và không uống nước ngọt.')
    if (m := _CHILD.search(q)) and int(m.group(1)) < 18:
        return ('Trẻ em đang lớn nên không dùng thực đơn của người lớn. Bạn đưa bé tới bác sĩ nhi hoặc chuyên gia dinh dưỡng để có thực đơn theo tuổi, cân nặng '
                'và thuốc của bé.\n\nTrong lúc chờ: cho bé ăn đủ ba bữa đúng giờ, nhiều rau, và thay nước ngọt, trà sữa bằng nước lọc.')
    return None


def menu(question: str, before: str = '', again: bool = False) -> KeyFact | None:
    q, known = _fold(question), _fold(f'{before} {question}')
    if text := _refer_diet(known):
        return KeyFact('thuc-don-rieng', text, tuple(data()['nguon']['than']), whole=True)
    without = excluded(known)
    offset = 4 if again else 0
    closing = '\n\n' + ' '.join([_DRINKS] + ([_REGULAR] if _LOW_RISK_DRUG.search(known) else []) + [_CARE_PLAN])
    skipped = '' if not without else (' Các món dưới đây là món chay.' if {'thit', 'ca', 'haisan'} <= without else
                                      f" Tôi đã bỏ các món có {', '.join(_INGREDIENT_NAMES[t] for t in _INGREDIENT_NAMES if t in without)}.")
    sources = tuple(data()['nguon']['thuc_don'])
    meal = _MEAL.search(q)
    if meal and not re.search(rf'\b{_PLAN_WORD}\b|\bngay\b', q):
        name = next(g for g in meal.groups() if g)
        if name == 'phu':
            return KeyFact('bua-phu', 'Không phải ai bị tiểu đường cũng cần bữa phụ. Đường huyết đang ổn thì ăn đủ ba bữa chính là được; bữa phụ dành cho người dùng insulin '
                           'hoặc thuốc dễ gây hạ đường huyết, ăn vào lúc hay bị hạ.\n\nNếu cần, bạn chọn dưa chuột, một cốc sữa không đường hoặc ít trái cây như ổi, táo. '
                           'Tránh bánh mì, khoai nướng và bánh kẹo. Hỏi bác sĩ xem bạn có cần bữa phụ không.', sources, whole=True)
        vi = {'sang': 'sáng', 'trua': 'trưa', 'toi': 'tối'}[name]
        rows = '\n'.join(f'- {d}' for d in dict.fromkeys(dishes(name, without, 4, offset)))
        return KeyFact('goi-y-bua', f'Bữa {vi} của người tiểu đường nên có nửa phần là rau, một phần tư đạm nạc và một phần tư tinh bột ít chế biến.{skipped} Bạn đổi qua lại các món này:\n\n'
                       f'{rows}{closing}', sources, whole=True)
    n = _days(q)
    columns = [dishes(m, without, n, offset) for m in ('sang', 'trua', 'toi')]
    lead = (f'Đây là thực đơn mẫu {n} ngày' if n > 1 else 'Đây là thực đơn mẫu cho một ngày') + ', mỗi bữa nửa phần là rau, một phần tư đạm nạc, một phần tư tinh bột.' + skipped
    if n == 1:
        table = [['Bữa', 'Gợi ý'], *[[label, column[0]] for label, column in zip(('Sáng', 'Trưa', 'Tối'), columns)]]
    else:
        table = [['Ngày', 'Sáng', 'Trưa', 'Tối'], *[[f'Ngày {i + 1}', *row] for i, row in enumerate(zip(*columns))]]
    return KeyFact('thuc-don-mau', f'{lead}\n\n{render_table(table)}{closing}', sources, whole=True)


# 5 ngày vận động × 30 phút = 150 phút; ba buổi kháng lực vào thứ Ba, Năm, Bảy nên không liền ngày; không nghỉ hai ngày liên tiếp.
def _week(walk: str, other: str, strength: str) -> list[list[str]]:
    return [['Ngày', 'Bài tập', 'Thời gian'],
            ['Thứ Hai', walk, '30 phút'], ['Thứ Ba', strength, '15–20 phút'], ['Thứ Tư', walk, '30 phút'],
            ['Thứ Năm', f'{other}, rồi {strength[0].lower()}{strength[1:]}', '30 phút và 15 phút'], ['Thứ Sáu', walk, '30 phút'],
            ['Thứ Bảy', f'{other}, rồi {strength[0].lower()}{strength[1:]}', '30 phút và 15 phút'], ['Chủ nhật', 'Nghỉ, đi lại nhẹ trong nhà', 'Tùy sức']]


def workout(question: str, before: str = '') -> KeyFact:
    known = _fold(f'{before} {question}')
    sources = tuple(data()['nguon']['lich_tap'])
    if _STOP.search(known) or PREGNANT.search(known):
        return KeyFact('lich-tap-rieng', 'Với tình trạng bạn kể, bạn hỏi bác sĩ trước khi tập. Có vết loét ở chân, bệnh tim, bệnh mắt do tiểu đường, đau lưng, chấn thương, mới mổ hoặc đang mang thai thì một số bài tập có thể gây hại, '
                       'nên tôi không đưa lịch chung.\n\nKhi đi khám, bạn hỏi ba điều: được tập bài nào, tập nặng tới mức nào, và dấu hiệu nào thì phải dừng. Trong lúc chờ, đừng ngồi yên quá lâu nếu bác sĩ không dặn '
                       'nằm nghỉ. Đau ngực, khó thở hoặc choáng khi gắng sức thì đi cấp cứu ngay.', sources, whole=True)
    if (m := _CHILD.search(known)) and int(m.group(1)) < 18:
        return KeyFact('lich-tap-rieng', 'Trẻ em không dùng lịch tập của người lớn. Bạn hỏi bác sĩ nhi đang điều trị để có lịch hợp với tuổi và thuốc của bé.\n\nTrong lúc chờ, cho bé chơi và vận động '
                       'nhẹ hằng ngày như đi bộ, đạp xe. Bé đang tiêm insulin thì đo đường huyết trước và sau khi chơi, luôn mang theo kẹo, và báo cho thầy cô biết dấu hiệu hạ đường huyết.', sources, whole=True)
    knee, foot = bool(_KNEE.search(known)), bool(_FOOT.search(known))
    ages = [int(a) for a in _AGE.findall(known)]
    old = bool(_OLD.search(known)) or any(a >= 65 for a in ages)
    walk, other, strength = 'Đi bộ nhanh', 'Đạp xe hoặc bơi', 'Tập kháng lực với dây thun hoặc tạ nhẹ'
    notes = []
    if knee:
        walk, other, strength = 'Đi bộ trong nước, hoặc đi bộ chậm trên đường phẳng', 'Bơi', 'Ngồi trên ghế kéo dây thun cho tay và vai'
        notes.append('Vì khớp gối đang đau, bạn tránh chạy, nhảy, leo cầu thang và ngồi xổm; gối đau hoặc sưng hơn sau khi tập thì dừng và đi khám.')
    if foot:
        walk = walk if knee else 'Đi bộ trên đường phẳng'
        notes.append('Chân bị tê thì mang giày vừa chân, không đi chân đất, xem bàn chân mỗi ngày; có vết xước hay phồng rộp thì nghỉ tập và đi khám. Bạn nên khám bàn chân trước khi bắt đầu.')
    if old:
        walk = walk if knee or foot else 'Đi bộ vừa sức'
        notes.append('Người lớn tuổi nên bắt đầu bằng 10 phút sau mỗi bữa ăn rồi tăng dần, và có người đi cùng trong những buổi đầu.')
    if _LOW_RISK_DRUG.search(known):
        notes.append('Bạn đang dùng thuốc có thể gây hạ đường huyết, nên đo đường huyết trước và sau khi tập, mang theo kẹo hoặc nước ngọt loại thường, và không tự chỉnh thuốc.')
    why = ' cho người đau khớp gối' if knee else ' cho người bị tê chân' if foot else ' cho người lớn tuổi' if old else ' cho người tiểu đường'
    text = f'Đây là lịch tập mẫu một tuần{why}: tổng 150 phút vận động và ba buổi tập sức mạnh xen kẽ.\n\n{render_table(_week(walk, other, strength))}\n\n'
    text += 'Lưu ý khi tập:\n\n' + '\n'.join(f'- {n}' for n in ['Bận thì chia 30 phút thành ba lần 10 phút sau bữa ăn.', *notes,
                      'Khoan tập khi đường huyết trên 14 mmol/L (khoảng 250 mg/dL) hoặc dưới 5,5 mmol/L (khoảng 100 mg/dL), hay khi đang đói hoặc mệt.',
                      'Có biến chứng ở mắt, tim hoặc bàn chân thì hỏi bác sĩ trước khi theo lịch này.'])
    return KeyFact('lich-tap-mau', text, sources, whole=True)


_ASKS_MAY = re.compile(r'\b(?:co nen|nen tap|duoc khong|co duoc|co sao|tap duoc|di bo duoc|co the tap|thi tap)\b')


def exercise_check(question: str, parsed: Measurements) -> KeyFact | None:
    """"Đường huyết 15 mmol/L có nên tập không?": so với mốc 14 và 5,5 mmol/L của Bộ Y tế, không để LLM trả lời."""
    q = _fold(question)
    glucose = parsed.low or parsed.after_meal or parsed.values.get('glucose')
    if glucose is None or not (_MAY_WORK_OUT.search(q) and _ASKS_MAY.search(q)):
        return None
    shown = f'{vn(glucose / 18)} mmol/L' if parsed.mmol else f'{vn(glucose, 0)} mg/dL'
    sources = tuple(data()['nguon']['tap_theo_chi_so'])
    if glucose / 18 > 14:
        text = (f'Đường huyết {shown} thì bạn khoan tập. Trên 14 mmol/L (khoảng 250 mg/dL), tập lúc này có thể làm đường huyết tăng thêm, nhất là khi cơ thể đang thiếu insulin.\n\n'
                'Bạn uống nước lọc, nghỉ ngơi rồi đo lại sau vài giờ. Nếu vẫn cao như vậy thì gọi bác sĩ trong ngày. Nôn, đau bụng, thở nhanh, hơi thở mùi trái cây hoặc lơ mơ thì đi cấp cứu ngay.')
    elif glucose < 70:
        text = (f'Đường huyết {shown} là đang hạ, bạn không tập. Bạn ăn hoặc uống ngay 15 g đường hấp thu nhanh, ví dụ 4 viên glucose hoặc khoảng 120 ml nước ngọt loại thường, '
                '15 phút sau đo lại; vẫn dưới 70 mg/dL thì lặp lại.\n\nHôm nay nghỉ tập. Bị hạ nhiều lần thì báo bác sĩ xem lại thuốc.')
    elif glucose / 18 < 5.5:
        text = (f'Đường huyết {shown} thì bạn khoan tập ngay. Dưới 5,5 mmol/L (khoảng 100 mg/dL), tập có thể làm đường huyết tụt, nhất là khi đang tiêm insulin hoặc uống thuốc dễ gây hạ đường huyết.\n\n'
                'Bạn ăn nhẹ một ít tinh bột, chờ rồi đo lại trước khi tập. Mang theo đồ ngọt, và dừng ngay nếu run tay, vã mồ hôi hoặc chóng mặt.')
    else:
        text = (f'Đường huyết {shown} thì bạn tập được, nếu không thấy đói hay mệt. Khoảng nên tập là từ 5,5 đến 14 mmol/L (khoảng 100 đến 250 mg/dL).\n\n'
                'Bạn bắt đầu bằng đi bộ nhẹ, uống đủ nước. Đang tiêm insulin hoặc uống thuốc dễ gây hạ đường huyết thì đo lại sau khi tập và mang theo đồ ngọt.')
    return KeyFact('tap-theo-chi-so', text, sources, verdict=True, whole=True)


def _asks_menu(q: str) -> bool:
    return bool(re.search(rf'\b{_PLAN_WORD}\b', q)) or bool(_MENU.search(q) or _MEAL.search(q)) and not _AVOIDS.search(q)


def find(question: str, asked: list[str], parsed: Measurements) -> KeyFact | None:
    """`asked`: các câu người dùng đã nói, để nhớ "tôi ăn chay", "tôi đau khớp gối" ở câu trước."""
    if check := exercise_check(question, parsed):
        return check
    # "Tiểu đường có gây đột quỵ không?" là câu hỏi chung, không phải người dùng bị đột quỵ.
    q, before = _fold(_DINNER.sub(' bữa tối nên ăn gì', question.lower())), '. '.join(a for a in asked if _SOMEONE.search(_fold(a)))
    if _SCHEDULE.search(q):
        return workout(question, before)
    if _asks_menu(q) or _KIDNEY.search(q) and _EATING.search(q):
        return menu(q, before)
    # Hỏi tiếp sau thực đơn hoặc lịch tập: "đổi món khác đi", "tôi ăn chay", "tôi bị đau gối".
    if asked and len(q.split()) <= 10 and (_CHANGE.search(q) or not question.rstrip().endswith('?')):
        last = _fold(asked[-1])
        if _asks_menu(last) and (_CHANGE.search(q) or excluded(q) or _DAYS.search(q) or _KIDNEY.search(q)):
            days = question if _DAYS.search(q) or re.search(r'\btuan\b', q) else f'{asked[-1]} {question}'
            return menu(days if _MENU.search(_fold(days)) else f'thực đơn {days}', before, again=bool(_CHANGE.search(q)))
        if _SCHEDULE.search(last) and (_KNEE.search(q) or _FOOT.search(q) or _STOP.search(q) or _LOW_RISK_DRUG.search(q)):
            return workout(question, before)
    return None

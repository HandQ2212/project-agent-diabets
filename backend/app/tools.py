"""Các tool tất định mà Planner Agent gọi trong luồng chat.

- `parse_measurements`: trích chỉ số người dùng nêu trong câu (tuổi, BMI, cân nặng, chiều cao, glucose, HbA1c,
  vòng eo, huyết áp) kèm đơn vị. LLM KHÔNG đọc số: mọi con số đưa vào mô hình đi qua bộ phân tích này.
- `calculator`: tính BMI, quy đổi glucose mg/dL <-> mmol/L (hệ số 18) và HbA1c % <-> mmol/mol (công thức IFCC),
  khớp các mốc trong kho tri thức (126 mg/dL ≈ 7,0 mmol/L; 6,5% ≈ 48 mmol/mol; 7% ≈ 53 mmol/mol).
- `prediction_inputs`: gom đầu vào của mô hình NHANES hoặc báo còn thiếu gì để hỏi lại.
- `level_of`: mức của các xét nghiệm đã biết, dùng để chọn chủ đề gợi ý.
Hàm thuần, kiểm thử không cần Neo4j/Ollama.
"""
import re
from dataclasses import dataclass, field, replace

from backend.app.diacritics import strip_diacritics

GLUCOSE_FACTOR = 18.0
# Miền hợp lệ (đơn vị chuẩn) — trùng miền của mô hình NHANES; ngoài miền thì bỏ, ghi chú cho người dùng.
BOUNDS = {
    'age': (18, 80, 'tuổi'), 'bmi': (10, 100, 'kg/m²'), 'weight': (20, 350, 'kg'), 'height': (100, 250, 'cm'),
    'glucose': (40, 500, 'mg/dL'), 'hba1c': (3, 20, '%'), 'waist': (30, 250, 'cm'),
    'sbp': (50, 300, 'mmHg'), 'dbp': (20, 200, 'mmHg'),
}
LABELS = {'age': 'tuổi', 'bmi': 'BMI', 'weight': 'cân nặng', 'height': 'chiều cao', 'glucose': 'đường huyết lúc đói',
          'hba1c': 'HbA1c', 'waist': 'vòng eo', 'sbp': 'huyết áp tâm thu', 'dbp': 'huyết áp tâm trương'}
LOW_SUGAR = 70
NUM = r'(\d+(?:[.,]\d+)?)'


def vn(x: float, digits: int = 1) -> str:
    """Số kiểu Việt Nam: dấu phẩy thập phân, bỏ ,0 thừa."""
    text = f'{x:.{digits}f}'.rstrip('0').rstrip('.') if digits else f'{x:.0f}'
    return text.replace('.', ',')


def _f(text: str) -> float:
    return float(text.replace(',', '.'))


@dataclass
class Measurements:
    values: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)       # chuyển đổi đơn vị, giá trị bị loại...
    glucose_fasting_stated: bool = False
    mmol: float | None = None                            # người dùng đưa đường huyết theo mmol/L: nhắc lại đúng đơn vị đó
    after_meal: float | None = None                      # đường huyết sau ăn (mg/dL): có mốc riêng, không vào mô hình
    low: float | None = None                             # đường huyết dưới 70 mg/dL, kể cả khi thấp hơn miền của mô hình

    def merged_into(self, memory: dict[str, float]) -> dict[str, float]:
        """Giá trị mới ghi đè bộ nhớ phiên; cân nặng/chiều cao mới làm BMI cũ (đã tính) mất hiệu lực."""
        old = dict(memory)
        if {'weight', 'height'} & self.values.keys() and 'bmi' not in self.values:
            old.pop('bmi', None)
        return {**old, **self.values}


# Lỗi gõ và chữ tắt hay gặp trong câu hỏi, sửa trên bản đã bỏ dấu. Chỉ sửa từ khoá mà code cần đọc, không sửa cả câu.
_TYPOS = [(re.compile(p), r) for p, r in (
    (r'\bhu(et|yt|eyt|yett)\b', 'huyet'), (r'\bdu(og|on|onh|oong|ongg)\b(?= (huyet|mau))', 'duong'),
    (r'\bt(ieu|iu|ie) (duon|duog|duongg|dg)\b', 'tieu duong'), (r'\b(dtd|dai duong)\b', 'dai thao duong'),
    (r'\bdh\b(?=\s*(luc|doi|sau|\d))', 'duong huyet'), (r'\bhb ?a1 ?c\b|\ba1c\b', 'hba1c'),
    (r'\b(ko|k|hok|hong)\b', 'khong'), (r'\b(dc|dk)\b', 'duoc'), (r'\bbn\b', 'bao nhieu'), (r'\b(ck|chog)\b', 'chong'), (r'\bvk\b', 'vo'),
)]


def _fold(text: str) -> str:
    folded = ' '.join(strip_diacritics(text.lower()).replace('\u00b2', '2').split())
    for pattern, right in _TYPOS:
        folded = pattern.sub(right, folded)
    return folded


# Con số đứng sau chữ "đường huyết" nhưng là số giờ, số lần, típ bệnh: "sau ăn 2 giờ bình thường là bao nhiêu?" từng bị đọc
# thành 2 mmol/L rồi báo hạ đường huyết.
_COUNTED = re.compile(r'\s*(gio|tieng|h|phut|ngay|tuan|thang|nam|lan|bua|tuoi|loai|cach|chi so|nguoi|buoc|muc|kg|cm|%)\b|\s*%')
_TYPE_WORD = re.compile(r'\b(tip|tuyp|type|typ)\s*$')
_AFTER_VALUE = re.compile(r'\s*($|[,.;?!)]|(co|thi|la|luc|sao|roi|met|nguy|bi|ma|va|a|ha|em|toi)\b)')


def _is_sugar(q: str, start: int, end: int, unit: str) -> bool:
    """Con số q[start:end] có phải giá trị đường huyết không. Số nguyên 1–3 không kèm đơn vị phần lớn là số đếm."""
    if unit:
        return True
    if _COUNTED.match(q, end) or _TYPE_WORD.search(q[:start]):
        return False
    return q[start:end] not in ('0', '1', '2', '3') or bool(_AFTER_VALUE.match(q, end))


def parse_measurements(text: str) -> Measurements:
    """Trích chỉ số từ câu tiếng Việt (có dấu hoặc không dấu)."""
    q = _fold(text)
    m = Measurements()
    raw: dict[str, float] = {}

    if hit := re.search(rf'hba1c\D{{0,12}}?{NUM}\s*(%|phan tram|mmol/mol)?', q):
        value, unit = _f(hit.group(1)), hit.group(2) or ''
        if unit == 'mmol/mol' or (not unit and value > 20):
            pct = value / 10.929 + 2.15
            m.notes.append(f'HbA1c {vn(value, 0)} mmol/mol ≈ {vn(pct)}% (công thức IFCC: % = mmol/mol ÷ 10,929 + 2,15)')
            value = pct
        raw['hba1c'] = value
    glucose_pat = rf'(duong huyet|glucose|duong mau)(\s*(luc|khi)?\s*(doi|nhin an|sang|bat ky|sau an))?\D{{0,12}}?{NUM}\s*(mg/dl|mg|mmol/l|mmol)?'
    if hit := re.search(glucose_pat, q):
        context, value, unit = (hit.group(4) or ''), _f(hit.group(5)), (hit.group(6) or '')
        end = hit.end(5)
        # "sau ăn 2 tiếng là 165": số đầu tiên là số giờ, không phải đường huyết. Đọc số kế tiếp, không có thì bỏ qua.
        if not _is_sugar(q, hit.start(5), end, unit):
            if not context and re.search(r'\bsau\b', q[hit.start():hit.start(5)]):
                context = 'sau an'
            later = re.compile(rf'\D{{0,25}}?{NUM}\s*(mg|mmol)?').match(q, end)
            if later and _is_sugar(q, later.start(1), later.end(1), later.group(2) or ''):
                value, unit = _f(later.group(1)), later.group(2) or ''
            else:
                hit = None
    if hit:
        # Ngữ cảnh có thể đứng SAU con số: "đường huyết 250 mg/dL sau bữa tối" (lỗi tìm ra ở tập held-out).
        after = q[hit.end():hit.end() + 30]
        if not context and re.search(r'sau (khi )?an|sau bua|bat ky|ngau nhien|sau \d+ ?(gio|h)\b', after):
            context = 'sau an'
        if context in ('bat ky', 'sau an'):
            m.notes.append('Mô hình dùng glucose LÚC ĐÓI; giá trị glucose bất kỳ/sau ăn không được đưa vào mô hình.')
            if context == 'sau an':
                m.after_meal = value * GLUCOSE_FACTOR if unit.startswith('mmol') or (not unit and value < 35) else value
        else:
            if unit.startswith('mmol') or (not unit and value < 35):
                mg = value * GLUCOSE_FACTOR
                m.mmol = value
                m.notes.append(f'Glucose {vn(value)} mmol/L × 18 ≈ {vn(mg, 0)} mg/dL')
                value = mg
            raw['glucose'] = value
            m.glucose_fasting_stated = context in ('doi', 'nhin an', 'sang')
            if not m.glucose_fasting_stated:
                m.notes.append('Câu hỏi không nói rõ glucose lúc đói; mô hình coi giá trị này là glucose lúc đói.')
    if hit := re.search(r'(\d{2,3})\s*tuoi|tuoi\D{0,6}(\d{2,3})', q):
        raw['age'] = float(hit.group(1) or hit.group(2))
    if hit := re.search(rf'bmi\D{{0,16}}?{NUM}', q):
        raw['bmi'] = _f(hit.group(1))
    if hit := re.search(rf'(?:can nang|nang|weight)\s*(?:la|khoang)?\s*{NUM}\s*(?:kg|ky|can)?|{NUM}\s*kg\b', q):
        raw['weight'] = _f(hit.group(1) or hit.group(2))
    if hit := re.search(r'(\d)\s*m\s*(\d{2})\b', q):                       # 1m65
        raw['height'] = float(hit.group(1)) * 100 + float(hit.group(2))
    elif hit := re.search(rf'(?:chieu cao|(?<!huyet )(?<!ap )(?<!mau )\bcao)\s*(?:la|khoang)?\s*{NUM}\s*(cm|m)?\b', q):
        h = _f(hit.group(1))
        raw['height'] = h * 100 if (hit.group(2) == 'm' or h < 3) else h
    if hit := re.search(rf'(?:vong eo|vong bung)\D{{0,8}}?{NUM}', q):
        raw['waist'] = _f(hit.group(1))
    if hit := re.search(r'huyet ap\D{0,10}?(\d{2,3})\s*/\s*(\d{2,3})', q):
        raw['sbp'], raw['dbp'] = float(hit.group(1)), float(hit.group(2))

    # "đo được 62" sau khi đã nhắc tới tiểu đường: máy đo tại nhà, không nói rõ lúc đói.
    if 'glucose' not in raw and m.after_meal is None and re.search(r'tieu duong|dai thao duong|duong huyet', q):
        if hit := re.search(rf'\bdo (?:duoc|ra|la|thay|bao)\s*(?:la|co|con)?\s*{NUM}(?!\s*(?:kg|cm|m\b|/|tuoi|%))', q):
            value = _f(hit.group(1))
            raw['glucose'] = value * GLUCOSE_FACTOR if value < 35 else value
    for sugar in (raw.get('glucose'), m.after_meal):
        if sugar is not None and 18 <= sugar < LOW_SUGAR:
            m.low = sugar
    if m.low is not None:
        raw.pop('glucose', None)      # đang hạ đường huyết thì không so với ngưỡng chẩn đoán, không đưa vào mô hình
    for key, value in raw.items():
        low, high, unit = BOUNDS[key]
        if low <= value <= high:
            m.values[key] = value
        else:
            m.notes.append(f'Bỏ qua {LABELS[key]} {vn(value)} {unit}: ngoài khoảng hợp lệ {vn(low)}–{vn(high)} {unit}.')
    return m


CONVERT_WORDS = ('doi sang', 'doi ra', 'quy doi', 'chuyen doi', 'doi don vi', 'bang bao nhieu', 'tuong duong', 'sang mmol', 'sang mg', 'la bao nhieu mmol',
                 'la bao nhieu mg', 'bao nhieu mmol', 'bao nhieu mg')


def calculator(question: str, values: dict[str, float]) -> tuple[dict[str, float], list[str]]:
    """Tính các giá trị dẫn xuất và quy đổi đơn vị. Trả về (giá trị bổ sung, các dòng kết quả có công thức)."""
    q = _fold(question)
    derived: dict[str, float] = {}
    lines: list[str] = []
    if 'bmi' not in values and 'weight' in values and 'height' in values:
        bmi = values['weight'] / (values['height'] / 100) ** 2
        derived['bmi'] = round(bmi, 1)
        lines.append(f"BMI = {vn(values['weight'])} kg ÷ ({vn(values['height'] / 100, 2)} m)² ≈ {vn(bmi)} kg/m²")
    if any(w in q for w in CONVERT_WORDS):
        for hit in re.finditer(rf'{NUM}\s*(mg/dl|mmol/l|mmol/mol|%)', q):
            value, unit = _f(hit.group(1)), hit.group(2)
            if unit == 'mg/dl':
                lines.append(f"{vn(value)} mg/dL ÷ 18 ≈ {f'{value / GLUCOSE_FACTOR:.1f}'.replace('.', ',')} mmol/L (glucose)")
            elif unit == 'mmol/l':
                lines.append(f'{vn(value)} mmol/L × 18 ≈ {vn(value * GLUCOSE_FACTOR, 0)} mg/dL (glucose)')
            elif unit == '%' and 3 <= value <= 20:
                lines.append(f'HbA1c {vn(value)}% ≈ ({vn(value)} − 2,15) × 10,929 ≈ {vn((value - 2.15) * 10.929, 0)} mmol/mol')
            elif unit == 'mmol/mol':
                lines.append(f'HbA1c {vn(value, 0)} mmol/mol ≈ {vn(value)} ÷ 10,929 + 2,15 ≈ {vn(value / 10.929 + 2.15)}%')
    return derived, lines


# Ngưỡng của đoạn kb2-duong-huyet-binh-thuong và kb2-beo-bung-chau-a trong kho tri thức.
BMI_CUTOFF = 23
LEVELS = {'glucose': ('mg/dL', 100, 126, 'khoảng 100–125 mg/dL', 'ngưỡng từ 126 mg/dL'),
          'hba1c': ('%', 5.7, 6.5, 'khoảng 5,7–6,4%', 'ngưỡng từ 6,5%')}
# Lời khuyên theo mức cao nhất tìm được. Con số lấy từ kb2-tien-dai-thao-duong, kb2-van-dong, kb2-ai-nen-sang-loc-bytvn.
NEXT = {
    'high': 'Đi khám sớm ở cơ sở y tế để xét nghiệm lại đường huyết lúc đói hoặc HbA1c. Mang theo kết quả đã có. Trong lúc chờ, bớt nước ngọt và '
            'đồ ngọt, đi bộ đều. Nếu khát nhiều, tiểu nhiều, sụt cân hoặc mệt lả thì đi khám ngay.',
    'high_both': 'Đi khám sớm ở cơ sở y tế, mang theo cả hai kết quả. Bác sĩ có thể cho làm thêm xét nghiệm thận, mắt, mỡ máu. Trong lúc chờ, bớt nước ngọt và '
            'đồ ngọt, đi bộ đều. Nếu khát nhiều, tiểu nhiều, sụt cân hoặc mệt lả thì đi khám ngay.',
    'mid': 'Tiền đái tháo đường chưa phải là bệnh đái tháo đường và có thể cải thiện được. Nếu thừa cân thì giảm 5–7% cân nặng, vận động ít nhất 150 phút mỗi tuần, bớt đồ ngọt. '
           'Kiểm tra lại ít nhất mỗi năm.',
    'normal': 'Giữ cân nặng, vận động đều. Kiểm tra lại trong vòng 1–3 năm, sớm hơn nếu có yếu tố nguy cơ.',
}
_PERSON = r'\b(toi|minh|em|e|anh|chi|chau|con|me|ma|bo|ba|ong|co|chu|bac|vo|chong|nguoi nha|ket qua|xet nghiem|do duoc)\b'
_NOT_A_READING = r'\b(duoi|tren|muc tieu|nguong|nghe noi)\b|\d\s*(-|–|den|toi)\s*\d'
PREGNANT = re.compile(r'\b(mang thai|co thai|thai ky|bau)\b')
_WHO = r'\b(toi|minh|em|e|anh|chi|chau|con|me|ma|bo|ba|ong|co|chu|bac|vo|chong)\b( (toi|minh|em|e|anh|chi))?'
# "tôi bị tiểu đường 5 năm rồi", "chồng em bị tiểu đường, ...": đã mắc bệnh thì mốc cần nói là mục tiêu, không phải ngưỡng chẩn đoán.
_KNOWN = re.compile(_WHO + r' (da |dang )?(bi|mac) (benh )?(tieu duong|dai thao duong)\b(?!.{0,8}\b(khong|chua|gi|ha|a)\b)'
                    r'|dang dieu tri|dang uong thuoc|da duoc chan doan|dang tiem')


# "Tôi 52 tuổi, đường huyết 118, mẹ tôi bị tiểu đường": người mắc bệnh là mẹ, số đo là của người hỏi.
_KIN = (r'\b(?:me|bo|ba|ong|vo|chong|bac|nguoi nha|(?:anh|chi|em) (?:trai|gai|ruot|ho|toi|minh)|con (?:trai|gai))'
        r'(?: (?:cua|noi|ngoai|ruot|vo|chong|toi|minh|em)\b)*')
_KIN_KNOWN = re.compile(_KIN + r' (?:da |dang |cung )*(?:(?:bi|mac) (?:benh )?(?:tieu duong|dai thao duong)|dieu tri|uong thuoc|duoc chan doan|tiem)\b')
_OWN_BODY = re.compile(r'\b\d{1,3} ?tuoi\b|\bcao (?:\d|1 ?m)|\bnang \d|\bbmi\b')
_OWN_WORDS = re.compile(r'\b(?:toi|minh|em) (?:(?:nam nay|hien|hien tai|thi|gio|cung|moi|vua|co) )*(?:\d{1,3} ?tuoi|cao \d|nang \d|bmi|hba1c|duong huyet|xet nghiem|di kham|(?:hay )?(?:khat|met))\b'
                        r'|\bcua (?:toi|minh|em)\b')


def _about_self(q: str) -> bool:
    """Người hỏi kể số đo, tuổi, triệu chứng của chính mình (câu đã bỏ dấu)."""
    kin = re.search(_KIN, q)
    return bool(_OWN_BODY.search(q[:kin.start()] if kin else q) or _OWN_WORDS.search(re.sub(_KIN, ' nguoi than ', q)))


def known_patient(question: str, also: str = '') -> bool:
    """Người được hỏi về đã mắc bệnh chưa. `also`: các câu khác trong phiên, để biết số đo là của người hỏi hay của người nhà."""
    q = _fold(question)
    if _KIN_KNOWN.search(q) and (_about_self(q) or also and _about_self(_fold(also))):
        q = _KIN_KNOWN.sub(' nguoi than ', q)
    return bool(_KNOWN.search(q)) and not re.search(r'\b(co phai|phai chang|lieu|so|lo) .{0,12}\b(bi|mac)\b', q)


@dataclass
class Reading:
    text: str                 # câu nói với người bệnh
    diagnostic: bool          # có chỉ số nào ở mức chẩn đoán
    count: int
    next: str = ''            # việc nên làm theo mức, đưa cho LLM diễn đạt lại
    complete: bool = False    # đã đủ ý, không cần LLM viết tiếp


def _sugar(value: float, m: Measurements) -> str:
    return f"{vn(value, 0)} mg/dL" + (f', tức {vn(m.mmol)} mmol/L' if m.mmol else '')


def _low_sugar(value: float, m: Measurements) -> Reading:
    """Hạ đường huyết: từng bước đều do code nói (kb2-ha-duong-huyet-15-15), không để LLM viết lại."""
    text = (f'{_sugar(value, m)} là hạ đường huyết, cần xử trí ngay. Nếu còn tỉnh và nuốt được: ăn hoặc uống 15–20 g đường, ví dụ '
            'khoảng 120 ml nước trái cây hoặc nước ngọt loại thường (không dùng loại ăn kiêng), hoặc 1 thìa canh đường hay mật ong. '
            'Chờ 15 phút rồi đo lại, vẫn dưới 70 mg/dL thì làm lại như vậy. Khi đã ổn thì ăn thêm bữa phụ có tinh bột.\n\n'
            'Nếu lơ mơ, co giật hoặc gọi không tỉnh: đừng cho ăn uống gì và gọi 115 ngay.')
    if value < 54:
        text += '\n\nMức dưới 54 mg/dL là thấp nhiều. Sau khi qua cơn, bạn cần báo bác sĩ điều trị để xem lại thuốc.'
    return Reading(text, False, 1, complete=True)


def _pregnancy_reading(value: float, m: Measurements) -> Reading:
    shown = f'Đường huyết lúc đói {_sugar(value, m)}'
    if value >= 92:
        return Reading(f'{shown} là cao khi đang mang thai. Mốc dùng cho thai kỳ thấp hơn người thường: từ 92 mg/dL lúc đói khi làm nghiệm pháp uống đường '
                       'đã là mức chẩn đoán đái tháo đường thai kỳ. Bạn nên báo bác sĩ khám thai sớm.', False, 1,
                       'Bác sĩ có thể cho làm nghiệm pháp uống 75 g glucose, thường ở tuần 24 đến 28. '
                       'Trong lúc chờ, bớt nước ngọt và đồ ngọt, đi bộ nhẹ sau bữa ăn nếu thai khỏe. Không tự ăn kiêng quá mức.')
    return Reading(f'{shown} thấp hơn mốc 92 mg/dL dùng cho thai kỳ.', False, 1,
                   'Vẫn làm nghiệm pháp uống 75 g glucose ở tuần 24 đến 28 theo lịch khám thai, vì một số đo lúc đói chưa đủ để loại trừ.')


def _after_meal_reading(value: float, known: bool) -> Reading:
    shown = f'Đường huyết sau ăn {vn(value, 0)} mg/dL'
    if known:
        above = value >= 180
        return Reading(f"{shown} {'cao hơn' if above else 'nằm trong'} mục tiêu thường đặt cho người đang điều trị (dưới 180 mg/dL ở thời điểm 1–2 giờ sau ăn).",
                       False, 1, 'Ghi lại các số đo kèm món đã ăn để bác sĩ xem. ' + ('Nếu nhiều ngày liền đều cao thì đi khám sớm, không tự chỉnh thuốc.' if above else ''))
    if value >= 200:
        return Reading(f'{shown} là cao. Từ 200 mg/dL trở lên mà kèm khát nhiều, tiểu nhiều hoặc sụt cân thì đã ở mức chẩn đoán đái tháo đường.', True, 1,
                       'Đi khám sớm để xét nghiệm đường huyết lúc đói hoặc HbA1c, vì số tự đo sau bữa ăn chưa đủ để kết luận.')
    if value >= 140:
        return Reading(f'{shown} cao hơn mốc tham khảo 140 mg/dL sau 2 giờ, nhưng số tự đo sau bữa ăn chưa đủ để xếp vào mức nào.', False, 1,
                       'Xét nghiệm đường huyết lúc đói hoặc HbA1c để biết rõ. Mốc 140 lấy từ nghiệm pháp uống 75 g glucose ở cơ sở y tế.')
    return Reading(f'{shown} thấp hơn mốc tham khảo 140 mg/dL sau 2 giờ.', False, 1,
                   'Muốn biết chắc thì xét nghiệm đường huyết lúc đói hoặc HbA1c, vì số đo sau ăn thay đổi theo bữa ăn.')


def _treatment_reading(m: Measurements) -> Reading | None:
    """Người đã mắc bệnh: so với mục tiêu điều trị thường dùng (kb2-muc-tieu-kiem-soat)."""
    parts, off = [], False
    if (g := m.values.get('glucose')) is not None:
        off = g > 130
        parts.append(f"đường huyết lúc đói {_sugar(g, m)} {'cao hơn' if off else 'thấp hơn' if g < 80 else 'nằm trong'} mục tiêu thường dùng 80–130 mg/dL")
    if (h := m.values.get('hba1c')) is not None:
        off = off or h >= 7
        parts.append(f"HbA1c {vn(h)}% {'chưa đạt' if h >= 7 else 'đạt'} mục tiêu thường dùng là dưới 7%")
    if not parts:
        return None
    text = ', '.join(parts) + '.'
    return Reading(text[0].upper() + text[1:], False, len(parts),
                   ('Dùng thuốc đúng như bác sĩ dặn, xem lại bữa ăn và vận động, ghi lại số đo. Nếu nhiều ngày liền vẫn cao thì đi khám sớm để bác sĩ chỉnh điều trị, '
                    'không tự tăng thuốc. ' if off else 'Giữ cách ăn, vận động và thuốc như đang làm, tái khám đúng hẹn. ')
                   + 'Mục tiêu của từng người có thể khác, người lớn tuổi thường được nới hơn.')


SYMPTOMS = (('khát nhiều', r'khat (nuoc|nhieu|suot|lien)|hay khat|uong (nuoc )?nhieu'),
            ('đi tiểu nhiều', r'(?<!benh )\b(di )?tieu (nhieu|dem|lien|\d|may)|day di tieu|di dai (nhieu|dem)'),
            ('sụt cân', r'\bsut (can|ky|kg|\d)|\bgay (di|rop|han|xuong)|nguoi (thi )?gay|\bom di\b'))
_WOUND = re.compile(r'\b(vet|cho) (xuoc|thuong|loet|tray|dut|phong)\b.*\b(chua|khong|lau|mai) (thay )?(lanh|khoi|kho|lien)|\b(loet|hoai tu) (ban )?chan')


def warning_signs(question: str) -> Reading | None:
    """Dấu hiệu phải đi khám sớm. Để code nói, vì LLM từng khuyên người khát nhiều, tiểu nhiều, sụt cân là "chờ 2 tuần"."""
    q = _fold(question)
    if re.search(r'trieu chung|dau hieu', q) or not re.search(_PERSON + r'|dao nay|gan day|bi (benh )?gi', q):
        return None
    if known_patient(question) and re.search(r'\b(nhin|mat)\b.{0,20}\b(mo|nhoe|loa|khong ro)\b', q):
        return Reading('Đã bị tiểu đường mà mắt nhìn mờ thì bạn nên đi khám mắt sớm. Đường huyết cao lâu ngày có thể làm tổn thương mạch máu nhỏ ở đáy mắt.', False, 1,
                       'Khám chuyên khoa mắt có soi đáy mắt, và báo bác sĩ đang điều trị tiểu đường. Phát hiện sớm thì giữ được thị lực tốt hơn. '
                       'Dù mắt hết mờ vẫn khám mắt định kỳ.')
    if _WOUND.search(q) and re.search(r'\bchan\b|tieu duong|dai thao duong', q):
        return Reading('Vết thương lâu lành là dấu hiệu bạn nên đi khám sớm, đừng tự theo dõi thêm.' +
                       (' Khi đã bị tiểu đường, vết thương nhỏ ở chân cũng dễ nhiễm trùng và loét.' if known_patient(question) else ''), False, 1,
                       'Đi khám trong những ngày tới. Đi ngay nếu vết thương sưng đỏ, chảy mủ, đổi màu da hoặc sốt. Trong lúc chờ: giữ vết thương sạch và khô, không ngâm chân, '
                       'không đi chân đất, không tự cắt lọc.')
    found = [name for name, pattern in SYMPTOMS if re.search(pattern, q)]
    if len(found) < 2:
        return None
    text = f"{', '.join(found[:-1])} và {found[-1]} là những dấu hiệu thường gặp khi đường huyết cao. "
    return Reading(text[0].upper() + text[1:] + 'Bạn nên đi xét nghiệm đường huyết sớm, đừng chờ xem có tự hết không.', False, len(found),
                   'Các dấu hiệu này cũng có thể do bệnh khác, xét nghiệm mới biết. Chỉ cần xét nghiệm đường huyết hoặc HbA1c ở cơ sở y tế gần nhà. '
                   'Trong lúc chờ: uống nước lọc, bớt nước ngọt. Nếu nôn, đau bụng, thở nhanh hoặc lơ mơ thì đi cấp cứu ngay.')


def read_levels(question: str, m: Measurements, before: str = '') -> Reading | None:
    """So số đo người dùng vừa đưa với đúng loại mốc bằng code, không để LLM tự xếp mức.

    Mang thai, đã mắc bệnh, sau ăn và hạ đường huyết đều có mốc riêng; còn lại dùng ngưỡng chẩn đoán.
    `before`: các câu người dùng nói trước đó, để "em bầu 26 tuần" ở câu trước vẫn có hiệu lực.
    Bỏ qua khi con số không phải kết quả đo ("dưới 6% là bình thường à?").
    """
    q = _fold(question)
    if re.search(_NOT_A_READING, q) or any(w in q for w in CONVERT_WORDS):
        return None
    if m.low is not None:
        return _low_sugar(m.low, m)
    if PREGNANT.search(f'{_fold(before)} {q}'):
        return _pregnancy_reading(m.values['glucose'], m) if 'glucose' in m.values else None
    known = known_patient(question, before) or known_patient(before, question)
    if m.after_meal is not None:
        return _after_meal_reading(m.after_meal, known)
    if known:
        return _treatment_reading(m)
    if not {'glucose', 'hba1c'} & m.values.keys() and not re.search(_PERSON, q):
        return None
    groups: dict[str, list[str]] = {}
    for key, (unit, low, high, mid_text, high_text) in LEVELS.items():
        if key not in m.values:
            continue
        value = m.values[key]
        name = 'HbA1c' if key == 'hba1c' else 'đường huyết lúc đói' if m.glucose_fasting_stated else 'đường huyết (nếu đo lúc đói)'
        shown = f'{name} ' + (f'{vn(value)}%' if key == 'hba1c' else _sugar(value, m))
        level = 'high' if value >= high else 'mid' if value >= low else 'normal'
        groups.setdefault(level, []).append(shown + {'high': f' ({high_text})', 'mid': f' ({mid_text})', 'normal': ''}[level])
    says = {'high': 'ở mức chẩn đoán đái tháo đường', 'mid': 'thuộc mức tiền đái tháo đường', 'normal': 'ở mức bình thường'}
    out = []
    for level in ('high', 'mid', 'normal'):
        if items := groups.get(level):
            line = f"{' và '.join(items)} {'đều ' if len(items) > 1 else ''}{says[level]}."
            out.append(line[0].upper() + line[1:])
    count = sum(map(len, groups.values()))
    if m.values.get('bmi', 0) >= BMI_CUTOFF:
        out.append(f"BMI {vn(m.values['bmi'])} thuộc nhóm thừa cân hoặc béo phì (từ 23 trở lên).")
        count += 1
    level = next((lv for lv in ('high', 'mid', 'normal') if lv in groups), '')
    advice = NEXT.get(level, '')
    if len(groups.get('high', [])) > 1:      # hai xét nghiệm khác nhau cùng đạt ngưỡng: đã đủ hai kết quả (kb2-chan-doan-ada)
        out.append('Hai xét nghiệm cùng ở mức này là dấu hiệu rõ, bạn cần đi khám sớm. Bác sĩ sẽ xem có phải xét nghiệm lại không rồi mới kết luận.')
        advice = NEXT['high_both']
    elif 'high' in groups and 'normal' in groups:
        out.append('Hai kết quả lệch nhau nên chưa thể tin riêng cái nào. Một lần đo chưa đủ để kết luận, bạn cần xét nghiệm lại để chắc chắn.')
    elif 'high' in groups:
        out.append('Một lần đo chưa đủ để kết luận, bạn cần xét nghiệm lại để chắc chắn.')
    elif 'mid' in groups:
        out.append('Một lần đo có thể lệch, nên xét nghiệm lại để xác nhận.')
    return Reading(' '.join(out), 'high' in groups, count, advice) if out else None


def fit_weight(reading: Reading, values: dict[str, float]) -> Reading:
    """Người chưa thừa cân thì không khuyên giảm cân (BMI có thể đến từ câu trước). LLM từng khuyên người BMI 22 giảm 5–7% cân nặng."""
    bmi = values.get('bmi') or calculator('', values)[0].get('bmi')
    if bmi is None or bmi >= BMI_CUTOFF or not re.search('thuộc mức tiền|ở mức chẩn đoán', reading.text):
        return reading
    return replace(reading, text=f'{reading.text} BMI {vn(bmi)} chưa tới mức thừa cân nên bạn không cần giảm cân.',
                   next=reading.next.replace('Nếu thừa cân thì giảm 5–7% cân nặng, vận động', 'Giữ cân nặng như hiện nay, vận động'))


_WHAT_NOW = re.compile(r'\b(phai|nen|can|gio) lam (gi|sao)\b|\blam (gi|sao) (bay gio|tiep|day|gio|duoc)\b|\bbat dau tu dau\b')


def recall_levels(question: str, values: dict[str, float], before: str) -> Reading | None:
    """"Vậy tôi phải làm gì?" sau khi đã đưa số đo ở câu trước: đọc lại mức từ bộ nhớ phiên thay vì trả lời chung chung."""
    known = {k: values[k] for k in LAB_TESTS if k in values}
    if not known or not _WHAT_NOW.search(_fold(question)):
        return None
    return read_levels(f'{question} (kết quả của tôi)', Measurements(values=known, glucose_fasting_stated=True), before)


def explain_conversion(question: str) -> str | None:
    """Câu chỉ hỏi đổi đơn vị đường huyết: trả lời trọn bằng code, kèm ý nghĩa của con số. None nếu còn hỏi thêm chuyện khác."""
    q = _fold(question)
    if not any(w in q for w in CONVERT_WORDS) or 'hba1c' in q or 'cholesterol' in q or 'ldl' in q or len(q.split()) > 25:
        return None
    hits = re.findall(rf'{NUM}\s*(mg/dl|mmol/l)', q)
    if len(hits) != 1:
        return None
    value = _f(hits[0][0]) * (GLUCOSE_FACTOR if hits[0][1] == 'mmol/l' else 1)
    if not 40 <= value <= 600:
        return None
    _, low, high, *_ = LEVELS['glucose']
    if value >= high:
        meaning = 'Nếu đo lúc đói thì con số này ở mức chẩn đoán đái tháo đường (từ 126 mg/dL, tức 7,0 mmol/L), bạn nên đi xét nghiệm lại ở cơ sở y tế.'
    elif value >= low:
        meaning = 'Nếu đo lúc đói thì con số này thuộc mức tiền đái tháo đường (100–125 mg/dL, tức 5,6–6,9 mmol/L).'
    else:
        meaning = 'Nếu đo lúc đói thì con số này ở mức bình thường (dưới 100 mg/dL, tức 5,6 mmol/L).'
    return meaning + ' Nếu đo sau ăn thì mốc khác, bạn cho tôi biết đo lúc nào nhé.'


def spoken(derived: dict[str, float], lines: list[str]) -> list[str]:
    """Kết quả phép tính nói thành câu; phép đổi đơn vị giữ nguyên công thức vì đó là điều người dùng hỏi."""
    out = []
    if 'bmi' in derived:
        group = ', thuộc nhóm thừa cân hoặc béo phì (từ 23 trở lên)' if derived['bmi'] >= BMI_CUTOFF else ''
        out.append(f"BMI của bạn là {vn(derived['bmi'])}{group}.")
    return out + [line.removesuffix(' (glucose)') + '.' for line in lines if not line.startswith('BMI =')]


MODEL_KEYS = {'age': 'RIDAGEYR', 'bmi': 'BMXBMI', 'glucose': 'LBXGLU', 'hba1c': 'LBXGH'}
LAB_TESTS = ('glucose', 'hba1c')


def prediction_inputs(values: dict[str, float]) -> tuple[dict[str, float] | None, list[str]]:
    """(đầu vào cho mô hình, danh sách còn thiếu). Cần tuổi, BMI và ít nhất một trong hai xét nghiệm."""
    missing = [LABELS[k] + (' (hoặc cân nặng và chiều cao)' if k == 'bmi' else '') for k in ('age', 'bmi') if k not in values]
    if not any(k in values for k in LAB_TESTS):
        missing.append('đường huyết lúc đói hoặc HbA1c')
    if missing:
        return None, missing
    return {MODEL_KEYS[k]: values[k] for k in MODEL_KEYS if k in values}, []


def level_of(values: dict[str, float]) -> str:
    """Mức cao nhất trong các xét nghiệm đã biết: 'high' (mức chẩn đoán), 'mid' (tiền đái tháo đường), 'normal', '' (chưa có)."""
    found = {('high' if values[k] >= LEVELS[k][2] else 'mid' if values[k] >= LEVELS[k][1] else 'normal') for k in LAB_TESTS if k in values}
    return next((lv for lv in ('high', 'mid', 'normal') if lv in found), '')

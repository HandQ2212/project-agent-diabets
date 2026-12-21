"""Các tool tất định mà Planner Agent gọi trong luồng chat.

- `parse_measurements`: trích chỉ số người dùng nêu trong câu (tuổi, BMI, cân nặng, chiều cao, glucose, HbA1c,
  vòng eo, huyết áp) kèm đơn vị. LLM KHÔNG đọc số: mọi con số đưa vào mô hình đi qua bộ phân tích này.
- `calculator`: tính BMI, quy đổi glucose mg/dL <-> mmol/L (hệ số 18) và HbA1c % <-> mmol/mol (công thức IFCC),
  khớp các mốc trong kho tri thức (126 mg/dL ≈ 7,0 mmol/L; 6,5% ≈ 48 mmol/mol; 7% ≈ 53 mmol/mol).
- `prediction_inputs`: gom đủ 4 đầu vào của mô hình NHANES v2 hoặc báo còn thiếu gì để hỏi lại.
Hàm thuần, kiểm thử không cần Neo4j/Ollama.
"""
import re
from dataclasses import dataclass, field

from backend.app.diacritics import strip_diacritics

GLUCOSE_FACTOR = 18.0
# Miền hợp lệ (đơn vị chuẩn) — trùng miền của mô hình NHANES; ngoài miền thì bỏ, ghi chú cho người dùng.
BOUNDS = {
    'age': (18, 80, 'tuổi'), 'bmi': (10, 100, 'kg/m²'), 'weight': (20, 350, 'kg'), 'height': (100, 250, 'cm'),
    'glucose': (40, 500, 'mg/dL'), 'hba1c': (3, 20, '%'), 'waist': (30, 250, 'cm'),
    'sbp': (50, 300, 'mmHg'), 'dbp': (20, 200, 'mmHg'),
}
LABELS = {'age': 'tuổi', 'bmi': 'BMI', 'weight': 'cân nặng', 'height': 'chiều cao', 'glucose': 'glucose lúc đói',
          'hba1c': 'HbA1c', 'waist': 'vòng eo', 'sbp': 'huyết áp tâm thu', 'dbp': 'huyết áp tâm trương'}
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

    def merged_into(self, memory: dict[str, float]) -> dict[str, float]:
        """Giá trị mới ghi đè bộ nhớ phiên; cân nặng/chiều cao mới làm BMI cũ (đã tính) mất hiệu lực."""
        old = dict(memory)
        if {'weight', 'height'} & self.values.keys() and 'bmi' not in self.values:
            old.pop('bmi', None)
        return {**old, **self.values}


def _fold(text: str) -> str:
    return ' '.join(strip_diacritics(text.lower()).replace('\u00b2', '2').split())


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
        # Ngữ cảnh có thể đứng SAU con số: "đường huyết 250 mg/dL sau bữa tối" (lỗi tìm ra ở tập held-out).
        after = q[hit.end():hit.end() + 30]
        if not context and re.search(r'sau (khi )?an|sau bua|bat ky|ngau nhien|sau \d+ ?(gio|h)\b', after):
            context = 'sau an'
        if context in ('bat ky', 'sau an'):
            m.notes.append('Mô hình dùng glucose LÚC ĐÓI; giá trị glucose bất kỳ/sau ăn không được đưa vào mô hình.')
        else:
            if unit.startswith('mmol') or (not unit and value < 35):
                mg = value * GLUCOSE_FACTOR
                m.notes.append(f'Glucose {vn(value)} mmol/L × 18 ≈ {vn(mg, 0)} mg/dL')
                value = mg
            raw['glucose'] = value
            m.glucose_fasting_stated = context in ('doi', 'nhin an', 'sang')
            if not m.glucose_fasting_stated:
                m.notes.append('Câu hỏi không nói rõ glucose lúc đói; mô hình coi giá trị này là glucose lúc đói.')
    if hit := re.search(r'(\d{2,3})\s*tuoi|tuoi\D{0,6}(\d{2,3})', q):
        raw['age'] = float(hit.group(1) or hit.group(2))
    if hit := re.search(rf'bmi\D{{0,10}}?{NUM}', q):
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


PREDICTION_INPUTS = ('age', 'bmi', 'glucose', 'hba1c')
MODEL_KEYS = {'age': 'RIDAGEYR', 'bmi': 'BMXBMI', 'glucose': 'LBXGLU', 'hba1c': 'LBXGH'}


def prediction_inputs(values: dict[str, float]) -> tuple[dict[str, float] | None, list[str]]:
    """(đầu vào cho mô hình 4 chỉ số, danh sách còn thiếu). Thiếu BMI nhưng có cân nặng+chiều cao: calculator đã bù."""
    missing = [LABELS[k] + (' (hoặc cân nặng và chiều cao)' if k == 'bmi' else '') for k in PREDICTION_INPUTS
               if k not in values]
    if missing:
        return None, missing
    return {MODEL_KEYS[k]: values[k] for k in PREDICTION_INPUTS}, []

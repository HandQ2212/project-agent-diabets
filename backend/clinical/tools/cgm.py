"""Chỉ số chuỗi đường huyết (mg/dL): CGM theo đồng thuận quốc tế (Battelino 2019), và xu hướng cho dữ liệu thưa.

Dữ liệu không đủ thì nói rõ `sufficient=False` — không giả vờ phân tích chính xác (02_ML_DL §B).
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import datetime, timezone

CGM_MIN_DAYS = 14
CGM_MIN_COVERAGE = 0.70
TREND_MIN_READINGS = 3
TREND_MIN_DAYS = 3


@dataclass(frozen=True)
class Reading:
    at: datetime
    mgdl: float


@dataclass(frozen=True)
class GlucoseMetrics:
    n: int
    span_days: float
    coverage: float | None    # None khi không biết chu kỳ đo (dữ liệu máy đo cá nhân)
    sufficient: bool
    mean: float
    sd: float
    cv: float                 # % ; mục tiêu ≤ 36
    gmi: float                # Glucose Management Indicator (%)
    tir: float                # % 70–180
    tbr_70: float             # % < 70 (gồm cả < 54)
    tbr_54: float             # % < 54
    tar_180: float            # % > 180 (gồm cả > 250)
    tar_250: float            # % > 250


def _pct(values: list[float], pred) -> float:
    return 100 * sum(1 for v in values if pred(v)) / len(values)


def glucose_metrics(readings: list[Reading], interval_minutes: float | None = None) -> GlucoseMetrics:
    """`interval_minutes`: chu kỳ ghi của CGM (5 hoặc 15). Có chu kỳ → tính độ phủ và tiêu chí đủ dữ liệu CGM."""
    if not readings:
        raise ValueError('Không có dữ liệu')
    rs = sorted(readings, key=lambda r: r.at)
    values = [r.mgdl for r in rs]
    span_minutes = (rs[-1].at - rs[0].at).total_seconds() / 60
    span_days = span_minutes / 1440
    coverage = None
    sufficient = False
    if interval_minutes:
        expected = span_minutes / interval_minutes + 1
        coverage = min(1.0, len(rs) / expected)
        sufficient = span_days >= CGM_MIN_DAYS - 1e-9 and coverage >= CGM_MIN_COVERAGE
    mean = statistics.fmean(values)
    sd = statistics.stdev(values) if len(values) > 1 else 0.0
    return GlucoseMetrics(
        n=len(rs), span_days=span_days, coverage=coverage, sufficient=sufficient, mean=mean, sd=sd,
        cv=100 * sd / mean, gmi=3.31 + 0.02392 * mean,
        tir=_pct(values, lambda v: 70 <= v <= 180), tbr_70=_pct(values, lambda v: v < 70),
        tbr_54=_pct(values, lambda v: v < 54), tar_180=_pct(values, lambda v: v > 180),
        tar_250=_pct(values, lambda v: v > 250),
    )


def daily_trend(readings: list[Reading]) -> float | None:
    """Độ dốc bình phương tối thiểu (mg/dL mỗi ngày). None khi < 3 lần đo hoặc trải < 3 ngày."""
    if len(readings) < TREND_MIN_READINGS:
        return None
    rs = sorted(readings, key=lambda r: r.at)
    t0 = rs[0].at
    xs = [(r.at - t0).total_seconds() / 86400 for r in rs]
    if xs[-1] < TREND_MIN_DAYS:
        return None
    ys = [r.mgdl for r in rs]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)


def window_exceedance(readings: list[Reading], start_hour: int, end_hour: int, threshold: float) -> tuple[int, int]:
    """Số ngày có lần đo trong khung giờ [start, end) vượt ngưỡng / số ngày có đo trong khung giờ đó.

    Dùng cho câu hỏi kiểu "đường huyết hay tăng sau bữa tối": trả về số liệu, không kết luận nguyên nhân.
    """
    days_measured: set = set()
    days_exceeded: set = set()
    for r in readings:
        if start_hour <= r.at.hour < end_hour:
            days_measured.add(r.at.date())
            if r.mgdl > threshold:
                days_exceeded.add(r.at.date())
    return len(days_exceeded), len(days_measured)


DATE_FORMATS = [
    '%Y-%m-%d %H:%M:%S',
    '%Y-%m-%dT%H:%M:%S',
    '%Y/%m/%d %H:%M:%S',
    '%d/%m/%Y %H:%M:%S',
    '%d-%m-%Y %H:%M:%S',
    '%m/%d/%Y %H:%M:%S',
    '%m/%d/%Y %I:%M:%S %p',
    '%m/%d/%Y %I:%M %p',
    '%d/%m/%Y %H:%M',
    '%d-%m-%Y %H:%M',
    '%Y-%m-%d %H:%M',
    '%Y/%m/%d %H:%M',
]


def _parse_timestamp(val: str | datetime) -> datetime | None:
    if isinstance(val, datetime):
        return val.astimezone(timezone.utc) if val.tzinfo else val.replace(tzinfo=timezone.utc)
    if not isinstance(val, str):
        return None
    s = val.strip()
    if not s:
        return None
    if 'T' in s and ('+' in s or s.endswith('Z')):
        try:
            return datetime.fromisoformat(s.replace('Z', '+00:00'))
        except Exception:
            pass
    for fmt in DATE_FORMATS:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    try:
        dt = datetime.fromisoformat(s)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def parse_cgm_file(data: bytes | str, filename: str = '') -> list[Reading]:
    """Phân tích dữ liệu CGM từ file CSV/TSV hoặc Excel (Freestyle Libre, Dexcom, CSV chuẩn).

    Trả về danh sách Reading(at, mgdl) được sắp xếp theo thời gian và đã chuẩn hóa đơn vị về mg/dL.
    """
    raw_rows: list[list] = []
    is_excel = filename.lower().endswith(('.xlsx', '.xls')) or (isinstance(data, bytes) and data.startswith((b'PK\x03\x04', b'\xd0\xcf\x11\xe0')))

    if is_excel and isinstance(data, bytes):
        import io
        if filename.lower().endswith('.xls') or data.startswith(b'\xd0\xcf\x11\xe0'):
            import xlrd
            book = xlrd.open_workbook(file_contents=data)
            sheet = book.sheet_by_index(0)
            for i in range(sheet.nrows):
                row = []
                for c in sheet.row(i):
                    if c.ctype == xlrd.XL_CELL_DATE:
                        row.append(xlrd.xldate_as_datetime(c.value, book.datemode))
                    else:
                        row.append(c.value)
                raw_rows.append(row)
        else:
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            ws = wb.active
            raw_rows = [list(r) for r in ws.iter_rows(values_only=True)]
    else:
        text = data.decode('utf-8-sig', errors='replace') if isinstance(data, bytes) else data
        import csv
        import io
        sniffer = csv.Sniffer()
        sample = text[:2048]
        try:
            dialect = sniffer.sniff(sample, delimiters=',;\t')
            delimiter = dialect.delimiter
        except Exception:
            delimiter = '\t' if '\t' in sample else (';' if sample.count(';') > sample.count(',') else ',')
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        raw_rows = [r for r in reader if r]

    if not raw_rows:
        return []

    # Tìm hàng tiêu đề (header)
    time_idx = -1
    glucose_idx = -1
    start_row = 0

    time_keywords = ('time', 'timestamp', 'date', 'thời gian', 'thoi gian', 'ngày', 'ngay', 'device timestamp')
    glucose_keywords = ('glucose', 'historic glucose', 'scan glucose', 'đường huyết', 'duong huyet', 'sensor glucose', 'value', 'mg/dl', 'mmol/l', 'gl')

    for row_idx, row in enumerate(raw_rows[:20]):
        row_str = [str(c).strip().lower() for c in row if c is not None]
        for c_idx, val in enumerate(row_str):
            if time_idx < 0 and any(k in val for k in time_keywords):
                time_idx = c_idx
            if glucose_idx < 0 and any(k in val for k in glucose_keywords):
                glucose_idx = c_idx
        if time_idx >= 0 and glucose_idx >= 0 and time_idx != glucose_idx:
            start_row = row_idx + 1
            break

    # Nếu không tìm thấy tên cột, thử đoán: cột 0 là ngày giờ, cột 1 là số
    if time_idx < 0 or glucose_idx < 0:
        time_idx, glucose_idx = 0, 1
        start_row = 0

    readings_dict: dict[datetime, float] = {}
    parsed_values: list[float] = []

    for row in raw_rows[start_row:]:
        if len(row) <= max(time_idx, glucose_idx):
            continue
        raw_t, raw_g = row[time_idx], row[glucose_idx]
        if raw_t is None or raw_g is None or raw_g == '':
            continue

        dt = _parse_timestamp(raw_t)
        if not dt:
            continue

        try:
            val = float(str(raw_g).replace(',', '.').strip())
        except (ValueError, TypeError):
            continue

        if val <= 0:
            continue

        parsed_values.append(val)
        readings_dict[dt] = val

    if not readings_dict:
        return []

    # Kiểm tra xem đơn vị có phải là mmol/L không (nếu max < 35 và mean < 25)
    mean_val = statistics.fmean(parsed_values)
    max_val = max(parsed_values)
    is_mmol = max_val < 35.0 and mean_val < 25.0

    result = []
    for dt, v in sorted(readings_dict.items()):
        mgdl = round(v * 18.016, 1) if is_mmol else round(v, 1)
        if 20 <= mgdl <= 600:
            result.append(Reading(at=dt, mgdl=mgdl))

    return result

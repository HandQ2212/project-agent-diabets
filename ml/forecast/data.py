"""Nạp bộ ShanghaiT1DM/T2DM (Zhao và cs., Scientific Data 2023; CC BY 4.0) và tạo cửa sổ dự báo.

- Dữ liệu thô: `data/raw/shanghai_cgm/extracted/Shanghai_T{1,2}DM/<bệnh nhân>_<kỳ>_<ngày>.xls[x]` (gitignore, không
  phân phối lại). Cột 0 = thời điểm, cột 1 = CGM (mg/dL), lấy mẫu 15 phút.
- Đọc bằng openpyxl/xlrd trực tiếp (pandas.read_excel lỗi segfault trên Python 3.15 khi chuyển cột thời gian).
- **Chia theo bệnh nhân** (mọi kỳ đo của một người đi cùng nhau), phân tầng theo típ.
- Một đoạn liên tục = các lần đo cách nhau đúng 15 phút; khoảng trống bất kỳ cắt đoạn (không nội suy, để không tạo dữ liệu
  giả). Cửa sổ không bao giờ vắt qua hai đoạn.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
RAW = REPO / 'data' / 'raw' / 'shanghai_cgm' / 'extracted'
STEP_MIN = 15


@dataclass
class Recording:
    patient: str            # '1002' — số bệnh nhân
    period: str             # '1002_1_20210521'
    dtype: str              # 'T1DM' | 'T2DM'
    times: list[datetime]
    cgm: np.ndarray         # mg/dL, NaN nếu thiếu


@dataclass
class Segment:
    patient: str
    dtype: str
    start: datetime
    cgm: np.ndarray         # liên tục, 15 phút một điểm


def _rows(path: Path) -> list[list]:
    if path.suffix == '.xlsx':
        import openpyxl
        ws = openpyxl.load_workbook(path, read_only=True, data_only=True).active
        return [list(r) for r in ws.iter_rows(values_only=True)]
    import xlrd
    book = xlrd.open_workbook(str(path))
    sheet = book.sheet_by_index(0)
    out = []
    for i in range(sheet.nrows):
        out.append([xlrd.xldate_as_datetime(c.value, book.datemode) if c.ctype == xlrd.XL_CELL_DATE else c.value
                    for c in sheet.row(i)])
    return out


def _num(v) -> float:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    try:
        return float(str(v).strip())
    except ValueError:
        return float('nan')


def load_recordings(root: Path = RAW) -> list[Recording]:
    if not root.exists():
        raise FileNotFoundError(f'Chưa có dữ liệu: {root}. Xem ml/forecast/README.md để tải (CC BY 4.0, figshare).')
    recs = []
    for dtype in ('T1DM', 'T2DM'):
        for path in sorted((root / f'Shanghai_{dtype}').glob('*.xls*')):
            rows = _rows(path)
            assert str(rows[0][0]).strip() == 'Date' and str(rows[0][1]).startswith('CGM'), path
            times, vals = [], []
            for r in rows[1:]:
                if isinstance(r[0], datetime):
                    times.append(r[0])
                    vals.append(_num(r[1]) if r[1] not in (None, '') else float('nan'))
            recs.append(Recording(path.stem.split('_')[0], path.stem, dtype, times, np.asarray(vals, dtype=float)))
    return recs


def segments(recs: list[Recording], min_len: int = 1) -> list[Segment]:
    """Cắt mỗi bản ghi thành các đoạn đúng 15 phút/điểm, không có giá trị thiếu."""
    out = []
    for r in recs:
        cur: list[int] = []
        for i in range(len(r.times) + 1):
            ok = i < len(r.times) and not np.isnan(r.cgm[i])
            joins = ok and cur and round((r.times[i] - r.times[cur[-1]]).total_seconds() / 60) == STEP_MIN
            if cur and not joins:
                if len(cur) >= min_len:
                    out.append(Segment(r.patient, r.dtype, r.times[cur[0]], r.cgm[cur].copy()))
                cur = []
            if ok:
                cur.append(i)
    return out


@dataclass
class Split:
    train: list[str]
    val: list[str]
    test: list[str]
    by_type: dict = field(default_factory=dict)


def split_patients(recs: list[Recording], seed: int = 42, val: float = 0.15, test: float = 0.15) -> Split:
    """Chia bệnh nhân, phân tầng theo típ. Mỗi người chỉ ở một tập."""
    rng = np.random.default_rng(seed)
    tr, va, te = [], [], []
    by_type = {}
    for dtype in ('T1DM', 'T2DM'):
        ids = sorted({r.patient for r in recs if r.dtype == dtype})
        by_type.update({p: dtype for p in ids})
        ids = list(rng.permutation(ids))
        n_te = max(1, round(len(ids) * test))
        n_va = max(1, round(len(ids) * val))
        te += ids[:n_te]
        va += ids[n_te:n_te + n_va]
        tr += ids[n_te + n_va:]
    assert not (set(tr) & set(va) or set(tr) & set(te) or set(va) & set(te)), 'rò rỉ bệnh nhân giữa các tập'
    return Split(sorted(tr), sorted(va), sorted(te), by_type)


@dataclass
class Windows:
    x: np.ndarray           # (n, history) mg/dL
    y: np.ndarray           # (n, horizon) mg/dL, bước 1..horizon
    patient: np.ndarray     # (n,)
    dtype: np.ndarray       # (n,)
    seg: np.ndarray         # (n,) chỉ số đoạn (để baseline cá nhân)


def make_windows(segs: list[Segment], patients: set[str], history: int, horizon: int, stride: int = 1) -> Windows:
    xs, ys, ps, ts, ss = [], [], [], [], []
    for k, s in enumerate(segs):
        if s.patient not in patients or len(s.cgm) < history + horizon:
            continue
        n = len(s.cgm) - history - horizon + 1
        idx = np.arange(0, n, stride)
        xs.append(np.stack([s.cgm[i:i + history] for i in idx]))
        ys.append(np.stack([s.cgm[i + history:i + history + horizon] for i in idx]))
        ps += [s.patient] * len(idx)
        ts += [s.dtype] * len(idx)
        ss += [k] * len(idx)
    if not xs:
        return Windows(np.zeros((0, history)), np.zeros((0, horizon)), np.array([]), np.array([]), np.array([]))
    return Windows(np.concatenate(xs), np.concatenate(ys), np.asarray(ps), np.asarray(ts), np.asarray(ss))

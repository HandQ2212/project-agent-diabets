"""Dữ liệu GIẢ LẬP cho demo và đánh giá phát hiện bất thường (Bước 9). Không phải dữ liệu người thật.

`simulate_series`: đường huyết tự đo (SMBG) 2–4 lần/ngày của người đái tháo đường típ 2:
- nền lúc đói ~ N(mức nền, 12) có xu hướng tuyến tính nhẹ; trước ăn gần lúc đói; sau ăn 2 giờ = nền + N(45, 20);
  trước khi ngủ = nền + N(20, 15); giờ đo dao động quanh giờ quen thuộc.
- tiêm bất thường có nhãn (để chấm điểm): `spike` lỗi máy/tay dính đường (×1,8–2,5), `unit_error` gõ 8,3 mmol/L thành "83"
  rồi lưu như mg/dL, `sick` 2–3 ngày ốm (+60–120), `hypo` hạ đường huyết đơn lẻ (45–65), `odd_hour` đo lúc 2–4 giờ sáng.
"""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone

from backend.clinical.monitoring import Reading
from backend.clinical.tools.units import MGDL_PER_MMOLL

SCHEDULE = [('fasting', 6.5), ('post_meal_2h', 13.5), ('pre_meal', 18.0), ('bedtime', 22.0)]
KINDS = ('spike', 'unit_error', 'sick', 'hypo', 'odd_hour')


def simulate_series(days: int = 60, seed: int = 0, n_anomalies: int = 6, base: float | None = None,
                    start: datetime | None = None) -> tuple[list[Reading], set[int], dict[int, str]]:
    """Trả (lần đo, id bất thường, loại bất thường theo id)."""
    rnd = random.Random(seed)
    base = base or rnd.uniform(110, 160)
    drift = rnd.uniform(-1.0, 1.0)                     # mg/dL / ngày
    start = start or datetime(2026, 9, 1, tzinfo=timezone.utc)
    out: list[Reading] = []
    for d in range(days):
        day_base = base + drift * d + rnd.gauss(0, 8)
        for timing, hour in SCHEDULE:
            if timing != 'fasting' and rnd.random() < 0.45:      # không phải ngày nào cũng đo đủ
                continue
            offset = {'fasting': 0, 'pre_meal': rnd.gauss(5, 10), 'post_meal_2h': rnd.gauss(45, 20),
                      'bedtime': rnd.gauss(20, 15)}[timing]
            v = max(60.0, day_base + offset + rnd.gauss(0, 12))
            at = start + timedelta(days=d, hours=hour + rnd.gauss(0, 0.6))
            out.append(Reading(len(out) + 1, round(v), timing, at))
    labels: dict[int, str] = {}
    picks = rnd.sample(range(5, len(out) - 5), k=min(n_anomalies, len(out) // 10))
    for i in picks:
        kind = rnd.choice(KINDS)
        r = out[i]
        if kind == 'spike':
            r.mgdl = round(min(600, r.mgdl * rnd.uniform(1.8, 2.5)))
        elif kind == 'unit_error':                       # 8,3 mmol/L gõ thành "83" rồi lưu như mg/dL
            r.mgdl = round(r.mgdl / MGDL_PER_MMOLL * 10)
        elif kind == 'sick':
            r.mgdl = round(r.mgdl + rnd.uniform(60, 120))
        elif kind == 'hypo':
            r.mgdl = round(rnd.uniform(45, 65))
        else:
            r.at = r.at.replace(hour=rnd.choice([2, 3, 4]))
        labels[r.id] = kind
    out.sort(key=lambda r: r.at)
    return out, set(labels), labels


def seed_demo_patient(store) -> str:
    """Tạo hồ sơ demo (giả lập) với 45 ngày đo, HbA1c, một thuốc. Trả id."""
    from backend.clinical.memory.store import MedicationIn, ObservationIn, Profile
    p = store.create_patient(Profile(display_name='Bệnh nhân demo (giả lập)', demo=True, diabetes_status='type2',
                                     status_source='self_reported', birth_year=1968, sex='male', pregnant=False))
    store.set_consent(p.id, 'store_health_data', True)
    store.set_consent(p.id, 'use_in_chat', True)
    end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    series, _, _ = simulate_series(days=45, seed=7, n_anomalies=4, base=150, start=end - timedelta(days=45))
    for r in series:
        store.add_observation(p.id, ObservationIn(type='blood_glucose', value=r.mgdl, unit='mg/dL', timing=r.timing,
                                                  source='demo', measured_at=r.at), actor='system')
    for months, v in ((5, 7.8), (2, 7.4)):
        store.add_observation(p.id, ObservationIn(type='hba1c', value=v, unit='%', source='lab',
                                                  measured_at=end - timedelta(days=30 * months)), actor='system')
    store.add_medication(p.id, MedicationIn(name='Metformin', note='theo đơn bác sĩ', started_on=date(2024, 3, 1)))
    return p.id


def simulate_cgm(end: datetime, hours: int = 24, seed: int = 0, scenario: str = 'stable') -> list[tuple[datetime, float]]:
    """CGM GIẢ LẬP 15 phút/điểm kết thúc ở `end` (chỉ để demo dự báo Bước 10, không dùng để đánh giá).

    Nền ~140 mg/dL + đáp ứng sau bữa (đỉnh ~60–90 phút) lúc 7h, 12h, 19h + nhiễu AR(1). `scenario='falling'`: 2 giờ cuối
    giảm dần về ~80 mg/dL (để thấy cảnh báo sắp hạ đường huyết)."""
    import math
    rnd = random.Random(seed)
    n = hours * 4
    start = end - timedelta(minutes=15 * (n - 1))
    base = rnd.uniform(125, 150)
    noise, out = 0.0, []
    for i in range(n):
        t = start + timedelta(minutes=15 * i)
        h = t.hour + t.minute / 60
        v = base
        for meal, size in ((7, 55), (12, 70), (19, 65)):
            dt = (h - meal) % 24
            if dt < 4:
                v += size * (dt / 1.25) * math.exp(1 - dt / 1.25)        # đỉnh ở 75 phút sau ăn
        noise = 0.8 * noise + rnd.gauss(0, 3)
        out.append([t, v + noise])
    if scenario == 'falling':
        k = 8                                                            # 2 giờ cuối
        top = out[-k - 1][1]
        for j in range(k):
            out[-k + j][1] = top + (80 - top) * (j + 1) / k + rnd.gauss(0, 1.5)
    return [(t, round(max(40.0, v), 1)) for t, v in out]

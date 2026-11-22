"""Nối hồ sơ (Patient Memory) với một lượt trò chuyện — chỉ khi người dùng đồng ý.

- `use_in_chat`: hồ sơ (trạng thái bệnh, tuổi, giới, thai kỳ) bổ sung cho dữ kiện trích từ hội thoại (hội thoại ưu tiên
  hơn — người dùng vừa nói là mới nhất) và Data Agent đọc lịch sử đo → không hỏi lại điều hồ sơ đã có.
- `store_health_data`: chỉ số đường huyết có đơn vị rõ trong tin nhắn hiện tại và kết quả mô hình nguy cơ được lưu;
  mọi lượt ghi audit (ý định, hành động, mức khẩn cấp).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from backend.clinical.extract.parser import Facts
from backend.clinical.memory.store import ConsentRequired, NotFound, ObservationIn, Patient, get_store


def linked_patient(patient_id: str | None) -> Patient | None:
    if not patient_id:
        return None
    store = get_store()
    try:
        if not store.consents(patient_id).get('use_in_chat'):
            return None
        return store.get_patient(patient_id)
    except NotFound:
        return None


def merge_profile(facts: Facts, patient: Patient) -> list[str]:
    """Điền chỗ trống của dữ kiện hội thoại bằng hồ sơ. Trả các dòng trace."""
    used = []
    if facts.diabetes_status == 'unknown' and patient.diabetes_status != 'unknown':
        facts.diabetes_status = patient.diabetes_status
        facts.status_source = patient.status_source or 'self_reported'
        used.append(f'trạng thái {patient.diabetes_status}')
    if facts.age is None and patient.birth_year:
        facts.age = float(date.today().year - patient.birth_year)
        used.append(f'tuổi {facts.age:g}')
    if facts.sex is None and patient.sex:
        facts.sex = patient.sex
        used.append(f'giới {patient.sex}')
    if facts.pregnant is None and patient.pregnant is not None:
        facts.pregnant = patient.pregnant
    return [f'Hồ sơ (đã đồng ý): dùng {", ".join(used)}'] if used else []


def history_summary(patient_id: str, days: int = 14) -> str:
    """Data Agent: tóm tắt các lần đo đã lưu trong `days` ngày gần nhất (số liệu của chính người dùng)."""
    from backend.clinical.monitoring import Reading, describe
    store = get_store()
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = [o for o in store.observations(patient_id, 'blood_glucose') if o.measured_at >= since]
    if not rows:
        return ''
    rep = describe([Reading(o.id, o.value, o.timing, o.measured_at) for o in rows])
    parts = [f'Hồ sơ: {rep.n} lần đo đường huyết trong {days} ngày gần nhất, trung bình {rep.mean:.0f} mg/dL',
             f'{rep.ranges.get("in_range", 0) * 100:.0f}% lần đo trong khoảng 70–180 mg/dL',
             f'{(rep.ranges.get("low", 0) + rep.ranges.get("very_low", 0)) * 100:.0f}% dưới 70 mg/dL']
    fasting = rep.by_timing.get('fasting')
    if fasting:
        parts.append(f'lúc đói trung bình {fasting["mean"]:.0f} mg/dL ({fasting["n"]} lần)')
    text = '; '.join(parts) + '.'
    if rep.patterns:
        text += ' ' + ' '.join(rep.patterns)
    hba1c = store.observations(patient_id, 'hba1c')
    if hba1c:
        text += f' HbA1c gần nhất {hba1c[-1].value:g}% ({hba1c[-1].measured_at:%m/%Y}).'
    return text


def save_turn(patient_id: str, facts: Facts, n_current: int, clinical, trace: list[str]) -> None:
    store = get_store()
    try:
        consents = store.consents(patient_id)
    except NotFound:
        return
    store.audit(patient_id, 'assistant', 'chat_turn',
                {'intent': clinical.intent, 'next_action': clinical.next_action, 'triage': clinical.triage.level,
                 'evidence': len(clinical.evidence), 'verified': clinical.safety_verified})
    if not consents.get('store_health_data'):
        return
    saved = 0
    now = datetime.now(timezone.utc)
    current = list(zip(facts.glucose, facts.timings))[len(facts.glucose) - n_current:] if n_current else []
    for g, timing in current:
        if g.hypothetical or g.certainty not in ('stated', 'certain'):
            continue
        try:
            store.add_observation(patient_id, ObservationIn(type='blood_glucose', value=g.mgdl[0], unit='mg/dL',
                                                            timing=timing, source='user_message', measured_at=now),
                                  actor='assistant')
            saved += 1
        except (ConsentRequired, ValueError):
            pass
    if not current and facts.last_glucose and facts.last_glucose[1] != 'unknown':
        # Lượt này chỉ trả lời thời điểm đo ("Đo lúc đói") → cập nhật lần đo đã lưu từ chat ở lượt trước.
        g, timing = facts.last_glucose
        recent = [o for o in store.observations(patient_id, 'blood_glucose')
                  if o.source == 'user_message' and o.timing == 'unknown' and abs(o.value - g.mgdl[0]) < 0.5
                  and now - o.measured_at < timedelta(hours=6)]
        if recent:
            store.update_timing(patient_id, recent[-1].id, timing)
            trace.append(f'Cập nhật thời điểm đo của chỉ số đã lưu: {timing}')
    for p in clinical.predictions:
        store.add_prediction(patient_id, p)
    if saved or clinical.predictions:
        trace.append(f'Đã lưu vào hồ sơ: {saved} chỉ số, {len(clinical.predictions)} kết quả mô hình (có đồng ý)')

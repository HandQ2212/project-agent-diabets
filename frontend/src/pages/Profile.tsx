import { useCallback, useEffect, useState, type FormEvent } from 'react';
import {
  STATUS_LABEL, api, apiMessage, getPatientId, setPatientId,
  type Consents, type Medication, type Patient, type Profile as ProfileT, type Status,
} from '../patient';

function NoPatient({ onReady }: { onReady: (id: string) => void }) {
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<string>) => {
    setBusy(true); setError('');
    try { onReady(await fn()); } catch (e) { setError(apiMessage(e)); } finally { setBusy(false); }
  };
  const create = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim()) run(async () => (await api.create({ display_name: name.trim(), demo: true, diabetes_status: 'unknown' })).id);
  };
  return (
    <div className="grid two">
      <form className="card stack" onSubmit={create}>
        <h2>Tạo hồ sơ mới</h2>
        <p>Chỉ dùng dữ liệu thử nghiệm. Hồ sơ gắn với trình duyệt này, không cần đăng nhập.</p>
        <label className="field">Tên hiển thị
          <input value={name} maxLength={60} onChange={e => setName(e.target.value)} placeholder="Ví dụ: Hồ sơ thử của tôi" />
        </label>
        <button className="primary" disabled={busy || !name.trim()}>Tạo hồ sơ</button>
      </form>
      <div className="card stack">
        <h2>Dùng hồ sơ demo</h2>
        <p>Hồ sơ giả lập có sẵn 45 ngày đo đường huyết, 2 lần HbA1c và một thuốc — để xem trang Theo dõi hoạt động thế nào.</p>
        <button className="ghost" disabled={busy} onClick={() => run(async () => (await api.demo()).id)}>Tạo hồ sơ demo (giả lập)</button>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
    </div>
  );
}

const STATUSES = Object.keys(STATUS_LABEL) as Status[];

export function Profile() {
  const [id, setId] = useState<string | null>(getPatientId);
  const [patient, setPatient] = useState<Patient | null>(null);
  const [consents, setConsents] = useState<Consents | null>(null);
  const [meds, setMeds] = useState<Medication[]>([]);
  const [form, setForm] = useState<ProfileT | null>(null);
  const [med, setMed] = useState({ name: '', note: '' });
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(async (pid: string) => {
    try {
      const r = await api.get(pid);
      setPatient(r.patient); setConsents(r.consents); setForm(r.patient);
      setMeds(await api.medications(pid));
    } catch (e) {
      setError(apiMessage(e));
      if ((e as { status?: number }).status === 404) { setPatientId(null); setId(null); }
    }
  }, []);
  useEffect(() => { if (id) load(id); }, [id, load]);

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    setError(''); setMsg('');
    try { await fn(); setMsg(ok); if (id) await load(id); } catch (e) { setError(apiMessage(e)); }
  };

  if (!id) {
    return (
      <section className="page">
        <p className="eyebrow">Patient Memory</p>
        <h1>Hồ sơ sức khỏe</h1>
        <p className="lead">Trợ lý chỉ lưu và dùng dữ liệu khi bạn đồng ý. Mỗi chỉ số ghi rõ nguồn và mức xác minh.</p>
        <NoPatient onReady={pid => { setPatientId(pid); setId(pid); }} />
      </section>
    );
  }
  if (!patient || !form || !consents) return <section className="page"><p className="muted">{error || 'Đang tải…'}</p></section>;

  const save = (e: FormEvent) => { e.preventDefault(); act(() => api.update(id, form), 'Đã lưu hồ sơ.'); };
  const set = <K extends keyof ProfileT>(k: K, v: ProfileT[K]) => setForm({ ...form, [k]: v });

  return (
    <section className="page">
      <p className="eyebrow">Patient Memory{patient.demo && ' · dữ liệu thử nghiệm'}</p>
      <h1>{patient.display_name}</h1>

      <div className="card stack">
        <h2>Đồng ý sử dụng dữ liệu</h2>
        <label className="check">
          <input type="checkbox" checked={consents.store_health_data}
            onChange={e => act(() => api.consent(id, 'store_health_data', e.target.checked), 'Đã cập nhật đồng ý.')} />
          <span>Lưu chỉ số sức khỏe (đường huyết, HbA1c, thuốc) và kết quả ước tính nguy cơ vào hồ sơ.</span>
        </label>
        <label className="check">
          <input type="checkbox" checked={consents.use_in_chat}
            onChange={e => act(() => api.consent(id, 'use_in_chat', e.target.checked), 'Đã cập nhật đồng ý.')} />
          <span>Cho trợ lý dùng hồ sơ khi trò chuyện (không phải hỏi lại tuổi, trạng thái bệnh; đọc lịch sử đo).</span>
        </label>
        <p className="small">Rút đồng ý bất cứ lúc nào: dữ liệu mới sẽ không được lưu hay dùng nữa.</p>
      </div>

      <form className="card stack" onSubmit={save}>
        <h2>Thông tin nền</h2>
        <div className="form-row">
          <label className="field">Trạng thái đái tháo đường
            <select value={form.diabetes_status} onChange={e => set('diabetes_status', e.target.value as Status)}>
              {STATUSES.map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
            </select>
          </label>
          <label className="field">Nguồn
            <select value={form.status_source ?? ''} onChange={e => set('status_source', (e.target.value || null) as ProfileT['status_source'])}>
              <option value="">—</option>
              <option value="self_reported">Tự khai</option>
              <option value="confirmed">Bác sĩ đã xác nhận</option>
            </select>
          </label>
          <label className="field">Năm sinh
            <input type="number" min={1900} max={2026} value={form.birth_year ?? ''}
              onChange={e => set('birth_year', e.target.value ? Number(e.target.value) : null)} />
          </label>
          <label className="field">Giới tính
            <select value={form.sex ?? ''} onChange={e => set('sex', (e.target.value || null) as ProfileT['sex'])}>
              <option value="">—</option><option value="male">Nam</option><option value="female">Nữ</option>
            </select>
          </label>
        </div>
        <label className="check">
          <input type="checkbox" checked={!!form.pregnant} onChange={e => set('pregnant', e.target.checked)} />
          <span>Đang mang thai</span>
        </label>
        <div><button className="primary">Lưu hồ sơ</button></div>
      </form>

      <div className="card stack">
        <h2>Thuốc đang dùng</h2>
        <p className="small">Ghi lại để mang theo khi khám. Trợ lý không gợi ý hay thay đổi liều thuốc.</p>
        {meds.length > 0 && <ul>{meds.map(m => <li key={m.id}><strong>{m.name}</strong>{m.note && ` — ${m.note}`}</li>)}</ul>}
        <form className="form-row" onSubmit={e => { e.preventDefault(); if (med.name.trim()) act(async () => { await api.addMedication(id, med); setMed({ name: '', note: '' }); }, 'Đã thêm thuốc.'); }}>
          <label className="field">Tên thuốc<input value={med.name} maxLength={80} onChange={e => setMed({ ...med, name: e.target.value })} /></label>
          <label className="field">Ghi chú<input value={med.note} maxLength={200} placeholder="vd. theo đơn bác sĩ" onChange={e => setMed({ ...med, note: e.target.value })} /></label>
          <button className="ghost" disabled={!med.name.trim()}>Thêm</button>
        </form>
      </div>

      <div className="card stack">
        <h2>Dữ liệu của bạn</h2>
        <div className="row">
          <button className="ghost" onClick={async () => {
            try {
              const data = await api.exportAll(id);
              const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
              const a = document.createElement('a'); a.href = url; a.download = 'ho-so-dcis.json'; a.click(); URL.revokeObjectURL(url);
            } catch (e) { setError(apiMessage(e)); }
          }}>Xuất toàn bộ dữ liệu (JSON)</button>
          <button className="danger" onClick={() => {
            if (confirm('Xóa vĩnh viễn hồ sơ và mọi dữ liệu? Không thể hoàn tác.')) {
              act(async () => { await api.remove(id); setPatientId(null); setId(null); setPatient(null); }, 'Đã xóa hồ sơ.');
            }
          }}>Xóa hồ sơ</button>
          <button className="link" onClick={() => { setPatientId(null); setId(null); setPatient(null); }}>Dùng hồ sơ khác</button>
        </div>
      </div>
      <p aria-live="polite" className={error ? 'form-error' : 'muted small'}>{error || msg}</p>
    </section>
  );
}

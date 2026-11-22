import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { TIMING_LABEL, api, apiMessage, band, getPatientId, type Monitoring, type Timing } from '../patient';

const BAND_LABEL: Record<string, string> = {
  very_low: 'Dưới 54', low: '54–69', in_range: '70–180', high: '181–250', very_high: 'Trên 250',
};
const fmtDate = (s: string) => new Date(s).toLocaleString('vi-VN', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
const pct = (x = 0) => `${Math.round(x * 100)}%`;

/** Biểu đồ điểm theo thời gian, dải mục tiêu 70–180 mg/dL; điểm bất thường (Isolation Forest) có viền. */
function Chart({ data }: { data: Monitoring }) {
  const pts = data.readings;
  if (pts.length < 2) return <p className="muted small">Cần ít nhất 2 lần đo để vẽ biểu đồ.</p>;
  const W = 720, H = 240, P = 32;
  const t0 = new Date(pts[0].at).getTime(), t1 = new Date(pts[pts.length - 1].at).getTime() || t0 + 1;
  const maxV = Math.max(300, ...pts.map(p => p.mgdl));
  const x = (t: string) => P + ((new Date(t).getTime() - t0) / Math.max(1, t1 - t0)) * (W - 2 * P);
  const y = (v: number) => H - P - (v / maxV) * (H - 2 * P);
  const odd = new Set(data.report.anomalies.map(a => a.id));
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img"
      aria-label={`Biểu đồ ${pts.length} lần đo đường huyết, dải mục tiêu 70 đến 180 mg/dL`}>
      <rect x={P} y={y(180)} width={W - 2 * P} height={y(70) - y(180)} className="target" />
      {[70, 180, 250].map(v => (
        <g key={v}><line x1={P} x2={W - P} y1={y(v)} y2={y(v)} className="gridline" />
          <text x={4} y={y(v) + 4} className="axis">{v}</text></g>
      ))}
      {pts.map(p => (
        <circle key={p.id} cx={x(p.at)} cy={y(p.mgdl)} r={odd.has(p.id) ? 5 : 3}
          className={`pt ${band(p.mgdl)}${odd.has(p.id) ? ' odd' : ''}`}>
          <title>{`${fmtDate(p.at)} · ${TIMING_LABEL[p.timing]} · ${Math.round(p.mgdl)} mg/dL${odd.has(p.id) ? ' · khác thói quen' : ''}`}</title>
        </circle>
      ))}
    </svg>
  );
}

export function Tracking() {
  const [id] = useState<string | null>(getPatientId);
  const [data, setData] = useState<Monitoring | null>(null);
  const [error, setError] = useState('');
  const [form, setForm] = useState({ value: '', unit: 'mg/dL', timing: 'fasting' as Timing, at: '' });

  const load = useCallback(async () => {
    if (!id) return;
    try { setData(await api.monitoring(id)); setError(''); } catch (e) { setError(apiMessage(e)); }
  }, [id]);
  useEffect(() => { load(); }, [load]);

  if (!id) {
    return (
      <section className="page">
        <p className="eyebrow">Theo dõi</p><h1>Theo dõi đường huyết</h1>
        <p className="lead">Chưa có hồ sơ. Tạo hồ sơ (hoặc hồ sơ demo giả lập) ở trang <a href="#/profile">Hồ sơ</a> trước.</p>
      </section>
    );
  }

  const add = async (e: FormEvent) => {
    e.preventDefault();
    const value = Number(form.value.replace(',', '.'));
    if (!value) return;
    try {
      await api.addObservation(id, {
        type: 'blood_glucose', value, unit: form.unit, timing: form.timing, source: 'manual',
        measured_at: form.at ? new Date(form.at).toISOString() : new Date().toISOString(),
      });
      setForm({ ...form, value: '' });
      await load();
    } catch (err) { setError(apiMessage(err)); }
  };

  const rep = data?.report;
  return (
    <section className="page">
      <p className="eyebrow">Theo dõi</p>
      <h1>Theo dõi đường huyết</h1>

      <form className="card form-row" onSubmit={add}>
        <label className="field">Chỉ số
          <input inputMode="decimal" required value={form.value} onChange={e => setForm({ ...form, value: e.target.value })} placeholder="vd. 126" />
        </label>
        <label className="field">Đơn vị
          <select value={form.unit} onChange={e => setForm({ ...form, unit: e.target.value })}>
            <option>mg/dL</option><option>mmol/L</option>
          </select>
        </label>
        <label className="field">Thời điểm đo
          <select value={form.timing} onChange={e => setForm({ ...form, timing: e.target.value as Timing })}>
            {(Object.keys(TIMING_LABEL) as Timing[]).map(t => <option key={t} value={t}>{TIMING_LABEL[t]}</option>)}
          </select>
        </label>
        <label className="field">Lúc
          <input type="datetime-local" value={form.at} onChange={e => setForm({ ...form, at: e.target.value })} />
        </label>
        <button className="primary">Thêm lần đo</button>
      </form>
      {error && <p className="form-error" role="alert">{error}</p>}

      {rep && rep.n > 0 && data && (
        <>
          <div className="stats">
            <div className="card"><p>Số lần đo</p><strong>{rep.n}</strong><span className="small muted">{rep.days} ngày</span></div>
            <div className="card"><p>Trung bình</p><strong>{rep.mean ?? '—'}</strong><span className="small muted">mg/dL</span></div>
            <div className="card"><p>Trong 70–180</p><strong>{pct(rep.ranges.in_range)}</strong><span className="small muted">số lần đo</span></div>
            <div className="card"><p>Dao động (CV)</p><strong>{rep.cv ?? '—'}%</strong><span className="small muted">ổn định khi ≤ 36%</span></div>
          </div>
          <div className="card"><Chart data={data} />
            <div className="legend">{Object.entries(BAND_LABEL).map(([k, v]) => (
              <span key={k}><i className={`dot ${k}`} />{v}: {pct(rep.ranges[k])}</span>))}
              <span><i className="dot odd" />Khác thói quen</span>
            </div>
          </div>
          <div className="grid two">
            <div className="card stack">
              <h2>Xu hướng</h2>
              {rep.fasting_slope_per_week !== null && rep.fasting_slope_ci
                ? <p>Đường huyết lúc đói/trước ăn thay đổi {rep.fasting_slope_per_week > 0 ? '+' : ''}{rep.fasting_slope_per_week} mg/dL mỗi tuần
                  (khoảng tin cậy 95%: {rep.fasting_slope_ci[0]} đến {rep.fasting_slope_ci[1]}{rep.fasting_slope_ci[0] <= 0 && rep.fasting_slope_ci[1] >= 0 ? ' — chưa rõ tăng hay giảm' : ''}).</p>
                : <p>Cần ít nhất 8 lần đo lúc đói trong 2 tuần để tính xu hướng.</p>}
              {rep.recent_vs_previous && <p>14 ngày gần nhất: trung bình {rep.recent_vs_previous.recent_mean} mg/dL (14 ngày trước: {rep.recent_vs_previous.previous_mean}).</p>}
              {rep.patterns.length > 0 && <ul>{rep.patterns.map(p => <li key={p}>{p}</li>)}</ul>}
              {data.hba1c.length > 0 && <p>HbA1c: {data.hba1c.map(h => `${h.value}% (${new Date(h.measured_at).toLocaleDateString('vi-VN')})`).join(' → ')}</p>}
            </div>
            <div className="card stack">
              <h2>Lần đo khác thói quen</h2>
              <p className="small">{rep.model_note}</p>
              {rep.anomalies.length > 0 && (
                <ul>{rep.anomalies.slice(-8).map(a => <li key={a.id}>{fmtDate(a.at)}: {Math.round(a.mgdl)} mg/dL — {a.reason}</li>)}</ul>
              )}
            </div>
          </div>
          <details className="card">
            <summary>Tất cả lần đo ({data.readings.length})</summary>
            <table className="table">
              <thead><tr><th>Lúc</th><th>Thời điểm</th><th>mg/dL</th><th>Nguồn</th><th /></tr></thead>
              <tbody>{[...data.readings].reverse().slice(0, 60).map(r => (
                <tr key={r.id}><td>{fmtDate(r.at)}</td><td>{TIMING_LABEL[r.timing]}</td><td className={band(r.mgdl)}>{Math.round(r.mgdl)}</td>
                  <td>{r.source}</td>
                  <td><button className="link" onClick={async () => { await api.deleteObservation(id, r.id); load(); }}>Xóa</button></td></tr>
              ))}</tbody>
            </table>
          </details>
          <p className="muted small">Số liệu chỉ để tự theo dõi, không thay thế đánh giá của bác sĩ. Tỉ lệ tính theo số lần đo
            (không phải "thời gian trong khoảng" của máy đo liên tục CGM).</p>
        </>
      )}
      {rep && rep.n === 0 && <p className="muted">Chưa có lần đo nào. Thêm lần đo đầu tiên ở trên.</p>}
    </section>
  );
}

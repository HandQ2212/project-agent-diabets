/** Trang Thử tìm: làm lại phần tìm tài liệu của Knowledge Agent và cho xem từng bước. */
import React, { useState } from 'react';
import { call, message, type Probe } from './api.ts';

const num = (x: number, d = 2) => x.toFixed(d).replace('.', ',');
const STATE = { used: ['Được dùng', 'ok'], spare: ['Đủ điểm, chưa dùng tới', 'off'], below: ['Dưới ngưỡng', 'off'], off: ['Đang tắt', 'bad'] } as const;

export function ProbePage() {
  const [q, setQ] = useState('');
  const [result, setResult] = useState<Probe | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try { setResult(await call<Probe>(`/probe?q=${encodeURIComponent(q)}`)); } catch (err) { setResult(null); setError(message(err)); }
    setBusy(false);
  };
  return (
    <div className="probe">
      <form className="probe-form" onSubmit={submit}>
        <label className="sr-only" htmlFor="probe-q">Câu hỏi</label>
        <input id="probe-q" className="field" type="search" required minLength={2} maxLength={500} placeholder="nguoi tieu duong cham soc ban chan the nao" value={q} onChange={e => setQ(e.target.value)} />
        <button className="primary" disabled={busy}>{busy ? 'Đang tìm…' : 'Tìm'}</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      {result && (
        <ol className="probe-steps" aria-live="polite">
          <li><h2>Đọc câu hỏi</h2>
            <p>{result.restored === result.question ? 'Câu đã có dấu, giữ nguyên.' : <>Câu gõ thiếu dấu, hệ thống hiểu là: <b>{result.restored}</b></>}</p></li>
          <li><h2>Tìm khái niệm trong đồ thị</h2>
            <p>{result.entities.length ? <>Nhận ra <b>{result.entities.join(', ')}</b>. Knowledge Graph Agent sẽ đọc quan hệ của các khái niệm này.</> : 'Không nhận ra khái niệm cụ thể nào, nên chỉ dùng các đoạn tài liệu ở dưới.'}</p></li>
          <li><h2>Đổi câu hỏi thành vector</h2>
            <p>{result.dim} con số, bắt đầu bằng {result.vector.map(x => num(x, 4)).join('; ')}; …</p></li>
          <li><h2>So với từng đoạn trong kho</h2>
            <p>Điểm càng gần 1 thì nghĩa càng gần. Vạch đứng là ngưỡng tối thiểu. Mỗi câu thường dùng 3 đoạn cao điểm nhất; dưới đây là 10 đoạn gần nhất.</p>
            <ul className="hits">
              {result.results.map(r => {
                const [label, tone] = STATE[r.state];
                return (
                  <li key={r.id} className={`hit-${r.state}`}>
                    <div className="hit-head"><strong>{r.title}</strong><span className={`badge badge-${tone}`}>{label}</span></div>
                    <div className="hit-score">
                      <span className="hit-track" aria-hidden="true"><i style={{ width: `${Math.max(0, r.score) * 100}%` }} /><b style={{ left: `${r.threshold * 100}%` }} /></span>
                      <span>{num(r.score, 3)} <small>ngưỡng {num(r.threshold)}</small></span>
                    </div>
                    <details><summary>Đọc đoạn này</summary><p>{r.text}</p></details>
                  </li>
                );
              })}
            </ul></li>
        </ol>
      )}
    </div>
  );
}

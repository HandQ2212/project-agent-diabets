import React, { useEffect, useState } from 'react';
import { call, message, type Usage } from './api.ts';
import { axisTop, KIND, summarize } from './usage.ts';

const today = () => new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh' });
const short = (day: string) => `${day.slice(8)}/${day.slice(5, 7)}`;

export function UsagePage() {
  const [usage, setUsage] = useState<Usage | null>(null);
  const [error, setError] = useState('');
  const [at, setAt] = useState<number | null>(null);
  useEffect(() => { call<Usage>('/usage').then(setUsage).catch(e => setError(message(e))); }, []);
  if (error) return <p className="error" role="alert">{error}</p>;
  if (!usage) return <p className="soft">Đang đọc số liệu…</p>;
  if (!usage.enabled) return <p className="empty">Thống kê đang tắt. Đặt USAGE_STATS=true trong file .env để bật.</p>;
  const s = summarize(usage.rows, today());
  if (!s.total) return <p className="empty">14 ngày qua chưa có lượt hỏi nào từ trang người dùng.</p>;
  const top = axisTop(Math.max(...s.daily.map(d => d.n)));
  const peak = s.daily.reduce((best, d, i) => d.n > s.daily[best].n ? i : best, 0);
  return (
    <div className="usage">
      <dl className="stat-tiles">
        <div className="stat-tile"><dt>lượt hỏi trong 14 ngày</dt><dd>{s.total}</dd></div>
        <div className="stat-tile"><dt>trả lời từ tài liệu</dt><dd>{s.count('answered')}</dd></div>
        <div className="stat-tile"><dt>không tìm thấy tài liệu</dt><dd>{s.count('no_source')}</dd></div>
        <div className="stat-tile"><dt>chuyển hướng gọi cấp cứu</dt><dd>{s.count('blocked_emergency')}</dd></div>
        {s.seconds !== undefined && <div className="stat-tile"><dt>giây cho một câu trả lời</dt><dd>{s.seconds.toFixed(1).replace('.', ',')}</dd></div>}
      </dl>
      <p className="soft">Nhiều lượt "không tìm thấy tài liệu" nghĩa là kho còn thiếu chủ đề, nên thêm PDF.</p>

      <section aria-labelledby="per-day">
        <h2 id="per-day">Số lượt hỏi mỗi ngày</h2>
        <div className="columns" role="group" aria-label="Số lượt hỏi mỗi ngày" onMouseLeave={() => setAt(null)}>
          {[top, top / 2, 0].map(v => <div key={v} className="grid-line" style={{ bottom: `${v / top * 100}%` }}><span>{v}</span></div>)}
          {s.daily.map((d, i) => (
            <button type="button" key={d.day} className="column" aria-label={`${short(d.day)}: ${d.n} lượt`} onMouseEnter={() => setAt(i)} onFocus={() => setAt(i)} onBlur={() => setAt(null)}>
              {(at === null ? i === peak : i === at) && <b style={{ bottom: `${d.n / top * 100}%` }}>{at === null ? d.n : `${d.n} lượt`}</b>}
              <i style={{ height: `${d.n / top * 100}%` }} />
              <small>{short(d.day)}</small>
            </button>
          ))}
        </div>
      </section>

      <section aria-labelledby="by-kind">
        <h2 id="by-kind">Kết quả của các lượt hỏi</h2>
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Kết quả</th><th className="num">Số lượt</th><th className="num">Thời gian trung bình</th></tr></thead>
          <tbody>{s.table.map(r => <tr key={r.kind}><td>{KIND[r.kind] ?? r.kind}</td><td className="num">{r.n}</td><td className="num">{r.seconds.toFixed(1).replace('.', ',')} giây</td></tr>)}</tbody>
        </table></div>
        <details className="data-help"><summary>Bảng số lượt theo ngày</summary>
          <table className="data-table"><thead><tr><th>Ngày</th><th className="num">Số lượt</th></tr></thead>
            <tbody>{s.daily.map(d => <tr key={d.day}><td>{short(d.day)}</td><td className="num">{d.n}</td></tr>)}</tbody></table></details>
      </section>
    </div>
  );
}

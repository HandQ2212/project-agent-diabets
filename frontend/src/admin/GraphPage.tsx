/** Trang Đồ thị: chọn một khái niệm để xem quan hệ của nó; thêm khái niệm và quan hệ mới. Bộ gốc chỉ xem. */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Icon } from '../Icon';
import { safeHref } from '../format.ts';
import { call, message, type Graph, type Relation } from './api.ts';

const fold = (s: string) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd');

export function GraphPage() {
  const [graph, setGraph] = useState<Graph | null>(null);
  const [error, setError] = useState('');
  const [filter, setFilter] = useState('');
  const [picked, setPicked] = useState('dtd-typ2');
  const load = useCallback(() => call<Graph>('/graph').then(setGraph).catch(e => setError(message(e))), []);
  useEffect(() => { void load(); }, [load]);

  const degree = useMemo(() => {
    const n = new Map<string, number>();
    graph?.relations.forEach(r => [r.from, r.to].forEach(id => n.set(id, (n.get(id) ?? 0) + 1)));
    return n;
  }, [graph]);
  if (!graph) return error ? <p className="error" role="alert">{error}</p> : <p className="soft">Đang đọc đồ thị…</p>;

  const names = new Map(graph.entities.map(e => [e.id, e.name]));
  const entity = graph.entities.find(e => e.id === picked) ?? graph.entities[0];
  const q = fold(filter.trim());
  const visible = graph.entities.filter(e => !q || [e.name, ...e.aliases].some(n => fold(n).includes(q)));
  const relations = graph.relations.filter(r => r.from === entity?.id || r.to === entity?.id);
  const run = async (work: Promise<unknown>) => {
    setError('');
    try { await work; await load(); return true; } catch (e) { setError(message(e)); return false; }
  };
  const remove = (r: Relation) => run(call(`/graph/relations?${new URLSearchParams({ start: r.from, type: r.type, end: r.to })}`, 'DELETE'));

  return (
    <div className="kg">
      <section className="kg-list" aria-label="Khái niệm">
        <label className="sr-only" htmlFor="kg-filter">Lọc khái niệm</label>
        <input id="kg-filter" className="field" type="search" placeholder={`Lọc ${graph.entities.length} khái niệm`} value={filter} onChange={e => setFilter(e.target.value)} />
        <div className="kg-scroll">
          {Object.entries(graph.kinds).map(([kind, label]) => {
            const group = visible.filter(e => e.kind === kind);
            return !!group.length && (
              <div key={kind}>
                <h2>{label}</h2>
                <ul>{group.map(e => (
                  <li key={e.id}><button type="button" aria-pressed={e.id === entity.id} onClick={() => setPicked(e.id)}>
                    <span>{e.name}{e.added && <em>bạn thêm</em>}</span><small title="số quan hệ">{degree.get(e.id) ?? 0}</small></button></li>
                ))}</ul>
              </div>
            );
          })}
          {!visible.length && <p className="empty">Không có khái niệm nào khớp.</p>}
        </div>
      </section>

      <div className="kg-main">
        {error && <p className="error" role="alert">{error}</p>}
        {entity && (
          <section aria-live="polite">
            <h2 className="kg-name">{entity.name}</h2>
            <p className="soft">{graph.kinds[entity.kind]}{!!entity.aliases.length && <>. Tên gọi khác: {entity.aliases.join(', ')}</>}</p>
            {entity.added && <button type="button" className="linkbutton danger" onClick={() => run(call(`/graph/entities/${entity.id}`, 'DELETE'))}>Xoá khái niệm này</button>}
            <ul className="triples">
              {relations.map(r => {
                const href = safeHref(r.source_url ?? '');
                const end = (id: string) => id === entity.id ? <b>{names.get(id)}</b> : <button type="button" className="linkbutton" onClick={() => setPicked(id)}>{names.get(id)}</button>;
                return (
                  <li key={`${r.from}-${r.type}-${r.to}`}>
                    <p>{end(r.from)} <span className="verb">{graph.relation_types[r.type]}</span> {end(r.to)}</p>
                    {(r.threshold || r.note) && <p className="soft">{[r.threshold && `Ngưỡng: ${r.threshold}`, r.note].filter(Boolean).join('. ')}</p>}
                    <p className="triple-foot"><code>{r.type}</code>{href && <a href={href} target="_blank" rel="noreferrer">Nguồn</a>}
                      {r.added && <button type="button" className="linkbutton danger" onClick={() => remove(r)}>Xoá quan hệ</button>}</p>
                  </li>
                );
              })}
            </ul>
            {!relations.length && <p className="empty">Khái niệm này chưa có quan hệ nào.</p>}
          </section>
        )}
        <AddRelation graph={graph} from={entity?.id ?? ''} onAdd={body => run(call('/graph/relations', 'POST', body))} />
        <AddEntity graph={graph} onAdd={async body => {
          let id = '';
          const ok = await run(call<{ id: string }>('/graph/entities', 'POST', body).then(r => { id = r.id; }));
          if (ok) { setFilter(''); setPicked(id); }
          return ok;
        }} />
      </div>
    </div>
  );
}

function AddRelation({ graph, from, onAdd }: { graph: Graph; from: string; onAdd: (body: unknown) => Promise<boolean> }) {
  const empty = { start: from, type: 'INCREASES_RISK_OF', end: '', threshold: '', note: '', url: '' };
  const [form, setForm] = useState(empty);
  useEffect(() => setForm(f => ({ ...f, start: from })), [from]);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm(f => ({ ...f, [k]: e.target.value }));
  const options = graph.entities.map(e => <option key={e.id} value={e.id}>{e.name}</option>);
  return (
    <details className="note">
      <summary><Icon name="plus" size={18} />Thêm quan hệ</summary>
      <form className="fields fields-3" onSubmit={async e => { e.preventDefault(); if (await onAdd(form)) setForm(empty); }}>
        <label>Từ<select required value={form.start} onChange={set('start')}>{options}</select></label>
        <label>Quan hệ<select value={form.type} onChange={set('type')}>{Object.entries(graph.relation_types).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label>Đến<select required value={form.end} onChange={set('end')}><option value="" disabled>Chọn khái niệm</option>{options}</select></label>
        <label>Ngưỡng, nếu có<input maxLength={160} placeholder="≥ 6,5%" value={form.threshold} onChange={set('threshold')} /></label>
        <label>Ghi chú, nếu có<input maxLength={300} value={form.note} onChange={set('note')} /></label>
        <label>Địa chỉ nguồn, nếu có<input type="url" placeholder="https://" value={form.url} onChange={set('url')} /></label>
        <button className="primary" disabled={!form.end}>Thêm quan hệ</button>
      </form>
    </details>
  );
}

function AddEntity({ graph, onAdd }: { graph: Graph; onAdd: (body: unknown) => Promise<boolean> }) {
  const [form, setForm] = useState({ name: '', kind: 'RiskFactor', aliases: '' });
  return (
    <details className="note">
      <summary><Icon name="plus" size={18} />Thêm khái niệm</summary>
      <form className="fields fields-3" onSubmit={async e => {
        e.preventDefault();
        if (await onAdd({ ...form, aliases: form.aliases.split(',') })) setForm({ ...form, name: '', aliases: '' });
      }}>
        <label>Tên<input required minLength={2} maxLength={120} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></label>
        <label>Loại<select value={form.kind} onChange={e => setForm({ ...form, kind: e.target.value })}>{Object.entries(graph.kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label>Tên gọi khác, cách nhau dấu phẩy<input value={form.aliases} onChange={e => setForm({ ...form, aliases: e.target.value })} /></label>
        <button className="primary">Thêm khái niệm</button>
      </form>
    </details>
  );
}

/** Trang Tri thức: thả PDF vào là xong. Bên phải là sáu bước đang chạy, kèm lý do của từng bước. */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Icon } from '../Icon';
import { call, message, type Chunk, type Item, type Knowledge } from './api.ts';
import { INGEST, isActive, size, stepDetail, stepStates, when } from './ingest.ts';

const MAX_BYTES = 50 * 1024 * 1024;
const CORE = { summary: 'đoạn tóm tắt', pdf: 'đoạn từ PDF Bộ Y tế', web: 'đoạn từ trang web' };

export function KnowledgePage() {
  const [data, setData] = useState<Knowledge | null>(null);
  const [error, setError] = useState('');
  const [problems, setProblems] = useState<string[]>([]);
  const [sending, setSending] = useState('');
  const [over, setOver] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const load = useCallback(() => call<Knowledge>('/knowledge').then(d => { setData(d); setError(''); }).catch(e => setError(message(e))), []);
  useEffect(() => { void load(); }, [load]);
  const busy = !!data && (data.items.some(isActive) || ['waiting', 'running'].includes(data.cypher.state));
  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(load, 1000);
    return () => window.clearInterval(timer);
  }, [busy, load]);

  const upload = async (files: File[]) => {
    const failed: string[] = [];
    setProblems([]);
    for (const file of files) {
      if (!/\.pdf$/i.test(file.name)) { failed.push(`${file.name}: không phải PDF.`); continue; }
      if (file.size > MAX_BYTES) { failed.push(`${file.name}: lớn hơn 50 MB.`); continue; }
      setSending(file.name);
      try {
        const item = await call<Item>(`/pdf?name=${encodeURIComponent(file.name)}`, 'POST', file);
        setPicked(item.id);
        await load();
      } catch (e) { failed.push(`${file.name}: ${message(e)}`); }
    }
    setSending('');
    setProblems(failed);
  };

  const shown = data?.items.find(i => i.status === 'running') ?? data?.items.find(i => i.id === picked) ?? data?.items[0];
  return (
    <div className="kb">
      <div className="kb-main">
        <label className={`drop${over ? ' drop-over' : ''}`} onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={e => { e.preventDefault(); setOver(false); void upload([...e.dataTransfer.files]); }}>
          <input ref={input} type="file" accept="application/pdf,.pdf" multiple disabled={!!sending}
            onChange={e => { const files = [...(e.target.files ?? [])]; e.target.value = ''; void upload(files); }} />
          <Icon name="file" size={34} />
          <strong>{sending ? `Đang gửi ${sending}…` : 'Thả PDF vào đây hoặc bấm để chọn'}</strong>
          <span>Tối đa 50 MB. PDF phải có chữ, không nhận bản chụp ảnh.</span>
        </label>
        {!!problems.length && <ul className="error" role="alert">{problems.map(p => <li key={p}>{p}</li>)}</ul>}
        {error && <p className="error" role="alert">{error}</p>}
        {data && !data.online && <p className="error" role="alert">Neo4j chưa chạy nên chưa nạp được tài liệu.</p>}
        <NoteForm onAdded={item => { setPicked(item.id); void load(); }} />

        <section aria-labelledby="added">
          <h2 id="added">Tài liệu bạn đã thêm</h2>
          {data && !data.items.length && <p className="empty">Chưa có tài liệu nào. Thêm PDF đầu tiên ở khung phía trên.</p>}
          <ul className="docs">{data?.items.map(i => <Doc key={i.id} item={i} picked={i.id === shown?.id} onPick={() => setPicked(i.id)} onChange={load} />)}</ul>
        </section>

        {data && data.online && (
          <section aria-labelledby="core">
            <h2 id="core">Bộ gốc</h2>
            <p className="soft">{data.core.map(c => `${c.chunks} ${CORE[c.kind]}`).join(', ')}. Các con số ở đây đã đối chiếu với bản gốc nên trang này chỉ cho xem.</p>
            <a className="btn-quiet" href="/api/admin/cypher" download><Icon name="download" size={18} />Tải file Cypher (sao lưu)</a>
            {data.cypher.at && <span className="soft beside">Xuất lúc {when(data.cypher.at)}</span>}
          </section>
        )}
      </div>
      <Steps item={shown} data={data} />
    </div>
  );
}

function Steps({ item, data }: { item?: Item; data: Knowledge | null }) {
  const states = item && data ? stepStates(item, data.cypher) : null;
  return (
    <aside className="ingest" aria-labelledby="ingest-title">
      <h2 id="ingest-title">{item ? (isActive(item) ? 'Đang nạp' : item.status === 'done' ? 'Các bước đã chạy' : 'Dừng ở bước nào') : 'Khi bạn thêm một PDF'}</h2>
      {item && <p className="ingest-doc">{item.title}</p>}
      <ol>
        {INGEST.map((s, i) => {
          const state = states?.[s.id] ?? 'todo';
          const detail = item ? stepDetail(s.id, item, state) : '';
          return (
            <li key={s.id} className={`ingest-${state}`} aria-current={state === 'now' ? 'step' : undefined}>
              <span className="ingest-dot">{state === 'done' ? <Icon name="check" size={16} /> : state === 'failed' ? <Icon name="x" size={16} /> : i + 1}</span>
              <div>
                <h3>{s.name}</h3>
                {detail && <p className="ingest-detail">{detail}</p>}
                {state === 'now' && item!.step === s.id && item!.total > 1 && <progress max={item!.total} value={item!.done} aria-label={s.name} />}
                <p>{s.what}</p>
                <details><summary>Vì sao cần bước này</summary><p>{s.why}</p><code>{s.file}</code></details>
              </div>
            </li>
          );
        })}
      </ol>
      <p className="soft">Thêm PDF làm hệ thống có thêm đoạn để đọc. Quan hệ y khoa mới thì bạn tự thêm ở trang Đồ thị.</p>
    </aside>
  );
}

function badge(item: Item): [string, string] {
  if (item.status === 'queued') return ['Đang chờ', 'wait'];
  if (item.status === 'running') return ['Đang nạp', 'wait'];
  if (item.status === 'failed') return ['Không nạp được', 'bad'];
  if (!item.stored) return ['Không còn trong Neo4j', 'bad'];
  return item.enabled ? ['Đang dùng', 'ok'] : ['Đang tắt', 'off'];
}

function Doc({ item, picked, onPick, onChange }: { item: Item; picked: boolean; onPick: () => void; onChange: () => Promise<void> }) {
  const [chunks, setChunks] = useState<Chunk[] | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const act = async (path: string, method: string, body?: unknown) => {
    setBusy(true);
    setError('');
    try { await call(`/knowledge/${item.id}${path}`, method, body); await onChange(); } catch (e) { setError(message(e)); }
    setBusy(false);
    setConfirm(false);
  };
  const toggleChunks = async () => {
    if (chunks) { setChunks(null); return; }
    try { setChunks(await call<Chunk[]>(`/knowledge/${item.id}/chunks`)); } catch (e) { setError(message(e)); }
  };
  const [label, tone] = badge(item);
  const usable = item.status === 'done' && item.stored > 0;
  return (
    <li className={picked ? 'doc doc-picked' : 'doc'}>
      <button type="button" className="doc-title" onClick={onPick} aria-pressed={picked}>
        <Icon name={item.kind === 'pdf' ? 'file' : 'response'} size={22} />
        <span><strong>{item.title}</strong>
          <small>{[usable && `${item.stored} đoạn`, item.kind === 'pdf' ? size(item.size) : 'Đoạn viết tay', when(item.added_at)].filter(Boolean).join(' · ')}</small></span>
      </button>
      <span className={`badge badge-${tone}`}>{label}</span>
      {item.error && <p className="doc-error">{item.error}</p>}
      {!isActive(item) && (
        <div className="doc-actions">
          {usable && <button type="button" className="linkbutton" aria-expanded={!!chunks} onClick={toggleChunks}>{chunks ? 'Ẩn các đoạn' : 'Xem các đoạn'}</button>}
          {usable && <button type="button" className="linkbutton" disabled={busy} onClick={() => act('/enabled', 'POST', { enabled: !item.enabled })}>{item.enabled ? 'Tạm tắt' : 'Bật lại'}</button>}
          {item.kind === 'pdf' && <a href={`/api/admin/pdf/${item.id}`} target="_blank" rel="noreferrer">Mở PDF</a>}
          {!usable && item.retry !== false && <button type="button" className="linkbutton" disabled={busy} onClick={() => act('/retry', 'POST')}>{item.status === 'done' ? 'Nạp lại' : 'Thử lại'}</button>}
          {confirm
            ? <span className="doc-confirm">Xoá khỏi Neo4j và xoá file?{' '}
                <button type="button" className="linkbutton danger" disabled={busy} onClick={() => act('', 'DELETE')}>Xoá hẳn</button>
                <button type="button" className="linkbutton" onClick={() => setConfirm(false)}>Thôi</button></span>
            : <button type="button" className="linkbutton" onClick={() => setConfirm(true)}>Xoá</button>}
        </div>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {chunks && (
        <ol className="chunks">
          {chunks.map(c => (
            <li key={c.id}>
              <p className="chunk-head">{[c.page && `Trang ${c.page}`, c.section].filter(Boolean).join(' · ') || 'Đoạn viết tay'}</p>
              <p>{c.text}</p>
              <p className="soft">Vector {c.dim} số: {c.vector.join('; ')}; …{!!c.entities.length && <> Nhắc tới: {c.entities.join(', ')}.</>}</p>
            </li>
          ))}
        </ol>
      )}
    </li>
  );
}

function NoteForm({ onAdded }: { onAdded: (item: Item) => void }) {
  const [form, setForm] = useState({ title: '', text: '', url: '' });
  const [error, setError] = useState('');
  const box = useRef<HTMLDetailsElement>(null);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setForm(f => ({ ...f, [k]: e.target.value }));
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    try {
      onAdded(await call<Item>('/note', 'POST', form));
      setForm({ title: '', text: '', url: '' });
      if (box.current) box.current.open = false;
    } catch (err) { setError(message(err)); }
  };
  return (
    <details className="note" ref={box}>
      <summary>Không có PDF? Viết một đoạn</summary>
      <form className="fields" onSubmit={submit}>
        <label>Tiêu đề<input required minLength={3} maxLength={160} value={form.title} onChange={set('title')} /></label>
        <label>Nội dung (40 đến 3.000 ký tự)<textarea required minLength={40} maxLength={3000} rows={5} value={form.text} onChange={set('text')} /></label>
        <label>Địa chỉ nguồn, nếu có<input type="url" placeholder="https://" value={form.url} onChange={set('url')} /></label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary">Thêm vào kho</button>
      </form>
    </details>
  );
}

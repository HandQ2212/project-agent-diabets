import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { useChat } from '../useChat';
import type { ChatTurn } from '../types';

const STARTERS = [
  'Đường huyết của tôi là 240, có nguy hiểm không?',
  'HbA1c 7,5% nghĩa là gì?',
  'Người tiểu đường nên ăn sáng như thế nào?',
  'Dấu hiệu nào ở bàn chân cần đi khám ngay?',
];

function AssistantTurn({ turn, last, busy, onPick, onRetry }: {
  turn: ChatTurn; last: boolean; busy: boolean; onPick: (q: string) => void; onRetry: () => void;
}) {
  const waiting = last && busy && !turn.content && !turn.emergency;
  return (
    <div className="turn assistant">
      {turn.emergency && <div className="emergency" role="alert"><strong>Cần hỗ trợ khẩn cấp</strong><p>{turn.emergency}</p></div>}
      {waiting ? <p className="muted typing">Đang suy nghĩ…</p> : turn.content && <p className="bubble">{turn.content}</p>}
      {turn.clarify && turn.done && (
        <div className="chips" role="group" aria-label="Câu trả lời gợi ý">
          {turn.clarify.map(q => <button key={q} type="button" className="chip" disabled={busy} onClick={() => onPick(q)}>{q}</button>)}
        </div>
      )}
      {turn.stopped && <p className="muted small">Đã dừng.</p>}
      {turn.error && (
        <div className="turn-error" role="alert">
          <span>{turn.error}</span>
          {last && <button type="button" className="link" onClick={onRetry} disabled={busy}>Thử lại</button>}
        </div>
      )}
      {turn.trace && turn.trace.length > 0 && (
        <details className="trace"><summary>Các bước xử lý</summary><ol>{turn.trace.map((s, i) => <li key={i}>{s}</li>)}</ol></details>
      )}
    </div>
  );
}

export function Chat() {
  const { turns, busy, send, stop, retry, reset } = useChat();
  const [draft, setDraft] = useState('');
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => { logRef.current?.scrollTo({ top: logRef.current.scrollHeight }); }, [turns]);

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (draft.trim().length < 2 || busy) return;
    send(draft);
    setDraft('');
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit();
  };

  return (
    <section className="chat" aria-label="Trò chuyện">
      <div className="chat-log" ref={logRef} role="log" aria-live="polite" aria-busy={busy}>
        {turns.length === 0 ? (
          <div className="empty">
            <h1>Bạn đang lo lắng điều gì về đái tháo đường?</h1>
            <p className="muted">Kể cho mình triệu chứng, chỉ số hoặc thắc mắc. Mình sẽ hỏi thêm khi cần để hiểu rõ tình trạng.</p>
            <div className="chips">
              {STARTERS.map(q => <button key={q} type="button" className="chip" onClick={() => send(q)}>{q}</button>)}
            </div>
          </div>
        ) : turns.map((t, i) => t.role === 'user'
          ? <div key={i} className="turn user"><p className="bubble">{t.content}</p></div>
          : <AssistantTurn key={i} turn={t} last={i === turns.length - 1} busy={busy} onPick={send} onRetry={retry} />)}
      </div>
      <form className="composer" onSubmit={submit}>
        <label htmlFor="q" className="sr-only">Câu hỏi</label>
        <textarea id="q" rows={2} maxLength={1500} value={draft} placeholder="Nhập câu hỏi… (Enter để gửi, Shift+Enter xuống dòng)"
          onChange={e => setDraft(e.target.value)} onKeyDown={onKey} />
        <div className="composer-actions">
          {turns.length > 0 && <button type="button" className="ghost" onClick={reset}>Cuộc trò chuyện mới</button>}
          {busy
            ? <button type="button" className="primary" onClick={stop}>Dừng</button>
            : <button type="submit" className="primary" disabled={draft.trim().length < 2}>Gửi</button>}
        </div>
      </form>
      <p className="disclaimer">Hệ thống hỗ trợ thông tin, không phải bác sĩ. Khi có dấu hiệu nguy hiểm hãy gọi 115.</p>
    </section>
  );
}

/** SCR-1 Hỏi đáp, dùng ở cả hai trang. `onGoData` chỉ trang quản lý truyền vào: khi đó hiện thêm từng bước của các Agent. */
import React, { useEffect, useRef } from 'react';
import { t } from './copy.ts';
import { AssistantBubble } from './AssistantBubble';
import { PendingTurn } from './PendingTurn';
import { AgentList } from './AgentList';
import { AgentSteps } from './AgentSteps';
import { Icon, type IconName } from './Icon';
import { memoryChips } from './memory.ts';
import { focusComposer, type ChatApi } from './useChat.ts';

const MSG_OLLAMA_DOWN = 'Chưa gửi được vì mô hình ngôn ngữ chưa chạy. Hãy khởi động Ollama rồi tải lại trang.';

export const STARTERS: { icon: IconName; title: string; question: string }[] = [
  { icon: 'calculator', title: 'Đọc kết quả xét nghiệm', question: 'Tôi 48 tuổi, cao 1m65, nặng 72 kg, đường huyết lúc đói 118 mg/dL, HbA1c 6,1% thì sao?' },
  { icon: 'graph', title: 'Chỉ số bao nhiêu là bệnh', question: 'HbA1c bao nhiêu thì bị tiểu đường?' },
  { icon: 'knowledge', title: 'Thực đơn mỗi ngày', question: 'Lập thực đơn 7 ngày cho người tiểu đường' },
  { icon: 'learning', title: 'Lịch tập mỗi tuần', question: 'Lập lịch tập 7 ngày cho người 60 tuổi bị tiểu đường và đau khớp gối' }
];

/** Ô nhập dùng chung cho Trang chủ và trang Hỏi đáp. */
export function Composer({ chat, ollamaDown, id = 'chat-question', placeholder, onSent }: {
  chat: ChatApi; ollamaDown: boolean; id?: string; placeholder: string; onSent?: () => void;
}) {
  const submit = () => { if (chat.canSend) { chat.send(); onSent?.(); } };
  return (
    <form className="composer" onSubmit={e => { e.preventDefault(); submit(); }}>
      <label className="sr-only" htmlFor={id}>Nhập câu hỏi</label>
      <textarea id={id} required minLength={2} maxLength={1500} rows={1} value={chat.question} placeholder={placeholder}
        aria-describedby={ollamaDown ? 'chat-hint chat-hint-off' : 'chat-hint'}
        onChange={e => chat.setQuestion(e.target.value)}
        onKeyDown={e => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) { e.preventDefault(); submit(); }
        }} />
      {chat.busy
        ? <button type="button" className="send send-stop" aria-label="Dừng câu trả lời" onClick={chat.stop}><Icon name="stop" /></button>
        : <button type="submit" className="send" disabled={!chat.canSend} aria-label="Gửi câu hỏi"><Icon name="up" /></button>}
    </form>
  );
}

export function Chat({ chat, ollamaDown, onGoData }: { chat: ChatApi; ollamaDown: boolean; onGoData?: (anchor: string) => void }) {
  const { turns, busy, live } = chat;
  const end = useRef<HTMLDivElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);

  // Chỉ cuộn khi có tin nhắn mới hoặc khi kết thúc, và chỉ khi người dùng đang ở gần đáy (không cuộn mỗi token).
  useEffect(() => {
    if (!nearBottom.current || !turns.length) return;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    end.current?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'nearest' });
  }, [turns.length, busy]);

  useEffect(() => { focusComposer(); }, []);

  const last = turns[turns.length - 1];
  const waiting = busy && (last?.role !== 'assistant' || (last.content === '' && !last.stopped));
  const done = [...turns].reverse().find(x => x.role === 'assistant' && x.trace?.length);
  const trace = live ? live.trace : done?.trace ?? [];
  const chips = memoryChips(chat.memory);

  return (
    <div className={`chat-page${onGoData ? ' chat-steps' : ''}`}>
      <section className="chat-main">
        {!onGoData && !turns.length && <h1 className="sr-only">Hỏi đáp</h1>}
        {(onGoData || !!turns.length) && <header className="chat-topbar">
          <h1>{onGoData ? 'Hỏi thử' : 'Hỏi đáp'}</h1>
          <button type="button" className="btn-quiet" disabled={busy || !turns.length} onClick={() => { chat.clear(); focusComposer(); }}>
            <Icon name="plus" size={18} />Cuộc trò chuyện mới
          </button>
        </header>}
        <div className="chat-messages" role="log" aria-live="polite" aria-busy={busy} aria-label="Nội dung cuộc trò chuyện" tabIndex={0} ref={log}
          onScroll={e => { const el = e.currentTarget; nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}>
          <div className="chat-column">
            {!turns.length && (
              <div className="chat-welcome">
                <h2>Bạn muốn hỏi gì?</h2>
                <p>Kể triệu chứng, chỉ số xét nghiệm hoặc điều bạn đang băn khoăn.</p>
                <div className="starters">
                  {STARTERS.map(s => (
                    <button type="button" key={s.question} disabled={ollamaDown} onClick={() => { chat.setQuestion(s.question); focusComposer(); }}>
                      <span className="starter-icon"><Icon name={s.icon} size={22} /></span>
                      <span><strong>{s.title}</strong>{s.question}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
            {turns.map((turn, index) => {
              const isLast = index === turns.length - 1;
              if (turn.role === 'user') {
                return <div key={index} className="chat-row user"><div className="chat-bubble"><div className="chat-text">{turn.content}</div></div></div>;
              }
              return (
                <AssistantBubble
                  key={index} turn={turn}
                  streaming={busy && isLast && !turn.done && !turn.error && !turn.stopped}
                  canRetry={isLast && !busy}
                  onRetry={chat.retry}
                  onGoData={onGoData}
                  onSuggest={isLast && !busy ? (q: string) => { chat.setQuestion(q); focusComposer(); } : undefined}
                />
              );
            })}
            {waiting && <PendingTurn key={chat.since} startedAt={chat.since} live={live} onSlow={() => chat.setStatus(t('status.slow'))} />}
            <div ref={end} />
          </div>
        </div>
        <p className="sr-only" id="chat-status" role="status">{chat.status}</p>
        <div className="chat-dock">
          {!!chips.length && (
            <div className="chat-memory" aria-label={t('chat.memory')}>
              <Icon name="memory" size={16} /><small>{t('chat.memory')}</small>
              {chips.map(c => <span className="memory-chip" key={c}>{c}</span>)}
              <button type="button" className="linkbutton" disabled={busy} onClick={chat.forget}>{t('chat.memoryClear')}</button>
            </div>
          )}
          <Composer chat={chat} ollamaDown={ollamaDown} placeholder="Nhập câu hỏi của bạn…" />
          {chat.question.length >= 1300 && <small className="chat-counter" aria-live="off">{chat.question.length}/1500 ký tự</small>}
          {ollamaDown && <p className="chat-note chat-note-warn" id="chat-hint-off">{MSG_OLLAMA_DOWN}</p>}
          <p className="chat-note" id="chat-hint">Chỉ để tham khảo, không thay cho việc đi khám. Đừng nhập họ tên, số điện thoại hay mã bệnh án.</p>
        </div>
      </section>

      {onGoData && <aside className="agent-panel" aria-label="Các Agent của câu trả lời">
        <h2>{live ? 'Đang xử lý' : done ? 'Các bước vừa chạy' : 'Các bước xử lý'}</h2>
        {trace.length || live
          ? <AgentSteps trace={trace} next={live?.next} />
          : <><p className="panel-hint">Mỗi câu hỏi đi qua một số trong tám bước này.</p><AgentList /></>}
      </aside>}
    </div>
  );
}

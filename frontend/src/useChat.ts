/** Trạng thái hội thoại: gửi, dừng, thử lại, đọc luồng NDJSON. Đặt ở App nên đổi trang không mất lượt đang chạy. */
import { useRef, useState } from 'react';
import type { ChatTurn } from './types.ts';
import { chatErrorMessage, readDetail, HttpError, StreamInterrupted, StreamFailed } from './api.ts';
import { NdjsonEventReader, type StreamEvent } from './stream.ts';
import { t } from './copy.ts';
import { EMPTY_MEMORY, type SessionMemory } from './memory.ts';

export type LiveRun = { trace: string[]; next: string | null };

export const focusComposer = () => window.requestAnimationFrame(() => {
  const el = document.getElementById('chat-question') as HTMLTextAreaElement | null;
  el?.focus();
  el?.setSelectionRange(el.value.length, el.value.length);
});

export function useChat(ollamaDown: boolean) {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [question, setQuestion] = useState('');
  // Bộ nhớ phiên của Agent: chỉ trong state của tab, mất khi tải lại trang hoặc bấm Cuộc trò chuyện mới.
  const [memory, setMemory] = useState<SessionMemory>(EMPTY_MEMORY);
  const [status, setStatus] = useState('');
  const [since, setSince] = useState(0);
  const [busy, setBusy] = useState(false);
  const [live, setLive] = useState<LiveRun | null>(null);
  const abort = useRef<AbortController | null>(null);

  async function run(text: string, retry: boolean) {
    // Thử lại: bỏ bong bóng lỗi cuối, giữ lượt hỏi; lịch sử gửi đi không gồm chính lượt hỏi đó.
    const base = retry && turns[turns.length - 1]?.error !== undefined ? turns.slice(0, -1) : turns;
    const prior = retry ? base.slice(0, -1) : base;
    const history = prior.filter(turn => !turn.error && turn.content).slice(-10)
      .map(turn => ({ role: turn.role, content: turn.content.slice(0, 1500) }));
    setTurns(retry ? base : [...base, { role: 'user', content: text }]);
    if (!retry || question.trim() === text) setQuestion('');
    setBusy(true);
    setLive({ trace: [], next: null });
    setStatus(t('status.start'));
    setSince(performance.now());
    const controller = new AbortController();
    abort.current = controller;
    let created = false;
    let started = false;
    const update = (append: string | undefined, change: Partial<ChatTurn>) => {
      const exists = created;
      created = true;
      setTurns(current => {
        const last = current[current.length - 1];
        if (exists && last?.role === 'assistant') {
          return [...current.slice(0, -1), { ...last, ...change, content: last.content + (append ?? '') }];
        }
        return [...current, { role: 'assistant', content: append ?? '', ...change }];
      });
    };
    try {
      const response = await fetch('/api/chat/stream', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: text, history, memory, stages: true }),
        signal: controller.signal
      });
      if (!response.ok || !response.body) throw new HttpError(response.status, await readDetail(response));
      started = true;
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      const events = new NdjsonEventReader();
      let done = false;
      const handle = (event: StreamEvent) => {
        if (event.type === 'stage') setLive({ trace: event.trace, next: event.next });
        else if (event.type === 'delta') {
          if (!created) setStatus(t('status.writing'));
          update(event.text, {});
        } else if (event.type === 'done') {
          update(undefined, { sources: event.sources, trace: event.trace, suggestion: event.suggestion, done: true });
          if (event.memory) setMemory(event.memory);
          setStatus(t('status.done'));
          done = true;
        } else throw new StreamFailed();
      };
      while (true) {
        const chunk = await reader.read();
        for (const event of events.push(decoder.decode(chunk.value, { stream: !chunk.done }))) handle(event);
        if (chunk.done) {
          for (const event of events.flush()) handle(event);
          break;
        }
      }
      if (!done) throw new StreamInterrupted();
    } catch (e) {
      setStatus('');
      if (controller.signal.aborted) {
        update(undefined, { stopped: true });
        focusComposer();
      } else {
        update(undefined, { error: chatErrorMessage(e, started, created) });
        if (!retry) setQuestion(text);
      }
    } finally {
      abort.current = null;
      setBusy(false);
      setLive(null);
    }
  }

  return {
    turns, question, setQuestion, memory, status, setStatus, since, busy, live,
    canSend: !busy && !ollamaDown && question.trim().length >= 2,
    /** Gửi `text` hoặc nội dung ô nhập. */
    send(text = question) {
      const q = text.trim();
      if (!busy && !ollamaDown && q.length >= 2) void run(q, false);
    },
    retry() {
      const last = [...turns].reverse().find(x => x.role === 'user');
      if (last && !busy && !ollamaDown) void run(last.content, true);
    },
    stop() { abort.current?.abort(); },
    clear() { setTurns([]); setMemory(EMPTY_MEMORY); setQuestion(''); setStatus(''); },
    forget() { setMemory({ ...memory, values: {} }); }
  };
}

export type ChatApi = ReturnType<typeof useChat>;

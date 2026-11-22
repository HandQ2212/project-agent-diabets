import { useCallback, useRef, useState } from 'react';
import { HttpError, StreamFailed, StreamInterrupted, chatErrorMessage, readDetail } from './api';
import { NdjsonEventReader, type StreamEvent } from './stream';
import type { ChatTurn } from './types';
import { getPatientId } from './patient';

const HISTORY_LIMIT = 10;

/** Một phiên chat: gửi câu hỏi, đọc stream NDJSON, cập nhật lượt trả lời đang chạy. */
export function useChat() {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [busy, setBusy] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const sessionId = useRef(crypto.randomUUID?.() ?? String(Date.now()));

  const patchLast = (fn: (t: ChatTurn) => ChatTurn) =>
    setTurns(prev => [...prev.slice(0, -1), fn(prev[prev.length - 1])]);

  const apply = (ev: StreamEvent) => {
    switch (ev.type) {
      case 'delta': return patchLast(t => ({ ...t, content: t.content + ev.text }));
      case 'clarify': return patchLast(t => ({ ...t, clarify: ev.questions }));
      case 'emergency': return patchLast(t => ({ ...t, emergency: ev.text }));
      case 'done': return patchLast(t => ({ ...t, trace: ev.trace, done: true }));
      case 'error': throw new StreamFailed();
    }
  };

  const send = useCallback(async (question: string, base: ChatTurn[] = turns) => {
    const q = question.trim();
    if (q.length < 2 || busy) return;
    const history = base
      .filter(t => !t.error && t.content)
      .slice(-HISTORY_LIMIT)
      .map(t => ({ role: t.role, content: t.content.slice(0, 1500) }));
    setTurns([...base, { role: 'user', content: q }, { role: 'assistant', content: '' }]);
    setBusy(true);
    const controller = new AbortController();
    abortRef.current = controller;
    let received = false;
    try {
      const r = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        // Hồ sơ (nếu có): máy chủ chỉ dùng khi người dùng đã đồng ý trong trang Hồ sơ.
        body: JSON.stringify({ question: q, history, session_id: sessionId.current, patient_id: getPatientId() }),
        signal: controller.signal,
      });
      if (!r.ok || !r.body) throw new HttpError(r.status, await readDetail(r));
      const reader = r.body.getReader();
      const decoder = new TextDecoder();
      const ndjson = new NdjsonEventReader();
      let done = false;
      for (;;) {
        const chunk = await reader.read();
        const events = chunk.done ? ndjson.flush() : ndjson.push(decoder.decode(chunk.value, { stream: true }));
        for (const ev of events) {
          apply(ev);
          if (ev.type === 'delta') received = true;
          if (ev.type === 'done') done = true;
        }
        if (chunk.done) break;
      }
      if (!done) throw new StreamInterrupted();
    } catch (e) {
      if (controller.signal.aborted) patchLast(t => ({ ...t, stopped: true, done: true }));
      else patchLast(t => ({ ...t, error: chatErrorMessage(e, received) }));
    } finally {
      abortRef.current = null;
      setBusy(false);
    }
  }, [turns, busy]);

  const stop = () => abortRef.current?.abort();

  /** Gửi lại câu hỏi của lượt lỗi cuối cùng. */
  const retry = () => {
    const lastUser = [...turns].reverse().find(t => t.role === 'user');
    if (lastUser) send(lastUser.content, turns.slice(0, -2));
  };

  const reset = () => { stop(); setTurns([]); };

  return { turns, busy, send, stop, retry, reset };
}

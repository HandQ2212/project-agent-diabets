/**
 * Đọc luồng NDJSON của `/api/chat/stream`. Cùng một code cho v1 (cả câu trả lời ~1 s trước `done`) và
 * v2 theo câu (REQ-DA-03), không cờ phiên bản. Sự kiện có `type` lạ hoặc sai kiểu → bỏ qua.
 */
import type { Source } from './types.ts';
import { toMemory, toSuggestion, type SessionMemory, type Suggestion } from './memory.ts';

export type StreamEvent =
  | { type: 'delta'; text: string }
  /** Tiến độ thật của Agent: nút vừa xong, nút chạy kế, trace tới lúc đó (chỉ khi yêu cầu gửi `stages: true`). */
  | { type: 'stage'; done: string | null; next: string | null; trace: string[] }
  | { type: 'done'; sources: Source[]; trace: string[]; memory: SessionMemory | null; suggestion: Suggestion | null }
  | { type: 'error' };

/** Chuẩn hoá một object JSON thành sự kiện UI hiểu; null = bỏ qua. */
export function toStreamEvent(raw: unknown): StreamEvent | null {
  if (!raw || typeof raw !== 'object') return null;
  const e = raw as Record<string, unknown>;
  if (e.type === 'delta') return typeof e.text === 'string' ? { type: 'delta', text: e.text } : null;
  const strings = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : []);
  const name = (v: unknown) => (typeof v === 'string' && v ? v : null);
  if (e.type === 'stage') {
    const [done, next] = [name(e.done), name(e.next)];
    return done || next ? { type: 'stage', done, next, trace: strings(e.trace) } : null;
  }
  if (e.type === 'done') {
    const sources = Array.isArray(e.sources) ? (e.sources as Source[]).filter(s => s && typeof s === 'object') : [];
    const trace = strings(e.trace);
    // memory/suggestion: Agent v2; backend cũ không gửi → null.
    return { type: 'done', sources, trace, memory: toMemory(e.memory), suggestion: toSuggestion(e.suggestion) };
  }
  if (e.type === 'error') return { type: 'error' };
  return null;
}

/** Bộ đệm dòng: nhận từng mẩu text, trả các sự kiện đã đủ dòng. JSON hỏng ném SyntaxError (→ ERR_SERVER). */
export class NdjsonEventReader {
  private buffer = '';

  push(chunk: string): StreamEvent[] {
    this.buffer += chunk;
    const lines = this.buffer.split('\n');
    this.buffer = lines.pop() ?? '';
    return this.parse(lines);
  }

  /** Gọi khi luồng đóng: xử lý dòng cuối không có `\n`. */
  flush(): StreamEvent[] {
    const rest = this.buffer;
    this.buffer = '';
    return this.parse([rest]);
  }

  private parse(lines: string[]): StreamEvent[] {
    const out: StreamEvent[] = [];
    for (const line of lines) {
      if (!line.trim()) continue;
      const ev = toStreamEvent(JSON.parse(line));
      if (ev) out.push(ev);
    }
    return out;
  }
}

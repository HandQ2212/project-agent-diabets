/**
 * Đọc luồng NDJSON của `/api/chat/stream` (giao thức v1, xem REBUILD.md).
 * Sự kiện có `type` lạ hoặc sai kiểu bị bỏ qua để backend có thể thêm sự kiện mới mà không làm hỏng UI.
 */
export type StreamEvent =
  | { type: 'delta'; text: string }
  | { type: 'clarify'; questions: string[] }
  | { type: 'emergency'; text: string }
  | { type: 'done'; trace: string[] }
  | { type: 'error' };

const strings = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : []);

/** Chuẩn hoá một object JSON thành sự kiện UI hiểu; null = bỏ qua. */
export function toStreamEvent(raw: unknown): StreamEvent | null {
  if (!raw || typeof raw !== 'object') return null;
  const e = raw as Record<string, unknown>;
  switch (e.type) {
    case 'delta':
      return typeof e.text === 'string' ? { type: 'delta', text: e.text } : null;
    case 'emergency':
      return typeof e.text === 'string' ? { type: 'emergency', text: e.text } : null;
    case 'clarify': {
      const questions = strings(e.questions);
      return questions.length ? { type: 'clarify', questions } : null;
    }
    case 'done':
      return { type: 'done', trace: strings(e.trace) };
    case 'error':
      return { type: 'error' };
    default:
      return null;
  }
}

/** Bộ đệm dòng: nhận từng mẩu text, trả các sự kiện đã đủ dòng. JSON hỏng ném SyntaxError. */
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

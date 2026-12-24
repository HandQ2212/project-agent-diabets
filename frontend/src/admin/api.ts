/** Gọi API quản lý. Phiên hết hạn (401) thì báo cho trang chính để hiện lại ô đăng nhập. */
import { ERR_GENERIC, friendlyError, HttpError, readDetail } from '../api.ts';

export type Step = 'read' | 'chunk' | 'embed' | 'write';
export type Item = {
  id: string; kind: 'pdf' | 'note'; title: string; size: number; added_at: string;
  status: 'queued' | 'running' | 'done' | 'failed'; step: Step | null; done: number; total: number;
  error: string | null; retry?: boolean; stored: number; enabled: boolean;
  result: { chunks: number; pages: number; dim: number; links: number; entities: string[] } | null;
};
export type Cypher = { state: 'idle' | 'waiting' | 'running' | 'done' | 'failed'; at: string | null };
export type Knowledge = { online: boolean; items: Item[]; core: { kind: 'summary' | 'pdf' | 'web'; chunks: number; sources: number }[]; cypher: Cypher };
export type Chunk = { id: string; page: number | null; section: string; text: string; dim: number; vector: number[]; entities: string[] };
export type Entity = { id: string; name: string; kind: string; aliases: string[]; added: boolean };
export type Relation = { from: string; type: string; to: string; threshold: string | null; note: string | null; source_url: string | null; added: boolean };
export type Graph = { entities: Entity[]; relations: Relation[]; kinds: Record<string, string>; relation_types: Record<string, string> };
export type Probe = {
  question: string; restored: string; dim: number; vector: number[]; entities: string[];
  results: { id: string; title: string; text: string; page: number | null; score: number; threshold: number; state: 'used' | 'spare' | 'below' | 'off' }[];
};
export type Usage = { enabled: boolean; rows: { day: string; kind: string; n: number; total_ms: number }[] };

export const SIGNED_OUT = 'quan-ly:het-phien';

export async function call<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const file = body instanceof Blob;
  const r = await fetch('/api/admin' + path, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': file ? 'application/pdf' : 'application/json' },
    body: body === undefined ? undefined : file ? body : JSON.stringify(body)
  });
  if (!r.ok) {
    if (r.status === 401 && path !== '/login') window.dispatchEvent(new Event(SIGNED_OUT));
    throw new HttpError(r.status, await readDetail(r));
  }
  return r.json();
}

/** Lỗi của API quản lý đã là tiếng Việt, kể cả mã 5xx (vd "Neo4j chưa chạy"), nên hiện nguyên. */
export function message(e: unknown): string {
  if (e instanceof HttpError && typeof e.detail === 'string') return e.detail;
  if (e instanceof HttpError && e.status === 422) return 'Có ô chưa đúng. Kiểm tra lại rồi gửi.';
  if (e instanceof HttpError && e.status === 413) return 'File lớn hơn 50 MB.';
  return friendlyError(e) || ERR_GENERIC;
}

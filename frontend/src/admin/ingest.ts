/** Sáu bước nạp một tài liệu, viết cho người quản lý đọc: làm gì, vì sao, nằm ở file nào. */
import type { Cypher, Item } from './api.ts';

export type StepId = 'receive' | 'read' | 'chunk' | 'embed' | 'write' | 'cypher';
export type StepState = 'todo' | 'now' | 'done' | 'failed';
export const INGEST: { id: StepId; name: string; what: string; why: string; file: string }[] = [
  { id: 'receive', name: 'Nhận file', what: 'Kiểm tra đúng là PDF và chưa có trong kho.',
    why: 'Nạp hai lần cùng một file thì câu trả lời sẽ lặp lại một nguồn.', file: 'backend/app/admin.py' },
  { id: 'read', name: 'Đọc chữ', what: 'Lấy chữ của từng trang, giữ bố cục.',
    why: 'Máy không tìm được trong ảnh trang giấy, chỉ tìm được trong chữ. Giữ bố cục để số trong bảng không rời tên cột.', file: 'ml/add_knowledge.py' },
  { id: 'chunk', name: 'Chia đoạn', what: 'Cắt theo từng mục, mỗi đoạn tối đa 1.000 ký tự.',
    why: 'Mỗi lần trả lời chỉ đọc vài đoạn đúng ý, không đọc cả cuốn. Đoạn vẫn nhớ tên mục và số trang.', file: 'ml/ingest_pdf.py' },
  { id: 'embed', name: 'Tạo vector', what: 'Mô hình bge-m3 đổi mỗi đoạn thành 1.024 con số.',
    why: 'Hai đoạn gần nghĩa có dãy số gần nhau, nên hỏi "tiểu đường" vẫn tìm ra "đái tháo đường".', file: 'backend/app/rag.py' },
  { id: 'write', name: 'Ghi vào Neo4j', what: 'Lưu các đoạn và nối với khái niệm được nhắc tới trong đồ thị.',
    why: 'Ghi trong một giao dịch: hoặc vào đủ, hoặc không vào gì, nên hỏi đáp không bao giờ gặp tài liệu nạp dở.', file: 'ml/add_knowledge.py' },
  { id: 'cypher', name: 'Cập nhật file Cypher', what: 'Xuất lại toàn bộ Neo4j ra knowledge_graph.cypher.',
    why: 'Đây là bản sao lưu. Chạy file này là dựng lại được cả kho ở máy khác.', file: 'ml/export_graph.py' }
];

export const isActive = (i: Item) => i.status === 'queued' || i.status === 'running';

/** Trạng thái từng bước của một tài liệu, suy từ tiến độ máy chủ báo. */
export function stepStates(item: Item, cypher: Cypher): Record<StepId, StepState> {
  const order: StepId[] = ['receive', 'read', 'chunk', 'embed', 'write'];
  const at = item.status === 'done' ? order.length : item.step ? order.indexOf(item.step) : 1;
  const states = Object.fromEntries(order.map((id, i) => [id,
    i < at ? 'done' : i > at || item.status === 'queued' ? 'todo' : item.status === 'failed' ? 'failed' : 'now'])) as Record<StepId, StepState>;
  states.cypher = item.status !== 'done' ? 'todo' : cypher.state === 'failed' ? 'failed'
    : cypher.state === 'waiting' || cypher.state === 'running' ? 'now' : 'done';
  return states;
}

/** Kết quả thật của từng bước, hiện dưới tên bước. */
export function stepDetail(id: StepId, item: Item, state: StepState): string {
  const r = item.result;
  if (state === 'failed') return id === 'cypher' ? 'Chưa xuất được. Tài liệu vẫn đã vào Neo4j.' : item.error ?? '';
  if (state === 'now' && item.step === id && item.total > 1) {
    const unit = { read: 'trang', chunk: 'đoạn', embed: 'đoạn' }[id as string] ?? '';
    return `${item.done}/${item.total} ${unit}`.trim();
  }
  if (state !== 'done') return '';
  if (id === 'receive') return item.kind === 'pdf' ? size(item.size) : `${item.size} ký tự`;
  if (!r) return '';
  if (id === 'read') return r.pages ? `${r.pages} trang có nội dung dùng được` : 'Đoạn viết tay';
  if (id === 'chunk') return `${r.chunks} đoạn`;
  if (id === 'embed') return `${r.chunks} vector, mỗi vector ${r.dim} số`;
  if (id === 'write') return r.entities.length ? `Nối với ${r.entities.length} khái niệm: ${r.entities.slice(0, 5).join(', ')}${r.entities.length > 5 ? '…' : ''}` : 'Không nhắc tới khái niệm nào trong đồ thị';
  return '';
}

export const size = (bytes: number) => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1).replace('.', ',')} MB`;
export const when = (iso: string) => new Date(iso).toLocaleString('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });

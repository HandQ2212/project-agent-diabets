/** Gộp số đếm theo ngày thành các con số của trang Thống kê. */
import type { Usage } from './api.ts';

export const KIND: Record<string, string> = {
  answered: 'Trả lời từ tài liệu', conversation: 'Chào hỏi, hỏi về hệ thống', no_source: 'Không tìm thấy tài liệu',
  blocked_emergency: 'Chuyển hướng gọi cấp cứu', blocked_medication_dosage: 'Từ chối vì hỏi liều thuốc',
  blocked_pii_sensitive: 'Từ chối vì có thông tin cá nhân', blocked_prompt_injection: 'Từ chối vì chứa lệnh điều khiển', error: 'Lỗi hệ thống'
};

export function summarize(rows: Usage['rows'], today: string, days = 14) {
  const end = new Date(`${today}T00:00:00Z`).getTime();
  const daily = Array.from({ length: days }, (_, i) => {
    const day = new Date(end - (days - 1 - i) * 86_400_000).toISOString().slice(0, 10);
    return { day, n: rows.filter(r => r.day === day).reduce((s, r) => s + r.n, 0) };
  });
  const kinds = new Map<string, { n: number; ms: number }>();
  rows.forEach(r => { const k = kinds.get(r.kind) ?? { n: 0, ms: 0 }; kinds.set(r.kind, { n: k.n + r.n, ms: k.ms + r.total_ms }); });
  const total = daily.reduce((s, d) => s + d.n, 0);
  const table = [...kinds].map(([kind, k]) => ({ kind, n: k.n, seconds: k.ms / k.n / 1000 })).sort((a, b) => b.n - a.n);
  return { daily, total, table, count: (kind: string) => kinds.get(kind)?.n ?? 0, seconds: table.find(r => r.kind === 'answered')?.seconds };
}

/** Mốc trên cùng của trục: số tròn nhỏ nhất (1, 2, 5 × 10ⁿ, hoặc 4 để chia đôi được) không thấp hơn giá trị lớn nhất. */
export function axisTop(max: number): number {
  for (let unit = 1; ; unit *= 10) for (const step of [2, 4, 10]) if (step * unit >= max) return step * unit;
}

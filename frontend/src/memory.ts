/**
 * Bộ nhớ phiên của Agent (Agent v2): chỉ số người dùng đã nêu và chủ đề đã tìm hiểu.
 * Chỉ giữ trong state React của tab (không lưu máy chủ, không localStorage); gửi lại mỗi lượt hỏi.
 * Hàm thuần để test bằng node --test.
 */
export type SessionMemory = { values: Record<string, number>; topics: number[] };
export type Suggestion = { topic: string; question: string };

export const EMPTY_MEMORY: SessionMemory = { values: {}, topics: [] };

/** Thứ tự và nhãn hiển thị; khóa lạ bị bỏ (backend cũng từ chối khóa lạ). */
const LABELS: [string, string, string][] = [
  ['age', 'Tuổi', ''], ['weight', 'Cân nặng', ' kg'], ['height', 'Chiều cao', ' cm'], ['bmi', 'BMI', ' kg/m²'],
  ['glucose', 'Glucose lúc đói', ' mg/dL'], ['hba1c', 'HbA1c', '%'], ['waist', 'Vòng eo', ' cm'],
  ['sbp', 'HA tâm thu', ' mmHg'], ['dbp', 'HA tâm trương', ' mmHg']
];
const KNOWN = new Set(LABELS.map(([k]) => k));

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

/** Chuẩn hoá `memory` từ sự kiện `done`; sai kiểu → null (giữ bộ nhớ cũ). */
export function toMemory(raw: unknown): SessionMemory | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  if (!r.values || typeof r.values !== 'object' || !Array.isArray(r.topics)) return null;
  const values: Record<string, number> = {};
  for (const [k, v] of Object.entries(r.values as Record<string, unknown>)) if (KNOWN.has(k) && isNum(v)) values[k] = v;
  const topics = (r.topics as unknown[]).filter((x): x is number => Number.isInteger(x) && (x as number) >= 0 && (x as number) < 4);
  return { values, topics: [...new Set(topics)].sort() };
}

export function toSuggestion(raw: unknown): Suggestion | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  return typeof r.topic === 'string' && typeof r.question === 'string' && r.question.length >= 2
    ? { topic: r.topic, question: r.question } : null;
}

const vn = (v: number) => (Math.round(v * 10) / 10).toString().replace('.', ',');

/** Nhãn chip, vd "BMI 26,4 kg/m²". */
export function memoryChips(m: SessionMemory): string[] {
  return LABELS.filter(([k]) => k in m.values).map(([k, label, unit]) => `${label} ${vn(m.values[k])}${unit}`);
}

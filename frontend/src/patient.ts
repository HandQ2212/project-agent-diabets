import { HttpError, readDetail } from './api';

export type Status = 'unknown' | 'no_diabetes' | 'prediabetes' | 'type1' | 'type2' | 'gestational' | 'other';
export type Timing = 'fasting' | 'pre_meal' | 'post_meal_2h' | 'bedtime' | 'random' | 'unknown';

export type Profile = {
  display_name: string;
  demo: boolean;
  diabetes_status: Status;
  status_source?: 'confirmed' | 'self_reported' | 'inferred' | null;
  birth_year?: number | null;
  sex?: 'male' | 'female' | null;
  pregnant?: boolean | null;
};
export type Patient = Profile & { id: string; created_at: string };
export type Consents = { store_health_data: boolean; use_in_chat: boolean };
export type Observation = {
  id: number; type: string; value: number; unit: string; timing: Timing; source: string;
  verification_level: string; measured_at: string;
};
export type Medication = { id: number; name: string; note: string; started_on?: string | null; stopped_on?: string | null };
export type Anomaly = { id: number; at: string; mgdl: number; score: number; reason: string };
export type Report = {
  n: number; days: number; mean: number | null; sd: number | null; cv: number | null;
  ranges: Record<string, number>;
  by_timing: Record<string, { n: number; mean: number; min: number; max: number }>;
  fasting_slope_per_week: number | null; fasting_slope_ci: [number, number] | null;
  recent_vs_previous: { recent_mean: number; previous_mean: number } | null;
  patterns: string[]; anomalies: Anomaly[]; model_note: string;
};
export type Monitoring = {
  report: Report; hba1c: Observation[];
  readings: { id: number; mgdl: number; timing: Timing; at: string; source: string }[];
};

export type ForecastPoint = { minutes: number; value: number; low: number; high: number; hypo_alarm: boolean };
export type ForecastResponse = {
  demo: boolean;
  cgm: { at: string; mgdl: number }[];
  forecast: { at: string; last: number; points: ForecastPoint[]; hypo_warning: string | null; model: string; caution: string } | null;
  reason: string | null;
};

export const STATUS_LABEL: Record<Status, string> = {
  unknown: 'Chưa rõ', no_diabetes: 'Chưa được chẩn đoán', prediabetes: 'Tiền đái tháo đường',
  type1: 'Đái tháo đường típ 1', type2: 'Đái tháo đường típ 2', gestational: 'Đái tháo đường thai kỳ', other: 'Thể khác',
};
export const TIMING_LABEL: Record<Timing, string> = {
  fasting: 'Lúc đói', pre_meal: 'Trước ăn', post_meal_2h: 'Sau ăn 2 giờ', bedtime: 'Trước ngủ', random: 'Ngẫu nhiên',
  unknown: 'Không rõ',
};

const KEY = 'dcis.patient_id';

/** Id hồ sơ trên trình duyệt này. Bộ nhớ trình duyệt có thể bị chặn → luôn bọc try/catch. */
export function getPatientId(): string | null {
  try { return localStorage.getItem(KEY); } catch { return null; }
}
export function setPatientId(id: string | null) {
  try {
    if (id) localStorage.setItem(KEY, id); else localStorage.removeItem(KEY);
  } catch { /* chế độ riêng tư: chỉ giữ trong phiên */ }
  dispatchEvent(new Event('dcis-patient'));
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`/api/patients${path}`, {
    ...init, headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  });
  if (!r.ok) throw new HttpError(r.status, await readDetail(r));
  return r.json() as Promise<T>;
}

export const api = {
  create: (p: Profile) => call<Patient>('', { method: 'POST', body: JSON.stringify(p) }),
  demo: () => call<{ id: string }>('/demo', { method: 'POST' }),
  get: (id: string) => call<{ patient: Patient; consents: Consents }>(`/${id}`),
  update: (id: string, p: Profile) => call<Patient>(`/${id}`, { method: 'PUT', body: JSON.stringify(p) }),
  remove: (id: string) => call<{ deleted: boolean }>(`/${id}`, { method: 'DELETE' }),
  consent: (id: string, purpose: keyof Consents, granted: boolean) =>
    call<Consents>(`/${id}/consents`, { method: 'POST', body: JSON.stringify({ purpose, granted }) }),
  addObservation: (id: string, o: { type: string; value: number; unit: string; timing: Timing; measured_at: string; source: string }) =>
    call<Observation>(`/${id}/observations`, { method: 'POST', body: JSON.stringify(o) }),
  deleteObservation: (id: string, oid: number) => call(`/${id}/observations/${oid}`, { method: 'DELETE' }),
  medications: (id: string) => call<Medication[]>(`/${id}/medications`),
  addMedication: (id: string, m: { name: string; note: string }) =>
    call<Medication>(`/${id}/medications`, { method: 'POST', body: JSON.stringify(m) }),
  monitoring: (id: string) => call<Monitoring>(`/${id}/monitoring`),
  forecast: (id: string) => call<ForecastResponse>(`/${id}/forecast`),
  demoCgm: (id: string, scenario: 'stable' | 'falling') =>
    call<{ added: number }>(`/${id}/demo-cgm`, { method: 'POST', body: JSON.stringify({ scenario }) }),
  uploadCgm: async (id: string, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    const r = await fetch(`/api/patients/${id}/cgm/upload`, {
      method: 'POST',
      body: fd,
    });
    if (!r.ok) throw new HttpError(r.status, await readDetail(r));
    return r.json() as Promise<{
      count: number;
      metrics: {
        n: number;
        span_days: number;
        sufficient: boolean;
        mean: number;
        sd: number;
        cv: number;
        gmi: number;
        tir: number;
        tbr_70: number;
        tbr_54: number;
        tar_180: number;
        tar_250: number;
      };
    }>;
  },
  exportAll: (id: string) => call<unknown>(`/${id}/export`),
};

/** Thông điệp lỗi từ API (đã Việt hoá ở máy chủ) hoặc thông điệp chung. */
export function apiMessage(e: unknown): string {
  if (e instanceof HttpError && typeof e.detail === 'string') return e.detail;
  if (e instanceof HttpError && e.status === 422) return 'Dữ liệu chưa hợp lệ, hãy kiểm tra lại.';
  if (e instanceof TypeError) return 'Không kết nối được tới máy chủ.';
  return 'Chưa xử lý được yêu cầu. Vui lòng thử lại.';
}

/** Xếp khoảng đường huyết (mg/dL) theo ADA để tô màu. */
export function band(mgdl: number): 'very_low' | 'low' | 'in_range' | 'high' | 'very_high' {
  if (mgdl < 54) return 'very_low';
  if (mgdl < 70) return 'low';
  if (mgdl <= 180) return 'in_range';
  if (mgdl <= 250) return 'high';
  return 'very_high';
}

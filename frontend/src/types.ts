import type { Suggestion } from './memory.ts';

/** Sự kiện đồ thị đi kèm nguồn `curated_graph` (B-3, backend chưa có – UI chạy được khi thiếu). */
export type GraphFact = { from: string; type: string; to: string; threshold?: string | number | null };

export type Source = {
  title: string;
  url: string;
  topic?: string;
  review_status?: string | null;
  fetched_at?: string | null;
  /** B-2 (chưa có ở backend): cơ quan ban hành. */
  publisher?: string | null;
  /** B-3 (chưa có ở backend). */
  facts?: GraphFact[];
  /** Agent v2: nội dung kết quả tool (review_status 'tool_result'). */
  text?: string | null;
};

export type Answer = {
  answer?: string;
  sources?: Source[];
  trace?: string[];
  score?: number;
  classification?: number;
  threshold?: number;
  topic?: string;
  /** Trang Mô phỏng RL: số thứ tự chủ đề DQN chọn, -1 khi đã học hết. */
  action?: number;
  disclaimer?: string;
  meaning?: string;
  model?: string;
  status?: string;
  message?: string;
  policy_overridden?: boolean;
};

export type ChatTurn = {
  role: 'user' | 'assistant';
  content: string;
  sources?: Source[];
  trace?: string[];
  /** Thông điệp lỗi đã Việt hoá; có giá trị nghĩa là lượt này bị lỗi. */
  error?: string;
  stopped?: boolean;
  done?: boolean;
  /** Agent v2: Learning Agent (DQN) gợi ý câu hỏi kế tiếp. */
  suggestion?: Suggestion | null;
};

export type HealthStatus = {
  status: string;
  models: { symptoms: boolean; brfss: boolean; nhanes_research: boolean; nhanes15_research: boolean };
  rl: boolean;
  services?: { neo4j: boolean; ollama: boolean };
};

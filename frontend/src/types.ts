export type Role = 'user' | 'assistant';

export type ChatTurn = {
  role: Role;
  content: string;
  /** Câu hỏi gợi ý từ engine (Clinical Interview) — hiện thành nút trả lời nhanh. */
  clarify?: string[];
  /** Thông điệp cấp cứu từ Safety Gate — hiện banner nổi bật. */
  emergency?: string;
  trace?: string[];
  /** Thông điệp lỗi đã Việt hoá; có giá trị nghĩa là lượt này bị lỗi. */
  error?: string;
  stopped?: boolean;
  done?: boolean;
};

export type HealthStatus = {
  status: string;
  engine: { name: string; ready: boolean };
};

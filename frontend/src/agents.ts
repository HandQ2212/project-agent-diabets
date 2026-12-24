/** Tám Agent/tool của hệ thống và trạng thái của chúng trong một lượt trả lời. Hàm thuần, test bằng node --test. */
import { groupTrace, type StepStatus } from './trace.ts';

export type AgentKey = 'rules' | 'planner' | 'calculator' | 'prediction' | 'knowledge' | 'graph' | 'learning' | 'response';
export type SegState = 'idle' | 'run' | Exclude<StepStatus, 'none'>;

export type AgentInfo = { key: AgentKey; label: string; tech: string; desc: string; reads: string };

export const AGENTS: AgentInfo[] = [
  { key: 'rules', label: 'Kiểm tra an toàn', tech: 'Rule Agent', reads: 'Luật viết sẵn',
    desc: 'Gặp dấu hiệu cấp cứu thì bảo gọi 115 ngay. Hỏi liều thuốc hoặc gửi thông tin cá nhân thì dừng và giải thích.' },
  { key: 'planner', label: 'Lập kế hoạch', tech: 'Planner Agent', reads: 'Câu hỏi và bộ nhớ phiên',
    desc: 'Đọc các chỉ số trong câu hỏi, nhớ cả chỉ số bạn đã nói trước đó, rồi chọn công cụ cần dùng.' },
  { key: 'calculator', label: 'Máy tính y khoa', tech: 'Tool', reads: 'Chỉ số bạn nhập',
    desc: 'Tính BMI, đổi đơn vị đường huyết và HbA1c, so chỉ số của bạn với ngưỡng chẩn đoán.' },
  { key: 'prediction', label: 'Mô hình dự đoán', tech: 'Prediction Agent · PyTorch', reads: 'Khảo sát NHANES Hoa Kỳ',
    desc: 'Mạng nơ-ron và gradient boosting cùng so hồ sơ với dữ liệu khảo sát khi có tuổi, BMI và một trong hai xét nghiệm đường huyết lúc đói, HbA1c. Hai bên khác nhau thì báo là chưa chắc.' },
  { key: 'knowledge', label: 'Tìm tài liệu', tech: 'Knowledge Agent · RAG', reads: 'Neo4j',
    desc: 'Tìm những đoạn tài liệu y khoa gần nghĩa nhất, bỏ đoạn viết cho nhóm khác như thai phụ hay người nằm viện.' },
  { key: 'graph', label: 'Tra đồ thị tri thức', tech: 'Knowledge Graph Agent · Neo4j', reads: 'Neo4j',
    desc: 'Tra bằng Cypher xem triệu chứng, yếu tố nguy cơ và biến chứng liên quan với nhau thế nào.' },
  { key: 'learning', label: 'Gợi ý chủ đề', tech: 'Learning Agent · DQN', reads: 'Chủ đề đã hỏi trong phiên',
    desc: 'Mô hình DQN gợi ý chủ đề nên tìm hiểu tiếp, không gợi lại chủ đề bạn đã hỏi.' },
  { key: 'response', label: 'Viết câu trả lời', tech: 'Response Agent · LLM', reads: 'Kết quả của các Agent trên',
    desc: 'Viết lời giải thích như bác sĩ nói với người bệnh, và bỏ câu nào có con số không khớp tài liệu.' }
];

export type AgentStates = Record<AgentKey, SegState>;

const BY_NAME: Record<string, AgentKey> = {
  'Rule Agent': 'rules', 'Planner Agent': 'planner', 'Máy tính y khoa': 'calculator', 'Công cụ lập kế hoạch': 'planner', 'Prediction Agent': 'prediction',
  'Knowledge Agent': 'knowledge', 'Knowledge Graph Agent': 'graph', 'Learning Agent': 'learning',
  'Response Agent': 'response', 'Conversation Agent': 'response'
};

/** Tên nút LangGraph (sự kiện `stage`) → Agent hiển thị; blocked/conversation/finish đều dẫn tới câu trả lời. */
export const agentOfNode = (node: string | null | undefined): AgentKey | null =>
  !node ? null : AGENTS.some(a => a.key === node) ? (node as AgentKey)
    : ['blocked', 'conversation', 'finish'].includes(node) ? 'response' : null;

export const agentOfName = (name: string): AgentKey | null => BY_NAME[name] ?? null;

/** Trạng thái từng Agent theo trace; `running` là Agent đang chạy (chỉ có khi máy chủ báo). */
export function agentStates(trace?: string[], running?: AgentKey | null): AgentStates {
  const out = Object.fromEntries(AGENTS.map(a => [a.key, 'idle'])) as AgentStates;
  for (const g of groupTrace(trace)) {
    const key = agentOfName(g.name);
    if (key) out[key] = g.status === 'none' ? 'ok' : g.status;
  }
  if (running) out[running] = 'run';
  return out;
}

export type SecondOpinion = { score: number; threshold: number; agree: boolean };
export type PredictionResult = { model: string; score: number; threshold: number; second?: SecondOpinion };

/** Điểm của Prediction Agent trong chat, đọc từ trace; không chạy mô hình → null. */
export function predictionOf(trace?: string[]): PredictionResult | null {
  for (const line of trace ?? []) {
    const m = line.match(/^Prediction Agent \((CNN|MLP), điểm ([\d.]+), ngưỡng ([\d.]+)(?:; gradient boosting ([\d.]+), ngưỡng ([\d.]+): (đồng ý|khác nhau))?\)$/);
    if (m) return {
      model: m[1] === 'CNN' ? 'CNN 1D' : m[1], score: Number(m[2]), threshold: Number(m[3]),
      ...(m[4] && { second: { score: Number(m[4]), threshold: Number(m[5]), agree: m[6] === 'đồng ý' } })
    };
  }
  return null;
}

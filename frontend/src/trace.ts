/**
 * Phân tích trace của hệ đa Agent (REQ-DA-04 design-ui.md mục 2c). Hàm thuần, không phụ thuộc React.
 * Dùng chung cho NDJSON v1 và stream theo câu v2 (REQ-DA-03): chỉ đọc `done.trace`, không cần cờ phiên bản.
 */
import { t, joinNums, type CopyKey } from './copy.ts';

export type AnswerOutcomeKind =
  | 'rule-blocked' | 'conversation' | 'no-source' | 'links-only'
  | 'number-blocked' | 'number-filtered' | 'verified' | 'unchecked';

export type AnswerOutcome = {
  kind: AnswerOutcomeKind;
  category?: 'EMERGENCY' | 'MEDICATION_DOSAGE' | 'PII_SENSITIVE' | 'PROMPT_INJECTION' | string;
  regenerated?: boolean;
  removed?: number;
  total?: number;
  unsupported?: string[];
  docs?: number;
  facts?: number;
  linkedDocs?: number;
};

/** Trạng thái một bước: ok ✓, skip –, warn !, blocked ✕, none (không icon). */
export type StepStatus = 'ok' | 'skip' | 'warn' | 'blocked' | 'none';

export type TraceGroup = {
  /** Tên agent gốc từ backend (dùng chọn màu). */
  name: string;
  /** Nhãn tiếng Việt, hoặc nguyên văn nếu agent lạ. */
  label: string;
  /** Phụ đề nhỏ (tên agent kỹ thuật), có thể rỗng. */
  subtitle: string;
  status: StepStatus;
  details: string[];
};

const LINE = /^(.*?)\s*\((.*)\)\s*$/;

export function parseLine(line: string): { name: string; detail: string } {
  const m = line.match(LINE);
  return { name: (m ? m[1] : line).trim(), detail: m ? m[2].trim() : '' };
}

const RULE_BLOCKED = /^Rule Agent \(Blocked:\s*(\w+)\)$/i;
const NUM_BLOCKED = /Number check: blocked(?:, unsupported: ?(.*?))?\)?$/i;
const NUM_FILTERED = /Number check: filtered (\d+)\/(\d+) sentences?(?:, unsupported: ?(.*?))?\)?$/i;
const NUM_REGENERATED = /Number check: regenerated(?:, unsupported: ?(.*?))?\)?$/i;
const NUM_PASSED = /Number check: passed/i;
const RETRIEVED = /^Knowledge Agent \(Retrieved (\d+) sources?\)$/i;
const FACTS = /^Knowledge Graph Agent \((\d+) facts?,\s*\+(\d+) linked docs?\)$/i;

/** Tách danh sách số backend nối bằng ", " (số thập phân kiểu "6,5" không có khoảng trắng nên không bị tách). */
export function splitNums(raw: string | undefined): string[] {
  if (!raw) return [];
  return raw.split(', ').map(s => s.trim()).filter(Boolean);
}

/** Phân loại kết quả của một lượt trả lời theo bảng quyết định 2c (gặp điều kiện đầu tiên thì dừng). */
export function answerOutcome(trace: string[] | undefined): AnswerOutcome {
  const lines = (trace ?? []).map(s => s.trim());
  const counts: Pick<AnswerOutcome, 'docs' | 'facts' | 'linkedDocs'> = {};
  for (const line of lines) {
    const r = line.match(RETRIEVED);
    if (r) counts.docs = Number(r[1]);
    const f = line.match(FACTS);
    if (f) { counts.facts = Number(f[1]); counts.linkedDocs = Number(f[2]); }
  }
  const find = (re: RegExp) => {
    for (const line of lines) { const m = line.match(re); if (m) return m; }
    return null;
  };

  const rule = find(RULE_BLOCKED);
  if (rule) return { kind: 'rule-blocked', category: rule[1].toUpperCase(), ...counts }; // category chuẩn hoá chữ hoa (TC-BUG2.6)
  if (lines.some(l => parseLine(l).name === 'Conversation Agent')) return { kind: 'conversation', ...counts };
  const blocked = find(NUM_BLOCKED);
  if (blocked) return { kind: 'number-blocked', unsupported: splitNums(blocked[1]), ...counts };
  const filtered = find(NUM_FILTERED);
  if (filtered) {
    return { kind: 'number-filtered', removed: Number(filtered[1]), total: Number(filtered[2]), unsupported: splitNums(filtered[3]), ...counts };
  }
  if (lines.includes('Response Agent (No source)')) return { kind: 'no-source', ...counts };
  if (lines.includes('Response Agent (Links to unreviewed sources)')) return { kind: 'links-only', ...counts };
  const regen = find(NUM_REGENERATED);
  if (regen) return { kind: 'verified', regenerated: true, unsupported: splitNums(regen[1]), ...counts };
  if (find(NUM_PASSED)) return { kind: 'verified', regenerated: false, ...counts };
  return { kind: 'unchecked', ...counts };
}

/** Sửa BUG-1: chỉ Rule Agent chặn mới là chặn an toàn; "Number check: blocked" KHÔNG phải. */
export const isBlockedTrace = (trace?: string[]) => answerOutcome(trace).kind === 'rule-blocked';

/** Chỉ EMERGENCY mới hiện Gọi 115 (BUG-2). */
export const needsEmergencyCall = (o: AnswerOutcome) => o.kind === 'rule-blocked' && o.category?.toUpperCase() === 'EMERGENCY';

type Translated = { text: string; status: StepStatus };

const BLOCKED_KEYS: Record<string, CopyKey> = {
  EMERGENCY: 'trace.d.blocked.emergency',
  MEDICATION_DOSAGE: 'trace.d.blocked.dosage',
  PII_SENSITIVE: 'trace.d.blocked.pii',
  PROMPT_INJECTION: 'trace.d.blocked.injection'
};

const DETAILS: [RegExp, (m: RegExpMatchArray) => Translated][] = [
  [/^Approved$/i, () => ({ text: t('trace.d.approved'), status: 'ok' })],
  [/^Blocked:\s*(\w+)$/i, m => ({ text: t(BLOCKED_KEYS[m[1].toUpperCase()] ?? 'trace.d.blocked.other'), status: 'blocked' })],
  [/^Blocked\b/i, () => ({ text: t('trace.d.blocked.other'), status: 'blocked' })],
  [/^Retrieved (\d+) sources?$/i, m => Number(m[1]) > 0
    ? { text: t('trace.d.retrieved', { n: Number(m[1]) }), status: 'ok' }
    : { text: t('trace.d.retrieved0'), status: 'skip' }],
  [/^(\d+) facts?,\s*\+(\d+) linked docs?$/i, m => ({
    text: t('trace.d.facts', { n: Number(m[1]) }) + (Number(m[2]) > 0 ? t('trace.d.factsLinked', { m: Number(m[2]) }) : ''),
    status: Number(m[1]) > 0 ? 'ok' : 'skip'
  })],
  [/^No matching entity$/i, () => ({ text: t('trace.d.noEntity'), status: 'skip' })],
  [/^Skipped:\s*no relevant source$/i, () => ({ text: t('trace.d.graphSkipped'), status: 'skip' })],
  [/^Cited Generation$/i, () => ({ text: t('trace.d.cited'), status: 'ok' })],
  [/^Curated answer$/i, () => ({ text: 'Trả lời bằng câu soạn sẵn từ tài liệu', status: 'ok' })],
  [/^Calculated$/i, () => ({ text: 'Trả lời bằng kết quả tính', status: 'ok' })],
  [/^(thuc-don|goi-y-bua|bua-phu)/, () => ({ text: 'Ghép thực đơn theo điều bạn kể', status: 'ok' })],
  [/^lich-tap/, () => ({ text: 'Lập lịch tập theo điều bạn kể', status: 'ok' })],
  [/^tap-theo-chi-so$/, () => ({ text: 'So đường huyết với mức nên tập', status: 'ok' })],
  [/^Key fact: .+$/i, () => ({ text: 'Dùng con số đã soạn sẵn từ tài liệu', status: 'ok' })],
  [/^No source$/i, () => ({ text: t('trace.d.nosource'), status: 'ok' })],
  [/^Links to unreviewed sources$/i, () => ({ text: t('trace.d.linksOnly'), status: 'ok' })],
  [/^Safety Directive$/i, () => ({ text: t('trace.d.safety'), status: 'ok' })],
  [/^Number check: passed$/i, () => ({ text: t('trace.d.num.passed'), status: 'ok' })],
  [/^Number check: regenerated(?:, unsupported: ?(.*))?$/i, m => ({
    text: t('trace.d.num.regenerated', { nums: joinNums(splitNums(m[1])) }), status: 'warn'
  })],
  [/^Number check: filtered (\d+)\/(\d+) sentences?(?:, unsupported: ?(.*))?$/i, m => {
    const nums = splitNums(m[3]);
    const vars = { k: Number(m[1]), n: Number(m[2]), nums: joinNums(nums) };
    return { text: nums.length ? t('trace.d.num.filtered', vars) : t('trace.d.num.filteredNoNums', vars), status: 'warn' };
  }],
  [/^Number check: blocked(?:, unsupported: ?(.*))?$/i, m => ({
    text: t('trace.d.num.blocked', { nums: joinNums(splitNums(m[1])) }), status: 'blocked'
  })],
  [/^Attribution check: relabeled (\d+)$/i, m => ({ text: t('trace.d.relabeled', { n: Number(m[1]) }), status: 'warn' })],
  // Agent v2
  [/^(\d+) phép tính$/i, m => ({ text: `${m[1]} phép tính`, status: 'ok' })],
  [/^đối chiếu (\d+) chỉ số$/i, m => ({ text: `So ${m[1]} chỉ số với ngưỡng`, status: 'ok' })],
  [/^không có phép tính$/i, () => ({ text: 'Không cần tính', status: 'skip' })],
  [/^thiếu: (.*)$/i, m => ({ text: `Thiếu chỉ số: ${m[1]} – đã hỏi lại bạn`, status: 'warn' })],
  [/^(CNN|MLP), điểm ([\d.]+), ngưỡng ([\d.]+); gradient boosting ([\d.]+), ngưỡng ([\d.]+): (đồng ý|khác nhau)$/i, m => {
    const vn = (x: string) => x.replace('.', ',');
    return {
      text: `Mô hình ${m[1] === 'CNN' ? 'CNN 1D' : m[1]}: điểm ${vn(m[2])} / ngưỡng ${vn(m[3])}. Ý kiến thứ hai (gradient boosting): `
        + `${vn(m[4])} / ngưỡng ${vn(m[5])}, ${m[6] === 'đồng ý' ? 'cùng kết luận' : 'khác kết luận nên chat báo là chưa chắc'}`,
      status: m[6] === 'đồng ý' ? 'ok' : 'warn'
    };
  }],
  [/^(CNN|MLP), điểm ([\d.]+), ngưỡng ([\d.]+)$/i, m => ({
    text: `Mô hình ${m[1] === 'CNN' ? 'CNN 1D' : m[1]}: điểm ${m[2].replace('.', ',')} / ngưỡng ${m[3].replace('.', ',')}`, status: 'ok'
  })],
  [/^(chưa có mô hình|lỗi mô hình.*|bỏ qua.*)$/i, m => ({ text: m[1], status: 'skip' })],
  [/^DQN gợi ý: (.*)$/i, m => ({ text: `DQN gợi ý: ${m[1]}`, status: 'ok' })],
  [/^đã tìm hiểu đủ 4 chủ đề$/i, () => ({ text: 'Đã tìm hiểu đủ 4 chủ đề', status: 'skip' })],
  // SCR-4 (Mô phỏng RL) – giữ bản dịch cũ.
  [/^DQN Policy$/i, () => ({ text: 'Chính sách DQN chọn chủ đề', status: 'none' })],
  [/^All modules completed$/i, () => ({ text: 'Đã học hết các chủ đề', status: 'none' })]
];

/** Dịch phần chi tiết; không khớp mẫu nào thì giữ nguyên văn (không mất thông tin). */
export function translateDetail(detail: string): Translated {
  for (const [re, fn] of DETAILS) {
    const m = detail.match(re);
    if (m) return fn(m);
  }
  return { text: detail, status: 'none' };
}

const AGENTS: Record<string, { key: CopyKey; subtitle: string }> = {
  'Rule Agent': { key: 'trace.step.rule', subtitle: 'Rule Agent' },
  'Knowledge Agent': { key: 'trace.step.knowledge', subtitle: 'Knowledge Agent · RAG' },
  'Knowledge Graph Agent': { key: 'trace.step.graph', subtitle: 'Knowledge Graph Agent · Neo4j' },
  'Response Agent': { key: 'trace.step.response', subtitle: 'Response Agent · LLM' },
  'Conversation Agent': { key: 'trace.step.conversation', subtitle: 'Conversation Agent' },
  // Agent v2: Planner chọn tool; tool chạy theo kế hoạch.
  'Planner Agent': { key: 'trace.step.planner', subtitle: 'Planner Agent' },
  'Máy tính y khoa': { key: 'trace.step.calculator', subtitle: 'Tool · Calculator' },
  'Công cụ lập kế hoạch': { key: 'trace.step.daily', subtitle: 'Tool · Daily plan' },
  'Prediction Agent': { key: 'trace.step.prediction', subtitle: 'Prediction Agent · PyTorch' },
  'Learning Agent': { key: 'trace.step.learning', subtitle: 'Learning Agent · DQN' }
};

const SEVERITY: StepStatus[] = ['none', 'ok', 'skip', 'warn', 'blocked'];
const worst = (a: StepStatus, b: StepStatus) => (SEVERITY.indexOf(b) > SEVERITY.indexOf(a) ? b : a);

/**
 * Gộp các dòng liên tiếp cùng tên agent thành một bước có nhiều dòng chi tiết (C6).
 * Dòng không có chi tiết bị nuốt nếu bước đó có chi tiết khác. `keepCoordinator`: SCR-4 vẫn hiện Coordinator.
 */
export function groupTrace(trace: string[] | undefined, opts: { keepCoordinator?: boolean } = {}): TraceGroup[] {
  const groups: TraceGroup[] = [];
  for (const raw of trace ?? []) {
    const { name, detail } = parseLine(raw.trim());
    if (!name) continue;
    if (name === 'Coordinator' && !opts.keepCoordinator) continue;
    let g = groups[groups.length - 1];
    if (!g || g.name !== name) {
      const agent = AGENTS[name];
      g = { name, label: agent ? t(agent.key) : name, subtitle: agent?.subtitle ?? '', status: agent ? 'ok' : 'none', details: [] };
      groups.push(g);
    }
    if (!detail) continue;
    if (/^Safety Directive$/i.test(detail)) g.subtitle = 'Response Agent · câu soạn sẵn'; // nhánh chặn không gọi LLM
    const tr = translateDetail(detail);
    g.details.push(tr.text);
    if (AGENTS[name]) {
      const s = tr.status === 'none' ? 'ok' : tr.status;
      g.status = g.details.length === 1 ? s : worst(g.status, s);
    }
  }
  return groups;
}

/** Tương thích SCR-4 (`TracePipeline`): mỗi bước 1 dòng chi tiết. */
export type TraceStep = { name: string; detail: string; blocked: boolean };
export function formatTrace(trace: string[]): TraceStep[] {
  return groupTrace(trace, { keepCoordinator: true }).map(g => ({
    name: g.name, detail: g.details.join(' · '), blocked: g.status === 'blocked'
  }));
}

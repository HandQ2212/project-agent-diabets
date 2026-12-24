/** Agent v2 ở UI: bộ nhớ phiên, gợi ý Learning Agent, nhóm nguồn công cụ, các bước trace mới. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { toMemory, toSuggestion, memoryChips } from '../src/memory.ts';
import { toStreamEvent } from '../src/stream.ts';
import { groupSources } from '../src/sourceGrouping.ts';
import { predictionOf } from '../src/agents.ts';
import { groupTrace, answerOutcome } from '../src/trace.ts';

test('toMemory giữ khóa đã biết, bỏ khóa lạ / giá trị không phải số / chủ đề ngoài 0..3', () => {
  assert.deepEqual(toMemory({ values: { bmi: 26.4, ldl: 3, age: 'x', hba1c: 6.1 }, topics: [3, 0, 3, 9, 1.5] }),
    { values: { bmi: 26.4, hba1c: 6.1 }, topics: [0, 3] });
  assert.equal(toMemory(null), null);
  assert.equal(toMemory({ values: {} }), null);
});

test('memoryChips theo thứ tự cố định, số kiểu Việt Nam', () => {
  assert.deepEqual(memoryChips({ values: { hba1c: 6.1, bmi: 26.446, age: 48 }, topics: [] }),
    ['Tuổi 48', 'BMI 26,4 kg/m²', 'HbA1c 6,1%']);
  assert.deepEqual(memoryChips({ values: {}, topics: [1] }), []);
});

test('toSuggestion chỉ nhận topic + question hợp lệ', () => {
  assert.deepEqual(toSuggestion({ topic: 'Vận động thể chất', question: 'Nên vận động bao nhiêu?' }),
    { topic: 'Vận động thể chất', question: 'Nên vận động bao nhiêu?' });
  assert.equal(toSuggestion({ topic: 'x' }), null);
  assert.equal(toSuggestion(null), null);
});

test('sự kiện done mang memory và suggestion của Agent v2', () => {
  const ev = toStreamEvent({ type: 'done', sources: [], trace: [], disclaimer: 'x',
    memory: { values: { age: 55 }, topics: [3] }, suggestion: { topic: 'Ăn uống cân bằng', question: 'Ăn tinh bột thế nào?' } });
  assert.deepEqual(ev, { type: 'done', sources: [], trace: [], memory: { values: { age: 55 }, topics: [3] },
    suggestion: { topic: 'Ăn uống cân bằng', question: 'Ăn tinh bột thế nào?' } });
});

test('nguồn tool_result thành nhóm "tool" sau đồ thị, giữ số [n] gốc', () => {
  const groups = groupSources([
    { title: 'Chẩn đoán', url: 'https://a', review_status: 'curated' },
    { title: 'Đồ thị tri thức Neo4j: HbA1c', url: 'https://b', review_status: 'curated_graph' },
    { title: 'Prediction Agent: mô hình học sâu NHANES v2', url: 'tool://prediction', review_status: 'tool_result', text: 'Điểm 0,75' }
  ]);
  assert.deepEqual(groups.map(g => [g.kind, g.items.map(i => i.n)]), [['reviewed', [1]], ['graph', [2]], ['tool', [3]]]);
  assert.equal(groups[2].items[0].publisher, null);
});

const TRACE = [
  'Coordinator', 'Rule Agent', 'Rule Agent (Approved)',
  'Planner Agent (Máy tính y khoa [tính BMI] → Prediction Agent [có chỉ số BMI, HbA1c, tuổi] → Knowledge Agent → Knowledge Graph Agent → Learning Agent)',
  'Máy tính y khoa (1 phép tính)',
  'Prediction Agent (thiếu: BMI (hoặc cân nặng và chiều cao), glucose lúc đói)',
  'Knowledge Agent (Retrieved 3 sources)', 'Knowledge Graph Agent (4 facts, +2 linked docs)',
  'Learning Agent (DQN gợi ý: Vận động thể chất)', 'Response Agent (Cited Generation)', 'Response Agent (Number check: passed)'
];

test('trace Agent v2: mỗi Agent một bước có nhãn tiếng Việt và trạng thái', () => {
  const g = groupTrace(TRACE);
  assert.deepEqual(g.map(s => [s.label, s.status]), [
    ['Kiểm tra an toàn', 'ok'], ['Lập kế hoạch', 'ok'], ['Máy tính y khoa', 'ok'], ['Mô hình dự đoán', 'warn'],
    ['Tìm tài liệu', 'ok'], ['Tra đồ thị tri thức', 'ok'], ['Gợi ý chủ đề', 'ok'], ['Viết câu trả lời', 'ok']
  ]);
  assert.match(g[1].details[0], /^Máy tính y khoa \[tính BMI\] → Prediction Agent/);
  assert.equal(g[3].details[0], 'Thiếu chỉ số: BMI (hoặc cân nặng và chiều cao), glucose lúc đói – đã hỏi lại bạn');
  assert.equal(answerOutcome(TRACE).kind, 'verified');
});

test('trace Prediction Agent có ý kiến thứ hai: đọc cả hai điểm, bất đồng thì cảnh báo', () => {
  const line = (end: string) => `Prediction Agent (MLP, điểm 0.30, ngưỡng 0.29; gradient boosting 0.28, ngưỡng 0.31: ${end})`;
  assert.deepEqual(predictionOf([line('khác nhau')]),
    { model: 'MLP', score: 0.3, threshold: 0.29, second: { score: 0.28, threshold: 0.31, agree: false } });
  assert.equal(predictionOf([line('đồng ý')])?.second?.agree, true);
  const [differ] = groupTrace([line('khác nhau')]);
  assert.equal(differ.status, 'warn');
  assert.match(differ.details[0], /0,30 \/ ngưỡng 0,29.*0,28 \/ ngưỡng 0,31, khác kết luận/);
  assert.equal(groupTrace([line('đồng ý')])[0].status, 'ok');
});

test('trace Prediction Agent chạy được hiển thị điểm và ngưỡng kiểu Việt Nam', () => {
  const [step] = groupTrace(['Prediction Agent (CNN, điểm 0.75, ngưỡng 0.47)']);
  assert.deepEqual([step.details[0], step.status], ['Mô hình CNN 1D: điểm 0,75 / ngưỡng 0,47', 'ok']);
});

test('công cụ lập kế hoạch có bước riêng trong trace', () => {
  const steps = (id: string) => groupTrace([`Công cụ lập kế hoạch (${id})`]).map(s => [s.label, s.details[0], s.status]);
  assert.deepEqual(steps('thuc-don-mau'), [['Lập kế hoạch hằng ngày', 'Ghép thực đơn theo điều bạn kể', 'ok']]);
  assert.deepEqual(steps('lich-tap-mau'), [['Lập kế hoạch hằng ngày', 'Lập lịch tập theo điều bạn kể', 'ok']]);
  assert.deepEqual(steps('tap-theo-chi-so'), [['Lập kế hoạch hằng ngày', 'So đường huyết với mức nên tập', 'ok']]);
});

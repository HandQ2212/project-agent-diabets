/** Định dạng câu trả lời, trạng thái múi Agent và sự kiện stage. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseBlocks, parseInline } from '../src/richText.ts';
import { agentOfNode, agentStates, predictionOf } from '../src/agents.ts';
import { toStreamEvent } from '../src/stream.ts';
import { groupTrace } from '../src/trace.ts';

test('chữ đậm', () => {
  assert.deepEqual(parseInline('HbA1c **từ 6,5%** là cao.'), [{ text: 'HbA1c ' }, { text: 'từ 6,5%', bold: true }, { text: ' là cao.' }]);
});

test('chuỗi ** chưa đóng khi đang stream không lộ dấu sao', () => {
  assert.deepEqual(parseInline('a **b'), [{ text: 'a ' }, { text: 'b', bold: true }]);
});

test('đoạn, tiêu đề, danh sách lồng và danh sách số', () => {
  const b = parseBlocks('### Kết quả\nDòng một\nDòng hai\n\n- A\n  - con\n- B\n\n1. Một\n2) Hai');
  assert.deepEqual(b.map(x => x.kind), ['h', 'p', 'ul', 'ol']);
  assert.equal(b[2].kind === 'ul' && b[2].items.length, 2);
  assert.equal(b[2].kind === 'ul' && b[2].items[0].sub?.length, 1);
  assert.equal(b[3].kind === 'ol' && b[3].items.length, 2);
});

test('số âm, "- " trong câu và HTML lạ vẫn là chữ', () => {
  const b = parseBlocks('Mức 70-99 mg/dL <img src=x onerror=alert(1)>');
  assert.deepEqual(b, [{ kind: 'p', inline: [{ text: 'Mức 70-99 mg/dL <img src=x onerror=alert(1)>' }] }]);
});

const TRACE = ['Coordinator', 'Rule Agent', 'Rule Agent (Approved)', 'Planner Agent (Prediction Agent)',
  'Prediction Agent (CNN, điểm 0.75, ngưỡng 0.47)', 'Knowledge Agent (Retrieved 0 sources)'];

test('múi: xong / bỏ qua / đang chạy / không dùng', () => {
  const s = agentStates(TRACE, agentOfNode('graph'));
  assert.deepEqual([s.rules, s.prediction, s.knowledge, s.graph, s.calculator], ['ok', 'ok', 'skip', 'run', 'idle']);
  assert.equal(agentStates(['Rule Agent (Blocked: EMERGENCY)']).rules, 'blocked');
  assert.equal(agentOfNode('finish'), 'response');
  assert.equal(agentOfNode('lạ'), null);
});

test('điểm mô hình đọc từ trace; thiếu chỉ số → null', () => {
  assert.deepEqual(predictionOf(TRACE), { model: 'CNN 1D', score: 0.75, threshold: 0.47 });
  assert.equal(predictionOf(['Prediction Agent (thiếu: BMI)']), null);
});

test('sự kiện stage và bước đối chiếu tên cơ quan', () => {
  assert.deepEqual(toStreamEvent({ type: 'stage', done: 'rules', next: 'planner', trace: ['Coordinator'] }),
    { type: 'stage', done: 'rules', next: 'planner', trace: ['Coordinator'] });
  assert.equal(toStreamEvent({ type: 'stage' }), null);
  const g = groupTrace(['Response Agent (Attribution check: relabeled 2)'])[0];
  assert.equal(g.status, 'warn');
  assert.match(g.details[0], /sửa 2 câu/);
});

test('bảng Markdown → tiêu đề và các dòng; dòng thiếu ô được bù', () => {
  const b = parseBlocks('So sánh:\n\n| | Típ 1 | Típ 2 |\n| --- | :---: | --- |\n| Khởi phát | **Nhanh** | Chậm |\n| Tỷ lệ | Ít |\n\nNên đi khám.');
  assert.deepEqual(b.map(x => x.kind), ['p', 'table', 'p']);
  const t = b[1];
  assert.ok(t.kind === 'table');
  assert.deepEqual(t.head, [[], [{ text: 'Típ 1' }], [{ text: 'Típ 2' }]]);
  assert.deepEqual(t.rows, [[[{ text: 'Khởi phát' }], [{ text: 'Nhanh', bold: true }], [{ text: 'Chậm' }]], [[{ text: 'Tỷ lệ' }], [{ text: 'Ít' }], []]]);
});

test('bảng đang stream (chưa có dòng kẻ) vẫn là bảng, không lộ dấu |', () => {
  const b = parseBlocks('| Mức | HbA1c |');
  assert.deepEqual(b, [{ kind: 'table', head: [[{ text: 'Mức' }], [{ text: 'HbA1c' }]], rows: [] }]);
});

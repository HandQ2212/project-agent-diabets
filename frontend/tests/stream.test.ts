// Giao thức stream NDJSON v1: delta / clarify / emergency / done / error; type lạ bị bỏ qua.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { NdjsonEventReader, toStreamEvent } from '../src/stream.ts';

const line = (o: unknown) => JSON.stringify(o) + '\n';
const DONE = { type: 'done', trace: ['SafetyGate', 'Orchestrator'], disclaimer: 'x' };

test('delta theo mẩu, dòng bị cắt giữa hai chunk, type lạ bị bỏ qua', () => {
  const r = new NdjsonEventReader();
  const full = line({ type: 'stage', name: 'x' }) + line({ type: 'delta', text: 'Câu 1. ' }) + line({ type: 'heartbeat' })
    + line({ type: 'delta', text: 'Câu 2.' }) + line(DONE);
  const cut = Math.floor(full.length / 2);
  const ev = [...r.push(full.slice(0, cut)), ...r.push(full.slice(cut)), ...r.flush()];
  assert.deepEqual(ev.map(e => e.type), ['delta', 'delta', 'done']);
  assert.equal(ev.filter(e => e.type === 'delta').map(e => (e as { text: string }).text).join(''), 'Câu 1. Câu 2.');
});

test('clarify và emergency', () => {
  const ev = new NdjsonEventReader().push(line({ type: 'emergency', text: 'Gọi 115' }) + line({ type: 'clarify', questions: ['mg/dL', 2, 'mmol/L'] }));
  assert.deepEqual(ev, [{ type: 'emergency', text: 'Gọi 115' }, { type: 'clarify', questions: ['mg/dL', 'mmol/L'] }]);
});

test('dòng cuối không có \\n vẫn được xử lý khi flush; dòng trống bỏ qua', () => {
  const r = new NdjsonEventReader();
  assert.deepEqual(r.push('\n\n' + JSON.stringify(DONE)), []);
  assert.deepEqual(r.flush(), [{ type: 'done', trace: ['SafetyGate', 'Orchestrator'] }]);
});

test('error → error; JSON hỏng → SyntaxError', () => {
  assert.deepEqual(new NdjsonEventReader().push(line({ type: 'error', message: 'x' })), [{ type: 'error' }]);
  assert.throws(() => new NdjsonEventReader().push('{hỏng\n'), SyntaxError);
});

test('toStreamEvent bỏ sự kiện sai kiểu', () => {
  assert.equal(toStreamEvent({ type: 'delta', text: 5 }), null);
  assert.equal(toStreamEvent({ type: 'clarify', questions: [] }), null);
  assert.equal(toStreamEvent({ type: 'emergency' }), null);
  assert.equal(toStreamEvent(null), null);
  assert.deepEqual(toStreamEvent({ type: 'done', trace: ['a', 1, null] }), { type: 'done', trace: ['a'] });
});

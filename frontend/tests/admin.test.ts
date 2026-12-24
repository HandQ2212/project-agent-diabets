import { test } from 'node:test';
import assert from 'node:assert/strict';
import type { Item } from '../src/admin/api.ts';
import { size, stepDetail, stepStates } from '../src/admin/ingest.ts';
import { axisTop, summarize } from '../src/admin/usage.ts';
import { safeHref } from '../src/format.ts';

const item = (over: Partial<Item>): Item => ({ id: 'them-a', kind: 'pdf', title: 'A', size: 2048, added_at: '2026-12-24T10:00:00+07:00', status: 'running',
  step: null, done: 0, total: 0, error: null, stored: 0, enabled: true, result: null, ...over });
const idle = { state: 'idle', at: null } as const;

test('các bước theo đúng tiến độ máy chủ báo', () => {
  const s = stepStates(item({ step: 'embed', done: 3, total: 9 }), idle);
  assert.deepEqual(s, { receive: 'done', read: 'done', chunk: 'done', embed: 'now', write: 'todo', cypher: 'todo' });
  assert.equal(stepDetail('embed', item({ step: 'embed', done: 3, total: 9 }), 'now'), '3/9 đoạn');
});

test('xong thì chỉ còn chờ file Cypher', () => {
  const done = item({ status: 'done', step: 'write' });
  assert.equal(stepStates(done, { state: 'running', at: null }).cypher, 'now');
  assert.equal(stepStates(done, { state: 'failed', at: null }).cypher, 'failed');
  assert.equal(stepStates(done, idle).write, 'done');
});

test('lỗi được gắn đúng bước đang chạy; đang chờ thì chưa bước nào chạy', () => {
  assert.equal(stepStates(item({ status: 'failed', step: null, error: 'PDF hỏng' }), idle).read, 'failed');
  assert.equal(stepDetail('read', item({ status: 'failed', error: 'PDF hỏng' }), 'failed'), 'PDF hỏng');
  assert.ok(!Object.values(stepStates(item({ status: 'queued' }), idle)).includes('now'));
});

test('thống kê đủ 14 ngày, qua cả ranh giới tháng', () => {
  const s = summarize([{ day: '2026-12-31', kind: 'answered', n: 3, total_ms: 9000 }, { day: '2027-01-02', kind: 'no_source', n: 1, total_ms: 500 }], '2027-01-03');
  assert.equal(s.daily.length, 14);
  assert.equal(s.daily[0].day, '2026-12-21');
  assert.deepEqual([s.total, s.count('answered'), s.count('error'), s.seconds], [4, 3, 0, 3]);
  assert.deepEqual([1, 3, 9, 41, 101].map(axisTop), [2, 4, 10, 100, 200]);
});

test('liên kết PDF nội bộ chỉ nhận đúng dạng', () => {
  assert.equal(safeHref('/api/admin/pdf/them-a-1#page=2'), '/api/admin/pdf/them-a-1#page=2');
  for (const bad of ['/api/admin/pdf/../x', '//evil.com', '/api/admin/logout', '/api/admin/pdf/a?x=1']) assert.ok(!safeHref(bad), bad);
  assert.equal(size(3 * 1024 * 1024), '3,0 MB');
});

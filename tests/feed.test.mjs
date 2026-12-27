import test from 'node:test';
import assert from 'node:assert/strict';
import { mix, domestic, fresh } from '../static/js/feed.js';
const now = Date.parse('2026-12-27T08:00Z');
const item = (i, social = false) => ({
  id: i,
  platform: 'p' + (i % 9),
  hotScore: 100 - i,
  sourceType: social ? 'social' : 'wire',
  region: i % 2 ? 'china' : 'global',
  published: new Date(now - 60000).toISOString(),
});
test('social dominates, alternates regions and diversifies platforms', () => {
  const rows = Array.from({ length: 140 }, (_, i) => item(i, i < 98));
  const feed = mix(rows, now);
  assert.equal(feed.length, 112);
  assert.equal(feed.filter((x) => x.sourceType === 'social').length, 98);
  assert.equal(new Set(feed.map((r) => r.id)).size, feed.length);
  assert.deepEqual(feed.slice(0, 6).map(domestic), [true, false, true, false, true, false]);
  assert.ok(new Set(feed.slice(0, 6).map((r) => r.platform)).size >= 4);
});
test('breaking is pinned once; without social we still show the whole wire', () => {
  const rows = Array.from({ length: 18 }, (_, i) => item(i));
  rows[10].level = 'critical';
  assert.equal(mix(rows, now)[0].id, 10);
  assert.equal(mix(rows, now).length, 18);
  rows[10].published = '2026-12-27T01:00:00Z';
  assert.equal(mix(rows, now)[0].id, 0);
  assert.ok(fresh(rows[10], now));
  assert.ok(!fresh(rows[10], now + 86400000));
  assert.ok(!fresh({ published: '2027-01-01T01:00:00Z' }, now));
});

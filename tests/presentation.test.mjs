import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { D, project, wrap } from '../static/js/geo.js';
import { PLACE_ZH } from '../static/js/places.js';

globalThis.matchMedia = () => ({ matches: false });
const { prefs } = await import('../static/js/state.js');
const { place, headline, pair, clock, sourceName, engagement } = await import('../static/js/i18n.js');
const { axis, trend, donut, heatmap } = await import('../static/js/timeCharts.js');
const { esc, link } = await import('../static/js/ui.js');

test('orthographic projection preserves distance, front and back hemispheres', () => {
  for (let tilt = -85; tilt <= 85; tilt += 17) {
    for (let lat = -90; lat <= 90; lat += 15) {
      for (let lon = -180; lon <= 180; lon += 20) {
        const { x, y, z } = project(lat * D, lon * D, Math.sin(tilt * D), Math.cos(tilt * D), 0, 0, 1);
        assert.ok(Math.abs(x * x + y * y + z * z - 1) < 1e-9);
      }
    }
  }
  assert.equal(project(0, 0, 0, 1, 50, 50, 40).z, 1);
  assert.equal(project(0, 180 * D, 0, 1, 50, 50, 40).z, -1);
  assert.equal(wrap(181), -179);
  assert.equal(wrap(-181), 179);
});

test('local Chinese names cover every known map location', () => {
  const places = JSON.parse(readFileSync(new URL('../data/places.json', import.meta.url), 'utf8'));
  prefs.langMode = 'zh';
  assert.ok(Object.keys(places).length >= 500);
  const missing = [];
  for (const name of Object.keys(places)) {
    const city = name.split(',')[0].trim();
    if (!PLACE_ZH[city] || !/\p{Script=Han}/u.test(place(name, true))) missing.push(name);
  }
  assert.deepEqual(missing, []);
  assert.equal(place('45 km NNE of Tokyo, Japan', true), '东京');
  prefs.langMode = 'en';
  assert.equal(place('Tokyo, Japan', true), 'Tokyo');
  assert.equal(sourceName('Zhihu 知乎热榜'), 'Zhihu');
  assert.doesNotMatch(engagement('3.5万热度'), /[\u3400-\u9fff]/);
});

test('original language leads bilingual text, unavailable translations are labelled', () => {
  const article = { lang: 'zh', title: '你好', titleEn: 'Hello', summary: '简讯' };
  prefs.langMode = 'bi';
  assert.deepEqual(headline(article), { main: '你好', sub: 'Hello', original: '你好' });
  prefs.langMode = 'en';
  assert.equal(headline(article).main, 'Hello');
  assert.equal(pair(article, 'summary').main, '');
  prefs.langMode = 'zh';
  assert.equal(headline({ lang: 'en', title: 'UNTITLED' }).main, '暂无中文译文');
  assert.equal(headline(article).sub, '');
});

test('hour ticks never clip the average or label missing history as usage', () => {
  for (let seconds = 0; seconds <= 90000; seconds += 599) {
    const average = 86400 - seconds;
    const scale = axis([{ activeSec: seconds }], average);
    assert.ok(scale.max >= seconds && scale.max >= average);
    assert.equal(scale.ticks[4] * 3600, scale.max);
    assert.equal(scale.pct(scale.max), '100.00%');
    assert.equal(scale.pct(-1), '0.00%');
    assert.ok(scale.ticks.every(Number.isInteger));
  }
  const days30 = Array.from({ length: 31 }, (_, i) => ({
    date: '2026-12-' + String(i + 1).padStart(2, '0'),
    activeSec: i * 500,
    recorded: i !== 0,
  }));
  const data = { days30, selectedDate: '2026-12-31', avg7Days: 7, avg7Sec: 7755 };
  const count = (text, pattern) => (text.match(pattern) || []).length;
  assert.equal(count(trend(data, 7, false), /class="bar-slot"/g), 7);
  assert.equal(count(trend(data, 14, false), /class="bar-slot"/g), 14);
  const history = heatmap(data);
  assert.equal(count(history, /data-st-date=/g), 31);
  assert.equal(count(history, /aria-pressed="true"/g), 1);
  assert.equal(count(history, /aria-disabled="true"/g), 1);
  assert.doesNotMatch(donut({ categories: {} }), /NaN|Infinity/);
  assert.equal(clock(3661), '01:01:01');
});

test('feed text stays literal and unsupported link types stay plain text', () => {
  assert.equal(esc('<A & "B">'), '&lt;A &amp; &quot;B&quot;&gt;');
  assert.equal(link('file:///example', 'A & B'), 'A &amp; B');
  assert.match(link('https://example.org/?a=1&b=2', 'A & B'), /https:\/\/example.org\/\?a=1&amp;b=2/);
});

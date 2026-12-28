import test from 'node:test';
import assert from 'node:assert/strict';
import { greatCircle } from '../static/js/geo.js';
import { MapLabels, placement, pointBox } from '../static/js/mapLabels.js';
import { Globe } from '../static/globe.js';

test('flight crosses the date line by the short route and curves toward the pole', () => {
  const route = greatCircle({ lat: 50, lon: 140 }, { lat: 50, lon: -140 });
  const middle = route(0.5);
  assert.ok(middle.lat > 56 && middle.lat < 58);
  assert.ok(Math.abs(Math.abs(middle.lon) - 180) < 1e-6);
  assert.ok(Math.abs(route(0).lon - 140) < 1e-6);
  assert.ok(Math.abs(route(1).lon + 140) < 1e-6);
  for (const to of [
    { lat: 0, lon: 0 },
    { lat: 0, lon: 180 },
    { lat: -90, lon: 0 },
    { lat: 90, lon: 170 },
  ]) {
    const path = greatCircle({ lat: 0, lon: 0 }, to);
    for (let i = 0; i <= 20; i++) {
      const { lat, lon } = path(i / 20);
      assert.ok(Math.abs(lat) <= 90 && Math.abs(lon) <= 180);
    }
    assert.ok(Math.abs(path(1).lat - to.lat) < 1e-6);
  }
});

test('callouts reserve actual controls, remember their quadrant and skip congested space', () => {
  const labels = new MapLabels();
  const rect = { w: 550, h: 420, r: 170 };
  const p = { x: 230, y: 170, level: 'watch' };
  const left = placement(p, rect, 100, 30, [pointBox(p)]);
  const element = (left, top, width, height) => ({ getBoundingClientRect: () => ({ left, top, width, height }) });
  labels.reserve(element(35, 15, 550, 420), [element(35 + left.bx, 15 + left.by, 100, 30), element(35, 15, 0, 0)]);
  assert.equal(labels.controls.length, 1);
  const other = placement(p, rect, 100, 30, labels.controls, left);
  assert.notDeepEqual(other.box, left.box);
  const stable = placement({ ...p, y: p.y + 1 }, rect, 100, 30, [], other);
  assert.deepEqual([stable.dx, stable.dy], [other.dx, other.dy]);
  assert.equal(placement(p, rect, 100, 30, [{ ...rect, x: 0, y: 0 }]), null);
  assert.equal(placement(p, rect, 600, 30, []), null);
});

test('raised marker remains selectable through pointer down, but old and faded labels do not', () => {
  const labels = new MapLabels();
  const dot = { x: 200, y: 180, id: 'city', level: 'watch' };
  assert.equal(labels.hit(200, 154, [dot]), null);
  assert.equal(labels.hit(200, 154, [dot], dot.id), 'city');
  assert.equal(labels.hit(200, 185, [dot], dot.id), 'city');
  const { y, h } = pointBox(dot, true);
  assert.ok(y <= 154 && y + h >= 185);
  const callout = { id: dot.id, bx: 30, by: 20, bw: 94, bh: 32, alpha: 1 };
  labels.states.set(dot.id, callout);
  assert.equal(labels.hit(45, 19, [dot], dot.id), dot.id);
  assert.equal(labels.hit(45, 25, []), null);
  callout.alpha = 0.2;
  assert.equal(labels.hit(45, 25, [dot]), null);

  const handlers = {};
  let selected;
  const globe = Object.assign(Object.create(Globe.prototype), {
    canvas: {
      style: {},
      getBoundingClientRect: () => ({ top: 0, left: 0 }),
      addEventListener: (name, fn) => (handlers[name] = fn),
      setPointerCapture() {},
    },
    rect: { r: 155 },
    events: new AbortController(),
    labels,
    items: [dot],
    points: [dot],
    pointers: new Map(),
    hovered: dot.id,
    callbacks: { onSelect: (id) => (selected = id) },
    request() {},
  });
  globe.attach();
  const event = { clientX: 200, clientY: 154, pointerId: 1, button: 0 };
  handlers.pointerdown(event);
  assert.equal(globe.hovered, null);
  handlers.pointerup({ ...event, type: 'pointerup' });
  assert.equal(selected, dot.id);
  selected = null;
  handlers.pointerdown({ ...event, clientY: 180 });
  handlers.pointercancel({ ...event, type: 'pointercancel', clientY: 180 });
  assert.equal(selected, null);
});

test('weak inertia settles and hidden or inactive globes stop requesting frames', () => {
  const old = globalThis.document;
  globalThis.document = { hidden: false };
  try {
    let scheduled = 0;
    let draws = 0;
    const globe = Object.assign(Object.create(Globe.prototype), {
      visible: true,
      motion: true,
      items: [],
      points: [],
      view: { lat: 10, lon: 20, zoom: 1 },
      velLon: 0.00059,
      velLat: -0.0006,
      targetZoom: 1,
      rect: { w: 500, h: 400, dpr: 1, cx: 250, cy: 200 },
      ctx: { setTransform() {}, clearRect() {} },
      surface: {
        draw() {
          draws++;
        },
      },
      labels: {
        draw() {
          return false;
        },
      },
      canvas: { parentElement: { style: { setProperty() {} } } },
      request() {
        scheduled++;
      },
    });
    globe.tick(16);
    assert.equal(scheduled, 0);
    assert.equal(globe.velLon, 0);
    assert.equal(globe.velLat, 0);
    assert.equal(draws, 1);
    globe.velLon = 0.18;
    globe.tick(32);
    assert.equal(scheduled, 1);
    assert.ok(globe.view.lon > 20);
    globalThis.document.hidden = true;
    globe.tick(48);
    globalThis.document.hidden = false;
    globe.visible = false;
    globe.tick(64);
    assert.equal(draws, 2);
    assert.equal(scheduled, 1);
  } finally {
    if (old === undefined) delete globalThis.document;
    else globalThis.document = old;
  }
});

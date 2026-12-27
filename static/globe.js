import { Surface } from './js/surface.js';
import { PI, D, TAU, clamp, wrap, lerp, project } from './js/geo.js';

const colors = { critical: '#ff5056', major: '#ff9425', watch: '#3568ef' };
const rings = { critical: '#DC2626', major: '#ad4804', watch: '#204baa' };
const priorities = { critical: 3, major: 2, watch: 1 };
const defaults = { lat: 28, lon: 105, zoom: 1.06 };
const circle = (g, x, y, r) => {
  g.beginPath();
  g.arc(x, y, r, 0, TAU);
};

// Silky Great-Circle Flight Trail with smooth draw-in and fade-out
function drawFlightArc(g, { cx, cy, r }, view, arc, time) {
  if (!arc) return;
  const elapsed = time - arc.start;
  const dur = 1100;
  if (elapsed > dur) return;
  const p = clamp(elapsed / dur, 0, 1);
  const drawT = 1 - Math.pow(1 - clamp(p / 0.62, 0, 1), 3);
  const alpha = p < 0.68 ? Math.min(1, p * 5) : 1 - (p - 0.68) / 0.32;
  const a = Math.sin(view.lat * D),
    b = Math.cos(view.lat * D);
  const steps = 36;
  const pts = [];
  for (let i = 0; i <= steps; i++) {
    const t = (i / steps) * drawT;
    const lat = arc.fromLat + (arc.toLat - arc.fromLat) * t;
    const lon = wrap(arc.fromLon + wrap(arc.toLon - arc.fromLon) * t);
    const lift = 1 + Math.sin(t * PI) * 0.14;
    const pr = project(lat * D, (lon - view.lon) * D, a, b, cx, cy, r * lift);
    if (pr.z > -0.04) pts.push(pr);
  }
  if (pts.length < 2) return;
  g.save();
  g.globalAlpha = alpha * 0.9;
  g.lineCap = 'round';
  g.lineJoin = 'round';
  g.beginPath();
  pts.forEach((pt, i) => (i ? g.lineTo(pt.x, pt.y) : g.moveTo(pt.x, pt.y)));
  g.strokeStyle = 'rgba(255,255,255,0.85)';
  g.lineWidth = 4.5;
  g.stroke();
  g.strokeStyle = '#FFC800';
  g.lineWidth = 2.2;
  g.stroke();

  const head = pts[pts.length - 1];
  if (head) {
    circle(g, head.x, head.y, 6.5);
    g.fillStyle = '#FFFFFF';
    g.fill();
    circle(g, head.x, head.y, 4);
    g.fillStyle = '#ff9425';
    g.fill();
  }
  g.restore();
}

function labelText(item, formatter) {
  if (formatter) return formatter(item);
  const place = String(item.location || '')
    .split(',')
    .map((x) => x.trim());
  const text = place.find((x) => x.length > 0 && x.length <= 18) || place[0] || '';
  return text.length > 18 ? text.slice(0, 16) + '…' : text;
}

function drawPoint(g, point, time, emphasis) {
  const { x, y, color, ring, phase, level } = point;
  const scale = emphasis ? 1.36 : level === 'critical' ? 1.15 : level === 'major' ? 1.0 : 0.86;
  const rad = scale * 5.6;
  const wave = (time / 2400 + phase) % 1;
  g.save();
  g.translate(x, y);

  if (level === 'critical' || emphasis) {
    const waves = level === 'critical' ? [wave, (wave + 0.5) % 1] : [wave];
    for (const wv of waves) {
      g.strokeStyle = color;
      g.globalAlpha = 0.55 * (1 - wv) * (1 - wv);
      g.lineWidth = 2.2;
      circle(g, 0, 0, rad * (1.2 + wv * 2.9));
      g.stroke();
    }
    g.globalAlpha = 1;
  }

  circle(g, 0, 2, rad + 2);
  g.fillStyle = 'rgba(15, 65, 105, 0.20)';
  g.fill();

  circle(g, 0, 0, rad + 2.2);
  g.fillStyle = '#FFFFFF';
  g.fill();

  circle(g, 0, 0, rad);
  g.fillStyle = color;
  g.fill();

  circle(g, -rad * 0.28, -rad * 0.28, rad * 0.26);
  g.fillStyle = 'rgba(255, 255, 255, 0.65)';
  g.fill();

  if (emphasis) {
    circle(g, 0, 0, rad + 6);
    g.strokeStyle = '#FFFFFF';
    g.lineWidth = 2.4;
    g.stroke();
    circle(g, 0, 0, rad + 8);
    g.strokeStyle = ring;
    g.lineWidth = 1.6;
    g.stroke();
  }
  g.restore();
}

export class Globe {
  constructor(canvas, callbacks = {}) {
    this.canvas = canvas;
    this.callbacks = callbacks;
    this.ctx = canvas.getContext('2d');
    this.visible = true;
    this.moving = false;
    this.view = { ...defaults };
    this.targetZoom = defaults.zoom;
    this.velLon = 0;
    this.velLat = 0;
    this.items = [];
    this.points = [];
    this.labelStates = new Map();
    this.pointers = new Map();
    this.motion = !matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.grid = true;
    this.autoSpin = false;
    this.arc = null;
    this.hovered = this.active = null;
    this.events = new AbortController();
    this.lastTime = 0;
    this.attach();
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(canvas);
    this.resize();
    this.surface = new Surface(canvas, () => this.request(), this.events.signal);
    document.addEventListener('visibilitychange', () => this.setVisible(this.visible), {
      signal: this.events.signal,
    });
    document.fonts.ready.then(() => this.request());
  }

  setVisible(visible) {
    this.visible = visible;
    if (!visible || document.hidden) {
      cancelAnimationFrame(this.frame);
      this.frame = this.lastTime = 0;
      this.pointers.clear();
      this.dragging = false;
      this.velLon = this.velLat = 0;
      this.clearHover();
    } else this.resize();
  }

  radius() {
    const { w, h } = this.rect;
    const room = h < 340 ? h * 0.385 : Math.min(h * 0.372, Math.max(h * 0.328, (h - 145) * 0.48));
    return Math.min(w * 0.412, room) * this.view.zoom;
  }

  resize() {
    const w = this.canvas.clientWidth,
      h = this.canvas.clientHeight;
    if (!w || !h) {
      this.rect = null;
      return;
    }
    const dpr = Math.min(window.devicePixelRatio || 1, 2.5);
    this.rect = { w, h, cx: w / 2, cy: h / 2, dpr, pixelScale: Math.min(dpr, Math.sqrt(2400000 / (w * h))) };
    this.rect.r = this.radius();
    this.canvas.width = Math.round(w * dpr);
    this.canvas.height = Math.round(h * dpr);
    this.request();
  }

  setEvents(items) {
    const sorted = items
      .filter((p) => Number.isFinite(p.lat) && Number.isFinite(p.lon))
      .map((item) => {
        const level = Object.hasOwn(colors, item.level) ? item.level : 'watch';
        return {
          id: item.id,
          lat: item.lat,
          lon: item.lon,
          text: labelText(item, this.callbacks.formatLabel),
          level,
          priority: priorities[level] * 2 + (item.sourceType === 'social' ? 0.5 : 0) + (item.hotScore || 0) / 100,
          color: colors[level],
          ring: rings[level],
          phase: Math.abs(item.lat + item.lon * 0.345) % 1,
        };
      });
    this.items = sorted.sort((a, b) => b.priority - a.priority);
    this.clearHover();
    this.request();
  }

  setActive(id) {
    if (this.active !== id) {
      this.active = id;
      this.request();
    }
  }
  rotate(dlat, dlon) {
    this.velLat = this.velLon = 0;
    this.go({ ...this.view, lat: clamp(this.view.lat + dlat, -85, 85), lon: wrap(this.view.lon + dlon) }, 260);
  }
  setGrid(enabled) {
    this.grid = !!enabled;
    this.request();
  }
  setMotion(enabled) {
    this.motion = !!enabled;
    this.request();
  }
  setAutoSpin(enabled) {
    this.autoSpin = !!enabled;
    this.request();
  }

  focus(id) {
    const item = this.items.find((p) => p.id === id);
    if (!item) return;
    this.active = id;
    this.velLon = this.velLat = 0;
    this.arc = {
      fromLat: this.view.lat,
      fromLon: this.view.lon,
      toLat: item.lat,
      toLon: item.lon,
      start: performance.now(),
    };
    const z = Math.max(1.18, this.targetZoom);
    this.targetZoom = z;
    this.go({ lat: item.lat, lon: item.lon, zoom: z }, 760);
  }

  flyTo(lat, lon, zoom = 1.06) {
    this.active = null;
    this.velLon = this.velLat = 0;
    this.targetZoom = zoom;
    this.arc = { fromLat: this.view.lat, fromLon: this.view.lon, toLat: lat, toLon: lon, start: performance.now() };
    this.go({ lat, lon, zoom }, 720);
  }

  reset() {
    this.active = null;
    this.arc = null;
    this.velLon = this.velLat = 0;
    this.targetZoom = defaults.zoom;
    this.go(defaults, 640);
  }

  zoomBy(amount) {
    this.flight = null;
    this.targetZoom = clamp(this.targetZoom * Math.pow(1.22, amount), 0.76, 3.6);
    this.request();
  }

  go(target, duration = 740) {
    this.clearHover();
    this.flight = {
      from: { ...this.view },
      to: { ...target },
      start: performance.now(),
      duration,
    };
    this.request();
  }

  invalidate() {
    this.request();
  }

  request() {
    if (!this.closed && this.visible && !document.hidden && this.rect && !this.frame)
      this.frame = requestAnimationFrame((time) => this.tick(time));
  }

  updateLabels(dt) {
    const { w, h, r } = this.rect;
    const g = this.ctx;
    const size = h < 400 ? 11 : 12.5;
    const font = '800 ' + size + 'px Nunito, "PingFang SC", "Microsoft YaHei UI", sans-serif';
    g.font = font;
    const markerBoxes = this.points.map((p) => ({ x: p.x - 14, y: p.y - 14, w: 28, h: 28 }));
    const uiBoxes = [
      { x: w / 2 - 280, y: 0, w: 560, h: h < 400 ? 32 : 73 },
      { x: w - 75, y: h - 205, w: 75, h: 205 },
      { x: 0, y: h - 80, w: Math.min(w * 0.48, 300), h: 80 },
    ];
    const blocked = [...markerBoxes, ...uiBoxes];
    const intersect = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

    const maxLabels = clamp(Math.round(Math.min(w, h) / 158), 1, 5);
    const activeIds = new Set();
    const takenText = new Set();
    let count = 0;

    for (const point of this.points) {
      const isFocus = point.id === this.active || point.id === this.hovered;
      if (!isFocus && count >= maxLabels) continue;
      if (!point.text || (!isFocus && takenText.has(point.text))) continue;
      if (point.z < 0.16 && !isFocus) continue;

      const prev = this.labelStates.get(point.id);
      const width = Math.ceil(g.measureText(point.text).width) + 26;
      const height = h < 400 ? 23 : 28;
      const reach = Math.min(34, r * 0.13);
      const dir = point.x < w / 2 ? -1 : 1;
      const vert = point.y < h / 2 ? -1 : 1;
      const baseOpts = [
        [dir, vert],
        [dir, -vert],
        [-dir, vert],
        [-dir, -vert],
        [dir, 0],
        [-dir, 0],
      ];
      // Quadrant hysteresis: prefer previous direction so labels never flip back and forth while spinning
      const options = prev
        ? [[prev.dx, prev.dy], ...baseOpts.filter(([a, b]) => a !== prev.dx || b !== prev.dy)]
        : baseOpts;

      for (const [dx, dy] of options) {
        const off = dy ? reach : 26;
        const px = point.x + dx * (off + 8);
        const py = point.y + dy * off;
        const bx = dx > 0 ? px : px - width;
        const by = py - height / 2;
        const box = { x: bx, y: by, w: width, h: height };
        if (box.x < 12 || box.x + width > w - 12 || box.y < 14 || box.y + height > h - 14) continue;
        if (
          blocked.some((b) => intersect(b, box)) &&
          (!isFocus ||
            uiBoxes.some((b) => intersect(b, box)) ||
            dx !== options.at(-1)[0] ||
            dy !== options.at(-1)[1])
        )
          continue;

        activeIds.add(point.id);
        takenText.add(point.text);
        if (!isFocus) count++;
        blocked.push({ x: bx - 8, y: by - 8, w: width + 16, h: height + 16 });

        if (prev) {
          const kPos = this.motion ? 1 - Math.exp(-dt * 0.022) : 1;
          const kAlp = this.motion ? 1 - Math.exp(-dt * 0.016) : 1;
          prev.x = point.x;
          prev.y = point.y;
          prev.px = lerp(prev.px, px, kPos);
          prev.py = lerp(prev.py, py, kPos);
          prev.bx = lerp(prev.bx, bx, kPos);
          prev.by = lerp(prev.by, by, kPos);
          prev.bw = width;
          prev.bh = height;
          prev.dx = dx;
          prev.dy = dy;
          prev.alpha = lerp(prev.alpha, 1, kAlp);
          prev.text = point.text;
          prev.color = point.color;
          prev.ring = point.ring;
          prev.font = font;
        } else {
          this.labelStates.set(point.id, {
            id: point.id,
            x: point.x,
            y: point.y,
            px,
            py,
            bx,
            by,
            bw: width,
            bh: height,
            dx,
            dy,
            alpha: this.motion ? 0.01 : 1,
            text: point.text,
            color: point.color,
            ring: point.ring,
            font,
          });
        }
        break;
      }
    }

    // Smooth fade-out for labels leaving visibility
    const kOut = this.motion ? 1 - Math.exp(-dt * 0.018) : 1;
    for (const [id, st] of this.labelStates) {
      if (!activeIds.has(id)) {
        st.alpha = lerp(st.alpha, 0, kOut);
        if (st.alpha < 0.03) this.labelStates.delete(id);
      }
    }
  }

  drawLabels(g) {
    g.save();
    g.textBaseline = 'middle';
    for (const st of this.labelStates.values()) {
      if (st.alpha < 0.03) continue;
      const selected = st.id === this.active || st.id === this.hovered;
      const { bx, by, bw, bh, x, y, px, py, color, ring, text, font, alpha } = st;

      g.save();
      g.globalAlpha = alpha;
      // Smooth curved leader line
      const midX = (x + px) * 0.5;
      const ctrlY = y + (py - y) * 0.85;
      g.beginPath();
      g.moveTo(x, y);
      g.quadraticCurveTo(midX, ctrlY, px, py);
      g.lineWidth = 3.5;
      g.strokeStyle = 'rgba(255,255,255,0.85)';
      g.lineCap = 'round';
      g.stroke();
      g.lineWidth = 1.6;
      g.strokeStyle = selected ? ring : color;
      g.stroke();

      const lift = selected ? -1.5 : 0;
      g.shadowColor = 'rgba(15, 23, 42, 0.10)';
      g.shadowBlur = 12;
      g.shadowOffsetY = 3;
      g.beginPath();
      g.roundRect(bx, by + lift, bw, bh, 9);
      g.fillStyle = selected ? ring : 'rgba(255, 255, 255, 0.97)';
      g.fill();
      g.shadowColor = 'transparent';
      g.lineWidth = 1.25;
      g.strokeStyle = selected ? ring : 'rgba(203, 224, 240, 0.95)';
      g.stroke();

      circle(g, bx + 11, by + bh / 2 + lift, 3.6);
      g.fillStyle = selected ? '#FFFFFF' : color;
      g.fill();

      g.font = font;
      g.fillStyle = selected ? '#FFFFFF' : '#0F172A';
      g.fillText(text, bx + 19, by + bh / 2 + 0.5 + lift);
      g.restore();
    }
    g.restore();
  }

  arrangePoints() {
    const { cx, cy, w, h, r } = this.rect;
    const a = Math.sin(this.view.lat * D),
      b = Math.cos(this.view.lat * D);
    this.points = [];
    const dist = clamp(r * 0.083, 19, 38);
    const focus = this.active || this.hovered;
    const append = (item) => {
      const { x, y, z } = project(item.lat * D, (item.lon - this.view.lon) * D, a, b, cx, cy, r);
      if (z <= 0.05 || x < 5 || x > w - 5 || y < 5 || y > h - 5) return;
      if (this.points.some((p) => (p.x - x) ** 2 + (p.y - y) ** 2 < dist ** 2)) return;
      this.points.push({ ...item, x, y, z });
    };
    const focused = focus && this.items.find((i) => i.id === focus);
    if (focused) append(focused);
    for (const item of this.items) {
      if (item !== focused) append(item);
    }
  }

  tick(time) {
    this.frame = 0;
    if (!this.rect || !this.visible || document.hidden) return;
    const dt = this.lastTime ? clamp(time - this.lastTime, 4, 48) : 16.67;
    this.lastTime = time;

    if (!this.motion) {
      this.velLat = this.velLon = 0;
      this.arc = null;
    }
    // 1. Silky camera flight OR drag momentum inertia OR gentle auto-spin
    if (this.flight) {
      const { from, to, start, duration } = this.flight;
      const raw = this.motion ? clamp((time - start) / duration, 0, 1) : 1;
      // Smooth easeOutQuart for natural deceleration into destination
      const t = 1 - Math.pow(1 - raw, 4);
      this.view.lat = lerp(from.lat, to.lat, t);
      this.view.lon = wrap(from.lon + wrap(to.lon - from.lon) * t);
      this.view.zoom = lerp(from.zoom, to.zoom, t);
      if (raw >= 1) this.flight = null;
    } else {
      // Smooth continuous zoom spring
      if (Math.abs(this.targetZoom - this.view.zoom) > 0.0008) {
        const kz = this.motion ? 1 - Math.exp(-dt * 0.014) : 1;
        this.view.zoom = lerp(this.view.zoom, this.targetZoom, kz);
      } else {
        this.view.zoom = this.targetZoom;
      }
      // Smooth inertia decay after drag release
      if (!this.dragging && (Math.abs(this.velLon) > 0.0006 || Math.abs(this.velLat) > 0.0006)) {
        this.view.lon = wrap(this.view.lon + this.velLon * dt);
        this.view.lat = clamp(this.view.lat + this.velLat * dt, -85, 85);
        const damp = Math.pow(0.928, dt / 16.67);
        this.velLon *= damp;
        this.velLat *= damp;
        if (Math.abs(this.velLon) < 0.0006) this.velLon = 0;
        if (Math.abs(this.velLat) < 0.0006) this.velLat = 0;
      } else if (this.autoSpin && this.motion && !this.pointers.size && this.hovered === null && !this.active) {
        this.view.lon = wrap(this.view.lon + dt * 0.0065);
      }
    }

    if (this.arc && time - this.arc.start > 1120) this.arc = null;

    const rect = this.rect;
    const moving = !!(
      this.flight ||
      this.velLon ||
      this.velLat ||
      this.dragging ||
      Math.abs(this.targetZoom - this.view.zoom) > 0.0008 ||
      (this.autoSpin && this.motion && !this.pointers.size && !this.hovered && !this.active)
    );
    const r = this.radius();
    if (r !== this.drawnR) {
      this.canvas.parentElement.style.setProperty('--radius-px', r + 'px');
      this.drawnR = r;
    }
    rect.r = r;
    const g = this.ctx;
    g.setTransform(rect.dpr, 0, 0, rect.dpr, 0, 0);
    g.clearRect(0, 0, rect.w, rect.h);
    this.surface.draw(rect, this.view, this.grid, moving);
    this.arrangePoints();
    this.updateLabels(dt);
    if (this.arc) drawFlightArc(g, rect, this.view, this.arc, time);
    for (const point of this.points) {
      drawPoint(g, point, this.motion ? time : 0, point.id === this.active || point.id === this.hovered);
    }

    this.drawLabels(g);
    // A still map stops scheduling frames after labels settle, including reduced-motion mode.
    const settle = [...this.labelStates.values()].some((s) => s.alpha < 0.994);
    if ((moving && !this.dragging) || this.arc || (settle && this.motion)) this.request();
  }

  at(x, y) {
    for (const st of this.labelStates.values()) {
      if (
        this.points.some((p) => p.id === st.id) &&
        st.alpha > 0.25 &&
        x >= st.bx &&
        y >= st.by &&
        x <= st.bx + st.bw &&
        y <= st.by + st.bh
      )
        return st.id;
    }
    let id = null,
      radius = 18;
    for (const p of this.points) {
      const d = Math.hypot(x - p.x, y - p.y);
      if (d < radius) {
        id = p.id;
        radius = d;
      }
    }
    return id;
  }

  clearHover() {
    if (this.hovered !== null) {
      this.hovered = null;
      this.callbacks.onHover?.(null, 0, 0);
      this.request();
    }
    this.canvas.style.cursor = 'grab';
  }

  attach() {
    const c = this.canvas;
    c.style.touchAction = 'none';
    c.style.cursor = 'grab';
    const listen = (name, fn) => c.addEventListener(name, fn, { signal: this.events.signal, passive: false });
    const xy = (e) => {
      const box = c.getBoundingClientRect();
      return { x: e.clientX - box.left, y: e.clientY - box.top, t: performance.now() };
    };
    const distance = () => {
      const [p, q] = this.pointers.values();
      return q ? Math.hypot(q.x - p.x, q.y - p.y) : 0;
    };
    listen('pointerdown', (e) => {
      if (!this.rect || e.button !== 0 || this.pointers.size >= 2) return;
      this.clearHover();
      this.flight = null;
      this.velLon = this.velLat = 0;
      c.setPointerCapture(e.pointerId);
      const p = xy(e);
      this.pointers.set(e.pointerId, p);
      this.anchor = p;
      this.dragging = this.pointers.size > 1;
      c.style.cursor = 'grabbing';
    });
    listen('pointermove', (e) => {
      if (!this.rect) return;
      const p = xy(e),
        old = this.pointers.get(e.pointerId);
      if (!old) {
        if (this.pointers.size || e.pointerType === 'touch') return;
        const id = this.at(p.x, p.y);
        if (id !== this.hovered) {
          this.hovered = id;
          c.style.cursor = id == null ? 'grab' : 'pointer';
          this.request();
          this.callbacks.onHover?.(id, p.x, p.y);
        } else if (id !== null) this.callbacks.onHover?.(id, p.x, p.y);
        return;
      }
      if (!this.dragging && Math.hypot(p.x - this.anchor.x, p.y - this.anchor.y) < 3.5) return;
      this.dragging = true;
      const prevDist = distance();
      this.pointers.set(e.pointerId, p);
      if (this.pointers.size === 1) {
        const scale = 1.05 / (this.rect.r * D);
        const dLon = -(p.x - old.x) * scale;
        const dLat = (p.y - old.y) * scale;
        const dtMove = Math.max(8, p.t - old.t);
        this.view.lon = wrap(this.view.lon + dLon);
        this.view.lat = clamp(this.view.lat + dLat, -85, 85);
        this.velLon = this.velLon * 0.5 + (dLon / dtMove) * 0.5;
        this.velLat = this.velLat * 0.5 + (dLat / dtMove) * 0.5;
      } else if (prevDist > 1) {
        this.targetZoom = this.view.zoom = clamp((this.view.zoom * distance()) / prevDist, 0.76, 3.6);
      }
      this.request();
    });
    const release = (e) => {
      const last = this.pointers.get(e.pointerId);
      if (!this.pointers.delete(e.pointerId) || this.pointers.size) return;
      c.style.cursor = 'grab';
      const { x, y, t } = xy(e);
      const click =
        !this.dragging && e.type === 'pointerup' && Math.hypot(x - this.anchor.x, y - this.anchor.y) < 7;
      this.dragging = false;
      // Stop stale momentum if user paused pointer before lifting
      if (!this.motion || t - last.t > 72 || click || e.type !== 'pointerup') this.velLon = this.velLat = 0;
      this.velLon = clamp(this.velLon, -0.32, 0.32);
      this.velLat = clamp(this.velLat, -0.22, 0.22);
      this.request();
      if (click) {
        const id = this.at(x, y);
        if (id !== null) this.callbacks.onSelect?.(id);
      }
    };
    listen('pointerup', release);
    listen('pointercancel', release);
    listen('lostpointercapture', release);
    listen('pointerleave', () => {
      if (!this.pointers.size) this.clearHover();
    });
    listen('wheel', (e) => {
      if (e.ctrlKey) return;
      e.preventDefault();
      this.zoomBy(clamp(-e.deltaY * (e.deltaMode ? 0.16 : 0.0028), -0.9, 0.9));
    });
  }

  destroy() {
    this.closed = true;
    this.observer.disconnect();
    this.events.abort();
    cancelAnimationFrame(this.frame);
    this.surface.destroy();
  }
}

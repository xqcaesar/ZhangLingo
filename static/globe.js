import { MapLabels } from './js/mapLabels.js';
import { Surface } from './js/surface.js';
import { PI, D, TAU, clamp, wrap, lerp, project, greatCircle } from './js/geo.js';

const colors = { critical: '#ff464d', major: '#ff921b', watch: '#3268ec' };
const rings = { critical: '#DC2626', major: '#ad4804', watch: '#204baa' };
const priorities = { critical: 3, major: 2, watch: 1 };
const defaults = { lat: 28, lon: 105, zoom: 1.06 };
const circle = (g, x, y, r) => {
  g.beginPath();
  g.arc(x, y, r, 0, TAU);
};

const stopSpeed = 0.0006;
const trailDuration = 1100;

function trail(from, to) {
  return { route: greatCircle(from, to), start: performance.now() };
}
function drawFlightArc(g, { cx, cy, r }, view, arc, time) {
  if (!arc) return;
  const elapsed = time - arc.start;
  const p = clamp(elapsed / trailDuration, 0, 1);
  const drawT = 1 - Math.pow(1 - clamp(p / 0.62, 0, 1), 3);
  const alpha = p < 0.68 ? Math.min(1, p * 5) : 1 - (p - 0.68) / 0.32;
  const a = Math.sin(view.lat * D),
    b = Math.cos(view.lat * D);
  const steps = 36;
  const pts = [];
  for (let i = 0; i <= steps; i++) {
    const t = (i / steps) * drawT;
    const { lat, lon } = arc.route(t);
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
    this.labels = new MapLabels();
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
    this.layoutObserver = new ResizeObserver(() => this.reserveControls());
    this.resize();
    this.surface = new Surface(canvas, () => this.request(), this.events.signal);
    document.addEventListener('visibilitychange', () => this.setVisible(this.visible), {
      signal: this.events.signal,
    });
    const fontsReady = () => {
      this.labels.widths.clear();
      this.request();
    };
    document.fonts.ready.then(fontsReady);
    document.fonts.addEventListener('loadingdone', fontsReady, { signal: this.events.signal });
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
    // Leave space above the globe for the bulletin in a short desktop window.
    const room = h <= 360 ? h * 0.383 : Math.min(h * 0.366, Math.max(h * 0.304, (h - 162) * 0.47));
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
    this.reserveControls();
    this.request();
  }

  avoid(controls) {
    this.controls = controls;
    this.layoutObserver.disconnect();
    for (const el of controls) this.layoutObserver.observe(el);
    this.reserveControls();
  }

  reserveControls() {
    if (!this.visible || !this.rect || !this.controls) return;
    this.labels.reserve(this.canvas, this.controls);
    this.request();
  }

  setEvents(items) {
    this.labels.widths.clear();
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
    this.arc = null;
    this.go({ ...this.view, lat: clamp(this.view.lat + dlat, -85, 85), lon: wrap(this.view.lon + dlon) }, 260);
  }
  setNight(night) {
    this.night = night;
    this.labels.night = night;
    this.request();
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
    this.arc = trail(this.view, item);
    const z = Math.max(1.18, this.targetZoom);
    this.targetZoom = z;
    this.go({ lat: item.lat, lon: item.lon, zoom: z }, 760);
  }

  flyTo(lat, lon, zoom = 1.06) {
    this.active = null;
    this.velLon = this.velLat = 0;
    this.targetZoom = zoom;
    this.arc = trail(this.view, { lat, lon });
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
    this.flight = this.arc = null;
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
      if (
        this.points.some((p) => {
          const gap =
            p.id === focus
              ? Math.max(dist, 26)
              : p.level !== 'watch' && item.level !== 'watch'
                ? Math.max(dist, 23)
                : dist;
          return (p.x - x) ** 2 + (p.y - y) ** 2 < gap ** 2;
        })
      )
        return;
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
    // Clear tiny velocities even if the last input arrived below the threshold.
    // Leaving them nonzero here would keep requesting frames on an idle globe.
    if (!this.dragging) {
      if (Math.abs(this.velLon) <= stopSpeed) this.velLon = 0;
      if (Math.abs(this.velLat) <= stopSpeed) this.velLat = 0;
    }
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
      if (!this.dragging && (this.velLon || this.velLat)) {
        this.view.lon = wrap(this.view.lon + this.velLon * dt);
        this.view.lat = clamp(this.view.lat + this.velLat * dt, -85, 85);
        const damp = Math.pow(0.928, dt / 16.67);
        this.velLon *= damp;
        this.velLat *= damp;
      } else if (this.autoSpin && this.motion && !this.pointers.size && this.hovered === null && !this.active) {
        this.view.lon = wrap(this.view.lon + dt * 0.0065);
      }
    }

    if (this.arc && time - this.arc.start >= trailDuration) this.arc = null;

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
    this.surface.draw(rect, this.view, this.grid, moving, this.night);
    this.arrangePoints();
    if (this.arc) drawFlightArc(g, rect, this.view, this.arc, time);
    const settle = this.labels.draw(g, rect, this.points, this.active || this.hovered, dt, this.motion);
    if ((moving && !this.dragging) || this.arc || settle) this.request();
  }

  at(x, y) {
    return this.labels.hit(x, y, this.points, this.active || this.hovered);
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
      const p = xy(e);
      // Clearing hover restores the small dot on the next frame. Remember the
      // original target to avoid losing a press on the raised tip of a pin.
      p.hit = this.at(p.x, p.y);
      this.clearHover();
      this.flight = this.arc = null;
      this.velLon = this.velLat = 0;
      c.setPointerCapture(e.pointerId);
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
          this.callbacks.onHover?.(id, e.clientX, e.clientY);
        } else if (id !== null) this.callbacks.onHover?.(id, e.clientX, e.clientY);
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
        const id = this.anchor.hit;
        if (id !== null && this.items.some((item) => item.id === id)) this.callbacks.onSelect?.(id);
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
    this.layoutObserver.disconnect();
    this.events.abort();
    cancelAnimationFrame(this.frame);
    this.surface.destroy();
  }
}

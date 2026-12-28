// Screen-space layout for the globe. No DOM reads while the camera moves.
import { TAU, clamp, lerp } from './geo.js';

const intersect = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
const pad = (box, gap) => ({ x: box.x - gap, y: box.y - gap, w: box.w + gap * 2, h: box.h + gap * 2 });
const family = 'Nunito, "ZL Han", "Microsoft YaHei UI", sans-serif';

export function pointBox({ x, y, level }, focused = false) {
  if (focused) return { x: x - 15, y: y - 28, w: 30, h: 37 };
  return level === 'watch' ? { x: x - 10, y: y - 10, w: 20, h: 20 } : { x: x - 13, y: y - 24, w: 26, h: 30 };
}

// Try the previous quadrant first so a one-pixel pan will not flip a label.
export function placement(point, rect, width, height, blocked, previous) {
  const { w, h, r } = rect;
  const dir = point.x < w / 2 ? -1 : 1;
  const vert = point.y < h / 2 ? -1 : 1;
  const directions = [
    [dir, vert],
    [dir, -vert],
    [-dir, vert],
    [-dir, -vert],
    [dir, 0],
    [-dir, 0],
  ];
  if (previous) directions.unshift([previous.dx, previous.dy]);
  const x = point.x,
    y = point.y - (point.level === 'watch' ? 0 : 10);
  const reach = clamp(r * 0.142, 21, 41);
  for (const [dx, dy] of directions) {
    const px = x + dx * (dy ? reach + 6 : reach);
    const py = y + dy * reach;
    const bx = Math.round(dx > 0 ? px : px - width);
    const by = Math.round(py - height / 2);
    if (bx < 9 || bx + width > w - 9 || by < 11 || by + height > h - 11) continue;
    const box = { x: bx, y: by, w: width, h: height };
    if (blocked.some((b) => intersect(b, box))) continue;
    return { x, y, px, py, bx, by, bw: width, bh: height, dx, dy, box };
  }
  return null;
}

const circle = (g, x, y, r, color) => {
  g.beginPath();
  g.arc(x, y, r, 0, TAU);
  g.fillStyle = color;
  g.fill();
};

function drawPoint(g, point, selected) {
  const { x, y, color, ring, level } = point;
  const pin = selected || level !== 'watch';
  const size = selected ? 1.2 : level === 'critical' ? 1.08 : 1;
  g.save();
  g.translate(x, y);
  g.scale(size, size);
  if (pin) {
    if (selected || level === 'critical') {
      circle(g, 0, 0, 16, '#ffffff52');
      circle(g, 0, 0, 12, color + '52');
      circle(g, 0, 0, 9, '#ffffffc7');
    }
    g.beginPath();
    g.ellipse(0, 1, 7.5, 3.4, 0, 0, TAU);
    g.fillStyle = '#12436d42';
    g.fill();
    g.beginPath();
    g.moveTo(0, 1);
    g.bezierCurveTo(-2.7, -1, -9.3, -7, -9.3, -12);
    g.arc(0, -12, 9.3, Math.PI, TAU);
    g.bezierCurveTo(9.3, -7, 2.7, -1, 0, 1);
    g.closePath();
    g.lineJoin = 'round';
    g.lineWidth = 2.25;
    g.strokeStyle = 'white';
    g.fillStyle = color;
    g.shadowColor = '#18456863';
    g.shadowBlur = 4;
    g.shadowOffsetY = 2;
    g.fill();
    g.shadowColor = 'transparent';
    g.stroke();
    circle(g, 0, -11.3, 4.4, ring + '9e');
    circle(g, 0, -12.4, 4.15, '#fff');
    circle(g, -4.4, -16.5, 1, '#ffffff82');
  } else {
    circle(g, 0, 1.5, 7.7, '#12437037');
    circle(g, 0, 0, 7.1, '#fff');
    circle(g, 0, 0, 5.1, color);
    circle(g, -1.45, -1.55, 1.48, '#ffffffc2');
  }
  g.restore();
}

function callout(g, label, selected, night) {
  const { x, y, px, py, bx, by, bw, bh, alpha, text, ring, color, font } = label;
  const lift = selected ? 2 : 0;
  g.save();
  g.globalAlpha = alpha;
  g.beginPath();
  g.moveTo(x, y);
  g.bezierCurveTo(lerp(x, px, 0.43), y, lerp(x, px, 0.5), py, px, py);
  g.lineWidth = 4;
  g.strokeStyle = '#ffffffe6';
  g.lineCap = 'round';
  g.stroke();
  g.lineWidth = 1.9;
  g.strokeStyle = selected ? ring : color;
  g.stroke();
  g.shadowColor = '#10376638';
  g.shadowBlur = 10;
  g.shadowOffsetY = 3;
  g.beginPath();
  g.roundRect(bx, by - lift, bw, bh, 10);
  g.fillStyle = selected ? ring : night ? '#142747f5' : '#fffffff9';
  g.fill();
  g.shadowColor = 'transparent';
  g.lineWidth = 1;
  g.strokeStyle = selected ? '#ffffffcc' : night ? '#4e80a9' : '#c6e1ee';
  g.stroke();
  circle(g, bx + 13, by + bh / 2 - lift, 4, selected ? '#fff' : color);
  g.font = font;
  g.fillStyle = selected || night ? '#fff' : '#142c49';
  g.textBaseline = 'middle';
  g.fillText(text, bx + 22, by + bh / 2 + 0.5 - lift);
  g.restore();
}

export class MapLabels {
  constructor() {
    this.states = new Map();
    this.controls = [];
    this.widths = new Map();
  }

  // Use actual control bounds: captions and toolbar sizes vary by language,
  // window scale, and whether there are any bulletins to show.
  reserve(container, nodes) {
    const rect = container.getBoundingClientRect();
    this.controls = [];
    for (const el of nodes) {
      const b = el.getBoundingClientRect();
      if (!b.width || !b.height) continue;
      this.controls.push(pad({ x: b.left - rect.left, y: b.top - rect.top, w: b.width, h: b.height }, 7));
    }
  }

  draw(g, rect, points, focus, dt, motion) {
    const { w, h } = rect;
    const small = h < 400 || w < 445;
    const size = small ? 11.5 : w < 650 ? 12.5 : 13.5;
    const font = '760 ' + size + 'px ' + family;
    const height = small ? 25 : 32;
    const blocked = [...points.map((point) => pointBox(point, point.id === focus)), ...this.controls];
    const taken = new Set();
    const showing = new Set();
    const limit = clamp(Math.round(Math.min(w, h) / 162), 1, 6);
    const blend = motion ? 1 - Math.exp(-dt * 0.021) : 1;
    g.font = font;
    for (const point of points) {
      const { text, id, ring, color } = point;
      if (showing.size >= limit) break;
      if (!text || taken.has(text) || (point.z < 0.16 && id !== focus)) continue;
      const key = size + ' ' + text;
      if (!this.widths.has(key)) this.widths.set(key, Math.ceil(g.measureText(text).width) + 33);
      const prev = this.states.get(id);
      const pin = id === focus && point.level === 'watch' ? { ...point, level: 'focused' } : point;
      const pos = placement(pin, rect, this.widths.get(key), height, blocked, prev);
      if (!pos) continue;
      showing.add(id);
      taken.add(text);
      blocked.push(pad(pos.box, 9));
      const next = { ...pos, id, ring, color, text, font, alpha: 1 };
      if (motion) {
        next.alpha = lerp(prev?.alpha || 0, 1, blend);
        // Only interpolate within the same quadrant. Never sweep a label over
        // the globe (and its other pins) when an edge forces it to switch sides.
        if (prev && pos.dx === prev.dx && pos.dy === prev.dy && prev.font === font) {
          for (const k of ['px', 'py', 'bx', 'by']) {
            const gap = Math.abs(prev[k] - pos[k]);
            if (gap > 0.45 && gap < 25) next[k] = lerp(prev[k], pos[k], blend);
          }
        }
      }
      this.states.set(id, next);
    }
    let settling = false;
    for (const [id, s] of this.states) {
      if (!showing.has(id)) {
        s.alpha = lerp(s.alpha, 0, blend);
        if (s.alpha < 0.035) {
          this.states.delete(id);
          continue;
        }
      }
      callout(g, s, id === focus, this.night);
      if (s.alpha < 0.994 || Math.abs(s.bx - s.box.x) > 0.45 || Math.abs(s.by - s.box.y) > 0.45) settling = true;
    }
    for (let i = points.length - 1; i >= 0; i--) drawPoint(g, points[i], points[i].id === focus);
    return settling && motion;
  }

  hit(x, y, points, focus = null) {
    for (const s of this.states.values()) {
      if (
        s.alpha > 0.25 &&
        x >= s.bx &&
        x <= s.bx + s.bw &&
        y >= s.by - (s.id === focus ? 2 : 0) &&
        y <= s.by + s.bh &&
        points.some((p) => p.id === s.id)
      )
        return s.id;
    }
    let id = null,
      radius = 18;
    for (const p of points) {
      // A focused dot grows into a pin above its location. Keep both the
      // original dot and the enlarged pin head inside the pointer target.
      let d = Math.hypot(x - p.x, y - p.y + (p.level === 'watch' ? 0 : 9));
      if (p.id === focus) d = Math.min(d, Math.hypot(x - p.x, y - p.y + 14));
      if (d < radius) {
        id = p.id;
        radius = d;
      }
    }
    return id;
  }
}

export const TAU = 2 * Math.PI,
  PI = Math.PI,
  D = PI / 180;
export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const wrap = (x) => x - Math.floor((x + 180) / 360) * 360;
export const lerp = (a, b, t) => a + (b - a) * t;
export function project(lat, lon, a, b, cx, cy, r) {
  const cos = Math.cos(lat),
    sin = Math.sin(lat);
  const back = Math.cos(lon) * cos;
  return {
    x: cx + r * Math.sin(lon) * cos,
    y: cy + r * (back * a - sin * b),
    z: back * b + sin * a,
  };
}

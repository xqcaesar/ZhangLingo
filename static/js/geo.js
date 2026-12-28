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

// The short great-circle route between two cities. Angles at the API boundary
// are in degrees, just like the globe camera. Build the basis once per flight.
export function greatCircle(from, to) {
  function vector({ lat, lon }) {
    const r = Math.cos(lat * D);
    return [r * Math.cos(lon * D), r * Math.sin(lon * D), Math.sin(lat * D)];
  }
  const u = vector(from),
    v = vector(to);
  const dot = clamp(
    u.reduce((sum, x, i) => sum + x * v[i], 0),
    -1,
    1,
  );
  const angle = Math.acos(dot);
  const axis = v.map((x, i) => x - dot * u[i]);
  const length = Math.hypot(...axis);
  if (length < 1e-7) {
    // Coincident and antipodal points have no unique tangent.
    return (t) => ({ lat: lerp(from.lat, to.lat, t), lon: wrap(from.lon + wrap(to.lon - from.lon) * t) });
  }
  const tangent = axis.map((x) => x / length);
  return (t) => {
    const a = Math.cos(t * angle),
      b = Math.sin(t * angle);
    const x = a * u[0] + b * tangent[0],
      y = a * u[1] + b * tangent[1],
      z = a * u[2] + b * tangent[2];
    return { lat: Math.atan2(z, Math.hypot(x, y)) / D, lon: Math.atan2(y, x) / D };
  };
}

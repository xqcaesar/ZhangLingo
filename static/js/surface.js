import { TAU, D, clamp } from './geo.js';
const offscreen = () => document.createElement('canvas');

const VS_SRC = `
  attribute vec2 aPos;
  varying vec2 vUv;
  void main() {
    vUv = aPos * 0.5 + 0.5;
    gl_Position = vec4(aPos, 0.0, 1.0);
  }
`;

const FS_SRC = `
  precision highp float;
  varying vec2 vUv;
  uniform sampler2D uMap;
  uniform vec2 uRes;
  uniform vec2 uCenter;
  uniform float uRadius;
  uniform float uLat;
  uniform float uLon;
  uniform float uGrid;

  const float PI = 3.14159265359;
  const float TAU = 6.28318530718;

  void main() {
    // Screen-space pixel coords (origin top-left, y pointing down to match Canvas 2D)
    vec2 px = vec2(vUv.x * uRes.x, (1.0 - vUv.y) * uRes.y);
    vec2 p = (px - uCenter) / uRadius;
    float r2 = dot(p, p);
    float dist = sqrt(r2);
    float aa = 1.6 / max(uRadius, 1.0);

    // Soft atmospheric outer glow just outside sphere limb
    if (dist > 1.0 + aa * 2.0) {
      discard;
    }

    float sphereAlpha = 1.0 - smoothstep(1.0 - aa, 1.0 + aa, dist);
    float z = sqrt(max(0.0, 1.0 - min(r2, 1.0)));
    float x = p.x;
    float y = p.y;

    float sinLat = sin(uLat);
    float cosLat = cos(uLat);
    float lat = asin(clamp(z * sinLat - y * cosLat, -1.0, 1.0));
    float dlon = atan(x, z * cosLat + y * sinLat);

    float u = fract(0.5 + (uLon / 360.0) + dlon / TAU);
    float v = clamp(0.5 - lat / PI, 0.0005, 0.9995);

    vec4 tex = texture2D(uMap, vec2(u, v));
    float lNorm = clamp((tex.r - 0.34) * 1.98, 0.0, 1.0);
    float land = lNorm * lNorm * (3.0 - 2.0 * lNorm);
    float relief = (tex.g - 0.5) * 0.25;
    float edge = tex.b;

    // Daylight comes from the upper left. Keep even the shaded coast saturated.
    float light = clamp(-0.41*x - 0.55*y + 0.80*z, 0.0, 1.0);
    float glint = pow(light, 6.0);
    float rim = pow(1.0 - z, 2.4) * 0.58;
    vec3 ocean = mix(vec3(.105,.356,.779), vec3(.148,.742,.955), .9*light + .1*z);
    ocean += vec3(.168,.110,.05)*glint;
    vec3 ground = mix(vec3(.055,.632,.54),vec3(.41,.87,.58),light);
    ground = ground*(1.0+relief) + vec3(.165,.030,.007)*glint;
    vec3 col = mix(ocean, ground, land);
    float coast = land*(1.0-land)*1.48;
    col = mix(col, vec3(.97,1.0,.94), min(.72,edge*.46 + coast));

    // Crisp GPU-drawn latitude / longitude graticule (zero jitter)
    if (uGrid > 0.5) {
      float degLat = lat * (180.0 / PI);
      float degLon = (uLon + dlon * (180.0 / PI));
      float gLat = abs(fract(degLat / 20.0 + 0.5) - 0.5) * 20.0;
      float gLon = abs(fract(degLon / 20.0 + 0.5) - 0.5) * 20.0 * max(0.18, cos(lat));
      float lineW = clamp(28.0 / max(uRadius, 120.0), 0.06, 0.22);
      float gl = max(1.0 - smoothstep(0.0, lineW, gLat), 1.0 - smoothstep(0.0, lineW, gLon));
      col = mix(col, vec3(1.0), gl * 0.255 * z);
    }

    // Soft daylight atmospheric rim
    col = mix(col, vec3(0.86, 0.97, 1.0), rim);

    // Crisp clean white rim ring at edge
    float ringBand = smoothstep(1.0 - aa * 2.8, 1.0, dist) * sphereAlpha;
    col = mix(col, vec3(1.0), ringBand * 0.65);

    gl_FragColor = vec4(col * sphereAlpha, sphereAlpha);
  }
`;

function createWebGLRenderer(image) {
  const canvas = offscreen();
  const gl = canvas.getContext('webgl', {
    alpha: true,
    antialias: false,
    depth: false,
    powerPreference: 'low-power',
    premultipliedAlpha: true,
  });
  if (!gl) return null;

  const compile = (type, src) => {
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) return null;
    return sh;
  };
  const vs = compile(gl.VERTEX_SHADER, VS_SRC);
  const fs = compile(gl.FRAGMENT_SHADER, FS_SRC);
  if (!vs || !fs) return null;

  const prog = gl.createProgram();
  gl.attachShader(prog, vs);
  gl.attachShader(prog, fs);
  gl.linkProgram(prog);
  gl.deleteShader(vs);
  gl.deleteShader(fs);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return null;

  gl.useProgram(prog);
  const buf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(prog, 'aPos');
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);

  // Ensure power-of-two texture for hardware REPEAT + LINEAR on all GPUs
  const isPOT = (n) => (n & (n - 1)) === 0;
  let texSource = image;
  if (!isPOT(image.width) || !isPOT(image.height)) {
    const pot = offscreen();
    pot.width = 2048;
    pot.height = 1024;
    const g = pot.getContext('2d');
    g.imageSmoothingQuality = 'high';
    g.drawImage(image, 0, 0, pot.width, pot.height);
    texSource = pot;
  }

  const tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, texSource);

  const u = {
    res: gl.getUniformLocation(prog, 'uRes'),
    center: gl.getUniformLocation(prog, 'uCenter'),
    radius: gl.getUniformLocation(prog, 'uRadius'),
    lat: gl.getUniformLocation(prog, 'uLat'),
    lon: gl.getUniformLocation(prog, 'uLon'),
    grid: gl.getUniformLocation(prog, 'uGrid'),
  };

  return {
    canvas,
    render(rect, view, grid) {
      const pw = Math.round(rect.w * rect.pixelScale);
      const ph = Math.round(rect.h * rect.pixelScale);
      if (canvas.width !== pw || canvas.height !== ph) {
        canvas.width = pw;
        canvas.height = ph;
        gl.viewport(0, 0, pw, ph);
      }
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform2f(u.res, pw, ph);
      gl.uniform2f(u.center, rect.cx * rect.pixelScale, rect.cy * rect.pixelScale);
      gl.uniform1f(u.radius, rect.r * rect.pixelScale);
      gl.uniform1f(u.lat, view.lat * D);
      gl.uniform1f(u.lon, view.lon);
      gl.uniform1f(u.grid, grid ? 1.0 : 0.0);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    },
    destroy() {
      gl.deleteTexture(tex);
      gl.deleteBuffer(buf);
      gl.deleteProgram(prog);
    },
  };
}

// 2D Software fallback if WebGL is unavailable
function readLevel(image, width) {
  const scratch = offscreen();
  scratch.width = width;
  scratch.height = width / 2;
  const g = scratch.getContext('2d', { willReadFrequently: true });
  g.imageSmoothingQuality = 'high';
  g.drawImage(image, 0, 0, width, width / 2);
  const pixels = g.getImageData(0, 0, width, width / 2).data;
  scratch.width = scratch.height = 1;
  return { width, pixels };
}

function softwareSurface(screen, rect, view, map, moving, grid) {
  const { cx, cy, r, w, h } = rect;
  const dw = Math.min(w, r * 2),
    dh = Math.min(h, r * 2);
  const sampling = Math.min(1.3, (moving ? 380 : 810) / Math.sqrt(dw * dh));
  const width = Math.max(1, Math.round(dw * sampling));
  const height = Math.max(1, Math.round(dh * sampling));
  const out = screen.getContext('2d');
  if (screen.width !== width || screen.height !== height) {
    screen.width = width;
    screen.height = height;
  }
  if (map.buffer?.width !== width || map.buffer?.height !== height) map.buffer = out.createImageData(width, height);
  const image = map.buffer,
    buf = image.data;
  buf.fill(0);
  const sin = Math.sin(view.lat * D),
    cos = Math.cos(view.lat * D);
  const scaleX = dw / r / width,
    scaleY = dh / r / height;
  const data = map.pixels,
    cols = map.width,
    mask = cols - 1;
  const k = cols / TAU,
    shift = cols * (1.5 + view.lon / 360);
  for (let iy = 0; iy < height; iy++) {
    const y = (iy + 0.5 - height * 0.5) * scaleY;
    const max = 1 - y * y;
    if (max <= 0) continue;
    const half = Math.sqrt(max) / scaleX;
    const start = Math.max(0, Math.ceil(width * 0.5 - half - 0.5));
    const end = Math.min(width, Math.ceil(width * 0.5 + half - 0.5));
    for (let ix = start, p = 4 * (width * iy + start); ix < end; ix++, p += 4) {
      const x = (ix + 0.5 - width * 0.5) * scaleX;
      const zz = max - x * x;
      const z = zz > 0 ? Math.sqrt(zz) : 0;
      const lon = (shift + k * Math.atan2(x, z * cos + y * sin)) & mask;
      const lat = Math.min((cols >> 1) - 1, (cols * 0.25 - k * Math.asin(clamp(z * sin - y * cos, -1, 1))) | 0);
      const pos = 4 * (lat * cols + lon);
      const land = data[pos] / 255;
      const light = clamp(-0.41 * x - 0.55 * y + 0.8 * z, 0, 1);
      const glint = light ** 6;
      const rim = (1 - z) ** 2 * 0.51;
      const lit = 0.9 * light + 0.1 * z;
      const relief = 1 + (data[pos + 1] - 128) / 1020;
      let tint = data[pos + 2] * 0.0018 + land * (1 - land) * 1.48;
      if (
        grid &&
        !moving &&
        (Math.abs((lon * 18) / cols - Math.round((lon * 18) / cols)) < 0.005 ||
          Math.abs((lat * 18) / cols - 0.5 - Math.round((lat * 18) / cols - 0.5)) < 0.005)
      )
        tint += 0.18 * z;
      tint = Math.min(0.8, tint + rim);
      const red = (1 - land) * (27 + 11 * lit + 43 * glint) + land * ((14 + 91 * light) * relief + 42 * glint);
      const green = (1 - land) * (91 + 98 * lit + 28 * glint) + land * ((161 + 61 * light) * relief + 8 * glint);
      const blue = (1 - land) * (199 + 45 * lit + 12 * glint) + land * ((137 + 11 * light) * relief + 2 * glint);
      buf[p] = red + (238 - red) * tint;
      buf[p + 1] = green + (252 - green) * tint;
      buf[p + 2] = blue + (251 - blue) * tint;
      buf[p + 3] = 255;
    }
  }
  out.putImageData(image, 0, 0);
  return [cx - dw / 2, cy - dh / 2, dw, dh];
}

// Draw only when the camera or settings change. A stationary globe incurs no texture uploads.
export class Surface {
  constructor(overlay, invalidate, signal) {
    this.overlay = overlay;
    const image = new Image();
    image.onload = () => {
      if (signal.aborted) return;
      const create = (software = false) => {
        this.gpu = software ? null : createWebGLRenderer(image);
        this.canvas?.remove();
        this.canvas = this.gpu?.canvas || offscreen();
        this.canvas.id = 'surface';
        this.canvas.setAttribute('aria-hidden', 'true');
        this.overlay.before(this.canvas);
        this.frameKey = null;
        if (!this.gpu) this.map = readLevel(image, 2048);
        else this.canvas.addEventListener('webglcontextlost', () => create(true), { signal, once: true });
        invalidate();
      };
      create();
    };
    image.onerror = () => {
      if (!signal.aborted) overlay.dispatchEvent(new Event('atlaserror'));
    };
    image.src = new URL('../geo/atlas.webp', import.meta.url).href;
  }
  draw(rect, view, grid, moving) {
    if (!this.canvas) return;
    const { r, w, h, pixelScale } = rect;
    const key = [w, h, r, pixelScale, view.lat, view.lon, grid, !this.gpu && moving].join('/');
    if (this.frameKey === key) return;
    this.frameKey = key;
    if (this.gpu) this.gpu.render(rect, view, grid);
    else {
      const [left, top, width, height] = softwareSurface(this.canvas, rect, view, this.map, moving, grid);
      Object.assign(this.canvas.style, {
        width: width + 'px',
        height: height + 'px',
        left: left + 'px',
        top: top + 'px',
      });
    }
    this.canvas.dataset.renderer = this.gpu ? 'webgl' : 'canvas';
  }
  destroy() {
    this.canvas?.remove();
    this.gpu?.destroy();
    this.map = null;
  }
}

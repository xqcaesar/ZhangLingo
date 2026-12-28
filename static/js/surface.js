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

const GRADIENT_EXTENSIONS = `
  #extension GL_OES_standard_derivatives : enable
  #extension GL_EXT_shader_texture_lod : enable
  #define WRAPPED_DERIVATIVES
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
  uniform float uNight;

  const float PI = 3.14159265359;
  const float TAU = 6.28318530718;

  // The repeated texture wraps longitudinally. Keeping u continuous across
  // the date line also gives the minification filter a correct footprint.
  vec2 coordinates(vec2 p) {
    float z = sqrt(max(0.0, 1.0 - dot(p,p)));
    float lat = asin(clamp(z * sin(uLat) - p.y * cos(uLat), -1.0, 1.0));
    float dlon = atan(p.x, z * cos(uLat) + p.y * sin(uLat));
    return vec2(.5 + (uLon / 360.0) + dlon / TAU, clamp(.5 - lat / PI, .0005, .9995));
  }

  void main() {
    vec2 px = vec2(vUv.x, 1.0 - vUv.y) * uRes;
    vec2 p = (px - uCenter) / uRadius;
    float r2 = dot(p,p);
    float dist = sqrt(r2);
    float aa = 1.05 / max(uRadius, 1.0);
    if (dist > 1.0 + aa) discard;

    float coverage = 1.0 - smoothstep(1.0 - aa, 1.0 + aa, dist);
    float z = sqrt(max(0.0, 1.0 - r2));
    vec2 uv = coordinates(p);
    // Correct the derivative across the back of the polar cap. An atan
    // discontinuity would otherwise sample an entire mip and draw a stripe.
    vec2 shift = vec2(.0045,.011) * smoothstep(.05,.52,z);
#ifdef WRAPPED_DERIVATIVES
    vec2 dx=dFdx(uv), dy=dFdy(uv);
    dx.x -= floor(dx.x+.5);
    dy.x -= floor(dy.x+.5);
    vec2 bevelUv = uRadius*(dx*shift.x-dy*shift.y);
    bevelUv = clamp(bevelUv,vec2(-.018),vec2(.018));
    vec3 atlas = texture2DGradEXT(uMap,uv,dx*1.12,dy*1.12).rgb;
    float side = texture2DGradEXT(uMap,uv-bevelUv,dx*1.3,dy*1.3).r;
    float slope = texture2DGradEXT(uMap,uv-bevelUv*.43,dx*1.75,dy*1.75).r;
    float shallow = texture2DGradEXT(uMap,uv,dx*5.6,dy*5.6).r;
#else
    vec3 atlas = texture2D(uMap,uv,.24).rgb;
    float side = texture2D(uMap, coordinates(p-shift), .45).r;
    float slope = texture2D(uMap, coordinates(p-shift*.43), .9).r;
    float shallow = texture2D(uMap,uv,2.5).r;
#endif
    float land = smoothstep(.15, .83, atlas.r);
    float relief = clamp(atlas.g-.51,-.37,.37)*.15;
    float light = clamp(dot(vec3(p,z), vec3(-.428,-.55,.72)), 0.,1.);
    float daylight = smoothstep(-.9,1., dot(vec3(p,z),vec3(-.44,-.72,.56)));
    float glint = pow(light,9.);
    float rim = pow(1.0-z,2.45);

    // A slim raised coastline casts a shadow away from the sun.
    vec3 water = mix(vec3(.055,.288,.770),vec3(.025,.703,.985),daylight);
    water += vec3(.16,.118,.01)*glint;
    water = mix(water,vec3(.22,.928,.958), min(1.,shallow*1.5) * .88);
    vec3 shore = mix(vec3(.011,.435,.457),vec3(.065,.713,.455),daylight);
    water = mix(water,shore, smoothstep(.21,.79,max(side,slope))*.96);

    if(uNight>.5){
      water=water*vec3(.55,.47,.70) + vec3(.015,.003,.035);
      water+=vec3(0.,.105,.14)*shallow;
    }
    if (uGrid > .5) {
      // Keep fine graticules at a stable pixel width at any zoom.
      float lat = (.5-uv.y)*PI;
      vec2 grid = abs(fract(uv*vec2(18.,9.) + vec2(.5,0.))-.5);
      float distLine = min(grid.x*max(.02,cos(lat)),grid.y) * uRadius * (PI/9.);
      float line = 1.-smoothstep(.03,1.12,distLine);
      water = mix(water,vec3(.95,1.,1.),line*.20*smoothstep(.12,.71,z));
    }
    vec3 ground = mix(vec3(.022,.612,.473),vec3(.371,.836,.40),daylight);
    ground += vec3(.191,.088,.024)*glint + vec3(relief);
    float bevel = (1.0-slope)*land;
    ground = mix(ground,vec3(.875,1.,.675),.44*bevel+.48*atlas.b);
    if(uNight>.5){
      ground=ground*vec3(.40,.74,.94) + vec3(.006,.019,.127);
      ground += vec3(.055,.177,.124)*bevel;
    }
    vec3 col = mix(water, ground, land);

    // A narrow milk-blue rim, with the reflection strongest on the sun side.
    col = mix(col,mix(vec3(.85,.985,1.),vec3(.3,.76,1.),uNight),rim*(.57+.23*daylight));
    float border = smoothstep(1.-aa*1.8, 1., dist);
    col = mix(col,vec3(.9,1.,1.),border*.86);
    gl_FragColor = vec4(col*coverage,coverage);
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
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      gl.deleteShader(sh);
      return null;
    }
    return sh;
  };
  const vs = compile(gl.VERTEX_SHADER, VS_SRC);
  const gradients = gl.getExtension('OES_standard_derivatives') && gl.getExtension('EXT_shader_texture_lod');
  const fs =
    (gradients && compile(gl.FRAGMENT_SHADER, GRADIENT_EXTENSIONS + FS_SRC)) || compile(gl.FRAGMENT_SHADER, FS_SRC);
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
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, texSource);
  gl.generateMipmap(gl.TEXTURE_2D);

  const u = {
    res: gl.getUniformLocation(prog, 'uRes'),
    center: gl.getUniformLocation(prog, 'uCenter'),
    radius: gl.getUniformLocation(prog, 'uRadius'),
    lat: gl.getUniformLocation(prog, 'uLat'),
    lon: gl.getUniformLocation(prog, 'uLon'),
    grid: gl.getUniformLocation(prog, 'uGrid'),
    night: gl.getUniformLocation(prog, 'uNight'),
  };

  return {
    canvas,
    render(rect, view, grid, night) {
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
      gl.uniform1f(u.night, night ? 1 : 0);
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

function softwareSurface(screen, rect, view, map, moving, grid, night) {
  const { cx, cy, r, w, h } = rect;
  const dw = Math.min(w, r * 2),
    dh = Math.min(h, r * 2);
  const sampling = Math.min(Math.max(1.35, rect.dpr), (moving ? 318 : 928) / Math.sqrt(dw * dh));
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
  if (map.mask?.length !== width * height) map.mask = new Uint8ClampedArray(width * height);
  const maskPixels = map.mask;
  maskPixels.fill(0);
  const dx = Math.max(1, Math.round(r * sampling * 0.0045)),
    dy = Math.max(1, Math.round(r * sampling * 0.011));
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
      const u = shift + k * Math.atan2(x, z * cos + y * sin);
      const latitude = Math.asin(clamp(z * sin - y * cos, -1, 1));
      const v = clamp(cols * 0.25 - k * latitude, 0.5, (cols >> 1) - 0.5);
      const texX = (u - 0.5) | 0,
        texY = (v - 0.5) | 0;
      const fx = u - 0.5 - texX,
        fy = v - 0.5 - texY;
      const pos = 4 * (texY * cols + (texX & mask));
      // The longitude wraps horizontally. Clamp vertically at the polar pixels.
      const adjacent = 4 * (texY * cols + ((texX + 1) & mask));
      const row = texY === (cols >> 1) - 1 ? 0 : cols * 4;
      const coast =
        (data[pos] * (1 - fx) + data[adjacent] * fx) * (1 - fy) +
        (data[pos + row] * (1 - fx) + data[adjacent + row] * fx) * fy;
      const t = clamp((coast - 38) / 174, 0, 1);
      const land = t * t * (3 - 2 * t);
      const i = p >> 2;
      maskPixels[i] = 255 * land;
      const side = iy >= dy && ix >= dx ? maskPixels[i - dy * width - dx] / 255 : 0;
      const dot = clamp((0.9 - 0.44 * x - 0.72 * y + 0.56 * z) / 1.9, 0, 1);
      const sun = dot * dot * (3 - 2 * dot);
      const light = clamp(-0.428 * x - 0.55 * y + 0.72 * z, 0, 1);
      const spec = light * light * light;
      const glint = spec * spec * spec;
      const shade = side * (1 - land);
      const water = 1 - land - shade;
      const relief = clamp((data[pos + 1] - 130) / 255, -0.37, 0.37) * 0.15;
      let rr =
        water * (14 - 8 * sun + 41 * glint) +
        shade * (3 + 14 * sun) +
        land * (6 + 89 * sun + 49 * glint + 92 * relief);
      let gg =
        water * (73 + 106 * sun + 30 * glint) +
        shade * (111 + 71 * sun) +
        land * (156 + 57 * sun + 22 * glint + 213 * relief);
      let bb = water * (196 + 55 * sun) + shade * (117 - sun) + land * (121 - 19 * sun + 6 * glint + 102 * relief);
      let tint = land * ((1 - side) * 0.24 + data[pos + 2] * 0.00115);
      if (grid && !moving && water > 0) {
        const gx = (u * 18) / cols,
          gy = (v * 18) / cols - 0.5;
        const line =
          Math.min(Math.abs(gx - Math.round(gx)) * Math.cos(latitude), Math.abs(gy - Math.round(gy))) *
          r *
          (Math.PI / 9);
        tint += 0.22 * water * clamp(1 - line, 0, 1) * Math.min(1, z * 2);
      }
      rr += (230 - rr) * tint;
      gg += (255 - gg) * tint;
      bb += (204 + water * 51 - bb) * tint;
      if (night) {
        rr = rr * (0.55 - 0.15 * land) + 3;
        gg = gg * (0.47 + 0.27 * land) + 6;
        bb = bb * (0.7 + 0.24 * land) + 10 + 22 * land;
      }
      const edge = 1 - z;
      const rim = edge * edge * (0.49 + 0.2 * sun);
      buf[p] = rr + ((night ? 76 : 218) - rr) * rim;
      buf[p + 1] = gg + ((night ? 194 : 251) - gg) * rim;
      buf[p + 2] = bb + (255 - bb) * rim;
      buf[p + 3] = 255 * clamp(zz * r * sampling * 0.5, 0, 1);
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
  draw(rect, view, grid, moving, night) {
    if (!this.canvas) return;
    const { r, w, h, pixelScale } = rect;
    const key = [w, h, r, pixelScale, view.lat, view.lon, grid, night, !this.gpu && moving].join('/');
    if (this.frameKey === key) return;
    this.frameKey = key;
    if (this.gpu) this.gpu.render(rect, view, grid, night);
    else {
      const [left, top, width, height] = softwareSurface(this.canvas, rect, view, this.map, moving, grid, night);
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

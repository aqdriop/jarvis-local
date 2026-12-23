/* Intro: agua, café, lava y arena caen desde cuatro planos, llenan el logo de
 * cristal, se mezclan y se convierten en el espacio. WebGL + partículas 2D. */
'use strict';

window.NovaIntro = (() => {
  const VERTEX = '#version 300 es\nin vec2 p; void main(){ gl_Position = vec4(p, 0., 1.); }';

  const FRAGMENT = `#version 300 es
precision highp float;
out vec4 outColor;
uniform vec2 res;
uniform float t;
uniform vec2 pts[56];      // 4 chorros x 14 puntos
uniform vec4 flow;         // cabeza de cada chorro (0..1)
uniform vec4 tail;         // cola de cada chorro
uniform vec4 fill;         // cantidad vertida: arena, lava, café, agua
uniform float mixing;      // 0..1 mezcla dentro del logo
uniform float space;       // 0..1 el logo se abre y queda el espacio

float hash(vec2 p){ p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float noise(vec2 p){
  vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p){ float v = 0., a = .5; for (int i = 0; i < 4; i++){ v += a * noise(p); p = p * 2.03 + 7.1; a *= .5; } return v; }

float capsule(vec2 p, vec2 a, vec2 b){ vec2 pa = p - a, ba = b - a; return length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0., 1.)); }
float logo(vec2 p){
  float d = capsule(p, vec2(-.13, -.19), vec2(-.13, .14));
  d = min(d, capsule(p, vec2(-.13, .14), vec2(.13, -.19)));
  d = min(d, capsule(p, vec2(.13, -.19), vec2(.13, .14)));
  return d - .058;
}

// ---- Materiales -----------------------------------------------------------
vec3 water(vec2 p){
  float c = abs(noise(p * 22. + vec2(t * .9, t * .4)) - noise(p * 19. - vec2(t * .7, -t)));
  vec3 col = mix(vec3(.02, .24, .55), vec3(.14, .66, .98), clamp(p.y * 2.2 + .65, 0., 1.));
  return col + vec3(.65, .95, 1.) * pow(1. - clamp(c * 3.2, 0., 1.), 6.) * .55;
}
vec3 coffee(vec2 p){
  float s = fbm(p * 11. + vec2(sin(p.y * 17. + t), t * .35));
  vec3 col = mix(vec3(.13, .055, .02), vec3(.43, .22, .09), s);
  return col + vec3(.75, .52, .3) * smoothstep(.62, .82, fbm(p * 24. - vec2(t * .5, 0.))) * .45;
}
vec3 lava(vec2 p){
  float n = fbm(p * 13. + vec2(0., t * .55)); float cracks = 1. - abs(fbm(p * 9. - vec2(t * .25, t * .15) + n) * 2. - 1.);
  vec3 col = mix(vec3(.2, .015, .0), vec3(1., .24, .02), smoothstep(.25, .75, n));
  return col + vec3(1., .72, .12) * pow(cracks, 5.) * 1.1;
}
vec3 sand(vec2 p){
  vec2 g = floor(p * 430.); float h = hash(g);
  vec3 col = mix(vec3(.66, .46, .2), vec3(.96, .8, .46), h * .7 + fbm(p * 14.) * .5);
  return col + vec3(1., .96, .8) * step(.985, hash(g + floor(t * 5.))) * .8;
}
vec3 material(int k, vec2 p){
  if (k == 0) return sand(p); if (k == 1) return lava(p); if (k == 2) return coffee(p); return water(p);
}

vec3 nebula(vec2 p){
  float a = t * .04; mat2 r = mat2(cos(a), -sin(a), sin(a), cos(a)); vec2 q = r * p;
  float n = fbm(q * 2.4 + fbm(q * 3.1 + t * .06) * 1.6);
  vec3 col = vec3(.012, .014, .045);
  col = mix(col, vec3(.16, .05, .36), smoothstep(.38, .78, n));
  col += vec3(.0, .42, .62) * pow(smoothstep(.45, .9, fbm(q * 3.6 - 3.)), 2.) * .8;
  col += vec3(.75, .12, .55) * pow(smoothstep(.5, .9, fbm(q * 2.1 + 11.)), 3.) * .8;
  for (int i = 0; i < 3; i++){
    float s = 38. + float(i) * 34.; vec2 g = q * s + float(i) * 17.3; vec2 id = floor(g);
    vec2 o = vec2(hash(id), hash(id + 3.7)) - .5; float d = length(fract(g) - .5 - o * .7);
    float on = step(.9, hash(id + 9.1));
    col += vec3(.75, .86, 1.) * on * smoothstep(.09, .0, d) * (.6 + .4 * sin(t * 3. + hash(id) * 30.));
  }
  return col;
}

// ---- Chorros: un plano distinto cada uno ------------------------------------
vec2 stream(vec2 p, int k){
  float best = 1e3, along = 0.;
  for (int i = 0; i < 13; i++){
    vec2 a = pts[k * 14 + i], b = pts[k * 14 + i + 1];
    vec2 pa = p - a, ba = b - a; float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-6), 0., 1.);
    float d = length(pa - ba * h);
    if (d < best){ best = d; along = (float(i) + h) / 13.; }
  }
  return vec2(best, along);
}
vec4 drawStream(vec2 p, int k, float head, float back, float width, float soft, float light){
  if (head <= 0. || back >= 1.) return vec4(0.);
  vec2 s = stream(p, k);
  float wob = noise(vec2(s.y * 26. - t * 9., float(k) * 5.)) - .5;
  float w = width * (1.18 - .42 * s.y) * (1. + wob * .75);
  float visible = smoothstep(back - .02, back + .02, s.y) * (1. - smoothstep(head - .02, head + .02, s.y));
  float a = (1. - smoothstep(w - soft, w + soft, s.x)) * visible;
  float glow = exp(-max(s.x - w, 0.) * 55.) * visible;
  vec2 uv = vec2((s.x) * 2.5, s.y * .9 - t * .75);
  vec3 col = material(k, uv) * light;
  col += vec3(.9, .97, 1.) * pow(max(0., 1. - s.x / max(w, .001)), 7.) * (k == 0 ? .1 : .42);
  if (k == 0) a *= .72 + .28 * step(.34, noise(p * 260. + vec2(0., t * 60.)));
  vec3 halo = k == 1 ? vec3(1., .3, .02) : k == 3 ? vec3(.1, .55, 1.) : k == 2 ? vec3(.7, .36, .14) : vec3(0.);
  return vec4(mix(halo, col, a), max(a, glow * (k == 1 ? .55 : k == 3 ? .4 : k == 2 ? .32 : 0.)));
}
void over(inout vec3 base, vec4 layer){ base = mix(base, layer.rgb, layer.a); }

void main(){
  vec2 p = (gl_FragCoord.xy - .5 * res) / res.y;
  p.y += .02;
  float d = logo(p);

  // Fondo de estudio: azul noche, halo y suelo con reflejo.
  vec3 col = mix(vec3(.012, .013, .032), vec3(.045, .05, .12), exp(-length(p * vec2(1., 1.5)) * 2.6));
  col += vec3(.02, .09, .16) * exp(-length((p - vec2(0., -.34)) * vec2(2.2, 11.)) * 2.2);
  if (p.y < -.29){
    vec2 m = vec2(p.x + sin(p.y * 180. + t * 3.) * .003, -.58 - p.y);
    float inside = 1. - smoothstep(0., .02, logo(m));
    float level = -.248 + dot(fill, vec4(.11));
    col += inside * mix(vec3(.02, .05, .09), vec3(.12, .2, .3), step(m.y, level)) * smoothstep(-.39, -.29, p.y);
  }

  // Planos traseros: agua (lejos, desenfocada) y café.
  over(col, drawStream(p, 3, flow.w, tail.w, .017, .005, 1.05));
  over(col, drawStream(p, 2, flow.z, tail.z, .022, .003, 1.45));

  // ---- Logo de cristal y su contenido ----
  float inner = d + .012;
  if (inner < 0.){
    vec2 q = p;
    if (mixing > 0.){
      float r = length(p - vec2(0., -.03));
      float a = mixing * (7. * exp(-r * 4.) + 2.) * sin(mixing * 2.4);
      vec2 c = p - vec2(0., -.03);
      q = vec2(c.x * cos(a) - c.y * sin(a), c.x * sin(a) + c.y * cos(a)) + vec2(0., -.03);
      q += (vec2(fbm(p * 9. + t), fbm(p * 9. - t + 4.)) - .5) * .2 * mixing;
    }
    float height = .445, y = q.y + .248;
    float pour = 1. - mixing;
    float w1 = sin(q.x * 41. + t * 5.) * .006 * pour, w2 = sin(q.x * 57. - t * 6.) * .005 * pour;
    float a0 = fill.x * .25 * height, a1 = a0 + fill.y * .25 * height;
    float a2 = a1 + fill.z * .25 * height, a3 = a2 + fill.w * .25 * height;
    vec3 liquid = vec3(0.); float present = 0.;
    if (y < a3 + w1){
      present = 1.;
      liquid = water(q);
      liquid = mix(liquid, coffee(q), 1. - smoothstep(a2 + w2 - .006, a2 + w2 + .006, y));
      liquid = mix(liquid, lava(q), 1. - smoothstep(a1 + w1 - .006, a1 + w1 + .006, y));
      liquid = mix(liquid, sand(q), 1. - smoothstep(a0 + w2 - .004, a0 + w2 + .004, y));
      liquid += vec3(.85, .97, 1.) * smoothstep(.007, .0, abs(y - a3 - w1)) * .7 * pour;
    }
    if (y < -1.) present = 1.;
    // Al mezclarse, los cuatro colores se vuelven nebulosa.
    if (mixing > .35){
      float m = smoothstep(.35, 1., mixing);
      liquid = mix(liquid, nebula(q * 1.6) * 1.5 + liquid * .25 * (1. - m), m);
      present = max(present, smoothstep(.6, 1., mixing));
    }
    col = mix(col, liquid, present * .96);
    col += vec3(.03, .06, .1) * (1. - present);
  }
  // Reflejos del cristal.
  vec2 e = vec2(.002, 0.);
  vec2 n = normalize(vec2(logo(p + e.xy) - logo(p - e.xy), logo(p + e.yx) - logo(p - e.yx)) + 1e-5);
  float glass = 1. - smoothstep(-.001, .003, d);
  float fresnel = smoothstep(-.045, 0., d) * glass;
  col += vec3(.35, .7, 1.) * fresnel * fresnel * .42;
  col += vec3(1.) * glass * smoothstep(.02, 0., abs(d + .02)) * pow(max(dot(n, normalize(vec2(-.8, .55))), 0.), 3.) * .85;
  col += vec3(.6, .5, 1.) * glass * smoothstep(.01, 0., abs(d + .011)) * pow(max(dot(n, normalize(vec2(.9, -.3))), 0.), 4.) * .6;
  float rim = smoothstep(.0035, 0., abs(d));
  col += mix(vec3(.3, .9, 1.), vec3(.85, .5, 1.), .5 + .5 * sin(atan(p.y, p.x) * 2. + t * 2.4)) * rim * .95;
  col += vec3(.1, .55, .9) * exp(-max(d, 0.) * 42.) * (1. - glass) * (.22 + .5 * mixing);

  // Planos delanteros: lava (cerca) y arena (primer plano).
  over(col, drawStream(p, 1, flow.y, tail.y, .022, .002, 1.05));
  over(col, drawStream(p, 0, flow.x, tail.x, .018, .0016, 1.));

  // El cristal se abre como un portal y queda el espacio.
  if (space > 0.){
    float e3 = space * space;
    float portal = d - e3 * 1.9;
    float open = 1. - smoothstep(-.02, .02, portal);
    col = mix(col, nebula(p * (1.6 - .6 * space)), open * smoothstep(0., .18, space));
    col += vec3(.45, .85, 1.) * smoothstep(.06, 0., abs(portal)) * (1. - space) * 1.3;
    float ang = atan(p.y, p.x), rad = length(p);
    float ray = step(.965, hash(vec2(floor(ang * 160.), 3.))) * smoothstep(.0, .3, fract(rad * 2.2 - t * 2.5 + hash(vec2(floor(ang * 160.), 1.))));
    col += vec3(.7, .85, 1.) * ray * sin(space * 3.14159) * smoothstep(.1, .6, rad) * .55;
  }
  col *= 1. - .35 * dot(p, p) * (1. - space);
  outColor = vec4(col, 1.);
}`;

  // Trayectorias: origen fuera de la pantalla y boca de una de las patas de la N.
  const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
  const smooth = (v) => { v = clamp(v); return v * v * (3 - 2 * v); };
  const STREAMS = [
    // arena: primer plano, desde arriba al centro-derecha
    { start: 0.5, stop: 4.6, depth: 1.0, mouth: [0.13, 0.19], from: (w) => [0.26, 0.62], c1: [0.14, 0.5], c2: [0.13, 0.42] },
    // lava: plano cercano, desde la izquierda en arco
    { start: 1.0, stop: 5.0, depth: 0.7, mouth: [-0.13, 0.19], from: (w) => [-w, 0.18], c1: [-0.42, 0.5], c2: [-0.135, 0.5] },
    // café: plano medio, desde la derecha
    { start: 1.5, stop: 5.3, depth: 0.45, mouth: [0.125, 0.19], from: (w) => [w, 0.34], c1: [0.4, 0.52], c2: [0.125, 0.46] },
    // agua: plano lejano, desde arriba a la izquierda
    { start: 2.0, stop: 5.6, depth: 0.2, mouth: [-0.125, 0.19], from: (w) => [-w * 0.62, 0.62], c1: [-0.2, 0.5], c2: [-0.125, 0.44] },
  ];
  const FALL = 0.85;           // segundos que tarda el chorro en llegar
  const MIX_AT = 6.0, SPACE_AT = 7.4, END_AT = 9.2;
  const COLORS = ['#f4d58a', '#ff7a1f', '#b9794a', '#6fd3ff'];

  const bezier = (a, b, c, d, s) => {
    const u = 1 - s;
    return [u * u * u * a[0] + 3 * u * u * s * b[0] + 3 * u * s * s * c[0] + s * s * s * d[0],
      u * u * u * a[1] + 3 * u * u * s * b[1] + 3 * u * s * s * c[1] + s * s * s * d[1]];
  };

  let running = null;

  function play(options = {}) {
    if (running) return running;
    const root = document.getElementById('intro');
    const scene = document.getElementById('introScene');
    const drops = document.getElementById('introDrops');
    const skip = document.getElementById('skip');
    const gl = scene.getContext('webgl2', { antialias: false, preserveDrawingBuffer: false });
    const info = (window.__intro = { webgl: !!gl });
    if (!gl) return Promise.resolve();
    const began = performance.now();

    const compile = (type, source) => {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
      return shader;
    };
    let program;
    try {
      program = gl.createProgram();
      gl.attachShader(program, compile(gl.VERTEX_SHADER, VERTEX));
      gl.attachShader(program, compile(gl.FRAGMENT_SHADER, FRAGMENT));
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    } catch (error) {
      console.error('Intro no disponible:', error);
      info.error = String(error.message || error);
      return Promise.resolve();
    }
    info.compileMs = Math.round(performance.now() - began);
    gl.useProgram(program);
    const buffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const attribute = gl.getAttribLocation(program, 'p');
    gl.enableVertexAttribArray(attribute);
    gl.vertexAttribPointer(attribute, 2, gl.FLOAT, false, 0, 0);
    const uniform = {};
    for (const name of ['res', 't', 'pts', 'flow', 'tail', 'fill', 'mixing', 'space']) {
      uniform[name] = gl.getUniformLocation(program, name === 'pts' ? 'pts[0]' : name);
    }

    const ink = drops.getContext('2d');
    // Sin tarjeta gráfica (WebGL por software) se dibuja mucho más pequeño y a menos fotogramas,
    // para no quitarle CPU a la IA ni a la voz. Además la calidad baja sola si el equipo va justo.
    const debug = gl.getExtension('WEBGL_debug_renderer_info');
    info.renderer = String(gl.getParameter(debug ? debug.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
    info.software = /swiftshader|basic render|llvmpipe|software/i.test(info.renderer);
    if (info.software) document.body.classList.add('lite');
    let budget = info.software ? 2.2e5 : 1.1e6, slow = 0;
    const gap = info.software ? 50 : 0;
    let width = 0, height = 0, scale = 1;
    const resize = () => {
      width = window.innerWidth; height = window.innerHeight;
      // El sombreador se calcula a menor resolución en pantallas grandes para ir fluido.
      scale = Math.min(window.devicePixelRatio || 1, Math.sqrt(budget / (width * height)));
      scene.width = Math.round(width * scale); scene.height = Math.round(height * scale);
      drops.width = width; drops.height = height;
      gl.viewport(0, 0, scene.width, scene.height);
    };
    resize();
    window.addEventListener('resize', resize);

    root.hidden = false;
    root.className = '';
    let time = options.at || 0, last = null, frame = 0, ended = false;
    const particles = [];
    const points = new Float32Array(112);
    const toScreen = (p) => [width / 2 + p[0] * height, height / 2 - (p[1] - 0.02) * height];

    const spawn = (x, y, vx, vy, life, size, color, glow) =>
      particles.length < 650 && particles.push({ x, y, vx, vy, life, max: life, size, color, glow });

    running = new Promise((resolve) => {
      const finish = () => {
        if (ended) return;
        ended = true;
        root.className = 'leaving';
        document.body.classList.add('reveal');
        resolve();
        setTimeout(() => {
          cancelAnimationFrame(frame);
          window.removeEventListener('resize', resize);
          root.hidden = true;
          running = null;
        }, 900);
      };
      const jump = () => { if (time < SPACE_AT) time = SPACE_AT + 0.7; };
      skip.onclick = jump;
      root.onclick = (event) => { if (event.target !== skip) jump(); };
      const onKey = (event) => { if (!ended && ['Escape', 'Enter', ' '].includes(event.key)) { event.preventDefault(); jump(); } };
      window.addEventListener('keydown', onKey, { once: false });

      const draw = (now) => {
        if (last !== null && now - last < gap) { frame = requestAnimationFrame(draw); return; }
        // La intro dura lo mismo en cualquier equipo: si va lento, se saltan fotogramas.
        const dt = last === null ? 0 : Math.min((now - last) / 1000, 0.25);
        slow = dt > 0.045 + gap / 1000 ? slow + 1 : Math.max(0, slow - 1);
        if (slow > 8 && budget > 1.2e5) { budget *= 0.55; slow = 0; resize(); }
        info.frames = (info.frames || 0) + 1;
        last = now;
        if (!window.NovaIntro.paused) time += dt;
        const half = width / height / 2 + 0.05;
        const flow = [], back = [], fill = [];
        STREAMS.forEach((s, k) => {
          const sway = Math.sin(time * 0.9 + k * 2) * 0.012 * s.depth;
          const from = s.from(half);
          const c1 = [s.c1[0] + sway * 2, s.c1[1]], c2 = [s.c2[0] + sway, s.c2[1]];
          for (let i = 0; i < 14; i++) {
            const p = bezier(from, c1, c2, s.mouth, i / 13);
            points[(k * 14 + i) * 2] = p[0];
            points[(k * 14 + i) * 2 + 1] = p[1];
          }
          flow.push(clamp((time - s.start) / FALL));
          back.push(clamp((time - s.stop) / 0.55));
          fill.push(smooth((time - s.start - FALL * 0.9) / (s.stop - s.start - 0.3)));

          // Salpicaduras donde el chorro entra en el cristal y gotas que arrastra.
          if (flow[k] >= 1 && back[k] < 1) {
            const [mx, my] = toScreen(s.mouth);
            for (let i = 0; i < (k === 0 ? 7 : 3); i++) {
              spawn(mx + (Math.random() - 0.5) * height * 0.03, my, (Math.random() - 0.5) * 210,
                -Math.random() * 190, 0.35 + Math.random() * 0.45, k === 0 ? 1.3 : 1.6 + Math.random() * 2.4 * s.depth,
                COLORS[k], k === 1);
            }
          }
          if (flow[k] > 0.05 && back[k] < 1) {
            const at = back[k] + Math.random() * (flow[k] - back[k]);
            const [x, y] = toScreen(bezier(from, c1, c2, s.mouth, at));
            spawn(x + (Math.random() - 0.5) * 18 * (0.4 + s.depth), y, (Math.random() - 0.5) * 30, 40 + Math.random() * 90,
              0.4 + Math.random() * 0.5, 0.6 + Math.random() * 2.2 * s.depth, COLORS[k], k === 1);
          }
        });
        const mixing = smooth((time - MIX_AT) / 1.5);
        const space = clamp((time - SPACE_AT) / 1.5);

        gl.uniform2f(uniform.res, scene.width, scene.height);
        gl.uniform1f(uniform.t, time);
        gl.uniform2fv(uniform.pts, points);
        gl.uniform4fv(uniform.flow, flow);
        gl.uniform4fv(uniform.tail, back);
        gl.uniform4fv(uniform.fill, fill);
        gl.uniform1f(uniform.mixing, mixing);
        gl.uniform1f(uniform.space, space);
        gl.drawArrays(gl.TRIANGLES, 0, 3);

        ink.clearRect(0, 0, width, height);
        for (let i = particles.length - 1; i >= 0; i--) {
          const p = particles[i];
          p.life -= dt;
          if (p.life <= 0) { particles.splice(i, 1); continue; }
          p.vy += 620 * dt; p.x += p.vx * dt; p.y += p.vy * dt;
          ink.globalAlpha = clamp(p.life / p.max * 1.6) * (1 - space);
          ink.shadowBlur = p.glow ? 12 : 0;
          ink.shadowColor = p.color;
          ink.fillStyle = p.color;
          ink.beginPath();
          ink.arc(p.x, p.y, p.size, 0, Math.PI * 2);
          ink.fill();
        }
        ink.globalAlpha = 1;
        root.classList.toggle('titled', time > SPACE_AT + 0.45);
        if (time >= END_AT) { window.removeEventListener('keydown', onKey); finish(); }
        if (!ended || root.classList.contains('leaving')) frame = requestAnimationFrame(draw);
      };
      frame = requestAnimationFrame(draw);
    });
    return running;
  }

  return { play, paused: false };
})();

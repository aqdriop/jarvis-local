/* Tutorial guiado: foco sobre cada parte de Nova, con olas, estrellas y explosiones. */
'use strict';

window.NovaTour = (() => {
  const STEPS = [
    { view: 'home', title: '¡Hola! Soy Nova', text: 'Te enseño la app en un minuto. Puedes saltarte el tutorial cuando quieras y volver a verlo en Configuración → Apariencia.' },
    { view: 'home', target: '#composer', title: 'Escríbeme', text: 'Pide cosas («abre YouTube», «toma una captura») o pregunta lo que quieras. Enter para enviar.' },
    { view: 'home', target: '#suggestions', title: 'Ideas rápidas', text: 'Un toque y se envía. Escribe «ayuda» para ver todo lo que sé hacer.' },
    { view: 'home', target: '#orb', title: 'Dictado', text: 'Púlsame y habla todo lo despacio que quieras: no envío nada hasta que vuelvas a pulsar o des a Enter. Toca una palabra mal entendida para cambiarla.' },
    { view: 'home', target: '#wakeSwitch', around: 'label', title: 'Sin manos', text: 'Con la escucha continua di «Nova» y la orden. El interruptor de abajo apaga mi voz.' },
    { view: 'quick', target: '#shortcuts', title: 'Accesos rápidos', text: 'Tus programas y webs favoritos a un clic.' },
    { view: 'quick', target: '#record', title: 'Graba macros', text: 'Pulsa, haz los pasos con ratón y teclado y termina con Ctrl + Mayús + F9. Luego los repito por ti.' },
    { view: 'agenda', target: '#routineForm', title: 'Rutinas y avisos', text: 'Junta varias tareas bajo un nombre, a una hora si quieres, o pídeme que te avise. Y con Ctrl + Alt + N me hablas desde cualquier programa.' },
    { view: 'settings', tab: 'ia', target: '#modelPresets', title: 'Elige mi cerebro', text: 'Un modelo mayor responde mejor y ocupa más memoria. Todo funciona en tu equipo.' },
    { view: 'settings', tab: 'voz', target: '#tabs', title: 'A tu gusto', text: 'Micrófono, voz, aplicaciones, webs, macros y apariencia.' },
    { view: 'home', target: '#openWorkspace', title: 'Mi taller', text: 'Toca mi logo (también mientras pienso) y verás mi razonamiento, las carpetas y archivos según los creo y la terminal.' },
    { view: 'settings', tab: 'memory', target: '#style', title: 'Personalidad y memoria', text: 'Dime cómo quieres que te hable o qué quieres que recuerde. También en otros idiomas: el de los menús se cambia en Apariencia.' },
    { view: 'history', target: '#history', title: 'Historial', text: 'Lo que has pedido y qué pasó. Consultarlo nunca repite nada.' },
    { view: 'updates', target: '#updates', title: 'Actualizaciones', text: 'Aquí verás cada novedad y cada parche explicados.' },
    { view: 'home', title: '¡Todo listo! 🚀', text: 'Di, escribe o graba. Yo me encargo.', last: true },
  ];
  const COLORS = ['#22e4ff', '#8b5cf6', '#ff3fb4', '#34f5a5', '#ffc857'];
  const $ = (id) => document.getElementById(id);
  const t = (...args) => window.NovaI18n.t(...args);
  let running = null;

  function play(show) {
    if (running) return running;
    const root = $('tour'), sky = $('tourSky'), spot = $('tourSpot'), card = $('tourCard');
    const ink = sky.getContext('2d');
    const lite = document.body.classList.contains('lite');
    let index = 0, frame = 0, last = 0, sparks = [], stars = [], waves = [], meteors = [];
    let focus = null, flash = 0;
    const guide = { x: window.innerWidth / 2, y: window.innerHeight + 60, tx: window.innerWidth / 2, ty: window.innerHeight / 2 };

    // Rayo quebrado y tembloroso entre dos puntos.
    function bolt(x1, y1, x2, y2, color, width) {
      const steps = 14, length = Math.hypot(x2 - x1, y2 - y1) || 1;
      ink.beginPath(); ink.moveTo(x1, y1);
      for (let i = 1; i < steps; i++) {
        const shake = (Math.random() - 0.5) * Math.min(36, length / 6) * Math.sin((i / steps) * Math.PI);
        ink.lineTo(x1 + (x2 - x1) * (i / steps) - ((y2 - y1) / length) * shake, y1 + (y2 - y1) * (i / steps) + ((x2 - x1) / length) * shake);
      }
      ink.lineTo(x2, y2);
      ink.strokeStyle = color; ink.lineWidth = width * 3; ink.globalAlpha = 0.25; ink.stroke();
      ink.strokeStyle = '#fff'; ink.lineWidth = width * 0.7; ink.globalAlpha = 0.9; ink.stroke();
    }
    // Nova en forma de chispa: vuela hasta lo que está explicando y deja estela.
    function drawGuide(dt, t) {
      const px = guide.x, py = guide.y;
      const pull = 1 - Math.pow(0.02, dt);
      guide.x += (guide.tx + Math.cos(t * 2.3) * 14 - guide.x) * pull;
      guide.y += (guide.ty + Math.sin(t * 3.1) * 10 - guide.y) * pull;
      if (!lite && Math.hypot(guide.x - px, guide.y - py) > 1.5) {
        for (let i = 0; i < 3; i++) sparks.push({ x: guide.x, y: guide.y, vx: (Math.random() - 0.5) * 80, vy: (Math.random() - 0.5) * 80, life: 0.5, color: COLORS[Math.floor(Math.random() * 3)] });
      }
      const glow = ink.createRadialGradient(guide.x, guide.y, 0, guide.x, guide.y, 34);
      glow.addColorStop(0, '#fff'); glow.addColorStop(0.25, '#22e4ff'); glow.addColorStop(0.6, 'rgba(139, 92, 246, .5)'); glow.addColorStop(1, 'rgba(139, 92, 246, 0)');
      ink.globalAlpha = 1; ink.fillStyle = glow;
      ink.beginPath(); ink.arc(guide.x, guide.y, 34, 0, Math.PI * 2); ink.fill();
      for (let i = 0; i < 3; i++) {
        const a = t * (2 + i) + i * 2.1;
        ink.fillStyle = COLORS[i]; ink.beginPath();
        ink.arc(guide.x + Math.cos(a) * (22 + i * 5), guide.y + Math.sin(a) * (12 + i * 4), 2.6, 0, Math.PI * 2); ink.fill();
      }
    }

    const resize = () => {
      sky.width = window.innerWidth; sky.height = window.innerHeight;
      stars = Array.from({ length: lite ? 40 : 130 }, () => ({ x: Math.random() * sky.width, y: Math.random() * sky.height, p: Math.random() * 7, s: Math.random() * 2 + 0.6 }));
    };
    function explode(x, y, amount) {
      const color = COLORS[Math.floor(Math.random() * COLORS.length)];
      for (let i = 0; i < (lite ? amount / 3 : amount); i++) {
        const angle = Math.random() * Math.PI * 2, speed = 60 + Math.random() * 320;
        sparks.push({ x, y, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed, life: 0.6 + Math.random() * 0.7, color: i % 4 ? color : '#fff' });
      }
      waves.push({ x, y, r: 0, color });
      sparks = sparks.slice(-600);
    }
    function draw(now) {
      frame = requestAnimationFrame(draw);
      if (now - last < (lite ? 66 : 15)) return;
      const dt = Math.min((now - last) / 1000 || 0.016, 0.1);
      last = now;
      const t = now / 1000, w = sky.width, h = sky.height;
      ink.clearRect(0, 0, w, h);
      // Olas eléctricas en la parte baja.
      ink.globalCompositeOperation = 'lighter';
      for (let k = 0; k < 3; k++) {
        ink.beginPath();
        for (let x = 0; x <= w + 16; x += 16) {
          const y = h - 40 - k * 24 + Math.sin(x / (90 + k * 35) + t * (1.6 + k * 0.5)) * (16 + k * 6) + Math.sin(x / 37 - t * 3) * 4;
          if (x === 0) ink.moveTo(x, y); else ink.lineTo(x, y);
        }
        ink.strokeStyle = COLORS[k]; ink.lineWidth = 2; ink.globalAlpha = 0.6; ink.stroke();
        ink.lineTo(w, h); ink.lineTo(0, h); ink.closePath();
        ink.fillStyle = COLORS[k]; ink.globalAlpha = 0.07; ink.fill();
      }
      // Estrellas fugaces.
      if (!lite && Math.random() < dt * 1.6) meteors.push({ x: Math.random() * w, y: -10, vx: -(220 + Math.random() * 260), vy: 260 + Math.random() * 260, life: 1.4 });
      for (const m of meteors) {
        m.life -= dt; m.x += m.vx * dt; m.y += m.vy * dt;
        const tail = ink.createLinearGradient(m.x, m.y, m.x - m.vx * 0.22, m.y - m.vy * 0.22);
        tail.addColorStop(0, '#fff'); tail.addColorStop(1, 'rgba(34, 228, 255, 0)');
        ink.globalAlpha = Math.max(0, Math.min(1, m.life)); ink.strokeStyle = tail; ink.lineWidth = 2;
        ink.beginPath(); ink.moveTo(m.x, m.y); ink.lineTo(m.x - m.vx * 0.22, m.y - m.vy * 0.22); ink.stroke();
      }
      meteors = meteors.filter((m) => m.life > 0);
      // Electricidad desde Nova hasta lo señalado y por el borde del foco.
      if (focus && !lite) {
        if (Math.sin(t * 5) > 0.2 || flash > 0) bolt(guide.x, guide.y, focus.x + focus.w / 2, focus.y, '#22e4ff', 2);
        if (Math.random() < 0.3 + flash) {
          const top = Math.random() < 0.5, a = focus.x + Math.random() * focus.w, y = top ? focus.y : focus.y + focus.h;
          bolt(a, y, Math.min(focus.x + focus.w, a + 40 + Math.random() * 90), y, COLORS[Math.floor(Math.random() * 3)], 1.5);
        }
      }
      if (flash > 0) {
        ink.globalAlpha = flash * 0.35; ink.fillStyle = '#8b5cf6'; ink.fillRect(0, 0, w, h);
        flash = Math.max(0, flash - dt * 2.5);
      }
      ink.fillStyle = '#fff';
      for (const star of stars) {
        ink.globalAlpha = 0.25 + Math.max(0, Math.sin(t * 2.4 + star.p)) * 0.7;
        ink.fillRect(star.x, star.y, star.s, star.s);
      }
      for (const wave of waves) {
        wave.r += 520 * dt;
        ink.globalAlpha = Math.max(0, 1 - wave.r / 340) * 0.8;
        ink.strokeStyle = wave.color; ink.lineWidth = 3;
        ink.beginPath(); ink.arc(wave.x, wave.y, wave.r, 0, Math.PI * 2); ink.stroke();
      }
      waves = waves.filter((wave) => wave.r < 340);
      for (const s of sparks) {
        s.life -= dt; s.vy += 160 * dt; s.x += s.vx * dt; s.y += s.vy * dt; s.vx *= 0.97; s.vy *= 0.97;
        ink.globalAlpha = Math.max(0, Math.min(1, s.life * 1.6));
        ink.strokeStyle = s.color; ink.lineWidth = 2;
        ink.beginPath(); ink.moveTo(s.x, s.y); ink.lineTo(s.x - s.vx * 0.03, s.y - s.vy * 0.03); ink.stroke();
      }
      sparks = sparks.filter((s) => s.life > 0).slice(-700);
      drawGuide(dt, t);
      ink.globalAlpha = 1; ink.globalCompositeOperation = 'source-over';
    }

    // Coloca el foco sobre el elemento y la tarjeta donde no lo tape.
    function place() {
      const step = STEPS[index];
      let element = step.target && document.querySelector(step.target);
      if (element && step.around) element = element.closest(step.around);
      const w = window.innerWidth, h = window.innerHeight, pad = 8, gap = 18;
      const cw = card.offsetWidth, ch = card.offsetHeight;
      let box = null;
      if (element) {
        const r = element.getBoundingClientRect();
        box = { x: r.left - pad, y: r.top - pad, w: r.width + pad * 2, h: Math.min(r.height, h - r.top - pad) + pad * 2 };
      }
      root.classList.toggle('plain', !box);
      Object.assign(spot.style, box ? { left: `${box.x}px`, top: `${box.y}px`, width: `${box.w}px`, height: `${box.h}px` }
        : { left: `${w / 2}px`, top: `${h / 2}px`, width: '0px', height: '0px' });
      const clamp = (v, max) => Math.max(12, Math.min(v, max - 12));
      let x = (w - cw) / 2, y = (h - ch) / 2;
      if (box) {
        if (box.y + box.h + gap + ch < h) { x = box.x + box.w / 2 - cw / 2; y = box.y + box.h + gap; }
        else if (box.y - gap - ch > 0) { x = box.x + box.w / 2 - cw / 2; y = box.y - gap - ch; }
        else if (box.x - gap - cw > 0) x = box.x - gap - cw;
        else if (box.x + box.w + gap + cw < w) x = box.x + box.w + gap;
        else y = h - ch - 12;
      }
      card.style.left = `${clamp(x, w - cw)}px`;
      card.style.top = `${clamp(y, h - ch)}px`;
      focus = box;
      guide.tx = clamp(x, w - cw) + cw - 18;
      guide.ty = clamp(y, h - ch) - 6;
      return box;
    }

    let timer = 0;
    function go(next) {
      index = Math.max(0, Math.min(next, STEPS.length - 1));
      const step = STEPS[index];
      show(step.view);
      if (step.tab) window.nova.showTab(step.tab);
      $('tourCount').textContent = t('{0} de {1}', index + 1, STEPS.length);
      const title = t(step.title);
      $('tourTitle').setAttribute('aria-label', title);
      $('tourTitle').replaceChildren(...title.split(' ').flatMap((word, w) => {
        const span = document.createElement('span');
        span.textContent = word;
        span.style.animationDelay = `${w * 90}ms`;
        return [span, ' '];
      }));
      flash = 1;
      $('tourText').textContent = t(step.text);
      $('tourBack').disabled = index === 0;
      $('tourNext').textContent = step.last ? t('¡Empezar!') : t('Siguiente');
      $('tourSkip').hidden = Boolean(step.last);
      $('tourDots').replaceChildren(...STEPS.map((_, i) => Object.assign(document.createElement('i'), { className: i === index ? 'on' : '' })));
      card.classList.remove('pop'); void card.offsetWidth; card.classList.add('pop');
      clearTimeout(timer);
      place();
      // La vista tarda un instante en terminar de entrar: se recoloca y estalla sobre el foco.
      timer = setTimeout(() => {
        const box = place();
        const x = box ? box.x + box.w / 2 : window.innerWidth / 2, y = box ? box.y + box.h / 2 : window.innerHeight / 3;
        explode(x, y, 70);
        if (step.last || index === 0) {
          for (let i = 1; i <= 5; i++) setTimeout(() => running && explode(Math.random() * sky.width, Math.random() * sky.height * 0.7, 80), i * 220);
        }
      }, 520);
    }

    running = new Promise((resolve) => {
      const finish = () => {
        cancelAnimationFrame(frame);
        clearTimeout(timer);
        root.hidden = true;
        window.removeEventListener('resize', onResize);
        window.removeEventListener('keydown', onKey, true);
        running = null;
        resolve();
      };
      const onResize = () => { resize(); place(); };
      const onKey = (event) => {
        const actions = { Escape: finish, ArrowRight: () => go(index + 1), ArrowLeft: () => go(index - 1),
          Enter: () => (STEPS[index].last ? finish() : go(index + 1)) };
        if (event.key === 'Tab' || (event.key === 'Enter' && event.target.closest('#tourCard button'))) return;
        event.preventDefault(); event.stopPropagation(); // nada llega a la app de debajo
        actions[event.key]?.();
      };
      root.hidden = false;
      resize();
      window.addEventListener('resize', onResize);
      window.addEventListener('keydown', onKey, true);
      $('tourNext').onclick = () => (STEPS[index].last ? finish() : go(index + 1));
      $('tourBack').onclick = () => go(index - 1);
      $('tourSkip').onclick = finish;
      frame = requestAnimationFrame(draw);
      go(0);
      $('tourNext').focus();
    });
    return running;
  }

  return { play, steps: STEPS.length };
})();

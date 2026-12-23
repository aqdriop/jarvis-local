/* Vista previa en un navegador normal (sin Python): datos y respuestas simulados.
 * Dentro de la aplicación no se activa, porque allí existe window.pywebview. */
'use strict';

window.NovaDemo = (() => {
  const active = /^https?:$/.test(location.protocol) && new URLSearchParams(location.search).has('demo');
  if (!active) return { active: false };
  const events = [];
  const emit = (name, ...data) => events.push({ name, data });
  const config = {
    interfaz: { intro: !new URLSearchParams(location.search).has('nointro'), animaciones: true },
    ollama: { url: 'http://localhost:11434', modelo: 'qwen2.5:1.5b', ruta: '', tiempo_inicio_s: 30, confirmar_acciones_ia: true },
    voz: { microfono: '', ruta_modelo_vosk: 'models/vosk-model-small-es-0.42', palabra_clave: 'nova', variantes_palabra_clave: ['noba', 'no va'], escucha_continua: false, respuesta_hablada: true, voz_tts: '', velocidad: 180, volumen: 0.9 },
    sistema: { carpeta_capturas: '%USERPROFILE%\\Pictures\\Nova AI', paso_volumen: 10, confirmar_cierre: true },
    aplicaciones: { vscode: { nombre: 'VS Code', alias: ['vs code'], rutas: ['Code.exe'], proceso: 'Code.exe' } },
    webs: { youtube: { nombre: 'YouTube', alias: ['youtube'], url: 'https://www.youtube.com' } },
    accesos_rapidos: [{ etiqueta: 'Roblox Studio', tipo: 'app', destino: 'roblox' }, { etiqueta: 'VS Code', tipo: 'app', destino: 'vscode' },
      { etiqueta: 'YouTube', tipo: 'web', destino: 'youtube' }, { etiqueta: 'Bloc de notas', tipo: 'app', destino: 'bloc' }],
    macros: { nota: { nombre: 'Nota de prueba', descripcion: 'Abre el Bloc de notas y escribe un saludo.', pasos: [{ accion: 'captura' }] } },
  };
  const history = [];
  const record = (command, result, status) => {
    const entry = { fecha: new Date().toLocaleString('es-ES'), origen: 'demo', comando: command, resultado: result, estado: status };
    emit('action', command, result, status, entry);
  };
  const later = (ms, fn) => setTimeout(fn, ms);
  async function answer(text) {
    emit('message', 'usuario', text);
    emit('busy', true);
    const reply = 'Esto es una vista previa en el navegador: aquí no hay IA ni se controla tu equipo. En la aplicación, la respuesta aparece así, palabra a palabra.';
    later(700, () => {
      emit('stream_start');
      reply.split(' ').forEach((word, i) => later(i * 55, () => emit('stream', word + ' ')));
      later(reply.split(' ').length * 55, () => { emit('stream_end'); emit('busy', false); record(text, reply, 'ok'); });
    });
  }
  const api = {
    init: async () => {
      later(900, () => { emit('ollama', 'on', 'IA iniciada por Nova', ''); emit('log', 'info', 'Modo demostración'); emit('voices', [['es', 'Microsoft Helena - Spanish']]); });
      return { version: 'demo', config: structuredClone(config), history };
    },
    poll: () => new Promise((done) => setTimeout(() => done(events.splice(0)), 60)),
    submit: async (text) => answer(text),
    listen: async () => {
      emit('voice', 'escuchando', 'Te escucho…', '');
      later(2600, () => emit('voice', 'procesando', 'Procesando…', ''));
      later(3600, () => { emit('voice', 'inactivo', 'Micrófono inactivo', ''); answer('cuéntame algo sobre las estrellas'); });
    },
    start_recording: async () => {
      later(4000, () => api.stop_recording());
      return { ok: true };
    },
    stop_recording: async () => emit('recorded', ['Esperar la ventana «Bloc de notas»', 'Mover el ratón hasta (640, 320)',
      'Clic en (640, 320)', 'Escribir «Hola desde la grabación»', 'Pulsar enter'], 'boton'),
    save_recording: async (name) => {
      config.macros.grabada = { nombre: name, descripcion: 'Grabada (simulada).', pasos: [{ accion: 'captura' }] };
      return { ok: true, config: structuredClone(config) };
    },
    discard_recording: async () => {},
    cancel: async () => {}, set_toggle: async () => ({ ok: true }),
    shortcut: async (i) => record('Acceso rápido: ' + config.accesos_rapidos[i].etiqueta, 'Simulado en la vista previa.', 'ok'),
    preview_macro: async () => [{ text: 'Abrir Bloc de notas', critical: false }, { text: 'Escribir «Hola»', critical: false }, { text: 'Tomar una captura', critical: false }],
    run_macro: async (key) => {
      const steps = await api.preview_macro(key);
      emit('confirm', 1, 'Ejecutar «Nota de prueba»', 'La macro hará lo siguiente:\n\n' + steps.map((s, i) => `${i + 1}. ${s.text}`).join('\n'));
    },
    answer_confirm: async (id, ok) => {
      if (!ok) return record('Macro Nota de prueba', 'Macro cancelada.', 'cancelado');
      const steps = await api.preview_macro('nota');
      steps.forEach((s, i) => {
        later(i * 1200, () => emit('macro', 'nota', i + 1, steps.length, s.text, 'en curso'));
        later(i * 1200 + 1000, () => emit('macro', 'nota', i + 1, steps.length, s.text, 'hecho'));
      });
      later(steps.length * 1200, () => emit('macro_end', 'nota', 'ok', 'Macro completada (simulada).'));
    },
    save_settings: async (changes) => {
      for (const [k, v] of Object.entries(changes)) config[k] = ['webs', 'accesos_rapidos'].includes(k) ? v : { ...config[k], ...v };
      return { ok: true, config: structuredClone(config) };
    },
    clear_history: async () => [], browse: async () => '',
  };
  for (const name of ['save_app', 'delete_app', 'save_macro', 'delete_macro', 'capture_point', 'capture_corner', 'import_image']) {
    api[name] = async () => ({ ok: false, error: 'No disponible en la vista previa.' });
  }
  for (const name of ['refresh_devices', 'refresh_models', 'pull_model', 'cancel_pull', 'reconnect_ollama', 'test_voice']) api[name] = async () => {};
  const at = Number(new URLSearchParams(location.search).get('at') || 0);
  return { active, api, introOptions: { at } };
})();

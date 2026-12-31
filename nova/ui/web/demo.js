/* Vista previa en un navegador normal (sin Python): datos y respuestas simulados.
 * Dentro de la aplicación no se activa, porque allí existe window.pywebview. */
'use strict';

window.NovaDemo = (() => {
  const active = /^https?:$/.test(location.protocol) && new URLSearchParams(location.search).has('demo');
  if (!active) return { active: false };
  const events = [];
  const emit = (name, ...data) => events.push({ name, data });
  // Recorrido de ejemplo para ver el taller sin IA.
  function simulateAgent(text) {
    const code = 'def main():\n    print("Hola desde la cocina")\n\n\nif __name__ == "__main__":\n    main()\n';
    const steps = [
      { tool: 'crear_carpeta', path: 'Escritorio/cocina', label: 'crear_carpeta', content: '', cmd: "New-Item -ItemType Directory -Force -Path 'C:\\Users\\tu\\Desktop\\cocina'" },
      { tool: 'escribir_archivo', path: 'Escritorio/cocina/ejecutador.py', label: 'escribir_archivo', content: code, cmd: "Set-Content -Path 'C:\\Users\\tu\\Desktop\\cocina\\ejecutador.py' -Value @'...'@" },
    ];
    emit('message', 'usuario', text);
    emit('busy', true);
    emit('agent_start', text, 'demostración');
    ['Piden una carpeta «cocina» ', 'con un script «ejecutador.py» dentro. ', 'Primero la carpeta y luego el archivo.'].forEach((piece, i) => later(400 + i * 600, () => emit('think', piece)));
    steps.forEach((step, i) => {
      later(2400 + i * 2600, () => emit('step', step));
      later(4400 + i * 2600, () => { emit('terminal', step.cmd, 'Vista previa: aquí no se crea nada.', 'ok'); emit('step_end', { ...step, ok: true, result: '' }); });
    });
    later(7800, () => { emit('message', 'nova', 'Esto es una demostración: en la aplicación crearía la carpeta cocina con el script ejecutador.py.'); emit('agent_end'); emit('busy', false); });
  }

  const config = {
    archivos: { permiso_protegidas: 'preguntar', powershell_sin_preguntar: false },
    interfaz: { intro: !new URLSearchParams(location.search).has('nointro'), animaciones: true, tutorial_visto: new URLSearchParams(location.search).has('notour'), idioma: new URLSearchParams(location.search).get('lang') || 'es', segundo_plano: false },
    ollama: { url: 'http://localhost:11434', modelo: 'qwen2.5:3b', modelo_vision: 'qwen2.5vl:3b', ruta: '', tiempo_inicio_s: 30, confirmar_acciones_ia: true, ordenes_rapidas: false, estilo: '' },
    voz: { microfono: '', ruta_modelo_vosk: 'models/vosk-model-small-es-0.42', palabra_clave: 'nova', variantes_palabra_clave: ['noba', 'no va'], escucha_continua: false, respuesta_hablada: true, voz_tts: '', velocidad: 180, volumen: 0.9, idioma: 'es', oido: 'small', voz_natural: 'es_ES-davefx-medium', atajo: 'ctrl+alt+n' },
    sistema: { carpeta_capturas: '%USERPROFILE%\\Pictures\\Nova AI', paso_volumen: 10, confirmar_cierre: true, iniciar_con_windows: false },
    aplicaciones: { vscode: { nombre: 'VS Code', alias: ['vs code'], rutas: ['Code.exe'], proceso: 'Code.exe' } },
    webs: { youtube: { nombre: 'YouTube', alias: ['youtube'], url: 'https://www.youtube.com' } },
    accesos_rapidos: [{ etiqueta: 'Roblox Studio', tipo: 'app', destino: 'roblox' }, { etiqueta: 'VS Code', tipo: 'app', destino: 'vscode' },
      { etiqueta: 'YouTube', tipo: 'web', destino: 'youtube' }, { etiqueta: 'Bloc de notas', tipo: 'app', destino: 'bloc' }],
    macros: { nota: { nombre: 'Nota de prueba', descripcion: 'Abre el Bloc de notas y escribe un saludo.', pasos: [{ accion: 'captura' }] } },
  };
  const history = [];
  const facts = ['Mi carpeta de clase es Documentos/Instituto'];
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
  let agenda = {
    rutinas: [{ nombre: 'modo estudio', instrucciones: 'Abre VS Code, pon música en YouTube y baja el volumen a 20.', hora: '17:00' }],
    recordatorios: [{ id: 1, texto: 'Sacar la pizza', cuando: new Date(Date.now() + 1200000).toISOString(), repetir: '' }],
  };
  // Entradas de ejemplo para ver el historial en la vista previa (no es lo que hizo nadie).
  const SAMPLE_HISTORY = [
    { fecha: '2026-12-25 12:00:00', origen: 'texto', via: 'orden directa', comando: 'qué hora es', resultado: 'Son las 12:00.', estado: 'ok', chat: 'principal' },
    { fecha: '2026-12-25 12:02:00', origen: 'voz', via: 'IA', comando: '¿Qué es un agujero negro?', resultado: 'Una región del espacio donde la gravedad es tan fuerte que nada escapa.', estado: 'ok', chat: 'principal' },
    { fecha: '2026-12-25 12:05:00', origen: 'texto', via: 'IA', comando: 'abre el juego de la vista previa', resultado: 'No pude abrirlo.', estado: 'error', chat: 'principal' },
  ];
  const api = {
    init: async () => {
      later(900, () => { emit('ollama', 'on', 'IA iniciada por Nova', ''); emit('log', 'info', 'Modo demostración'); emit('voices', [['es', 'Microsoft Helena - Spanish']]); });
      return { version: 'demo', config: structuredClone(config), history, chats: [{ id: 'principal', titulo: 'Chat principal' }], chat: 'principal', chat_entries: [] };
    },
    poll: () => new Promise((done) => setTimeout(() => done(events.splice(0)), 60)),
    submit: async (text) => { if (/carpeta|script/i.test(text)) simulateAgent(text); else answer(text); },
    start_dictation: async () => {
      emit('voice', 'dictando', 'Dictando…', '');
      ['hola', 'amigo', 'que tal', 'estás'].forEach((word, i) => later(700 + i * 900, () => emit('dictated', word)));
      return { ok: true };
    },
    stop_dictation: async () => { emit('voice', 'inactivo', 'Micrófono inactivo', ''); emit('dictation_end'); },
    dictate: async (text, heard) => ({ text: `${text} ${heard}`.trim(), selected: null, note: '' }),
    undo: async () => emit('terminal', '# deshacer el último cambio', 'Vista previa: aquí no se toca ningún archivo.', 'ok'),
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
    agenda: async () => structuredClone(agenda),
    add_reminder: async (texto, cuando) => { agenda.recordatorios.push({ id: Date.now(), texto, cuando, repetir: '' }); return { ok: true }; },
    delete_reminder: async (id) => { agenda.recordatorios = agenda.recordatorios.filter((r) => r.id !== id); return { ok: true }; },
    save_routine: async (nombre, instrucciones, hora) => {
      agenda.rutinas = [...agenda.rutinas.filter((r) => r.nombre !== nombre), { nombre, instrucciones, hora }];
      return { ok: true };
    },
    delete_routine: async (name) => { agenda.rutinas = agenda.rutinas.filter((r) => r.nombre !== name); return { ok: true }; },
    run_routine: async (name) => answer(`Haz la rutina «${name}»`),
    memory: async () => [...facts],
    add_memory: async (fact) => { facts.push(fact); return { ok: true }; },
    delete_memory: async (fact) => { facts.splice(facts.indexOf(fact), 1); return { ok: true }; },
    natural_options: async () => ({
      languages: { es: 'español', en: 'inglés', de: 'alemán', fr: 'francés' },
      voices: [['es_ES-davefx-medium', 'David (España)', false], ['en_US-lessac-medium', 'Lessac (EE. UU.)', false]],
      ears: [['small', 'Bueno (≈0,5 GB)', false], ['medium', 'Muy bueno y más lento (≈1,5 GB)', false]],
    }),
    clear_history: async () => [], browse: async () => '',
    search_history: async (text = '', onlyErrors = false, chat = '') => {
      const needle = String(text).toLowerCase();
      return SAMPLE_HISTORY.filter((e) => (!onlyErrors || e.estado === 'error') && (!chat || e.chat === chat)
        && (!needle || `${e.comando} ${e.resultado}`.toLowerCase().includes(needle)));
    },
    new_chat: async () => ({ ok: true, chats: [{ id: 'principal', titulo: 'Chat principal' }], chat: 'principal', chat_entries: [] }),
    open_chat: async () => ({ ok: true, chats: [{ id: 'principal', titulo: 'Chat principal' }], chat: 'principal', chat_entries: [] }),
    run_diagnostics: async () => { later(400, () => emit('diagnostic', [['Ollama y modelos', true, 'Vista previa: no hay Ollama real'], ['Volumen', true, 'vista previa']], ['Interfaz', 'Micrófono', 'Voz de salida'])); },
  };
  for (const name of ['save_app', 'delete_app', 'save_macro', 'delete_macro', 'capture_point', 'capture_corner', 'import_image']) {
    api[name] = async () => ({ ok: false, error: 'No disponible en la vista previa.' });
  }
  for (const name of ['refresh_devices', 'refresh_models', 'pull_model', 'cancel_pull', 'reconnect_ollama', 'download_natural', 'test_voice']) api[name] = async () => {};
  const at = Number(new URLSearchParams(location.search).get('at') || 0);
  return { active, api, introOptions: { at } };
})();

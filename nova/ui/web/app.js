/* Lógica de la interfaz. Todo el texto variable se inserta con textContent:
 * lo que llega del modelo, del micrófono o de ventanas nunca se interpreta. */
'use strict';

(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const t = window.NovaI18n.t;
  const split = (text, sep) => text.split(sep).map((s) => s.trim()).filter(Boolean);
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));

  let api = null, config = null, history = [], streamBubble = null, typing = null, terminalBlock = null;
  let dictating = false, sending = false, selectedWord = null, dictationQueue = Promise.resolve();
  let microphones = [], voices = [], historyFilter = 'all', chats = [], currentChat = 'principal', historySeq = 0;
  const confirms = [];
  const SUGGESTIONS = ['ayuda', 'qué hora es', 'abre YouTube', 'toma una captura', 'sube el volumen', 'ejecuta la macro nota de prueba'];
  const STATUS = { ok: 'var(--green)', error: 'var(--red)', cancelado: 'var(--amber)', 'aclaración': 'var(--cyan)' };
  const PALETTE = [['#22e4ff', '#3b6cff'], ['#8b5cf6', '#ff3fb4'], ['#ff7a1f', '#ff3f6c'], ['#34f5a5', '#0ea5e9'], ['#ffc857', '#ff7a1f']];
  const DEFAULT_MIC = 'Predeterminado del sistema', AUTO_VOICE = 'Automática (español)', NEW = '(nuevo)';
  const EXAMPLES = {
    es: '«borra la última palabra», «cambia casa por caza», «borrar todo»',
    en: '«delete the last word», «change cat to hat», «delete everything»',
    de: '«lösche das letzte Wort», «ersetze Haus durch Maus», «alles löschen»',
    fr: '«efface le dernier mot», «remplace chat par chien», «efface tout»',
  };
  const locale = () => ({ es: 'es-ES', en: 'en-GB', de: 'de-DE', fr: 'fr-FR' })[window.NovaI18n.language];

  // ---- Utilidades -----------------------------------------------------------
  function toast(message, error = false) {
    const node = el('div', { className: 'toast' + (error ? ' error' : ''), textContent: t(message) });
    $('toasts').append(node);
    setTimeout(() => node.remove(), error ? 7000 : 3000);
  }

  function options(select, values, current) {
    select.replaceChildren(...values.map((v) => el('option', { textContent: t(v), value: v })));
    select.value = values.includes(current) ? current : values[0];
  }

  function ask(title, message, yes = 'Confirmar') {
    return new Promise((resolve) => queueConfirm({ title, message, yes, done: resolve }));
  }
  function queueConfirm(item) {
    confirms.push(item);
    if (confirms.length === 1) showConfirm();
  }
  function showConfirm() {
    const item = confirms[0];
    $('modal').hidden = !item;
    if (!item) return;
    $('modalTitle').textContent = t(item.title);
    $('modalText').textContent = item.message;
    $('modalYes').textContent = t(item.yes || 'Confirmar');
    $('modalNo').focus(); // por defecto, lo seguro
    // Evita aceptar con un clic o una tecla que iban dirigidos a otra cosa.
    $('modalYes').disabled = true;
    setTimeout(() => { $('modalYes').disabled = false; }, 450);
  }
  function answerConfirm(value) {
    const item = confirms.shift();
    if (item) item.done(value);
    showConfirm();
  }

  // ---- Chat -----------------------------------------------------------------
  const stamp = () => new Date().toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
  function scrollChat() { $('chat').scrollTop = $('chat').scrollHeight; }
  // Toda burbuja de Nova lleva su foto: al tocarla se abre el taller.
  function avatar() {
    const button = el('button', { type: 'button', className: 'avatar', title: t('Ver cómo trabajo'), onclick: () => window.NovaWorkspace.open() });
    button.innerHTML = '<svg><use href="#logo"/></svg>';
    return button;
  }
  function append(node) {
    $('chat').append(node);
    while ($('chat').children.length > 200) $('chat').firstChild.remove();
    if (typing) $('chat').append(typing);
    scrollChat();
  }
  function addMessage(role, text) {
    const body = el('span', { textContent: role === 'nova' ? t(text) : text });
    const bubble = el('div', { className: 'msg ' + role }, body, el('time', { textContent: stamp() }));
    if (role === 'nova') bubble.prepend(avatar());
    terminalBlock = null;
    append(bubble);
    return body;
  }
  function setBusy(busy) {
    if (busy && !typing) {
      typing = el('div', { className: 'msg nova thinking', onclick: () => window.NovaWorkspace.open() }, avatar(),
        el('span', { className: 'typing' }, el('i'), el('i'), el('i')), el('small', { textContent: t('Pensando… tócame para verlo') }));
      $('chat').append(typing);
      scrollChat();
    } else if (!busy && typing) { typing.remove(); typing = null; }
  }
  // La terminal sale en el propio chat mientras Nova hace cosas.
  function addTerminal(command, output, status) {
    window.NovaWorkspace.terminal(command, output, status);
    if (!terminalBlock || !terminalBlock.isConnected) {
      terminalBlock = el('div', { className: 'term console' }, el('div', { className: 'term-bar' }, el('i'), el('i'), el('i'), el('b', { textContent: t('Terminal') })));
      append(terminalBlock);
    }
    const short = (text) => (text.length > 500 ? `${text.slice(0, 500)}…` : text);
    terminalBlock.append(el('div', { className: `line ${status}` },
      el('code', {}, el('b', { textContent: 'PS> ' }), short(command)), el('pre', { textContent: short(output) })));
    scrollChat();
  }
  function addLog(level, text) {
    $('log').prepend(el('li', { className: level, textContent: `${stamp()} · ${t(text)}` }));
    while ($('log').children.length > 80) $('log').lastChild.remove();
  }

  const send = (text) => { if (text.trim()) api.submit(text.trim()); };

  // ---- Dictado -----------------------------------------------------------------
  function renderWords() {
    const words = $('input').value.split(/\s+/).filter(Boolean);
    if (selectedWord !== null && selectedWord >= words.length) selectedWord = null;
    $('words').replaceChildren(...words.map((word, index) => el('span', { className: 'word' + (index === selectedWord ? ' selected' : '') },
      el('button', { type: 'button', textContent: word, onclick: () => selectWord(index) }),
      el('button', { type: 'button', textContent: '✕', title: t('Borrar «{0}»', word), onclick: () => removeWord(index) }))));
    $('words').scrollTop = $('words').scrollHeight;
  }
  function setText(text) {
    $('input').value = text;
    renderWords();
  }
  function selectWord(index) {
    selectedWord = selectedWord === index ? null : index;
    renderWords();
    if (selectedWord === null) return;
    // La palabra queda marcada en la caja: al teclear se sustituye.
    const match = [...$('input').value.matchAll(/\S+/g)][index];
    $('input').focus();
    $('input').setSelectionRange(match.index, match.index + match[0].length);
  }
  function removeWord(index) {
    const words = $('input').value.split(/\s+/).filter(Boolean);
    words.splice(index, 1);
    selectedWord = null;
    setText(words.join(' '));
  }
  async function startDictation() {
    const result = await api.start_dictation();
    if (!result.ok) { toast(result.error, true); return; }
    dictating = true;
    sending = false;
    selectedWord = null;
    $('dictationNote').textContent = '';
    $('dictationState').textContent = t('Dictando');
    $('dictation').hidden = false;
    renderWords();
  }
  function finishDictation() {
    if (sending) return;
    sending = true;
    $('dictationState').textContent = t('Enviando…');
    api.stop_dictation();
  }
  function closeDictation() {
    dictating = false;
    sending = false;
    selectedWord = null;
    $('dictation').hidden = true;
  }
  function discardDictation() {
    closeDictation();
    $('input').value = '';
    api.stop_dictation();
  }
  function dictated(heard) {
    // En orden: cada frase se aplica sobre el resultado de la anterior.
    dictationQueue = dictationQueue.then(async () => {
      if (!dictating) return;
      const result = await api.dictate($('input').value, heard, selectedWord);
      if (!dictating) return;
      selectedWord = result.selected;
      $('dictationNote').textContent = result.note;
      setText(result.text);
    }).catch((error) => console.error(error));
  }
  function dictationEnded() {
    dictationQueue = dictationQueue.then(() => {
      if (!dictating) return;
      const text = $('input').value.trim(), wanted = sending;
      closeDictation();
      if (wanted && text) { send(text); $('input').value = ''; }
    });
  }
  function submitComposer() {
    if (dictating) { finishDictation(); return; }
    send($('input').value);
    $('input').value = '';
  }

  // ---- Modelos ------------------------------------------------------------------
  async function downloadModel(model, extra = '') {
    if (model && await ask('Descargar modelo', t('Se descargará «{0}» desde el registro de Ollama (necesita Internet y puede ocupar varios GB).', model) + (extra && ` ${t(extra)}`), 'Descargar')) api.pull_model(model);
  }
  async function choosePreset(model) {
    const result = await api.save_settings({ ollama: { modelo: model } });
    if (!(await committed(result, t('Modelo elegido: {0}', model)))) return;
    const installed = [...$('models').options].map((o) => o.value);
    if (!installed.includes(model)) downloadModel(model, 'Si ya lo tienes, cancela.');
  }

  // ---- Actualizaciones ---------------------------------------------------------
  // Modelos instalados y el recomendado para la memoria de este equipo.
  let modelState = { models: [], selected: '' }, recommendation = '';
  function renderModelInfo() {
    const { models, selected } = modelState;
    const has = models.some((m) => m === selected || m === `${selected}:latest`);
    $('modelInfo').textContent = [t('Modelos instalados: {0}.', models.join(', ') || t('ninguno')), recommendation,
      has ? '' : t('Falta «{0}»: usa «Descargar modelo…».', selected)].filter(Boolean).join(' ');
  }
  async function loadHardware() {
    try {
      const hardware = await api.hardware();
      recommendation = t('Tu equipo tiene {0} GB de memoria; el recomendado es {1}.', hardware.ram_gb, hardware.recomendado);
      renderModelInfo();
    } catch { /* sin memoria conocida no se recomienda nada */ }
  }
  function renderUpdates(entries) {
    $('updates').replaceChildren(...(entries.length ? entries.map((entry) => el('article', { className: 'update glass ' + (entry.tipo === 'parche' ? 'patch' : 'feature') },
      el('small', {}, el('b', { textContent: t(entry.tipo === 'parche' ? 'Parche' : 'Actualización') }), ` · ${entry.fecha}`),
      el('h3', { textContent: entry.titulo }),
      el('ul', {}, ...entry.detalles.map((detail) => el('li', { textContent: detail })))))
      : [el('p', { className: 'muted', textContent: t('Todavía no hay notas publicadas.') })]));
  }

  // ---- Accesos y macros -------------------------------------------------------
  function renderQuick() {
    $('shortcuts').replaceChildren(...config.accesos_rapidos.map((item, index) => {
      const [a, b] = PALETTE[index % PALETTE.length];
      const tile = el('button', { className: 'tile glass', onclick: () => api.shortcut(index) },
        el('i', { textContent: item.etiqueta.slice(0, 1).toUpperCase() }),
        el('b', { textContent: item.etiqueta }),
        el('small', { textContent: t(item.tipo === 'app' ? 'Aplicación' : 'Web') }));
      tile.style.setProperty('--a', a);
      tile.style.setProperty('--b', b);
      tile.style.animationDelay = `${index * 60}ms`;
      return tile;
    }));
    $('macros').replaceChildren(...Object.entries(config.macros).map(([key, macro]) =>
      el('div', { className: 'macro glass' }, el('b', { textContent: macro.nombre }),
        el('p', { textContent: macro.descripcion || '' }),
        el('div', { className: 'inline' },
          el('button', { className: 'primary', textContent: t('▶ Ejecutar'), onclick: () => api.run_macro(key) }),
          el('button', { textContent: t('Ver pasos'), onclick: () => preview(key) }),
          el('button', { textContent: '✕', title: t('Eliminar macro'), className: 'danger', onclick: () => removeMacro(key) })))));
  }
  async function removeMacro(key) {
    if (await ask('Eliminar macro', t('¿Eliminar «{0}»?', config.macros[key].nombre), 'Eliminar')) {
      committed(await api.delete_macro(key), 'Macro eliminada.');
    }
  }

  // ---- Grabación ----------------------------------------------------------------
  async function record() {
    const ok = await ask('Grabar una macro', t('Nova se minimizará y apuntará tus clics, los movimientos del ratón y lo que teclees. Para terminar pulsa Ctrl + Mayús + F9, o vuelve a Nova y pulsa «Terminar grabación». No escribas contraseñas: lo grabado se guarda como texto en tu equipo.'), 'Empezar a grabar');
    if (!ok) return;
    $('recording').hidden = false;
    const result = await api.start_recording();
    if (!result.ok) { $('recording').hidden = true; toast(result.error, true); }
  }
  function showRecorded(steps, reason) {
    $('recording').hidden = true;
    if (!steps.length) { api.discard_recording(); toast('No se ha grabado ningún paso.', true); return; }
    show('quick');
    $('recordedName').value = t('Mi macro {0}', Object.keys(config.macros).length + 1);
    $('recordedInfo').textContent = t('{0} pasos', steps.length) + (reason === 'limite' ? ` · ${t('se alcanzó el límite de grabación')}` : '');
    $('recordedSteps').replaceChildren(...steps.map((text) => el('li', { textContent: text })));
    $('recorded').hidden = false;
    $('recordedName').select();
  }
  async function saveRecorded(event) {
    event.preventDefault();
    if (await committed(await api.save_recording($('recordedName').value), 'Macro guardada.')) $('recorded').hidden = true;
  }
  async function preview(key) {
    const steps = await api.preview_macro(key);
    $('runTitle').textContent = config.macros[key].nombre;
    $('progressBar').style.width = '0';
    $('progressText').textContent = t('{0} pasos', steps.length);
    renderSteps(steps.map((s) => (s.critical ? '⚠ ' : '') + s.text), steps.map((s) => s.critical));
  }
  function renderSteps(texts, critical = []) {
    $('steps').replaceChildren(...texts.map((text, i) =>
      el('li', { className: critical[i] ? 'critical' : '', textContent: `${i + 1}. ${text}` })));
  }
  async function macroProgress(key, index, total, text, state) {
    $('runTitle').textContent = config.macros[key]?.nombre || t('Macro');
    if (index === 1 && state === 'en curso') $('steps').replaceChildren();
    while ($('steps').children.length < index) $('steps').append(el('li'));
    const item = $('steps').children[index - 1];
    item.textContent = `${index}. ${text} — ${t(state)}`;
    item.dataset.state = state;
    item.scrollIntoView({ block: 'nearest' });
    $('progressBar').style.width = `${(state === 'hecho' ? index : index - 1) / total * 100}%`;
    $('progressText').textContent = t('Paso {0} de {1}', index, total);
  }

  // ---- Historial ---------------------------------------------------------------
  function renderHistory() {
    loadHistory();
  }
  async function loadHistory() {
    const seq = ++historySeq;
    const list = await api.search_history($('historySearch').value, historyFilter === 'error', $('historyChat').value);
    if (seq !== historySeq) return; // llegó una búsqueda más reciente
    $('history').replaceChildren(...(list.length ? list.map((e, i) => historyNode(e, i)) : [el('p', { className: 'muted', textContent: t('No hay entradas.') })]));
  }
  function historyNode(e, i) {
    const chat = chats.find((c) => c.id === e.chat);
    const via = e.via ? ` · ${t(e.via)}` : '';
    const node = el('div', { className: 'entry glass' },
      el('small', {}, `${e.fecha} · ${t(e.origen)}${via}${chat ? ` · ${t(chat.titulo)}` : ''} · `, el('b', { textContent: t(e.estado) })),
      el('div', { className: 'cmd', textContent: e.comando }),
      el('div', { className: 'muted', textContent: e.resultado }));
    if ((e.origen === 'texto' || e.origen === 'voz') && (e.via === 'IA' || e.via === 'orden directa')) {
      node.append(el('button', { className: 'repeat', textContent: t('Repetir'), onclick: () => { show('home'); api.submit(e.comando); } }));
    }
    node.style.setProperty('--c', STATUS[e.estado] || 'var(--muted)');
    node.style.animationDelay = `${Math.min(i, 12) * 45}ms`;
    return node;
  }

  // ---- Chats -------------------------------------------------------------------
  function renderChatSelect() {
    const options = chats.map((c) => el('option', { value: c.id, textContent: t(c.titulo) }));
    $('chatSelect').replaceChildren(...options);
    $('chatSelect').value = currentChat;
    const all = el('option', { value: '', textContent: t('Todos los chats') });
    const keep = $('historyChat').value;
    $('historyChat').replaceChildren(all, ...chats.map((c) => el('option', { value: c.id, textContent: t(c.titulo) })));
    $('historyChat').value = keep;
  }
  // Pinta el chat tal como estaba: lo que escribiste y lo que contestó Nova.
  function applyChat(result) {
    chats = result.chats;
    currentChat = result.chat;
    renderChatSelect();
    $('chat').replaceChildren();
    terminalBlock = null;
    streamBubble = null;
    typing = null;
    if (result.chat_entries.length) {
      for (const e of result.chat_entries) { addMessage('usuario', e.comando); addMessage('nova', e.resultado); }
    } else {
      addMessage('nova', t('Hola, soy Nova. Escribe «ayuda» para ver lo que puedo hacer.'));
    }
    scrollChat();
  }

  // ---- Comprobación de la instalación -------------------------------------------
  function renderDiagnostic(results, skipped) {
    $('runDiag').disabled = false;
    $('diagList').replaceChildren(...results.map(([name, ok, text]) => el('li', { className: ok ? '' : 'error' },
      el('b', { textContent: `${ok ? '✓' : '✗'} ${t(name)}: ` }), el('span', { textContent: text }))));
    $('diagNote').textContent = t('No se comprueban aquí: {0}. Pruébalos con sus botones.', skipped.map((n) => t(n)).join(', '));
  }

  // ---- Configuración ----------------------------------------------------------
  function fillSettings() {
    const { voz, ollama, sistema, interfaz } = config;
    options($('mic'), [DEFAULT_MIC, ...new Set([...microphones, voz.microfono].filter(Boolean))], voz.microfono || DEFAULT_MIC);
    const voiceList = [['', AUTO_VOICE], ...voices];
    if (voz.voz_tts && !voiceList.some(([id, name]) => id === voz.voz_tts || name === voz.voz_tts)) {
      voiceList.push([voz.voz_tts, 'Voz guardada (no instalada)']);
    }
    $('voice').replaceChildren(...voiceList.map(([id, name]) => el('option', { value: id, textContent: t(name) })));
    $('voice').value = (voiceList.find(([id, name]) => id === voz.voz_tts || name === voz.voz_tts) || voiceList[0])[0];
    const values = {
      vosk: voz.ruta_modelo_vosk, wake: voz.palabra_clave, variants: voz.variantes_palabra_clave.join(', '),
      rate: voz.velocidad, volume: voz.volumen, captures: sistema.carpeta_capturas, step: sistema.paso_volumen,
      hotkey: voz.atajo, model: ollama.modelo, visionModel: ollama.modelo_vision, ollamaPath: ollama.ruta, ollamaUrl: ollama.url, ollamaTimeout: ollama.tiempo_inicio_s,
    };
    for (const [id, value] of Object.entries(values)) $(id).value = value;
    $('confirmClose').checked = sistema.confirmar_cierre;
    $('quickOrders').checked = ollama.ordenes_rapidas;
    $('introSwitch').checked = interfaz.intro;
    $('animSwitch').checked = interfaz.animaciones;
    $('protectedMode').value = config.archivos.permiso_protegidas;
    $('shellFree').checked = config.archivos.powershell_sin_preguntar;
    $('style').value = ollama.estilo;
    $('uiLanguage').value = interfaz.idioma;
    $('autostart').checked = sistema.iniciar_con_windows;
    $('background').checked = interfaz.segundo_plano;
    $('checkUpdates').checked = !!interfaz.avisar_versiones;
    renderMemory();
    showSliders();
    fillNatural();
    $('webRows').replaceChildren(...Object.entries(config.webs).map(([key, web]) =>
      webRow(key, web.nombre, web.alias.join(', '), web.url)));
    $('shortcutRows').replaceChildren(...config.accesos_rapidos.map((s) => shortcutRow(s.etiqueta, s.tipo, s.destino)));
    fillChoice('appChoice', config.aplicaciones, loadApp);
    fillChoice('macroChoice', config.macros, loadMacro);
  }
  async function fillNatural() {
    const found = await api.natural_options();
    const { idioma, voz_natural: voice, oido } = config.voz;
    const mark = (name, ready) => `${t(name)}${ready ? ` ✔ ${t('descargado')}` : ''}`;
    const list = (id, items, value) => {
      $(id).replaceChildren(...items.map(([v, name]) => el('option', { value: v, textContent: t(name) })));
      $(id).value = value;
    };
    const voicesFor = (language, chosen) => {
      const items = found.voices.filter(([v]) => v.startsWith(language)).map(([v, name, ready]) => [v, mark(name, ready)]);
      list('naturalVoice', [['', 'Ninguna (voz de Windows)'], ...items],
        chosen && !chosen.startsWith(language) ? items[0][0] : chosen);
    };
    list('language', Object.entries(found.languages), idioma);
    list('ear', found.ears.map(([v, name, ready]) => [v, mark(name, ready)]), oido);
    voicesFor(idioma, voice);
    $('language').onchange = () => voicesFor($('language').value, voice || 'x');
  }
  async function download(kind, id) {
    if (!$(id).value) return toast('Elige primero una voz natural.', true);
    if (await save()) api.download_natural(kind, $(id).value);
  }
  function showSliders() {
    $('rateOut').textContent = $('rate').value;
    $('volOut').textContent = `${Math.round($('volume').value * 100)} %`;
  }
  const field = (value, placeholder) => el('input', { value, placeholder: t(placeholder), title: t(placeholder) });
  const remover = () => el('button', { textContent: '✕', className: 'danger', title: t('Quitar'), onclick: (e) => e.target.parentNode.remove() });
  const webRow = (key = '', name = '', alias = '', url = 'https://') =>
    el('div', {}, field(key, 'identificador'), field(name, 'nombre'), field(alias, 'alias, alias'), field(url, 'https://…'), remover());
  function shortcutRow(label = '', type = 'app', target = '') {
    const select = el('select', { title: t('tipo') });
    options(select, ['app', 'web'], type);
    return el('div', {}, field(label, 'etiqueta'), select, field(target, 'identificador'), remover());
  }
  function fillChoice(id, items, loader) {
    const select = $(id), current = select.value;
    const keys = Object.keys(items);
    options(select, [...keys, NEW], keys.includes(current) || current === NEW ? current : keys[0] || NEW);
    loader(select.value);
  }
  function loadApp(key) {
    const app = config.aplicaciones[key] || {};
    $('appKey').value = key === NEW ? '' : key;
    $('appName').value = app.nombre || '';
    $('appAlias').value = (app.alias || []).join(', ');
    $('appPaths').value = (app.rutas || []).join('; ');
    $('appProcess').value = app.proceso || '';
  }
  function loadMacro(key) {
    const macro = config.macros[key] || { nombre: t('Mi macro {0}', 1), descripcion: '', confirmar_inicio: true, pasos: [{ accion: 'captura' }] };
    $('macroKey').value = key === NEW ? '' : key;
    $('macroJson').value = JSON.stringify(macro, null, 2);
  }

  function applyConfig(next) {
    config = next;
    document.body.classList.toggle('calm', !config.interfaz.animaciones);
    $('wakeSwitch').checked = config.voz.escucha_continua;
    $('speechSwitch').checked = config.voz.respuesta_hablada;
    const word = config.voz.palabra_clave;
    $('wakeLabel').textContent = t('Escucha continua con «{0}»', word[0].toUpperCase() + word.slice(1));
    $('dictationExamples').textContent = EXAMPLES[config.voz.idioma];
    window.NovaI18n.set(config.interfaz.idioma);
    renderQuick();
  }
  async function committed(result, message) {
    if (!result.ok) { toast(result.error, true); return false; }
    if (result.config) { applyConfig(result.config); fillSettings(); }
    toast(message);
    return true;
  }

  async function save() {
    const mode = $('protectedMode').value;
    if (mode === 'sin_preguntar' && config.archivos.permiso_protegidas !== mode && !(await ask('Sin preguntar en carpetas protegidas',
      t('Nova podrá crear, cambiar y eliminar en carpetas protegidas sin pedirte permiso. Un error al entenderte puede estropear programas o Windows. ¿Activarlo?'), 'Activar'))) {
      $('protectedMode').value = config.archivos.permiso_protegidas;
      return false;
    }
    if ($('shellFree').checked && !config.archivos.powershell_sin_preguntar && !(await ask('PowerShell sin preguntar',
      t('Nova ejecutará comandos de PowerShell sin enseñártelos antes. Si te entiende mal puede borrar archivos sin vuelta atrás. ¿Activarlo?'), 'Activar'))) {
      $('shellFree').checked = false;
      return false;
    }
    const webs = {};
    for (const row of $('webRows').children) {
      const [key, name, alias, url] = [...row.querySelectorAll('input')].map((i) => i.value.trim());
      if (key) webs[key] = { nombre: name, alias: split(alias, ','), url };
    }
    const shortcuts = [...$('shortcutRows').children].map((row) => {
      const [label, type, target] = [...row.querySelectorAll('input, select')].map((i) => i.value.trim());
      return { etiqueta: label, tipo: type, destino: target };
    });
    return committed(await api.save_settings({
      archivos: { permiso_protegidas: mode, powershell_sin_preguntar: $('shellFree').checked },
      voz: {
        microfono: $('mic').value === DEFAULT_MIC ? '' : $('mic').value,
        ruta_modelo_vosk: $('vosk').value.trim(), palabra_clave: $('wake').value.trim().toLowerCase(),
        variantes_palabra_clave: split($('variants').value, ','), voz_tts: $('voice').value,
        atajo: $('hotkey').value.trim().toLowerCase(),
        idioma: $('language').value || config.voz.idioma, voz_natural: $('naturalVoice').value, oido: $('ear').value || config.voz.oido,
        velocidad: Number($('rate').value), volumen: Number($('volume').value),
      },
      sistema: { carpeta_capturas: $('captures').value.trim(), paso_volumen: Number($('step').value), confirmar_cierre: $('confirmClose').checked, iniciar_con_windows: $('autostart').checked },
      ollama: {
        modelo: $('model').value.trim(), modelo_vision: $('visionModel').value.trim(), ruta: $('ollamaPath').value.trim(), url: $('ollamaUrl').value.trim(),
        tiempo_inicio_s: Number($('ollamaTimeout').value), ordenes_rapidas: $('quickOrders').checked, estilo: $('style').value.trim(),
      },
      interfaz: { intro: $('introSwitch').checked, animaciones: $('animSwitch').checked, idioma: $('uiLanguage').value, segundo_plano: $('background').checked, avisar_versiones: $('checkUpdates').checked },
      webs, accesos_rapidos: shortcuts,
    }), 'Configuración guardada.');
  }

  async function countdown(message, seconds) {
    for (let s = seconds; s > 0; s--) {
      $('calibration').value = t('{0} en {1}…', t(message), s);
      await wait(1000);
    }
  }
  const calibrated = (result) => {
    $('calibration').value = result.ok ? result.text : '';
    if (!result.ok && result.error) toast(result.error, true);
  };

  // ---- Sucesos que llegan de Python ----------------------------------------
  const handlers = {
    message: (role, text) => addMessage(role, text),
    stream_start: () => { streamBubble = addMessage('nova', ''); },
    agent_start: (task, model) => window.NovaWorkspace.start(task, model),
    think: (piece) => window.NovaWorkspace.think(piece),
    step: (info) => window.NovaWorkspace.step(info),
    step_end: (info) => window.NovaWorkspace.stepEnd(info),
    agent_end: () => window.NovaWorkspace.end(),
    stream: (piece) => { if (streamBubble) { streamBubble.textContent += piece; scrollChat(); } },
    stream_end: () => { streamBubble = null; },
    busy: (busy) => setBusy(busy),
    terminal: (command, output, status) => addTerminal(command, output, status),
    agenda: () => renderAgenda(),
    memory: () => renderMemory(),
    config: (next) => { applyConfig(next); $('style').value = next.ollama.estilo; },
    reminder: (text) => ask('⏰ Aviso', text, 'Entendido'),
    recorded: (steps, reason) => showRecorded(steps, reason),
    dictated: (text) => dictated(text),
    dictation_end: () => dictationEnded(),
    log: (level, text) => addLog(level, text),
    diagnostic: (results, skipped) => renderDiagnostic(results, skipped),
    action: (command, result, status, entry) => {
      $('lastAction').textContent = `${command.slice(0, 100)} → ${result}`;
      $('lastAction').style.color = STATUS[status] || '';
      // Actividad: qué se pidió, cómo se resolvió (orden directa, IA, macro…) y qué pasó.
      const how = entry?.via ? `[${t(entry.via)}] ` : '';
      addLog(status === 'error' ? 'error' : 'info', `${how}${command.slice(0, 60)} → ${t(result).slice(0, 160)}`);
      if (entry && $('view-history').classList.contains('active')) renderHistory();
    },
    voice: (state, label, detail) => {
      $('micChip').dataset.state = state;
      const word = config.voz.palabra_clave;
      const shown = state === 'esperando' ? t('Di «{0}»', word[0].toUpperCase() + word.slice(1)) : t(label);
      $('micChip').lastElementChild.textContent = shown;
      $('orb').dataset.state = state;
      $('orbText').textContent = state === 'inactivo' ? t('Dictar') : state === 'dictando' ? t('Pulsa para enviar') : shown;
      if (state === 'error' && detail) { addLog('error', detail); addMessage('nova', detail); }
    },
    ollama: (state, label) => {
      $('ollamaChip').dataset.state = state;
      $('ollamaChip').lastElementChild.textContent = t(label);
    },
    models: (models, selected) => {
      $('models').replaceChildren(...models.map((m) => el('option', { value: m })));
      modelState = { models, selected };
      renderModelInfo();
    },
    pull: (text) => { $('pullStatus').textContent = text; },
    download: (text) => {
      $('downloadStatus').textContent = text;
      if (text === 'Descarga completada') { toast(text); fillNatural(); }
    },
    microphones: (names) => { microphones = names; const v = config.voz.microfono; options($('mic'), [DEFAULT_MIC, ...new Set([...names, v].filter(Boolean))], v || DEFAULT_MIC); },
    voices: (list) => {
      voices = list;
      const select = $('voice'), current = config.voz.voz_tts;
      select.replaceChildren(...[['', AUTO_VOICE], ...voices].map(([id, name]) => el('option', { value: id, textContent: t(name) })));
      select.value = ([...voices].find(([id, name]) => id === current || name === current) || [''])[0];
    },
    confirm: (id, title, message) => queueConfirm({ id, title, message, done: (v) => api.answer_confirm(id, v) }),
    confirm_closed: (id) => {
      const at = confirms.findIndex((c) => c.id === id);
      if (at >= 0) { confirms.splice(at, 1); if (at === 0) showConfirm(); }
    },
    macro: macroProgress,
    macro_end: (key, status, result) => {
      $('progressText').textContent = result;
      $('progressText').style.color = STATUS[status] || '';
      if (status === 'ok') $('progressBar').style.width = '100%';
    },
  };

  async function pump() {
    for (;;) {
      try {
        for (const event of await api.poll()) {
          try { handlers[event.name]?.(...event.data); } catch (error) { console.error(event.name, error); }
        }
      } catch (error) {
        console.error(error);
        await wait(1000);
      }
    }
  }

  // ---- Fondo de estrellas -----------------------------------------------------
  function stars() {
    const canvas = $('space'), ink = canvas.getContext('2d');
    let list = [], last = 0, width = 0, height = 0, meteor = null;
    const resize = () => {
      width = canvas.width = window.innerWidth; height = canvas.height = window.innerHeight;
      list = Array.from({ length: Math.round(width * height / 9000) }, () => ({
        x: Math.random() * width, y: Math.random() * height, z: Math.random(), phase: Math.random() * 7,
      }));
      paint(0);
    };
    function paint(now) {
      ink.clearRect(0, 0, width, height);
      const time = now / 1000;
      for (const star of list) {
        const x = (star.x + time * (2 + star.z * 9)) % width;
        ink.globalAlpha = 0.25 + star.z * 0.5 + Math.sin(time * 2 + star.phase) * 0.2;
        ink.fillStyle = star.z > 0.92 ? '#22e4ff' : '#dfe6ff';
        ink.fillRect(x, star.y, 0.6 + star.z * 1.6, 0.6 + star.z * 1.6);
      }
      if (!meteor && Math.random() < 0.006) meteor = { x: Math.random() * width, y: Math.random() * height * 0.5, life: 1 };
      if (meteor) {
        const gradient = ink.createLinearGradient(meteor.x, meteor.y, meteor.x - 120, meteor.y - 55);
        gradient.addColorStop(0, '#fff'); gradient.addColorStop(1, 'transparent');
        ink.globalAlpha = meteor.life; ink.strokeStyle = gradient; ink.lineWidth = 1.6;
        ink.beginPath(); ink.moveTo(meteor.x, meteor.y); ink.lineTo(meteor.x - 120, meteor.y - 55); ink.stroke();
        meteor.x += 17; meteor.y += 8; meteor.life -= 0.04;
        if (meteor.life <= 0) meteor = null;
      }
      ink.globalAlpha = 1;
    }
    const loop = (now) => {
      // 30 fotogramas por segundo y en pausa si no se ve: poco consumo.
      if (now - last > 33 && !document.hidden && config?.interfaz.animaciones && $('intro').hidden && !document.body.classList.contains('lite')) { last = now; paint(now); }
      requestAnimationFrame(loop);
    };
    window.addEventListener('resize', resize);
    resize();
    requestAnimationFrame(loop);
  }

  // ---- Rutinas y recordatorios --------------------------------------------
  async function agendaDone(result, message) {
    if (!result.ok) { toast(result.error, true); return false; }
    toast(message);
    renderAgenda();
    return true;
  }
  async function renderAgenda() {
    const data = await api.agenda();
    const empty = (text) => [el('p', { className: 'muted', textContent: t(text) })];
    const button = (text, onclick, className = '') => el('button', { type: 'button', textContent: t(text), onclick, className });
    const routines = data.rutinas.map((r) => el('div', { className: 'macro glass' },
      el('b', { textContent: r.hora ? t('{0} · cada día a las {1}', r.nombre, r.hora) : r.nombre }),
      el('p', { textContent: r.instrucciones }),
      el('div', { className: 'buttons' },
        button('▶ Hacer ahora', () => { show('home'); api.run_routine(r.nombre); }, 'primary'),
        button('Editar', () => { $('routineName').value = r.nombre; $('routineSteps').value = r.instrucciones; $('routineTime').value = r.hora; }),
        button('Eliminar', async () => {
          if (await ask('Eliminar rutina', t('¿Elimino la rutina «{0}»?', r.nombre), 'Eliminar')) agendaDone(await api.delete_routine(r.nombre), 'Rutina eliminada.');
        }, 'danger'))));
    $('routines').replaceChildren(...(routines.length ? routines : empty('Aún no hay rutinas.')));
    const reminders = data.recordatorios.map((r) => el('div', { className: 'macro glass' },
      el('b', { textContent: r.texto }),
      el('p', { textContent: new Date(r.cuando).toLocaleString(locale(), { dateStyle: 'medium', timeStyle: 'short' }) + (r.repetir ? ` · ${t(r.repetir)}` : '') }),
      button('Eliminar', async () => agendaDone(await api.delete_reminder(r.id), 'Recordatorio eliminado.'), 'danger')));
    $('reminders').replaceChildren(...(reminders.length ? reminders : empty('No hay recordatorios pendientes.')));
  }

  // ---- Memoria ------------------------------------------------------------------
  async function renderMemory() {
    const facts = await api.memory();
    $('memories').replaceChildren(...(facts.length ? facts.map((fact) => el('div', { className: 'memory' },
      el('span', { textContent: fact }),
      el('button', { type: 'button', className: 'danger', textContent: '✕', title: t('Olvidar'), onclick: async () => {
        await api.delete_memory(fact);
        renderMemory();
      } }))) : [el('p', { className: 'muted', textContent: t('Todavía no recuerdo nada.') })]));
  }

  // Lo que depende del idioma de los menús y se pinta desde aquí.
  function localize() {
    renderUpdates(window.NOVEDADES || []);
    $('suggestions').replaceChildren(...SUGGESTIONS.map((source, i) => {
      const text = t(source);
      const b = el('button', { type: 'button', textContent: text, onclick: () => send(text) });
      b.style.animationDelay = `${i * 70}ms`;
      return b;
    }));
    if (!config) return;
    renderHistory();
    renderAgenda();
    renderMemory();
  }

  // ---- Navegación y botones ----------------------------------------------------
  function show(name) {
    const buttons = [...document.querySelectorAll('#nav button')];
    buttons.forEach((b) => b.classList.toggle('active', b.dataset.view === name));
    const index = buttons.findIndex((b) => b.dataset.view === name);
    document.querySelector('.indicator').style.transform = `translateY(${index * 48}px)`;
    document.querySelectorAll('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${name}`));
    document.body.classList.remove('reveal');
    if (name === 'history') renderHistory();
    if (name === 'settings') fillSettings();
    if (name === 'agenda') renderAgenda();
  }
  function showTab(name) {
    document.querySelectorAll('#tabs button').forEach((b) => b.classList.toggle('active', b.dataset.tab === name));
    document.querySelectorAll('.tab').forEach((t) => t.classList.toggle('active', t.id === `tab-${name}`));
  }

  function bind() {
    $('nav').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) show(b.dataset.view); });
    $('tabs').addEventListener('click', (e) => { if (e.target.dataset.tab) showTab(e.target.dataset.tab); });
    $('filter').addEventListener('click', (e) => {
      if (!e.target.dataset.filter) return;
      historyFilter = e.target.dataset.filter;
      for (const b of $('filter').children) b.classList.toggle('active', b === e.target);
      renderHistory();
    });
    $('routineForm').onsubmit = async (e) => {
      e.preventDefault();
      if (await agendaDone(await api.save_routine($('routineName').value, $('routineSteps').value, $('routineTime').value), 'Rutina guardada.')) e.target.reset();
    };
    $('reminderForm').onsubmit = async (e) => {
      e.preventDefault();
      if (await agendaDone(await api.add_reminder($('reminderText').value, $('reminderWhen').value), 'Recordatorio añadido.')) e.target.reset();
    };
    $('composer').onsubmit = (e) => { e.preventDefault(); submitComposer(); };
    $('input').oninput = () => { if (dictating) { selectedWord = null; renderWords(); } };
    $('dictationDiscard').onclick = discardDictation;
    document.addEventListener('keydown', (e) => {
      // Enter envía el dictado aunque el foco no esté en la caja (salvo sobre un botón o un diálogo).
      if (e.key === 'Enter' && dictating && !['INPUT', 'BUTTON', 'TEXTAREA'].includes(e.target.tagName)
          && $('modal').hidden) { e.preventDefault(); finishDictation(); }
    });
    for (const button of $('modelPresets').children) button.onclick = () => choosePreset(button.dataset.model);
    $('replayTour').onclick = () => startTour();
    $('memoryForm').onsubmit = async (e) => {
      e.preventDefault();
      const result = await api.add_memory($('memoryText').value);
      if (result.ok) { e.target.reset(); renderMemory(); } else toast(result.error, true);
    };
    $('undo').onclick = () => api.undo();
    $('openWorkspace').onclick = () => window.NovaWorkspace.open();
    $('wsAvatar').onclick = () => window.NovaWorkspace.close();
    $('wsClose').onclick = () => window.NovaWorkspace.close();
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && $('modal').hidden) window.NovaWorkspace.close(); });
    $('wsForm').onsubmit = (e) => { e.preventDefault(); send($('wsInput').value); $('wsInput').value = ''; };
    $('orb').onclick = () => (dictating ? finishDictation() : startDictation());
    $('cancel').onclick = () => { if (dictating) discardDictation(); api.cancel(); };
    for (const [id, key] of [['wakeSwitch', 'escucha_continua'], ['speechSwitch', 'respuesta_hablada']]) {
      $(id).onchange = async (e) => {
        const result = await api.set_toggle(key, e.target.checked);
        if (!result.ok) toast(result.error, true); else config.voz[key] = e.target.checked;
      };
    }
    $('modalYes').onclick = () => answerConfirm(true);
    $('modalNo').onclick = () => answerConfirm(false);
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('modal').hidden) answerConfirm(false); });

    document.querySelectorAll('[data-call]').forEach((b) => { b.onclick = () => api[b.dataset.call](); });
    document.querySelectorAll('[data-browse]').forEach((b) => {
      b.onclick = async (e) => {
        e.preventDefault();
        const path = await api.browse(b.dataset.browse);
        if (path) $(b.dataset.target).value = path;
      };
    });
    $('rate').oninput = $('volume').oninput = showSliders;
    $('save').onclick = save;
    $('testVoice').onclick = async (e) => { e.preventDefault(); if (await save()) api.test_voice(); };
    $('getVoice').onclick = () => download('voz', 'naturalVoice');
    $('getEar').onclick = () => download('oido', 'ear');
    $('pullVision').onclick = async () => {
      const model = $('visionModel').value.trim();
      if (model && await ask('Descargar modelo de visión', `Se descargará «${model}» con Ollama (varios GB). ¿Continuar?`, 'Descargar')) api.pull_model(model);
    };
    $('pull').onclick = () => downloadModel($('model').value.trim());
    $('newChat').onclick = async () => {
      const result = await api.new_chat();
      if (result.ok) applyChat(result); else toast(result.error, true);
    };
    $('chatSelect').onchange = async (e) => {
      const result = await api.open_chat(e.target.value);
      if (result.ok) applyChat(result);
      else { toast(result.error, true); chats = result.chats; currentChat = result.chat; renderChatSelect(); }
    };
    $('historySearch').oninput = renderHistory;
    $('historyChat').onchange = renderHistory;
    $('runDiag').onclick = () => {
      $('runDiag').disabled = true;
      $('diagNote').textContent = '';
      $('diagList').replaceChildren(el('li', { textContent: t('Comprobando…') }));
      api.run_diagnostics();
    };
    $('appChoice').onchange = (e) => loadApp(e.target.value);
    $('saveApp').onclick = async () => {
      const key = $('appKey').value.trim().toLowerCase().replace(/ /g, '_');
      const result = await api.save_app(key, { nombre: $('appName').value.trim(), alias: split($('appAlias').value, ','), rutas: split($('appPaths').value, ';'), proceso: $('appProcess').value.trim() });
      if (await committed(result, 'Aplicación guardada.')) { $('appChoice').value = key; loadApp(key); }
    };
    $('deleteApp').onclick = async () => {
      const key = $('appChoice').value;
      if (key !== NEW && await ask('Eliminar aplicación', `¿Eliminar «${key}»?`, 'Eliminar')) committed(await api.delete_app(key), 'Aplicación eliminada.');
    };
    $('record').onclick = record;
    $('stopRecord').onclick = () => api.stop_recording();
    $('recordedForm').onsubmit = saveRecorded;
    $('discardRecord').onclick = () => { api.discard_recording(); $('recorded').hidden = true; };
    $('addWeb').onclick = () => $('webRows').append(webRow());
    $('addShortcut').onclick = () => $('shortcutRows').append(shortcutRow());
    $('macroChoice').onchange = (e) => loadMacro(e.target.value);
    $('validateMacro').onclick = async () => committed(await api.save_macro('', $('macroJson').value, false), 'La macro es válida.');
    $('saveMacro').onclick = async () => {
      const key = $('macroKey').value.trim().toLowerCase().replace(/ /g, '_');
      if (await committed(await api.save_macro(key, $('macroJson').value, true), 'Macro guardada.')) { $('macroChoice').value = key; loadMacro(key); }
    };
    $('deleteMacro').onclick = async () => {
      const key = $('macroChoice').value;
      if (key !== NEW && await ask('Eliminar macro', `¿Eliminar «${key}»?`, 'Eliminar')) committed(await api.delete_macro(key), 'Macro eliminada.');
    };
    $('capturePoint').onclick = async () => {
      await countdown('Coloca el ratón sobre el botón; capturo', 5);
      calibrated(await api.capture_point());
    };
    $('captureImage').onclick = async () => {
      await countdown('Ratón en la esquina SUPERIOR IZQUIERDA', 4);
      if (!(await api.capture_corner('first')).ok) return;
      await countdown('Ahora la esquina INFERIOR DERECHA', 4);
      calibrated(await api.capture_corner('second'));
    };
    $('importImage').onclick = async () => calibrated(await api.import_image());
    $('clearHistory').onclick = async () => {
      if (await ask('Borrar historial', 'Se borrará todo el historial.', 'Borrar')) { history = await api.clear_history(); renderHistory(); }
    };
    $('replay').onclick = () => window.NovaIntro.play().then(() => setTimeout(() => document.body.classList.remove('reveal'), 1500));
  }

  // ---- Arranque -------------------------------------------------------------
  async function start(bridge) {
    api = bridge;
    bind();
    const state = await api.init();
    loadHardware();
    history = state.history;
    chats = state.chats;
    currentChat = state.chat;
    window.NovaI18n.set(state.config.interfaz.idioma);
    window.NovaI18n.onChange(() => { localize(); applyConfig(config); fillSettings(); });
    applyConfig(state.config);
    localize();
    $('version').textContent = `v${state.version} · ${t('todo se procesa en tu equipo')}`;
    fillSettings();
    renderHistory();
    stars();
    pump(); // los sucesos se reciben también durante la intro
    applyChat(state);
    // Solo manda el interruptor de Nova: muchos Windows tienen las animaciones del sistema apagadas.
    // Escondida junto al reloj no se ve ni la intro ni el tutorial (y no avanzarían).
    if (config.interfaz.intro && !state.hidden) {
      const intro = window.NovaIntro.play(window.NovaDemo?.introOptions);
      document.body.classList.remove('waiting');
      await intro;
      setTimeout(() => document.body.classList.remove('reveal'), 1600);
    }
    document.body.classList.remove('waiting');
    if (!config.interfaz.tutorial_visto && !state.hidden) startTour(); else $('input').focus();
  }

  function startTour() {
    return window.NovaTour.play(show).then(async () => {
      show('home');
      if (config.interfaz.tutorial_visto) return;
      const result = await api.save_settings({ interfaz: { tutorial_visto: true } });
      if (result.ok) config = result.config;
    });
  }

  window.nova = { show, showTab };
  document.body.classList.add('waiting');
  const ready = () => window.pywebview?.api?.init;
  if (ready()) start(window.pywebview.api);
  else {
    let done = false;
    window.addEventListener('pywebviewready', () => { if (!done) { done = true; start(window.pywebview.api); } });
    // Fuera de la aplicación (vista previa en el navegador) se usa el modo demostración.
    if (window.NovaDemo?.active) { done = true; start(window.NovaDemo.api); }
  }
})();

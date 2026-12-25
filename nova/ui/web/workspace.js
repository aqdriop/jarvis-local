/* El taller de Nova: lo que piensa, lo que va creando y su terminal, en directo. */
'use strict';

window.NovaWorkspace = (() => {
  const $ = (id) => document.getElementById(id);
  const t = window.NovaI18n.t;
  const make = (tag, className = '', text = '') => Object.assign(document.createElement(tag), { className, textContent: text });
  const ICONS = { crear_carpeta: '📁', escribir_archivo: '📄', leer_archivo: '👀', ver_carpeta: '🗂️', buscar: '🔎',
    mover: '🚚', copiar: '🧬', eliminar: '🗑️', abrir: '🚀', buscar_en_internet: '🌐', volumen: '🔊',
    captura_de_pantalla: '📸', ejecutar_macro: '⚙️', powershell: '⌨️', deshacer: '↶', recordar: '🧠', olvidar: '🧽', cambiar_estilo: '🎭', al_reves: '🔁' };
  const VERBS = { crear_carpeta: 'Creando carpeta', escribir_archivo: 'Escribiendo', leer_archivo: 'Leyendo',
    ver_carpeta: 'Mirando', buscar: 'Buscando', mover: 'Moviendo', copiar: 'Copiando', eliminar: 'Eliminando',
    abrir: 'Abriendo', buscar_en_internet: 'Buscando en Internet', volumen: 'Volumen', captura_de_pantalla: 'Captura',
    ejecutar_macro: 'Macro', powershell: 'PowerShell', deshacer: 'Deshaciendo', recordar: 'Recordando', olvidar: 'Olvidando',
    cambiar_estilo: 'Cambiando mi estilo', al_reves: 'Dando la vuelta' };
  let current = null, typer = 0;

  const name = (path) => String(path || '').split(/[\\/]/).filter(Boolean).pop() || '';
  const bottom = (node) => { node.scrollTop = node.scrollHeight; };

  function status(text, working) {
    $('wsStatus').textContent = t(text);
    $('workspace').classList.toggle('working', working);
  }
  function start(task, model) {
    $('wsTask').textContent = task;
    $('wsModel').textContent = model;
    $('wsThought').textContent = '';
    $('wsStage').replaceChildren();
    status('Pensando…', true);
  }
  function think(piece) {
    const box = $('wsThought');
    box.textContent = (box.textContent + piece).slice(-6000);
    bottom(box);
    status('Pensando…', true);
  }

  // El contenido de los archivos se va «tecleando» delante del usuario.
  function type(target, text) {
    clearInterval(typer);
    let at = 0;
    const size = Math.max(2, Math.ceil(text.length / 120));
    typer = setInterval(() => {
      at += size;
      target.textContent = text.slice(0, at);
      bottom(target);
      if (at >= text.length) clearInterval(typer);
    }, 24);
  }

  function step(info) {
    const card = make('article', 'ws-card running');
    card.dataset.tool = info.tool;
    const title = make('div', 'ws-title');
    title.append(make('span', 'ws-icon', ICONS[info.tool] || '✦'), make('b', '', t(VERBS[info.tool] || info.tool)),
      make('span', 'ws-name', name(info.path) || info.label.replace(info.tool, '').trim()));
    card.append(title);
    if (info.path) card.append(make('small', '', info.path));
    if (info.content) {
      const code = make('pre', 'ws-code');
      card.append(code);
      type(code, info.content);
    }
    $('wsStage').append(card);
    current = card;
    status(`${t(VERBS[info.tool] || info.tool)}…`, true);
    bottom($('wsStage'));
  }
  function stepEnd(info) {
    if (!current) return;
    current.classList.remove('running');
    current.classList.add(info.ok ? 'done' : 'failed');
    if (!info.ok) current.append(make('small', 'ws-error', info.result));
    current = null;
    bottom($('wsStage'));
  }
  function terminal(command, output, state) {
    const line = make('div', `line ${state}`);
    const code = make('code', '', command);
    code.prepend(make('b', '', 'PS> '));
    line.append(code, make('pre', '', output));
    $('wsConsole').append(line);
    while ($('wsConsole').children.length > 200) $('wsConsole').firstChild.remove();
    bottom($('wsConsole'));
  }
  function end() {
    status('Lista', false);
    if (!$('wsStage').children.length) $('wsStage').append(make('p', 'muted', t('Esta vez solo he contestado; no he tocado nada.')));
  }
  const open = () => { $('workspace').hidden = false; bottom($('wsStage')); bottom($('wsConsole')); };
  const close = () => { $('workspace').hidden = true; };

  return { start, think, step, stepEnd, terminal, end, open, close };
})();

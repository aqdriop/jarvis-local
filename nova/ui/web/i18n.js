/* Idioma de los menús. La clave de cada texto es el original en español; los
 * textos están en textos.js. Lo que no tenga traducción se queda en español. */
'use strict';

window.NovaI18n = (() => {
  const ATTRIBUTES = ['placeholder', 'title'];
  const listeners = [];
  let language = 'es', fixed = null;

  const clean = (text) => String(text).replace(/\s+/g, ' ').trim();
  function t(source, ...values) {
    const entry = window.NOVA_TEXTS[clean(source)];
    const text = (language !== 'es' && entry && entry[['en', 'de', 'fr'].indexOf(language)]) || source;
    return String(text).replace(/\{(\d)\}/g, (all, i) => (i < values.length ? values[i] : all));
  }

  // Los textos escritos en la página se anotan una vez, antes de que nada los cambie.
  function collect() {
    const found = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const key = clean(node.textContent);
      if (window.NOVA_TEXTS[key] && !node.parentElement.closest('script, svg')) {
        const [, before, after] = node.textContent.match(/^(\s*)[\s\S]*?(\s*)$/);
        found.push({ node, key, before, after, shown: node.textContent });
      }
    }
    for (const element of document.body.querySelectorAll('[placeholder], [title]')) {
      for (const name of ATTRIBUTES) {
        const key = clean(element.getAttribute(name) || '');
        if (window.NOVA_TEXTS[key]) found.push({ element, name, key, shown: element.getAttribute(name) });
      }
    }
    return found;
  }

  function set(next) {
    fixed ||= collect();
    if (next === language) return;
    language = next;
    document.documentElement.lang = next;
    for (const item of fixed) {
      // Si la aplicación ha escrito otra cosa ahí, no se pisa.
      if (item.node) {
        if (item.node.textContent !== item.shown) continue;
        item.node.textContent = item.shown = item.before + t(item.key) + item.after;
      } else {
        if (item.element.getAttribute(item.name) !== item.shown) continue;
        item.shown = t(item.key);
        item.element.setAttribute(item.name, item.shown);
      }
    }
    listeners.forEach((listener) => listener());
  }

  return { t, set, onChange: (listener) => listeners.push(listener), get language() { return language; } };
})();

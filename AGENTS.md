# Normas del proyecto

- **No cambies el número de versión** (`nova/__init__.py`, `instalador/nova.iss`) hasta que el usuario lo pida.
- El apartado **Actualizaciones** se alimenta de `nova/ui/web/novedades.js`.
  - Funciones nuevas o cambios: `tipo: 'actualizacion'`. Arreglos de errores: `tipo: 'parche'`.
  - Cada entrada explica con detalle y en lenguaje sencillo qué cambia.
  - El usuario pidió **no escribir todavía el texto de la versión 1** (la actual): la lista está vacía a propósito.
    Pregúntale cuándo empezar a escribir.

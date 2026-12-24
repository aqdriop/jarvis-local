# Normas del proyecto

- **No cambies el número de versión** (`nova/__init__.py`, `instalador/nova.iss`) hasta que el usuario lo pida.
- El apartado **Actualizaciones** se alimenta de `nova/ui/web/novedades.js`.
  - Funciones nuevas o cambios: `tipo: 'actualizacion'`. Arreglos de errores: `tipo: 'parche'`.
  - Cada entrada explica con detalle y en lenguaje sencillo qué cambia.
  - **No hay entrada para la versión 1** (lo que existía antes del dictado) porque el usuario pidió no
    escribirla todavía. Cada cambio posterior sí se anota.

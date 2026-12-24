# Normas del proyecto

- **No cambies el número de versión** (`nova/__init__.py`, `instalador/nova.iss`) hasta que el usuario lo pida.
- El apartado **Actualizaciones** (`nova/ui/web/novedades.js`) se queda **vacío**. El usuario pidió dos veces
  que no se escriba nada ahí hasta que él lo diga.
  - Cuando lo pida: funciones o cambios, `tipo: 'actualizacion'`; arreglos, `tipo: 'parche'`; cada entrada explica
    con detalle y en lenguaje sencillo qué cambia.

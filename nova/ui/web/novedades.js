/* Notas que se ven en «Actualizaciones», la más reciente primero.
 * Formato: { tipo: 'actualizacion' | 'parche', fecha: 'DD/MM/AAAA', titulo: '…', detalles: ['…'] }
 * Se añaden al preparar cada versión (ver AGENTS.md). */
window.NOVEDADES = [
  {
    tipo: 'actualizacion', fecha: '23/12/2026', titulo: 'Chats, historial y diagnóstico',
    detalles: [
      'Nuevos chats: el botón «Nuevo chat» de la cabecera empieza una conversación limpia. Cada chat recuerda su propio contexto y el selector te deja volver a cualquiera.',
      'Historial con búsqueda: busca por texto, filtra por chat o muestra solo los errores. Cada entrada indica si la resolvió una orden directa, la IA, una macro o la agenda.',
      'Actividad clara: cada acción muestra su resultado y el botón «Repetir» vuelve a lanzar una respuesta de IA u orden directa.',
      'Diagnóstico en un clic: en Configuración → Diagnóstico compruebo Ollama, los modelos y el resto del sistema. Interfaz, micrófono y voz se prueban con sus propios botones.',
      'Desinstalación limpia: al desinstalar te pregunto si quieres borrar tus datos. Por defecto se conservan; si confirmas, se borran chats, memoria, historial, imágenes y configuración.'
    ]
  },
  {
    tipo: 'actualizacion', fecha: '25/12/2026', titulo: 'Versión 1.1.0: memoria, idiomas y arranque junto al reloj',
    detalles: [
      'Memoria: dile «recuerda que…» y lo guardo. También puedes pedirme que lo olvide. Lo que guardo aparece en la pestaña Memoria.',
      'Forma de hablar: pídeme que te hable de otra manera (por ejemplo, «háblame como un pirata») y lo mantengo en las siguientes respuestas.',
      'Idioma de los menús: español, inglés, alemán o francés, en Configuración → Apariencia. Los avisos que genera el motor siguen en español por ahora.',
      'Icono junto al reloj: Nova puede arrancar con Windows escondida junto al reloj y avisarte desde allí. Viene desactivado; se activa en Apariencia.',
      'Modelo de serie: qwen2.5:7b, que actúa mucho mejor como agente. Necesita más memoria; si tu equipo va justo, elige el modelo ligero en IA local.',
      'Visión: si el modelo de visión se atasca repitiendo palabras, Nova lo vuelve a intentar con un ajuste para evitarlo.',
      'Micrófono: Nova busca el micrófono en todas las fuentes de audio de Windows, no solo en una.',
      'Aviso de versión nueva: si lo activas en Configuración → Apariencia, Nova mira en GitHub si hay una versión más reciente y te lo dice en la actividad. Viene desactivado y no envía nada tuyo.',
      'Mensajes en otros idiomas: los avisos y errores más habituales salen en inglés, alemán o francés cuando cambias el idioma de los menús.',
      'Modelo recomendado: Configuración → IA local te dice cuánta memoria tiene tu equipo y qué modelo le conviene.'
    ]
  },
  {
    tipo: 'parche', fecha: '25/12/2026', titulo: 'Arreglos del agente y de las rutas',
    detalles: [
      'Si Nova dice que ha hecho algo sin hacerlo, ahora insiste y completa la acción antes de contestar.',
      'Una tarea de varios pasos ya no se queda a medias con una frase como «a continuación…».',
      'Las rutas que empiezan por /Escritorio, /Documentos, /Descargas… se resuelven en tus carpetas de usuario.',
      'Decir «recuerda que…» ya no crea carpetas por error.',
      'Los errores de imagen y de Ollama explican qué falta y dónde arreglarlo.'
    ]
  }
];

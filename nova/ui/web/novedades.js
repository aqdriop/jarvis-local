/* Notas que se ven en «Actualizaciones», la más reciente primero.
 * Formato: { tipo: 'actualizacion' | 'parche', fecha: 'DD/MM/AAAA', titulo: '…', detalles: ['…'] }
 * Ver AGENTS.md antes de añadir nada. */
window.NOVEDADES = [
  { tipo: 'actualizacion', fecha: '23/12/2026', titulo: 'Carpetas, archivos y Terminal', detalles: [
    'Crea carpetas y archivos con una frase: «crea una carpeta Viajes en documentos», «en descargas crea la carpeta Fotos», «crea una carpeta A y dentro otra llamada B» o «crea la carpeta Tal al revés».',
    'También mueve, copia, renombra, elimina, lee y edita archivos de texto: «añade \'leche\' al archivo compra» o «cambia leche por pan en el archivo compra».',
    'Nueva sección Terminal: muestra el comando de PowerShell equivalente a cada acción y su resultado.',
    'Eliminar o sobrescribir pide confirmación. Con «deshaz» o el botón Deshacer se recupera el último cambio.',
    'Nuevo ajuste en Configuración → Archivos para las carpetas protegidas: preguntar (por defecto), prohibir o hacerlo sin preguntar.',
  ] },
  { tipo: 'actualizacion', fecha: '23/12/2026', titulo: 'Dictado, tutorial y elección de modelo', detalles: [
    'El micrófono ya no se apaga solo ni envía nada hasta que vuelves a pulsarlo o das a Enter.',
    'Puedes corregir palabras tocándolas, por voz o escribiendo.',
    'Tutorial guiado y animado al abrir Nova. Se puede saltar y repetir en Configuración → Apariencia.',
    'Tres modelos de IA para elegir en Configuración → IA local.',
    'Este apartado de Actualizaciones.',
  ] },
];

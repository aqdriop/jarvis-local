<div align="center">

# 🧠 Nova AI

**Tu asistente de escritorio en español para Windows 11.**
Háblale o escríbele: abre apps, pone el volumen, ordena archivos, recuerda cosas y responde preguntas.
**Todo se procesa en tu equipo.** Sin cuenta, sin suscripción, sin claves de API.

[![Beta](https://img.shields.io/badge/estado-beta-7c5cff)](https://github.com/aqdriop/jarvis-local/releases)
[![Windows 11](https://img.shields.io/badge/Windows-11-22d3ee)](#instalación-con-el-exe)
[![Licencia](https://img.shields.io/badge/uso-gratis-34d399)](#privacidad-y-seguridad)

[**⬇️ Descargar la beta**](https://github.com/aqdriop/jarvis-local/releases) · [🌐 Página de presentación](https://aqdriop.github.io/jarvis-local/) · [📖 Qué está comprobado](#qué-está-comprobado-y-qué-no)

</div>

---

### ✨ Qué puede hacer

| 🎙️ Voz y dictado | 📁 Archivos | 🖥️ Tu equipo | 🧠 Memoria | ⚡ Macros |
|---|---|---|---|---|
| Dictado con correcciones, escucha continua con «Nova» y respuestas habladas en español. | Busca, mueve, renombra y ordena. Pregunta antes de borrar o sobrescribir. | Abre apps y webs, volumen, capturas, bloqueo y PowerShell con tu permiso. | Guarda datos y recordatorios, los olvida cuando se lo pides y recuerda cómo quieres que te hable. | Graba clics y teclas, ponles nombre y ejecútalas cuando quieras. |

- 🎨 Interfaz animada con una intro: agua, café, lava y arena llenan una «N» de cristal.
- 🔒 **Local de verdad:** la IA corre con [Ollama](https://ollama.com) en tu equipo. Los modelos «cloud» están bloqueados.
- 🌍 Menús en **español, inglés, alemán y francés** (Configuración → Apariencia).
- 🧭 Tutorial guiado en el primer arranque, historial de acciones y apartado **Actualizaciones**.

### 🚀 Empieza en 3 pasos

1. **Descarga** `NovaAI-Instalar.exe` desde [la última beta](https://github.com/aqdriop/jarvis-local/releases).
2. **Instala** [Ollama](https://ollama.com/download/windows) y descarga el modelo desde Nova: Configuración → IA local → *Mejor* (`qwen2.5:7b`).
3. **Pruébalo:** escribe «ayuda» o pulsa el micrófono.

> ⚠️ **Es una beta.** El instalador no está firmado, así que Windows puede avisarte al abrirlo (*Más información → Ejecutar de todas formas*). Lo que está comprobado y lo que no, [aquí](#qué-está-comprobado-y-qué-no).

## Índice

1. [Instalación con el .exe](#instalación-con-el-exe) o [desde el código](#instalación-desde-el-código)
2. [Ejecutar](#ejecutar)
3. [Uso](#uso)
4. [Configuración](#configuración)
5. [Macros](#macros)
6. [Arquitectura](#arquitectura)
7. [Privacidad y seguridad](#privacidad-y-seguridad)
8. [Qué está comprobado y qué no](#qué-está-comprobado-y-qué-no)
9. [Limitaciones conocidas](#limitaciones-conocidas)
10. [Pruebas](#pruebas)
11. [Solución de problemas](#solución-de-problemas)

## Instalación con el .exe

No necesita Python: el instalador incluye el programa y el modelo de voz. La ventana usa **Microsoft Edge WebView2**, que Windows 11 ya trae.

1. En GitHub, abre **Actions → windows**, entra en la última ejecución correcta y descarga **NovaAI-Instalar** (un ZIP; dentro está `NovaAI-Instalar.exe`). GitHub borra estas descargas a los 90 días.
2. Ejecútalo. El `.exe` no está firmado: si aparece «Windows protegió su PC», pulsa **Más información → Ejecutar de todas formas**, solo si lo has descargado de tu repositorio.
3. Instala Ollama y el modelo ([paso 4](#4-ollama-y-el-modelo-de-lenguaje)) y revisa la voz en español ([paso 5](#5-voz-en-español-para-las-respuestas)). Sin Ollama, las órdenes directas funcionan igual.

Se instala en `%LOCALAPPDATA%\Programs\Nova AI`, sin permisos de administrador. Ahí quedan `config.json`, `datos\` e `imagenes\`; se conservan al actualizar y al desinstalar. Para borrarlos, elimina la carpeta.

El menú Inicio incluye **Nova AI - Diagnóstico**, que comprueba interfaz, modelo de voz, micrófono, voz, volumen e imágenes y guarda `datos\diagnostico.txt`.

Para construirlo tú (en Windows, con las dependencias instaladas e [Inno Setup 6](https://jrsoftware.org/isdl.php)):

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python.exe scripts\construir_exe.py
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" instalador\nova.iss
```

El resultado queda en `dist\NovaAI-Instalar.exe`.

## Instalación desde el código

Requisitos: Windows 11 de 64 bits y **Python 3.11 de 64 bits**. Con 8 GB de RAM el modelo por defecto funciona con holgura. Internet solo hace falta para instalar.

Todos los comandos son para PowerShell.

### 1. Python y el código

```powershell
winget install -e --id Python.Python.3.11
winget install -e --id Git.Git
```

Cierra y vuelve a abrir PowerShell. Después:

```powershell
git clone https://github.com/aqdriop/jarvis-local.git
cd jarvis-local
```

El repositorio es privado: Git te pedirá iniciar sesión en GitHub. También puedes descargar el ZIP desde la web. Si el código aún no está en `main`, cambia a la rama que lo contiene con `git switch arena/1f426e50-jarvis-local`.

### 2. Entorno virtual y dependencias

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Usando la ruta completa del intérprete no necesitas activar el entorno ni cambiar la política de ejecución de scripts.

### 3. Modelo de voz Vosk en español

```powershell
.\.venv\Scripts\python.exe scripts\descargar_modelo_vosk.py
```

Descarga `vosk-model-small-es-0.42` (unos 39 MB) de alphacephei.com en `models\`.

A mano: descarga el ZIP desde <https://alphacephei.com/vosk/models>, descomprímelo y deja la carpeta como `models\vosk-model-small-es-0.42` (debe contener `am`, `conf`, `graph`…). Puedes usar otra ubicación y elegirla en **Configuración → Voz → Modelo Vosk**.

### 4. Ollama y el modelo de lenguaje

```powershell
winget install -e --id Ollama.Ollama
```

O usa el instalador de <https://ollama.com/download/windows>. Abre una ventana nueva de PowerShell y descarga el modelo (alrededor de 1 GB):

```powershell
ollama pull qwen2.5:7b
```

También puedes hacerlo desde **Configuración → IA local → Descargar modelo…**, que pide confirmación.

El instalador de Ollama suele dejar un icono en la bandeja que arranca con Windows. En ese caso Nova muestra «Ollama activo» y no lo detiene al cerrar. Si quieres que Nova lo inicie y lo pare, sal de Ollama desde la bandeja y desactiva su inicio automático en **Configuración de Windows → Aplicaciones → Inicio**.

### 5. Voz en español para las respuestas

Comprueba en **Configuración de Windows → Hora e idioma → Voz → Agregar voces** que tienes una voz en español. Después elígela en **Configuración → Voz → Voz de salida**. Si no hay ninguna, Nova avisa y usa la voz disponible.

Para el micrófono, activa **Privacidad y seguridad → Micrófono → Permitir que las aplicaciones de escritorio accedan al micrófono**.

## Ejecutar

Sin consola:

```powershell
.\.venv\Scripts\pythonw.exe main.pyw
```

Con consola, para ver errores al depurar:

```powershell
.\.venv\Scripts\python.exe main.py
```

Para crear un acceso directo en el escritorio, ejecuta esto dentro de la carpeta del proyecto:

```powershell
$destino = (Get-Location).Path
$acceso = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\Nova AI.lnk")
$acceso.TargetPath = "$destino\.venv\Scripts\pythonw.exe"
$acceso.Arguments = "main.pyw"
$acceso.WorkingDirectory = $destino
$acceso.Save()
```

El lanzador `pyw main.pyw` usa el Python global, no el entorno virtual; solo sirve si instalas las dependencias de forma global.

## Uso

| Quieres | Di o escribe |
|---|---|
| Abrir una aplicación o web | «abre VS Code», «abre YouTube», «abre github.com» |
| Buscar | «busca gatos en YouTube», «busca recetas en Google» |
| Volumen | «sube el volumen», «pon el volumen al cuarenta», «silencia el sonido» |
| Captura de pantalla | «toma una captura» |
| Bloquear | «bloquea el equipo» |
| Cerrar | «cierra la ventana», «cierra el bloc de notas» |
| Macros | «ejecuta la macro nota de prueba» |
| Hora y fecha | «qué hora es», «qué día es» |
| Parar | «cancela», o el botón **Cancelar** |
| Ayuda | «ayuda» |

Cualquier otra cosa la piensa la IA local, que decide qué herramientas usar (ver abajo).

**Dictar** (el botón del micrófono) deja el micrófono abierto, sin límite de silencio, y no envía nada hasta que vuelves a pulsarlo o das a `Enter`. Para corregir:

- Toca una palabra y di o escribe la buena, o pulsa su ✕.
- Di «borra la última palabra», «borra la palabra X», «cambia X por Y», «selecciona la palabra X» o «borrar todo».

El tutorial se puede saltar con `Esc` y repetir en **Configuración → Apariencia**.

### El agente: carpetas, archivos y tu PC

Pídelo con tus palabras («crea en el escritorio una carpeta cocina con un script de Python llamado ejecutador», «ahora llámala Agua», «ordena mis fotos»). No hay frases fijas: el modelo decide los pasos y Nova le da herramientas para listar, buscar, leer, crear, escribir, mover, copiar y eliminar archivos, abrir programas y webs, buscar en internet, cambiar el volumen, hacer capturas, ejecutar macros y, lanzar comandos de PowerShell (preguntando, salvo que lo desactives).

- En el chat aparece una terminal con lo que va haciendo. Toca el logo de Nova para abrir el **Taller**: los pasos, lo que piensa y la terminal en directo.
- «deshaz» (o el botón) revierte los cambios de archivos de la última petición. No deshace comandos de PowerShell ni lo hecho por macros.
- Pide confirmación antes de eliminar, sobrescribir, ejecutar PowerShell o una macro, y en carpetas protegidas (PowerShell y las protegidas se pueden configurar).
- Puede equivocarse, sobre todo con modelos pequeños: revisa lo que ha hecho. En una prueba de 6 peticiones en un servidor sin gráfica: `qwen2.5:7b` acertó 4, `3b` 3 y `1.5b` 2.

**Permisos.** Para Windows, Archivos de programa, ProgramData, AppData y otros usuarios se aplica **Configuración → Archivos**: preguntar (por defecto), prohibir o hacerlo sin preguntar. Las herramientas de archivos no borran ni mueven las carpetas esenciales ni tocan la propia Nova; un comando de PowerShell que apruebes no tiene ese límite. Si Windows exige administrador, Nova no puede saltárselo. Lo eliminado va a `datos/papelera` (no a la Papelera de Windows) y no se vacía solo.

### Rutinas, recordatorios y atajo

- **Atajo global:** `Ctrl + Alt + N` hace que Nova escuche desde cualquier programa (se cambia en **Configuración → Voz**).
- **Recordatorios:** «avísame en 20 minutos», «recuérdame mañana a las 9 entregar el trabajo», o en la sección **Rutinas y avisos**. Solo avisan con Nova abierta; los que venzan con ella cerrada se muestran al abrirla.
- **Rutinas:** varias tareas con un nombre («crea una rutina modo estudio que…»), que puedes pedir o programar a una hora. Al pedírselo a la IA, te enseña lo que guardará. Lo delicado sigue pidiendo confirmación al ejecutarse.

**Respuestas rápidas:** por defecto la IA decide todo, también «abre YouTube». Si tu equipo es lento, actívalas en **Configuración → IA local**. Si Ollama o el modelo no están, las órdenes básicas usan reglas fijas.

### Voz, idiomas y visión

- **Voz natural (Piper) y oído mejorado (Whisper):** en **Configuración → Voz**, pulsa **Descargar** en cada uno. Se descargan una vez (voz ≈ 60–110 MB; oído ≈ 0,5 o 1,5 GB) y funcionan sin Internet. Whisper corre en el procesador: tarda unos segundos por frase según tu equipo.
- **Idiomas:** español, inglés, alemán y francés para hablar y responder. Fuera del español hace falta el oído mejorado; la interfaz sigue en español.
- **Visión:** en **Configuración → IA local**, **Descargar visión** (`qwen2.5vl:3b`, unos 3 GB). Después pregunta «¿qué hay en mi pantalla?».

Piper (`piper-tts`) tiene licencia GPL-3.0 y `pystray` (el icono junto al reloj) LGPL-3.0; tenlo en cuenta si vas a distribuir Nova.

### Personalidad y memoria

- «Háblame como un pirata», «sé muy breve» o «vuelve a hablar normal». También en **Configuración → Memoria**.
- «Recuerda que mi carpeta de clase es Documentos/Instituto». Se guarda en `datos/memoria.json` y se puede borrar
  en la misma pestaña. Si Nova acaba de leer un archivo, pide permiso antes de recordar algo.

### Menús en otros idiomas

En **Configuración → Apariencia → Idioma de los menús**: español, inglés, alemán o francés. Los mensajes que genera
el motor (el detalle de las confirmaciones, errores, pasos de macros y avisos de actividad) siguen en español.
El idioma **hablado** es otro ajuste, en **Configuración → Voz**; las correcciones del dictado siguen a ese.

### Junto al reloj

En **Configuración → Apariencia**, ambas opciones desactivadas por defecto:

- **Iniciar con Windows**: arranca escondida. Un aviso o una confirmación muestran la ventana.
- **Al cerrar la ventana, seguir junto al reloj**. Para salir, botón derecho en el icono → **Salir**.

### PowerShell sin preguntar

**Configuración → Archivos**. Desactivado por defecto. Si se activa, los comandos se ejecutan sin confirmación,
salvo cuando en esa petición Nova haya leído archivos, carpetas o la pantalla. Con las carpetas protegidas
en «Prohibido», PowerShell queda desactivado.

### Elegir el modelo de IA

En **Configuración → IA local** hay tres botones: `qwen2.5:1.5b` (1 GB, cualquier equipo), `qwen2.5:3b` (2 GB) y `qwen2.5:7b` (4,7 GB, recomendado con una gráfica de 8 GB). Si no está descargado, Nova ofrece descargarlo. **Escucha continua** requiere empezar por «Nova» («Nova, sube el volumen»), o decir «Nova» y dar la orden en los 8 segundos siguientes. El indicador de arriba muestra cuándo el micrófono está abierto.

**Parada de emergencia de macros:** lleva el ratón a una esquina de la pantalla.

### Intro y animaciones

La intro se puede saltar con un clic, `Esc` o `Intro`. En **Configuración → Apariencia** puedes desactivarla, volver a verla o apagar las animaciones de fondo. En equipos sin aceleración gráfica (o máquinas virtuales) Nova baja la calidad sola para no quitarle CPU a la IA.

### Velocidad de las respuestas

Con «Respuestas rápidas» activadas (o sin IA disponible), las órdenes cortas responden al momento; si no, pasan por el modelo. En las preguntas abiertas, Nova carga el modelo al arrancar, lo mantiene en memoria 30 minutos y empieza a hablar al terminar la primera frase, con respuestas cortas. En el servidor de pruebas, hasta la primera frase se pasó de 5,6–7,4 s a 2,1–4,1 s (dos mediciones; tu tiempo depende del procesador y la tarjeta gráfica). A cambio, el modelo ocupa memoria mientras Nova está abierta.

## Configuración

Todo se guarda en `config.json`. Casi todo se puede editar desde la interfaz; `argumentos` de una aplicación solo se edita en el archivo. Si editas el archivo, hazlo con Nova cerrada. Si queda mal formado, Nova lo aparta como `config.invalido-*.json` y arranca con los valores iniciales.

| Sección | Claves principales |
|---|---|
| `ollama` | `url` (solo local), `modelo`, `ruta` de `ollama.exe`, `tiempo_inicio_s`, `ordenes_rapidas` |
| `voz` | `microfono`, `ruta_modelo_vosk`, `palabra_clave`, `variantes_palabra_clave`, `escucha_continua`, `respuesta_hablada`, `voz_tts`, `velocidad`, `volumen`, `atajo` |
| `sistema` | `carpeta_capturas`, `paso_volumen`, `confirmar_cierre` |
| `interfaz` | `intro`, `animaciones`, `tutorial_visto` |
| `aplicaciones` | `nombre`, `alias`, `rutas` (admiten `%VARIABLES%` y `*`), `proceso`, `argumentos` |
| `webs` | `nombre`, `alias`, `url` |
| `accesos_rapidos` | `etiqueta`, `tipo` (`app` o `web`), `destino` |
| `macros` | Ver abajo |

Vienen configurados VS Code, Roblox Studio, Bloc de notas, Calculadora, YouTube, Google, GitHub y Roblox. Si una ruta no existe en tu equipo, Nova lo dice y sigue funcionando.

Los alias como «estudio de juegos» existen porque el modelo de voz pequeño no conoce la palabra «Roblox».

## Macros

### Grabar una macro (lo más fácil)

1. En **Accesos y macros**, pulsa **● Grabar macro**. Nova se minimiza.
2. Haz los pasos como siempre: clics, dobles clics, arrastrar, rueda, mover el ratón y teclear.
3. Pulsa **Ctrl + Mayús + F9** (o vuelve a Nova y pulsa **Terminar grabación**).
4. Ponle nombre y guarda. Para repetirla, pulsa **▶ Ejecutar** o di «ejecuta la macro» y su nombre.

Conviene saber:

- **No grabes contraseñas:** lo tecleado se guarda como texto en `config.json`.
- Los clics se repiten en las mismas coordenadas. Nova vuelve a poner la ventana donde estaba, pero si el contenido cambia (una lista que se desplaza, otra resolución o escala) pueden caer en otro sitio.
- Para que la macro abra el programa, ábrelo durante la grabación, o empieza con él ya abierto y déjalo así al ejecutarla.
- **Para detenerla**, mueve el ratón mientras Nova lo está moviendo, pulsa **Cancelar** o llévalo a una esquina.
- En los clics grabados Nova no sabe qué botón es: solo confirma al empezar. Marca con `"critico": true` los pasos delicados.
- Las teclas mantenidas a la vez (por ejemplo, W y espacio) se repiten una detrás de otra. No se graban las ventanas de administrador.
- Máximo 5 minutos por grabación.

### Editar a mano

Se editan en **Configuración → Macros** (JSON) o en `config.json`.

```json
{
  "nombre": "Saludo",
  "descripcion": "Escribe un saludo en el Bloc de notas.",
  "confirmar_inicio": true,
  "pasos": [
    {"accion": "abrir_app", "app": "bloc_de_notas"},
    {"accion": "esperar_ventana", "titulo": ["Bloc de notas", "Notepad"], "timeout": 20, "activar": true},
    {"accion": "teclas", "teclas": "ctrl+n"},
    {"accion": "escribir", "texto": "Hola"}
  ]
}
```

| `accion` | Obligatorio | Opcional |
|---|---|---|
| `abrir_app` | `app` | |
| `abrir_web` | `url` (http o https) | |
| `esperar` | `segundos` (máximo 600) | |
| `esperar_ventana` | `titulo` (texto o lista) | `timeout`, `activar`, `posicion`, `maximizada` |
| `teclas` | `teclas` (`"ctrl+s"`) | `ventana`, `duracion` (mantener) |
| `escribir` | `texto` (máximo 5000 caracteres) | `ventana` |
| `clic` | `x`, `y` | `boton`, `clics`, `modificadores`, `ventana` |
| `clic_imagen` | `imagen` | `timeout`, `confianza` (0.5 a 1), `ventana` |
| `captura` | | |
| `mover` | `puntos` (`[[ms, x, y], …]`) | |
| `arrastrar` | `puntos` | `boton`, `modificadores`, `ventana` |
| `rueda` | `x`, `y`, `muescas` (negativo: abajo) | `horizontal`, `ventana` |
| `confirmar` | `mensaje` | |

Todos los pasos admiten además `descripcion` y `critico`.

Reglas:

- Antes de teclear o hacer clic debe haber un `esperar_ventana` con `"activar": true`, o el paso debe indicar `ventana`. Si el foco no está donde toca, la macro se detiene.
- Antes de empezar se comprueban rutas, coordenadas e imágenes. Si falta algo, no se ejecuta ningún paso.
- Si un paso falla, la macro se detiene y explica cuál y por qué.
- Se pide confirmación en los pasos marcados como `critico` y en los que parecen publicar, borrar, comprar o enviar, o usan atajos como `alt+f4`, `ctrl+s` o `delete`. La detección es heurística: marca tú con `critico` lo que sea delicado.

### Calibrar las macros de Roblox

`roblox_baseplate` y `roblox_publicar` vienen **sin calibrar a propósito**: no incluyen imágenes ni coordenadas inventadas y no se ejecutan hasta que las añadas.

1. Abre Roblox Studio en el estado donde se ve el botón.
2. En **Configuración → Macros**, elige la macro.
3. Para imagen: pulsa **Capturar imagen…**, guarda como `imagenes\roblox_baseplate.png` y señala con el ratón las dos esquinas cuando lo pida la cuenta atrás.
4. Para coordenadas: pulsa **Capturar coordenadas (5 s)**, deja el ratón sobre el botón y copia `"x": …, "y": …` en el paso.
5. Pulsa **Validar** y **Guardar macro**.

Hay que recalibrar si cambian la resolución, el escalado, el tema o la versión del programa. No se garantiza que funcionen en todas las versiones de Roblox Studio. Las imágenes y los clics solo funcionan en la pantalla principal.

## Arquitectura

```
Texto ──┐
        ├─► Assistant ─► reglas locales ─► acciones / macros
Voz ────┘       │              │
 (Vosk)         │          sin coincidencia
                │              ▼
                │        Ollama (localhost): agente con herramientas
                ▼
          cola de eventos ─► puente pywebview ─► interfaz web
```

El micrófono, la síntesis, los comandos, las macros y las llamadas a Ollama van en hilos aparte. La interfaz es una página local (`nova/ui/web`) que recoge los eventos y solo puede llamar a los métodos de `nova/ui/api.py`.

El modelo de lenguaje elige herramientas; `agent.py` las valida y ejecuta, y pide confirmación en lo delicado.

```
jarvis-local/
├── main.py                  Arranque con consola, registro e instancia única
├── main.pyw                 Arranque sin consola
├── instalador/nova.iss      Instalador (Inno Setup)
├── config.json              Configuración editable
├── requirements.txt         Dependencias con versiones fijadas
├── nova/
│   ├── diagnostico.py       Autocomprobación de la instalación
│   ├── assistant.py         Coordinación, confirmaciones y ciclo de vida
│   ├── rules.py             Órdenes directas en español
│   ├── agent.py             El agente: herramientas y bucle
│   ├── files.py             Archivos, permisos y deshacer
│   ├── agenda.py            Recordatorios y rutinas
│   ├── hotkey.py            Atajo de teclado global
│   ├── ollama_client.py     API local y arranque o parada del servidor
│   ├── voice.py             Micrófono, Vosk y pyttsx3
│   ├── actions.py           Aplicaciones, webs, volumen, capturas, ventanas
│   ├── macro_engine.py      Validación y ejecución de macros
│   ├── recorder.py          Grabador de ratón y teclado
│   ├── win32.py             Llamadas a la API de Windows
│   ├── config_manager.py    Carga, validación y guardado
│   ├── history.py           Historial persistente
│   ├── events.py            Cola entre hilos e interfaz
│   └── ui/                  Ventana WebView2, puente y página (HTML, CSS, WebGL)
├── scripts/                 descargar_modelo_vosk.py, construir_exe.py, vista_previa.py
├── imagenes/                Tus imágenes de referencia
├── tests/                   Pruebas unitarias y e2e/
├── models/                  Modelo Vosk (lo creas al instalar, fuera de Git)
└── datos/                   historial.jsonl y nova.log (se crean, fuera de Git)
```

## Privacidad y seguridad

- El audio se transcribe con Vosk en el equipo y no se guarda. En escucha continua, lo que no empieza por la palabra clave se descarta. No se usa ningún reconocimiento remoto.
- La IA solo se consulta en `localhost`. Nova rechaza los modelos «cloud» de Ollama y, cuando inicia el servidor, define `OLLAMA_NO_CLOUD=1`. Un servidor que ya estaba abierto conserva su propia configuración.
- Solo se abre una web cuando lo pides. Una búsqueda envía su texto a Google o YouTube a través del navegador.
- Las órdenes y respuestas se guardan en texto plano en `datos\historial.jsonl`. Puedes borrarlo desde **Historial**.
- No se ejecutan scripts ni comandos del sistema desde la voz, la IA o las macros. No se puede apagar ni reiniciar el equipo.
- Las ventanas se cierran de forma normal y nunca se fuerzan. Si un programa pide guardar, decides tú.
- Las rutas de `aplicaciones` se ejecutan tal cual: añade solo programas en los que confíes.
- Nova no evita que Windows o los programas instalados, incluido Ollama, hagan sus propias conexiones (por ejemplo, para actualizarse).

## Qué está comprobado y qué no

Las pruebas automáticas se ejecutan en GitHub Actions sobre `windows-latest`, que es **Windows Server, no Windows 11**, con Python 3.11.9.

**Comprobado allí:**

- Instalador en una carpeta con espacios y ñ: instalar, diagnóstico del `.exe`, abrir, cerrar, actualizar y desinstalar.
- Instalación de `requirements.txt` y 90 pruebas unitarias.
- Escritura con tildes, emoji y símbolos; clic; búsqueda de imagen; imagen ausente; parada de emergencia.
- Grabación real de ratón y teclado y repetición con la ventana movida de sitio, también desde el botón.
- Cierre de ventanas, macro completa en el Bloc de notas y capturas.
- Volumen y silencio contra un dispositivo de audio virtual.
- Arranque y parada de Ollama por Nova, respeto de un servidor ajeno, descarga del modelo, chat y clasificación.
- Carga de Vosk desde una ruta con tildes y escucha continua y por botón desde un micrófono **virtual**.
- La intro y la interfaz en WebView2 sin tarjeta gráfica.
- Navegación por la interfaz, guardado de ajustes, confirmaciones, `pythonw main.pyw` y segunda instancia.

**Sin comprobar (revísalo con la lista de [pruebas manuales](#pruebas-manuales)):**

- Windows 11 real.
- Un micrófono físico, voces humanas y ruido ambiente.
- Que el audio se oiga por los altavoces, y una voz SAPI en español (el servidor de pruebas solo tiene voces en inglés).
- El bloqueo del equipo, la apertura del navegador, VS Code y Roblox Studio.

### Precisión de voz medida

Con tres voces sintéticas en español y 14 órdenes por voz; los rangos recogen la variación entre ejecuciones. No equivale a tu voz.

| Voz | Frase suelta, sin palabra clave | Continua con «Nova» | Activaciones falsas |
|---|---|---|---|
| España 1 | 12–13 de 14 | 5–7 de 14 | 0/8 |
| España 2 | 12–13 de 14 | 13 de 14 | 0/8 |
| México | 12 de 14 | 10 de 14 | 0/8 |

## Limitaciones conocidas

- **«Nova» se reconoce mal según la voz.** El modelo pequeño suele oír «no va», «no da» o «no». Algunas variantes se aceptan, con filtros para evitar activaciones. Si te falla, cambia la palabra clave en **Configuración → Voz**: en una prueba con esas voces sintéticas, «computadora» y «sistema» se reconocieron 8/8 veces. El dictado no depende de la palabra clave.
- El modelo Vosk pequeño se equivoca con nombres propios e inglés. Añade como alias lo que veas transcrito.
- `qwen2.5:1.5b` y `3b` son pequeños: puede dar respuestas erróneas o con un español torpe, y clasificar mal una petición. No te fíes de sus datos sin comprobarlos. Un modelo mayor mejora a cambio de memoria y tiempo.
- Nova no escucha mientras habla. Para interrumpirla, pulsa el micrófono o **Cancelar**.
- El control de ratón y teclado no funciona con la sesión bloqueada ni sobre ventanas de administrador (salvo que Nova también lo sea, cosa no recomendada).
- El instalador no está firmado; Windows SmartScreen o el antivirus pueden avisar. No incluye Ollama.

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

Las pruebas de `tests\e2e\` mueven el ratón, cambian el volumen, cierran ventanas y descargan modelos. Están pensadas para el servidor de pruebas: **no las ejecutes en tu equipo**.

### Pruebas manuales

| # | Acción | Resultado esperado |
|---|---|---|
| 1 | Abrir con `pythonw main.pyw` | Ventana oscura sin consola; indicadores de Ollama y micrófono |
| 2 | Recorrer las cuatro secciones | Sin errores ni bloqueos |
| 3 | Abrir Nova por segunda vez | Aviso de que ya está abierta |
| 4 | Salir de Ollama y abrir Nova | «Ollama: iniciado por Nova»; al cerrar, desaparece `ollama.exe` |
| 5 | Abrir Ollama antes que Nova | «Ollama activo»; al cerrar Nova sigue en marcha |
| 6 | Poner una ruta de Ollama inexistente con Ollama cerrado | Error claro; «toma una captura» sigue funcionando |
| 7 | Preguntar «¿Qué es la fotosíntesis?» | La respuesta aparece poco a poco |
| 8 | Elegir un modelo no instalado | Instrucciones o descarga con confirmación |
| 9 | Pulsar el micrófono, decir «sube el volumen» y pulsarlo otra vez | Aparece el texto y, al enviar, sube el volumen |
| 10 | Activar escucha continua y decir «Nova, qué hora es» | Responde; sin «Nova» no hace nada |
| 11 | Desconectar o desactivar el micrófono | Error visible, sin cierre |
| 12 | Cambiar voz, velocidad y volumen y pulsar **Probar** | Se oye el cambio |
| 13 | «abre YouTube», «abre VS Code» | Se abren, o se explica la ruta que falta |
| 14 | «pon el volumen al cuarenta», «silencia el sonido», «activa el sonido» | El mezclador de Windows lo refleja |
| 15 | «bloquea el equipo» | Pantalla de bloqueo |
| 16 | Escribir sin guardar en el Bloc de notas y decir «cierra el bloc de notas» | Pide confirmación y no fuerza el cierre |
| 17 | Ejecutar «Nota de prueba» | Muestra los pasos, pide permiso y los completa |
| 18 | Repetir y llevar el ratón a una esquina | La macro se detiene |
| 19 | Ejecutar «Roblox: publicar» sin calibrar | No empieza y explica qué falta |
| 20 | Calibrar y ejecutar las macros de Roblox en un lugar de prueba | Pide confirmación antes de publicar |
| 21 | Cerrar y reabrir | Se conservan configuración e historial |

## Solución de problemas

| Síntoma | Qué hacer |
|---|---|
| «No se encontró Ollama» | Instálalo o indica `ollama.exe` en **Configuración → IA local** |
| «Falta el modelo» | `ollama pull qwen2.5:7b` |
| Error del modelo de voz | Repite el paso 3 o revisa la carpeta configurada |
| No oye nada | Elige el micrófono y revisa los permisos de Windows |
| Falla `pip install` | Comprueba `.\.venv\Scripts\python.exe --version`: debe ser 3.11 de 64 bits |
| No se abre la ventana | Instala [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) |
| La intro va a saltos | Desactívala en **Configuración → Apariencia** |
| Se cierra sin avisar | Mira `datos\nova.log` o arranca con `python.exe main.py` |

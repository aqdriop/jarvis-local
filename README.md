# Nova AI — Asistente de Escritorio Local para Windows 11

**Nova AI** es un asistente de voz y automatización estilo JARVIS, **100% gratuito, local y sin APIs de pago**, diseñado para ejecutarse en Windows 11.

## Características principales
- **Control por voz y texto:** Reconocimiento de voz en español (`es-ES`) y respuestas habladas offline.
- **IA local en segundo plano (Ollama headless):** Arranca Ollama de forma totalmente invisible al abrir la app y lo cierra al salir para no consumir RAM ni gráfica cuando no se usa.
- **Sistema híbrido rápido:** Motor de reglas instantáneo para comandos directos (abrir apps, webs, control de volumen) + IA local para conversación y órdenes complejas.
- **Automatización y Macros:** Encadenamiento de acciones reales en Windows (ej. abrir programas, escribir texto, crear y publicar proyectos mediante macros configurables).
- **Interfaz moderna en modo oscuro:** Panel de chat, accesos rápidos, historial de comandos y ajustes personalizables desde `config.json`.

## Requisitos
- Windows 11
- Python 3.10 o superior
- [Ollama](https://ollama.com/) instalado en el sistema
- Un modelo ligero descargado (ejemplo recomendado):
  ```bash
  ollama pull qwen2.5:1.5b

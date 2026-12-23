import json
import tempfile
import time
from pathlib import Path

from common import check, finish

from nova.assistant import Assistant
from nova.config_manager import ConfigManager
from nova.events import EventBus
from nova.history import History


def diag():
    import webview

    from nova.ui.app import create

    work = Path(tempfile.mkdtemp())
    events = EventBus()
    assistant = Assistant(ConfigManager(work / "c.json"), events, History(work / "h.jsonl"), start_voice=False)
    window, _ = create(assistant.config, assistant, x=0, y=0, width=1024, height=728)
    out = []

    def drive():
        start = time.monotonic()
        try:
            window.events.loaded.wait(30)
            for _ in range(20):
                state = window.evaluate_js(
                    "JSON.stringify({hidden: document.getElementById('intro').hidden,"
                    " cls: document.getElementById('intro').className, body: document.body.className,"
                    " version: document.getElementById('version').textContent, info: window.__intro || null})")
                out.append(f"\n{time.monotonic() - start:.1f}s {state} ollama={assistant.server.state}")
                if json.loads(state)["cls"] == "leaving":
                    break
                time.sleep(2)
        finally:
            window.destroy()

    webview.start(drive, gui="edgechromium", private_mode=True)
    assistant.shutdown()
    return "".join(out)


check("diag", diag)
finish("e2e-ui")

"""Configuración editable con guardado persistente en ``config.json``."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .. import ollama_client
from ..config_manager import PROJECT_DIR, ConfigError
from ..macro_engine import validate_macro
from .common import MUTED, heading, set_text, title

DEFAULT_MIC = "Predeterminado del sistema"
AUTO_VOICE = "Automática (español)"
NEW_ITEM = "(nuevo)"


class SettingsPage(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.voice_ids: dict[str, str] = {AUTO_VOICE: ""}
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", pady=(0, 6))
        title(header, "Configuración").pack(side="left")
        ctk.CTkButton(header, text="Guardar cambios", command=self.save).pack(side="right")
        self.status = ctk.CTkLabel(header, text="", text_color=MUTED)
        self.status.pack(side="right", padx=12)
        tabs = ctk.CTkTabview(self)
        tabs.pack(fill="both", expand=True)
        self._voice_tab(tabs.add("Voz"))
        self._ai_tab(tabs.add("IA local"))
        self._apps_tab(tabs.add("Aplicaciones"))
        self._webs_tab(tabs.add("Webs y accesos"))
        self._macro_tab(tabs.add("Macros"))
        self.tabs = tabs
        self.load()

    # --- Utilidades --------------------------------------------------------
    @staticmethod
    def _row(parent, label: str, widget_factory, button: tuple | None = None):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=4)
        ctk.CTkLabel(row, text=label, width=190, anchor="w").pack(side="left")
        widget = widget_factory(row)
        if button:
            ctk.CTkButton(row, text=button[0], width=110, command=button[1]).pack(side="right", padx=(8, 0))
        widget.pack(side="left", fill="x", expand=True)
        return widget

    @staticmethod
    def _set_entry(entry, value: str) -> None:
        entry.delete(0, "end")
        entry.insert(0, value)

    def _browse_into(self, entry, directory: bool = False, types=()) -> None:
        path = filedialog.askdirectory(parent=self) if directory else filedialog.askopenfilename(
            parent=self, filetypes=list(types) or [("Todos", "*.*")])
        if path:
            self._set_entry(entry, str(Path(path)))

    def notify(self, text: str, error: bool = False) -> None:
        self.status.configure(text=text, text_color="#f87171" if error else "#34d399")

    def _commit(self, data: dict, ok: str) -> bool:
        previous = self.app.config_manager.snapshot()
        try:
            self.app.config_manager.save(data)
        except (ConfigError, OSError) as exc:
            self.notify("No se ha guardado", error=True)
            messagebox.showerror("Configuración no válida", str(exc), parent=self)
            return False
        self.notify(ok)
        self.app.config_changed(previous)
        return True

    # --- Voz -----------------------------------------------------------------
    def _voice_tab(self, tab) -> None:
        self.mic = self._row(tab, "Micrófono", lambda r: ctk.CTkOptionMenu(r, values=[DEFAULT_MIC]),
                             ("Actualizar", self.app.refresh_devices))
        self.vosk = self._row(tab, "Modelo Vosk (carpeta)", ctk.CTkEntry,
                              ("Examinar", lambda: self._browse_into(self.vosk, directory=True)))
        self.wake = self._row(tab, "Palabra clave", ctk.CTkEntry)
        self.variants = self._row(tab, "Variantes (con comas)", ctk.CTkEntry)
        self.voice = self._row(tab, "Voz de salida", lambda r: ctk.CTkOptionMenu(r, values=[AUTO_VOICE]),
                               ("Probar", self.test_voice))
        self.rate_label, self.rate = self._slider(tab, "Velocidad", 80, 350, 27, lambda v: f"{v:.0f}")
        self.volume_label, self.volume = self._slider(tab, "Volumen de la voz", 0, 1, 20, lambda v: f"{v:.0%}")
        self.captures = self._row(tab, "Carpeta de capturas", ctk.CTkEntry,
                                  ("Examinar", lambda: self._browse_into(self.captures, directory=True)))
        self.step = self._row(tab, "Paso de volumen (%)", ctk.CTkEntry)
        self.confirm_close = ctk.CTkSwitch(tab, text="Pedir confirmación antes de cerrar ventanas")
        self.confirm_close.pack(anchor="w", padx=8, pady=6)

    def _slider(self, tab, label, low, high, steps, formatter):
        holder = {}

        def build(row):
            value = ctk.CTkLabel(row, text="", width=60)
            value.pack(side="right")
            holder["label"] = value
            return ctk.CTkSlider(row, from_=low, to=high, number_of_steps=steps,
                                 command=lambda v: value.configure(text=formatter(v)))

        slider = self._row(tab, label, build)
        holder["label"].formatter = formatter
        return holder["label"], slider

    def set_microphones(self, names: list[str]) -> None:
        current = self.app.config_manager.section("voz")["microfono"]
        values = [DEFAULT_MIC, *dict.fromkeys(names)]
        if current and current not in values:
            values.append(current)
        self.mic.configure(values=values)
        self.mic.set(current or DEFAULT_MIC)

    def set_voices(self, voices: list[tuple[str, str]]) -> None:
        self.voice_ids = {AUTO_VOICE: ""}
        for voice_id, name in voices:
            self.voice_ids[name] = voice_id
        self.voice.configure(values=list(self.voice_ids))
        current = self.app.config_manager.section("voz")["voz_tts"]
        match = next((n for n, i in self.voice_ids.items() if current in (i, n)), None)
        if match is None:
            match = AUTO_VOICE
            self.notify("La voz guardada no está instalada; se usará otra.", error=True)
        self.voice.set(match)

    def test_voice(self) -> None:
        if self.save() and self.app.assistant.speaker:
            self.app.assistant.speaker.say("Hola, soy Nova. Así suena mi voz.", force=True)

    # --- IA ---------------------------------------------------------------------
    def _ai_tab(self, tab) -> None:
        self.model = self._row(tab, "Modelo", lambda r: ctk.CTkComboBox(r, values=["qwen2.5:1.5b"]),
                               ("Detectar", self.app.assistant.refresh_models))
        self.model_info = ctk.CTkLabel(tab, text="Modelos instalados: sin comprobar.", text_color=MUTED,
                                       anchor="w", justify="left", wraplength=700)
        self.model_info.pack(fill="x", padx=8)
        self.ollama_path = self._row(tab, "Ruta de ollama.exe (opcional)", ctk.CTkEntry, (
            "Examinar", lambda: self._browse_into(self.ollama_path, types=[("Ejecutable", "*.exe")])))
        self.ollama_url = self._row(tab, "Dirección local", ctk.CTkEntry)
        self.ollama_timeout = self._row(tab, "Espera al arrancar (s)", ctk.CTkEntry)
        self.confirm_ai = ctk.CTkSwitch(tab, text="Confirmar las acciones que interprete la IA (recomendado)")
        self.confirm_ai.pack(anchor="w", padx=8, pady=8)
        buttons = ctk.CTkFrame(tab, fg_color="transparent")
        buttons.pack(fill="x", padx=8, pady=8)
        ctk.CTkButton(buttons, text="Reconectar Ollama", command=self.app.assistant.connect_ollama).pack(side="left")
        ctk.CTkButton(buttons, text="Descargar modelo…", command=self.download_model).pack(side="left", padx=8)
        ctk.CTkButton(buttons, text="Cancelar descarga", fg_color="#475569",
                      command=self.app.assistant.cancel_pull).pack(side="left")
        self.pull_status = ctk.CTkLabel(tab, text="", anchor="w")
        self.pull_status.pack(fill="x", padx=8)
        ctk.CTkLabel(tab, justify="left", anchor="w", text_color=MUTED, wraplength=700, text=(
            "Ollama se instala aparte: https://ollama.com/download/windows\n"
            "También puedes descargar el modelo en PowerShell:  ollama pull qwen2.5:1.5b\n"
            "Los modelos «cloud» están bloqueados porque envían tus consultas fuera del equipo.")).pack(
            fill="x", padx=8, pady=10)

    def set_models(self, models: list[str], selected: str) -> None:
        self.model.configure(values=models or [selected])
        missing = not ollama_client.OllamaClient.has_model(selected, models)
        text = "Modelos instalados: " + (", ".join(models) or "ninguno") + "."
        if missing:
            text += f"\nFalta «{selected}»: usa «Descargar modelo…»."
        self.model_info.configure(text=text)

    def set_pull_status(self, text: str) -> None:
        self.pull_status.configure(text=text)

    def download_model(self) -> None:
        model = self.model.get().strip()
        if not model:
            return
        if messagebox.askyesno("Descargar modelo", (
                f"Se descargará «{model}» desde el registro de Ollama (necesita Internet y puede ocupar "
                "varios GB; qwen2.5:1.5b ronda 1 GB).\n\n¿Descargar ahora?"), parent=self):
            self.app.assistant.pull_model(model)

    # --- Aplicaciones ----------------------------------------------------------
    def _apps_tab(self, tab) -> None:
        self.app_choice = self._row(tab, "Aplicación", lambda r: ctk.CTkOptionMenu(
            r, values=[NEW_ITEM], command=self.load_app))
        self.app_key = self._row(tab, "Identificador", ctk.CTkEntry)
        self.app_name = self._row(tab, "Nombre visible", ctk.CTkEntry)
        self.app_alias = self._row(tab, "Alias (con comas)", ctk.CTkEntry)
        self.app_paths = self._row(tab, "Rutas (separadas por ;)", ctk.CTkEntry, ("Examinar", lambda: self._browse_into(
            self.app_paths, types=[("Programas y accesos directos", "*.exe *.lnk")])))
        self.app_process = self._row(tab, "Proceso (para cerrar)", ctk.CTkEntry)
        buttons = ctk.CTkFrame(tab, fg_color="transparent")
        buttons.pack(fill="x", padx=8, pady=8)
        ctk.CTkButton(buttons, text="Guardar aplicación", command=self.save_app).pack(side="left")
        ctk.CTkButton(buttons, text="Eliminar", fg_color="#7f1d1d", command=self.delete_app).pack(side="left", padx=8)
        ctk.CTkLabel(tab, text="Las rutas admiten %VARIABLES% y comodines *. Si hay varias, se usa la primera "
                               "que exista.", text_color=MUTED, anchor="w").pack(fill="x", padx=8)

    def load_app(self, key: str) -> None:
        app = self.app.config_manager.section("aplicaciones").get(key, {})
        self._set_entry(self.app_key, "" if key == NEW_ITEM else key)
        self._set_entry(self.app_name, app.get("nombre", ""))
        self._set_entry(self.app_alias, ", ".join(app.get("alias", [])))
        self._set_entry(self.app_paths, "; ".join(app.get("rutas", [])))
        self._set_entry(self.app_process, app.get("proceso", ""))

    def save_app(self) -> None:
        key = self.app_key.get().strip().lower().replace(" ", "_")
        if not key or not self.app_name.get().strip():
            self.notify("Indica identificador y nombre.", error=True)
            return
        data = self.app.config_manager.snapshot()
        entry = data["aplicaciones"].get(key, {})
        entry.update(nombre=self.app_name.get().strip(), alias=_split(self.app_alias.get(), ","),
                     rutas=_split(self.app_paths.get(), ";"), proceso=self.app_process.get().strip())
        data["aplicaciones"][key] = entry
        if self._commit(data, "Aplicación guardada."):
            self._reload_choices()
            self.app_choice.set(key)

    def delete_app(self) -> None:
        key = self.app_choice.get()
        data = self.app.config_manager.snapshot()
        if key not in data["aplicaciones"] or not messagebox.askyesno(
                "Eliminar aplicación", f"¿Eliminar «{key}»?", parent=self):
            return
        del data["aplicaciones"][key]
        data["accesos_rapidos"] = [a for a in data["accesos_rapidos"]
                                   if not (a["tipo"] == "app" and a["destino"] == key)]
        if self._commit(data, "Aplicación eliminada."):
            self._reload_choices()

    # --- Webs y accesos rápidos ------------------------------------------------
    def _webs_tab(self, tab) -> None:
        heading(tab, "Webs  (identificador | nombre | alias, alias | URL)").pack(fill="x", padx=8)
        self.webs_box = ctk.CTkTextbox(tab, height=140)
        self.webs_box.pack(fill="both", expand=True, padx=8, pady=4)
        heading(tab, "Accesos rápidos  (etiqueta | app o web | identificador)").pack(fill="x", padx=8)
        self.shortcuts_box = ctk.CTkTextbox(tab, height=120)
        self.shortcuts_box.pack(fill="both", expand=True, padx=8, pady=4)
        ctk.CTkLabel(tab, text="Se guardan con «Guardar cambios».", text_color=MUTED).pack(anchor="w", padx=8)

    def _parse_webs(self, data: dict) -> None:
        webs, shortcuts = {}, []
        for number, line in enumerate(self.webs_box.get("1.0", "end").splitlines(), 1):
            if not line.strip():
                continue
            parts = [p.strip() for p in line.split("|")]
            if len(parts) != 4 or not parts[0]:
                raise ConfigError(f"Webs, línea {number}: se esperan 4 campos separados por |.")
            webs[parts[0]] = {"nombre": parts[1], "alias": _split(parts[2], ","), "url": parts[3]}
        for number, line in enumerate(self.shortcuts_box.get("1.0", "end").splitlines(), 1):
            if not line.strip():
                continue
            parts = [p.strip() for p in line.split("|")]
            if len(parts) != 3:
                raise ConfigError(f"Accesos, línea {number}: se esperan 3 campos separados por |.")
            shortcuts.append({"etiqueta": parts[0], "tipo": parts[1], "destino": parts[2]})
        data["webs"], data["accesos_rapidos"] = webs, shortcuts

    # --- Macros -------------------------------------------------------------------
    def _macro_tab(self, tab) -> None:
        self.macro_choice = self._row(tab, "Macro", lambda r: ctk.CTkOptionMenu(
            r, values=[NEW_ITEM], command=self.load_macro))
        self.macro_key = self._row(tab, "Identificador", ctk.CTkEntry)
        buttons = ctk.CTkFrame(tab, fg_color="transparent")
        buttons.pack(side="bottom", fill="x", padx=8, pady=4)
        calibrate = ctk.CTkFrame(tab, fg_color="transparent")
        calibrate.pack(side="bottom", fill="x", padx=8)
        self.macro_box = ctk.CTkTextbox(tab, font=ctk.CTkFont(family="Consolas", size=13), wrap="none")
        self.macro_box.pack(fill="both", expand=True, padx=8, pady=4)
        ctk.CTkButton(buttons, text="Validar", width=90, command=lambda: self.save_macro(False)).pack(side="left")
        ctk.CTkButton(buttons, text="Guardar macro", command=lambda: self.save_macro(True)).pack(side="left", padx=8)
        ctk.CTkButton(buttons, text="Eliminar", width=90, fg_color="#7f1d1d",
                      command=self.delete_macro).pack(side="left")
        ctk.CTkButton(calibrate, text="Capturar coordenadas (5 s)", command=self.capture_point).pack(side="left")
        ctk.CTkButton(calibrate, text="Capturar imagen…", command=self.capture_image).pack(side="left", padx=8)
        ctk.CTkButton(calibrate, text="Importar imagen…", command=self.import_image).pack(side="left")
        self.calibration = ctk.CTkEntry(calibrate, placeholder_text="Resultado para copiar en la macro")
        self.calibration.pack(side="left", fill="x", expand=True, padx=(8, 0))

    def load_macro(self, key: str) -> None:
        macro = self.app.config_manager.section("macros").get(key) or {
            "nombre": "Mi macro", "descripcion": "", "confirmar_inicio": True,
            "pasos": [{"accion": "captura"}],
        }
        self._set_entry(self.macro_key, "" if key == NEW_ITEM else key)
        set_text(self.macro_box, json.dumps(macro, ensure_ascii=False, indent=2), readonly=False)

    def save_macro(self, store: bool) -> None:
        data = self.app.config_manager.snapshot()
        try:
            macro = json.loads(self.macro_box.get("1.0", "end"))
        except ValueError as exc:
            messagebox.showerror("JSON no válido", str(exc), parent=self)
            return
        errors = validate_macro(macro, data)
        if errors:
            messagebox.showerror("Macro no válida", "\n".join(errors), parent=self)
            return
        if not store:
            self.notify("La macro es válida.")
            return
        key = self.macro_key.get().strip().lower().replace(" ", "_")
        if not key:
            self.notify("Indica un identificador para la macro.", error=True)
            return
        data["macros"][key] = macro
        if self._commit(data, "Macro guardada."):
            self._reload_choices()
            self.macro_choice.set(key)

    def delete_macro(self) -> None:
        key = self.macro_choice.get()
        data = self.app.config_manager.snapshot()
        if key in data["macros"] and messagebox.askyesno("Eliminar macro", f"¿Eliminar «{key}»?", parent=self):
            del data["macros"][key]
            if self._commit(data, "Macro eliminada."):
                self._reload_choices()

    def _calibration_result(self, text: str) -> None:
        self._set_entry(self.calibration, text)

    def _countdown(self, message: str, seconds: int, then) -> None:
        if seconds:
            self.notify(f"{message} en {seconds}…")
            self.after(1000, self._countdown, message, seconds - 1, then)
        else:
            then()

    def capture_point(self) -> None:
        def read() -> None:
            import pyautogui

            x, y = pyautogui.position()
            self._calibration_result(f'"x": {x}, "y": {y}')
            self.notify("Posición capturada.")

        self._countdown("Coloca el ratón sobre el botón; capturo", 5, read)

    def capture_image(self) -> None:
        """Dos esquinas señaladas con el ratón delimitan la imagen de referencia."""
        path = filedialog.asksaveasfilename(parent=self, initialdir=PROJECT_DIR / "imagenes",
                                            defaultextension=".png", filetypes=[("PNG", "*.png")])
        if not path:
            return

        def first() -> None:
            import pyautogui

            corner = pyautogui.position()

            def second() -> None:
                from PIL import ImageGrab

                end = pyautogui.position()
                box = (min(corner.x, end.x), min(corner.y, end.y), max(corner.x, end.x), max(corner.y, end.y))
                if box[2] - box[0] < 8 or box[3] - box[1] < 8:
                    self.notify("Zona demasiado pequeña; repite.", error=True)
                    return
                ImageGrab.grab(bbox=box).save(path)
                self._calibration_result(f'"imagen": {json.dumps(_relative(path), ensure_ascii=False)}')
                self.notify("Imagen guardada.")

            self._countdown("Ahora la esquina INFERIOR DERECHA", 4, second)

        self._countdown("Ratón en la esquina SUPERIOR IZQUIERDA", 4, first)

    def import_image(self) -> None:
        source = filedialog.askopenfilename(parent=self, filetypes=[("Imágenes", "*.png *.jpg *.jpeg")])
        if not source:
            return
        folder = PROJECT_DIR / "imagenes"
        folder.mkdir(exist_ok=True)
        target = folder / Path(source).name
        if Path(source).resolve() != target.resolve():
            if target.exists() and not messagebox.askyesno(
                    "Sustituir", f"Ya existe {target.name}. ¿Sustituirla?", parent=self):
                return
            shutil.copy2(source, target)
        self._calibration_result(f'"imagen": {json.dumps(_relative(str(target)), ensure_ascii=False)}')

    # --- Carga y guardado general ---------------------------------------------
    def _reload_choices(self) -> None:
        config = self.app.config_manager.snapshot()
        for menu, section, loader in ((self.app_choice, "aplicaciones", self.load_app),
                                      (self.macro_choice, "macros", self.load_macro)):
            keys = list(config[section])
            menu.configure(values=[*keys, NEW_ITEM])
            current = menu.get() if menu.get() in keys else (keys[0] if keys else NEW_ITEM)
            menu.set(current)
            loader(current)

    def load(self) -> None:
        config = self.app.config_manager.snapshot()
        voz, ollama, sistema = config["voz"], config["ollama"], config["sistema"]
        self.mic.set(voz["microfono"] or DEFAULT_MIC)
        for entry, value in ((self.vosk, voz["ruta_modelo_vosk"]), (self.wake, voz["palabra_clave"]),
                             (self.variants, ", ".join(voz["variantes_palabra_clave"])),
                             (self.captures, sistema["carpeta_capturas"]), (self.step, str(sistema["paso_volumen"])),
                             (self.ollama_path, ollama["ruta"]), (self.ollama_url, ollama["url"]),
                             (self.ollama_timeout, str(ollama["tiempo_inicio_s"]))):
            self._set_entry(entry, value)
        for label, slider, value in ((self.rate_label, self.rate, voz["velocidad"]),
                                     (self.volume_label, self.volume, voz["volumen"])):
            slider.set(value)
            label.configure(text=label.formatter(value))
        self.model.set(ollama["modelo"])
        for switch, value in ((self.confirm_close, sistema["confirmar_cierre"]),
                              (self.confirm_ai, ollama["confirmar_acciones_ia"])):
            switch.select() if value else switch.deselect()
        set_text(self.webs_box, "\n".join(
            f"{k} | {w['nombre']} | {', '.join(w['alias'])} | {w['url']}" for k, w in config["webs"].items()),
            readonly=False)
        set_text(self.shortcuts_box, "\n".join(
            f"{a['etiqueta']} | {a['tipo']} | {a['destino']}" for a in config["accesos_rapidos"]), readonly=False)
        self._reload_choices()

    def save(self) -> bool:
        """Guarda voz, IA, webs y accesos. Apps y macros tienen su propio botón."""
        data = self.app.config_manager.snapshot()
        mic = self.mic.get()
        try:
            data["voz"].update(
                microfono="" if mic == DEFAULT_MIC else mic,
                ruta_modelo_vosk=self.vosk.get().strip(),
                palabra_clave=self.wake.get().strip().lower(),
                variantes_palabra_clave=_split(self.variants.get(), ","),
                voz_tts=self.voice_ids.get(self.voice.get(), data["voz"]["voz_tts"]),
                velocidad=int(round(self.rate.get())),
                volumen=round(float(self.volume.get()), 2),
            )
            data["sistema"].update(carpeta_capturas=self.captures.get().strip(),
                                   paso_volumen=int(self.step.get()),
                                   confirmar_cierre=bool(self.confirm_close.get()))
            data["ollama"].update(modelo=self.model.get().strip(), ruta=self.ollama_path.get().strip(),
                                  url=self.ollama_url.get().strip(),
                                  tiempo_inicio_s=int(self.ollama_timeout.get()),
                                  confirmar_acciones_ia=bool(self.confirm_ai.get()))
            self._parse_webs(data)
        except ValueError as exc:  # incluye ConfigError y números mal escritos
            self.notify("No se ha guardado", error=True)
            messagebox.showerror("Dato no válido", str(exc), parent=self)
            return False
        return self._commit(data, "Configuración guardada.")


def _split(text: str, separator: str) -> list[str]:
    return [part.strip() for part in text.split(separator) if part.strip()]


def _relative(path: str) -> str:
    try:
        return Path(path).resolve().relative_to(PROJECT_DIR).as_posix()
    except ValueError:
        return str(Path(path))

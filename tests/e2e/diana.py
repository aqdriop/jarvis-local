"""Ventana de prueba: registra lo que recibe de las macros."""
import json
import sys
import tkinter as tk

state = {"texto": "", "azul": 0, "rojo": 0, "rueda": 0, "dobles": 0, "arrastre": 0, "enter": 0}
root = tk.Tk()
root.title("NovaDiana")
root.geometry(sys.argv[2] if len(sys.argv) > 2 else "600x340+200+150")
entry = tk.Entry(root, width=60, font=("Segoe UI", 12))
entry.pack(pady=20)


def press(name):
    state[name] += 1


state["teclas"] = []
entry.bind("<KeyPress>", lambda e: state["teclas"].append(e.char))
blue = tk.Button(root, text="BOTON AZUL", bg="#1144cc", fg="white", font=("Segoe UI", 16),
                 command=lambda: press("azul"))
blue.pack(pady=10)
red = tk.Button(root, text="ROJO 7391", bg="#cc2211", fg="yellow", font=("Consolas", 18),
                command=lambda: press("rojo"))
red.pack(pady=10)

zone = tk.Label(root, text="ZONA", bg="#333333", fg="white", width=40, height=2)
zone.pack(pady=4)
start = [0]
zone.bind("<ButtonPress-1>", lambda e: start.__setitem__(0, e.x_root))
zone.bind("<ButtonRelease-1>", lambda e: state.__setitem__("arrastre", max(state["arrastre"], e.x_root - start[0])))
zone.bind("<Double-Button-1>", lambda e: press("dobles"))
root.bind_all("<MouseWheel>", lambda e: state.__setitem__("rueda", state["rueda"] + e.delta))
entry.bind("<Return>", lambda e: press("enter"))


def dump():
    state["texto"] = entry.get()
    state["cajas"] = {n: [w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()]
                      for n, w in (("azul", blue), ("rojo", red), ("zona", zone), ("caja", entry))}
    with open(sys.argv[1], "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    root.after(200, dump)


entry.focus_force()
root.after(300, dump)
root.mainloop()

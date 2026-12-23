"""Ventana de prueba: registra lo que recibe de las macros."""
import json
import sys
import tkinter as tk

state = {"texto": "", "azul": 0, "rojo": 0}
root = tk.Tk()
root.title("NovaDiana")
root.geometry("600x300+200+150")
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


def dump():
    state["texto"] = entry.get()
    state["cajas"] = {n: [w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()]
                      for n, w in (("azul", blue), ("rojo", red))}
    with open(sys.argv[1], "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    root.after(200, dump)


entry.focus_force()
root.after(300, dump)
root.mainloop()

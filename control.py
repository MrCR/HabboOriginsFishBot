"""Painel de controle do bot: python control.py"""
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

from rooms import room_names

HERE = os.path.dirname(os.path.abspath(__file__))
LINUX = sys.platform != "win32"
ENV = {**os.environ, "PYTHONUNBUFFERED": "1", "QT_QPA_PLATFORM": "xcb"}  # o Qt do opencv não traz o plugin wayland
if LINUX:
    ENV["GAME_DISPLAY"] = os.environ.get("GAME_DISPLAY", ":99")

procs = {}  # nome -> Popen
logs = queue.Queue()


def run(name, args, **kw):
    """Roda um script do projeto e manda a saída para o log."""
    stop(name)
    p = subprocess.Popen([sys.executable, *args], cwd=HERE, env=ENV, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, **kw)
    procs[name] = p

    def pump():
        # a saída do bot também vai para bot.log, que o controle remoto (celular) mostra
        botlog = open(os.path.join(HERE, "bot.log"), "a") if name == "bot" else None
        for line in p.stdout:
            if botlog:  # o console mostra o bot.log (follow_bot_log), assim aparece também o bot aberto pelo remoto
                botlog.write(time.strftime("%H:%M:%S ") + line)
                botlog.flush()
            else:
                logs.put(f"[{name}] {line}")
        logs.put(f"[{name}] encerrado (código {p.wait()})\n")
    threading.Thread(target=pump, daemon=True).start()
    return p


def stop(name):
    p = procs.pop(name, None)
    if p and p.poll() is None:
        p.terminate()
    if name == "bot":
        subprocess.run(["pkill", "-f", "fishing_bot.py"])  # também o que o controle remoto abriu


def running(name):
    if name == "bot":
        return subprocess.run(["pgrep", "-f", "fishing_bot.py"], capture_output=True).returncode == 0
    p = procs.get(name)
    return p is not None and p.poll() is None


def follow_bot_log():
    path = os.path.join(HERE, "bot.log")
    open(path, "a").close()
    with open(path, errors="replace") as f:
        f.seek(0, os.SEEK_END)
        while True:
            line = f.readline()
            if line:
                logs.put(f"[bot] {line}")
            else:
                time.sleep(0.3)


threading.Thread(target=follow_bot_log, daemon=True).start()


root = tk.Tk()
root.title("FishBot")
root.attributes("-topmost", True)
frm = ttk.Frame(root, padding=8)
frm.pack(fill="both", expand=True)

# --- bot ---
debug_var = tk.BooleanVar(value=False)
auto_room_var = tk.BooleanVar(value=True)
bot_btn = ttk.Button(frm, text="▶ Iniciar bot")


def toggle_bot():
    if running("bot"):
        stop("bot")
    else:
        run("bot", ["fishing_bot.py"] + ([] if debug_var.get() else ["--no-debug"])
            + (["--auto-room"] if auto_room_var.get() else []))


bot_btn.configure(command=toggle_bot)
bot_btn.grid(row=0, column=0, sticky="ew")
opts = ttk.Frame(frm)
opts.grid(row=0, column=1, sticky="w")
ttk.Checkbutton(opts, text="Janela de debug", variable=debug_var).pack(side="left")
ttk.Checkbutton(opts, text="Trocar de quarto sozinho", variable=auto_room_var).pack(side="left")

# --- quarto ---
# lista editável: digite um nome novo (ex: INFOBUS_PARK) para cadastrar outro quarto
room_var = tk.StringVar(value=room_names()[0])
room_box = ttk.Combobox(frm, textvariable=room_var, values=room_names(), width=16,
                        postcommand=lambda: room_box.configure(values=room_names()))
room_box.grid(row=1, column=0, sticky="ew")
ttk.Button(frm, text="Salvar referência do quarto",
           command=lambda: run("quarto", ["rooms.py", "capture", room_var.get()])).grid(row=1, column=1, sticky="ew")
ttk.Button(frm, text="Detectar quarto", command=lambda: run("quarto", ["rooms.py"])).grid(row=2, column=1, sticky="ew")
ttk.Button(frm, text="Marcar áreas de pesca do quarto",
           command=lambda: run("quarto", ["rooms.py", "areas", room_var.get()])).grid(row=5, column=0, sticky="ew")
ttk.Button(frm, text="Marcar ponto de espera do quarto",
           command=lambda: run("quarto", ["rooms.py", "spot", room_var.get()])).grid(row=5, column=1, sticky="ew")

# --- Linux: display do jogo e área de transferência ---
if LINUX:
    GAME_DISPLAY = ENV["GAME_DISPLAY"]
    X_SOCKET = f"/tmp/.X11-unix/X{GAME_DISPLAY.lstrip(':')}"

    def open_game(tries=25):
        if not os.path.exists(X_SOCKET):
            if tries == 25:
                logs.put(f"[jogo] abrindo display {GAME_DISPLAY}\n")
                # start_new_session: display e jogo sobrevivem ao fechar o painel
                subprocess.Popen([os.path.join(HERE, "game_display.sh")], cwd=HERE, start_new_session=True)
            if tries:
                root.after(200, open_game, tries - 1)
            else:
                logs.put("[jogo] display não abriu\n")
            return
        logs.put("[jogo] iniciando Habbo pela Steam\n")
        subprocess.Popen(["steam", "steam://rungameid/3809900"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def toggle_hidden():
        # Wayland não deixa um app minimizar janela de outro: pede ao KWin via script
        js = os.path.join(HERE, ".toggle_game.js")
        with open(js, "w") as f:
            f.write('for (const w of workspace.windowList())'
                    f' if (w.caption.endsWith("on {GAME_DISPLAY}")) w.minimized = !w.minimized;')
        q = ["qdbus-qt6", "org.kde.KWin", "/Scripting"]
        try:
            subprocess.run(q + ["org.kde.kwin.Scripting.unloadScript", "fishbot_toggle"], capture_output=True)
            subprocess.run(q + ["org.kde.kwin.Scripting.loadScript", js, "fishbot_toggle"], capture_output=True, check=True)
            subprocess.run(q + ["org.kde.kwin.Scripting.start"], capture_output=True, check=True)
        except (OSError, subprocess.CalledProcessError) as e:
            logs.put(f"[jogo] não deu para esconder/mostrar (só funciona no KDE): {e}\n")

    ttk.Button(frm, text="Abrir jogo", command=open_game).grid(row=2, column=0, sticky="ew")
    ttk.Button(frm, text="Esconder / mostrar jogo", command=toggle_hidden).grid(row=4, column=1, sticky="ew")

    def paste():
        run("colar", ["clip99.py"])
        root.after(60_000, lambda: stop("colar"))  # não deixa a senha disponível para sempre
    ttk.Button(frm, text="Enviar área de transferência ao jogo (60s)", command=paste).grid(
        row=3, column=0, columnspan=2, sticky="ew")

def start_remote():
    if subprocess.run(["pgrep", "-f", "remote.py"], capture_output=True).returncode == 0:
        logs.put("[remoto] já está rodando\n")
    else:
        # sessão própria: continua no ar depois de fechar o painel
        subprocess.Popen([sys.executable, "-u", "remote.py"], cwd=HERE, env=ENV, start_new_session=True,
                         stdout=open(os.path.join(HERE, "remote.log"), "w"), stderr=subprocess.STDOUT)
        time.sleep(1.5)
    with open(os.path.join(HERE, "remote.log")) as f:
        logs.put("".join(f"[remoto] {line}" for line in f.readlines()[-6:]))


ttk.Button(frm, text="Ligar controle remoto (celular)", command=start_remote).grid(row=7, column=0, columnspan=2, sticky="ew")

top_var = tk.BooleanVar(value=True)
ttk.Checkbutton(frm, text="Sempre no topo", variable=top_var,
                command=lambda: root.attributes("-topmost", top_var.get())).grid(row=4, column=0, sticky="w")

# --- log ---
log = tk.Text(frm, height=14, width=70, state="disabled", bg="#111", fg="#ddd")
log.grid(row=6, column=0, columnspan=2, sticky="nsew", pady=(6, 0))
frm.rowconfigure(6, weight=1)
frm.columnconfigure(0, weight=1)
frm.columnconfigure(1, weight=1)


def tick():
    bot_btn.configure(text="■ Parar bot" if running("bot") else "▶ Iniciar bot")
    lines = []
    while not logs.empty():
        lines.append(logs.get())
    if lines:
        log.configure(state="normal")
        log.insert("end", "".join(lines))
        log.delete("1.0", "end-1000l")  # guarda só as últimas 1000 linhas
        log.see("end")
        log.configure(state="disabled")
    root.after(200, tick)


def on_close():
    for name in list(procs):
        stop(name)
    root.destroy()


root.protocol("WM_DELETE_WINDOW", on_close)
tick()
root.mainloop()

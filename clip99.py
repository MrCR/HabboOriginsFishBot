"""Copia a área de transferência do desktop (Wayland) para o display do jogo (:99).

Uso: copie o texto normalmente, rode `python clip99.py` e dê Ctrl+V no jogo.
Fica servindo o texto até você copiar outra coisa dentro do :99 ou apertar Ctrl+C.
"""
import os
import subprocess

from Xlib import X, Xatom, display
from Xlib.protocol import event

text = subprocess.run(["wl-paste", "--no-newline"], capture_output=True, check=True).stdout

d = display.Display(os.environ.get("GAME_DISPLAY", ":99"))
win = d.screen().root.create_window(0, 0, 1, 1, 0, X.CopyFromParent)
CLIPBOARD, TARGETS, UTF8 = (d.intern_atom(a) for a in ("CLIPBOARD", "TARGETS", "UTF8_STRING"))

for sel in (CLIPBOARD, Xatom.PRIMARY):
    win.set_selection_owner(sel, X.CurrentTime)
d.flush()
print(f"{len(text)} bytes prontos para colar no :99 (Ctrl+C para sair)")

owned = 2
while owned:
    e = d.next_event()
    if e.type == X.SelectionClear:
        owned -= 1
    elif e.type == X.SelectionRequest:
        prop = e.property or e.target
        if e.target == TARGETS:
            e.requestor.change_property(prop, Xatom.ATOM, 32, [TARGETS, UTF8, Xatom.STRING])
        elif e.target in (UTF8, Xatom.STRING):
            e.requestor.change_property(prop, e.target, 8, text)
        else:
            prop = X.NONE
        e.requestor.send_event(event.SelectionNotify(
            time=e.time, requestor=e.requestor, selection=e.selection, target=e.target, property=prop))
        d.flush()

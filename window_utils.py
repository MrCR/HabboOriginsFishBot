import os
import sys

import cv2
import numpy as np

# grab(rect) e click(x, y) usam coordenadas relativas à área cliente do jogo.

if sys.platform == "win32":
    WINDOW_TITLE = "Habbo Hotel: Origins"

    import pyautogui
    import win32gui
    from mss import mss

    _sct = mss()

    def get_client_rect(title):
        hwnd = win32gui.FindWindow(None, title)
        if not hwnd:
            raise Exception("Janela não encontrada")

        # retângulo da área cliente (0,0 até w,h)
        left, top, right, bottom = win32gui.GetClientRect(hwnd)

        # converte para coordenadas de tela
        tl = win32gui.ClientToScreen(hwnd, (left, top))
        br = win32gui.ClientToScreen(hwnd, (right, bottom))

        return {
            "left": tl[0],
            "top": tl[1],
            "width": br[0] - tl[0],
            "height": br[1] - tl[1]
        }

    class GameWindow:
        def __init__(self, title):
            self.title = title

        def size(self):
            r = get_client_rect(self.title)
            return r["width"], r["height"]

        def grab(self, x, y, w, h):
            c = get_client_rect(self.title)
            img = np.array(_sct.grab({"left": c["left"] + x, "top": c["top"] + y, "width": w, "height": h}))
            return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

        def click(self, x, y):
            c = get_client_rect(self.title)
            pyautogui.moveTo(c["left"] + x, c["top"] + y, 0.2)
            pyautogui.click()

        def press(self, key):
            pyautogui.press(key)

        def hover(self, x, y):
            c = get_client_rect(self.title)
            pyautogui.moveTo(c["left"] + x, c["top"] + y, 0.2)

        def double_click(self, x, y):
            c = get_client_rect(self.title)
            pyautogui.moveTo(c["left"] + x, c["top"] + y, 0.2)
            pyautogui.doubleClick()

        def key_down(self, key):
            pyautogui.keyDown(key)

        def mouse_down(self, x, y):
            self.hover(x, y)
            pyautogui.mouseDown()

        def mouse_up(self):
            pyautogui.mouseUp()

        def key_up(self, key):
            pyautogui.keyUp(key)

else:
    import time
    from Xlib import XK, X, display
    from Xlib.ext import xtest

    WINDOW_TITLE = "Habbo Origins"  # no Proton o título é "Habbo Origins: Keystone"; busca por trecho

    def _default_display():
        # o :99 do game_display.sh, se estiver aberto (o Xwayland usa socket abstrato, sem arquivo em /tmp)
        try:
            display.Display(":99").close()
            return ":99"
        except Exception:
            return os.environ.get("DISPLAY")

    # Display onde o jogo roda: GAME_DISPLAY, senão o :99 aberto, senão o DISPLAY atual
    GAME_DISPLAY = os.environ.get("GAME_DISPLAY") or _default_display()

    class GameWindow:
        def __init__(self, title):
            self.d = display.Display(GAME_DISPLAY)
            self.root = self.d.screen().root
            self.win = self._find(self.root, title)
            if self.win is None:
                raise Exception(f"Janela com '{title}' não encontrada no display {GAME_DISPLAY}")

        def _find(self, win, title):
            # busca recursiva: sem window manager não existe _NET_CLIENT_LIST
            name = win.get_wm_name()
            if isinstance(name, str) and title in name:
                return win
            for child in win.query_tree().children:
                found = self._find(child, title)
                if found:
                    return found
            return None

        def size(self):
            g = self.win.get_geometry()
            return g.width, g.height

        def grab(self, x, y, w, h):
            raw = self.win.get_image(x, y, w, h, X.ZPixmap, 0xFFFFFFFF)
            return np.frombuffer(raw.data, np.uint8).reshape(h, w, 4)[..., :3].copy()

        def double_click(self, x, y):
            # um click() leva ~0,4 s (chegar + parar em cima); dois seguidos não contam como duplo clique
            self.click(x, y)
            time.sleep(0.08)
            xtest.fake_input(self.d, X.ButtonPress, 1)
            self.d.sync()
            time.sleep(0.03)
            xtest.fake_input(self.d, X.ButtonRelease, 1)
            self.d.sync()

        def click(self, x, y):
            self.hover(x, y)
            time.sleep(0.15)
            xtest.fake_input(self.d, X.ButtonPress, 1)
            self.d.sync()
            time.sleep(0.05)
            xtest.fake_input(self.d, X.ButtonRelease, 1)
            self.d.sync()

        def hover(self, x, y):
            pos = self.root.translate_coords(self.win, x, y)  # cliente -> root
            # igual ao pyautogui.moveTo(..., 0.2): o jogo (~25 FPS) precisa ver o mouse chegando
            # e parado em cima do alvo antes do clique, senão ignora
            start = self.root.query_pointer()
            for i in range(1, 11):
                xtest.fake_input(self.d, X.MotionNotify,
                                 x=start.root_x + (pos.x - start.root_x) * i // 10,
                                 y=start.root_y + (pos.y - start.root_y) * i // 10)
                self.d.sync()
                time.sleep(0.02)

        def press(self, key):
            # vai para a janela sob o ponteiro (no :99 não há window manager; o bot já clicou no jogo)
            self._key(XK.string_to_keysym(key))

        def _key(self, keysym):
            code = self.d.keysym_to_keycode(keysym)
            if not code:
                return
            # maiúsculas e símbolos ficam no 2º nível da tecla: segura Shift
            shift = self.d.keycode_to_keysym(code, 0) != keysym
            shift_code = self.d.keysym_to_keycode(XK.XK_Shift_L)
            if shift:
                xtest.fake_input(self.d, X.KeyPress, shift_code)
            xtest.fake_input(self.d, X.KeyPress, code)
            self.d.sync()
            time.sleep(0.03)
            xtest.fake_input(self.d, X.KeyRelease, code)
            if shift:
                xtest.fake_input(self.d, X.KeyRelease, shift_code)
            self.d.sync()

        def type_text(self, text):
            # Latin-1 (inclui á, ç, ê...): o keysym é o próprio código do caractere
            for ch in text:
                if ord(ch) < 256:
                    self._key(ord(ch))
                    time.sleep(0.02)

        def press_special(self, name):
            """Enter, Escape, BackSpace..."""
            self._key(XK.string_to_keysym(name))

        def key_down(self, key):
            xtest.fake_input(self.d, X.KeyPress, self.d.keysym_to_keycode(XK.string_to_keysym(key)))
            self.d.sync()

        def mouse_down(self, x, y):
            self.hover(x, y)
            time.sleep(0.15)
            xtest.fake_input(self.d, X.ButtonPress, 1)
            self.d.sync()

        def mouse_up(self):
            xtest.fake_input(self.d, X.ButtonRelease, 1)
            self.d.sync()

        def key_up(self, key):
            xtest.fake_input(self.d, X.KeyRelease, self.d.keysym_to_keycode(XK.string_to_keysym(key)))
            self.d.sync()

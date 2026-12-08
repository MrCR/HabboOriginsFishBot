"""Reconhecimento de quarto e áreas de pesca.

Salvar referência (fique no quarto, câmera na posição padrão):
    python rooms.py capture GARDEN
Marcar as áreas de pesca do quarto com o mouse (pode marcar várias):
    python rooms.py areas GARDEN
Testar qual quarto está aberto agora:
    python rooms.py
"""
import json
import os
import re
import sys

import cv2

ROOMS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rooms")
AREAS_FILE = os.path.join(ROOMS_DIR, "areas.json")

# Áreas de pesca (x, y, largura, altura) relativas à área cliente; rooms/areas.json tem prioridade
DEFAULT_AREAS = {
    "GARDEN": [[145, 270, 470, 215]],
    # tela toda abaixo dos balões de chat, sem a caixa "Ponto de Pesca" do canto direito
    "SNOUTHILL_PIER": [[0, 180, 790, 300], [790, 180, 170, 190]],
    # lago do chafariz (2 partes: o jato do chafariz no meio parece sombra de peixe),
    # canal da ponte, lago do ônibus (sem a caixa "Ponto de Pesca")
    "INFOBUS_PARK": [[285, 280, 62, 70], [395, 295, 55, 55], [145, 360, 160, 65], [780, 200, 180, 170]],
}

# Ponto de espera perto da água: o boneco longe não anda até o peixe no clique
DEFAULT_SPOTS = {
    "GARDEN": [420, 385],
    "SNOUTHILL_PIER": [450, 385],
    "INFOBUS_PARK": [395, 365],
}
SPOTS_FILE = os.path.join(ROOMS_DIR, "spots.json")

MIN_SCORE = 0.5
_SIZE = (240, 120)


def load_areas():
    areas = dict(DEFAULT_AREAS)
    if os.path.exists(AREAS_FILE):
        with open(AREAS_FILE) as f:
            areas.update(json.load(f))
    return areas


def load_spots():
    spots = dict(DEFAULT_SPOTS)
    if os.path.exists(SPOTS_FILE):
        with open(SPOTS_FILE) as f:
            spots.update(json.load(f))
    return spots


def room_names():
    names = set(load_areas())
    if os.path.isdir(ROOMS_DIR):
        names |= {f[:-4] for f in os.listdir(ROOMS_DIR) if f.endswith(".png")}
    return sorted(names)


def _prep(frame):
    # tira a barra inferior (igual em todos os quartos) e reduz: avatares e balões viram ruído pequeno
    h = frame.shape[0]
    gray = cv2.cvtColor(frame[: int(h * 0.88)], cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, _SIZE, interpolation=cv2.INTER_AREA)


_refs = {}


def _load_refs():
    if not _refs and os.path.isdir(ROOMS_DIR):
        for f in os.listdir(ROOMS_DIR):
            img = cv2.imread(os.path.join(ROOMS_DIR, f)) if f.endswith(".png") else None
            if img is not None:
                _refs[f[:-4]] = _prep(img)
    return _refs


def detect_room(frame):
    """Recebe o frame da área cliente inteira; devolve (nome, score) ou (None, score)."""
    cur = _prep(frame)
    best, best_score = None, -1.0
    for name, ref in _load_refs().items():
        score = float(cv2.matchTemplate(cur, ref, cv2.TM_CCOEFF_NORMED)[0][0])
        if score > best_score:
            best, best_score = name, score
    return (best if best_score >= MIN_SCORE else None), best_score


def _full_frame(game):
    w, h = game.size()
    return game.grab(0, 0, w, h)


if __name__ == "__main__":
    from window_utils import WINDOW_TITLE, GameWindow

    game = GameWindow(WINDOW_TITLE)
    cmd = sys.argv[1] if len(sys.argv) > 1 else None

    if cmd in ("capture", "areas", "spot"):
        name = sys.argv[2].strip().upper().replace(" ", "_") if len(sys.argv) > 2 else ""
        if not re.fullmatch(r"[A-Z0-9_]+", name):
            sys.exit("Nome de quarto inválido: use letras, números e _ (ex: INFOBUS_PARK)")
        os.makedirs(ROOMS_DIR, exist_ok=True)
        frame = _full_frame(game)

        if cmd == "spot":
            clicked = []
            title = f"{name}: clique no ponto de espera perto da agua (ESC cancela)"
            cv2.imshow(title, frame)
            cv2.setMouseCallback(title, lambda ev, x, y, *_: ev == cv2.EVENT_LBUTTONDOWN and clicked.append([x, y]))
            while not clicked and cv2.waitKey(50) != 27:
                pass
            cv2.destroyAllWindows()
            if not clicked:
                sys.exit("Nada salvo.")
            saved = {}
            if os.path.exists(SPOTS_FILE):
                with open(SPOTS_FILE) as f:
                    saved = json.load(f)
            saved[name] = clicked[0]
            with open(SPOTS_FILE, "w") as f:
                json.dump(saved, f, indent=2)
            print(f"Ponto de espera de {name}: {clicked[0]}")
        elif cmd == "capture":
            cv2.imwrite(os.path.join(ROOMS_DIR, f"{name}.png"), frame)
            print(f"Referência salva: rooms/{name}.png")
        else:
            title = f"{name}: arraste cada area e aperte ENTER; ESC termina"
            rects = [list(map(int, r)) for r in cv2.selectROIs(title, frame, showCrosshair=False)]
            cv2.destroyAllWindows()
            if not rects:
                sys.exit("Nenhuma área marcada, nada salvo.")
            saved = {}
            if os.path.exists(AREAS_FILE):
                with open(AREAS_FILE) as f:
                    saved = json.load(f)
            saved[name] = rects
            with open(AREAS_FILE, "w") as f:
                json.dump(saved, f, indent=2)
            print(f"{len(rects)} área(s) salva(s) para {name}: {rects}")
            if not os.path.exists(os.path.join(ROOMS_DIR, f"{name}.png")):
                cv2.imwrite(os.path.join(ROOMS_DIR, f"{name}.png"), frame)
                print(f"Referência do quarto também salva: rooms/{name}.png")
    else:
        if not _load_refs():
            sys.exit("Nenhuma referência em rooms/. Use: python rooms.py capture <QUARTO>")
        print("Quarto detectado (nome, score):", detect_room(_full_frame(game)))

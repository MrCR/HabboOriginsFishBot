"""Buracos de pesca (mobis) no quarto próprio: achar por tipo, escolher o tipo que rende peixe faltando,
andar até um tile vizinho livre e pescar com duplo clique (o boneco não anda sozinho até o buraco).

Teste numa captura: python holes.py print.png
"""
import os
import sys
from datetime import datetime, timezone

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
# modelo em nav/ -> grupo de peixes no fish_data.json (location, ou event para o Arctic)
HOLE_TYPES = {
    "hole_arctic": {"event": "arcticdawn"},
    "hole_glukko": {"location": "Glukko Hole"},
    "hole_deepgrove": {"location": "Deepgrove Hole"},
    "hole_sandy": {"location": "Guest Room"},
}
MATCH = 0.75
FLOOR = (100, 151, 151)   # cor do chão do quarto (BGR)
# tiles vizinhos na grade isométrica (tile de 32x16 px)
NEIGHBORS = [(16, 8), (-16, 8), (16, -8), (-16, -8)]
_tpl = {}


def find_holes(frame):
    """[(tipo, (x, y) centro)] de todos os buracos visíveis."""
    out = []
    for kind in HOLE_TYPES:
        if kind not in _tpl:
            _tpl[kind] = cv2.imread(os.path.join(HERE, "nav", f"{kind}.png"))
        t = _tpl[kind]
        r = cv2.matchTemplate(frame, t, cv2.TM_CCOEFF_NORMED)
        pts = []
        ys, xs = np.nonzero(r >= MATCH)
        for y, x in sorted(zip(ys, xs), key=lambda p: -r[p]):
            if all(abs(x - px) > 10 or abs(y - py) > 6 for px, py in pts):
                pts.append((x, y))
        out += [(kind, (int(x) + t.shape[1] // 2, int(y) + t.shape[0] // 2)) for x, y in pts]
    return out


HOLE_ROTATE = 3600  # s em cada tipo de buraco com peixe faltando


def _fish_of(kind, fish):
    sel = HOLE_TYPES[kind]
    if "event" in sel:
        return [f for f in fish if f.get("event") == sel["event"]]
    return [f for f in fish if f.get("location") == sel["location"] and not f.get("event")]


def best_kinds(present, now=None):
    """Tipos presentes ordenados pelos peixes que faltam e estão ativos agora (o primeiro é o alvo)."""
    from fish_map import SKIP_FILE, active, caught, load_fish
    now = now or datetime.now(timezone.utc)
    fish, have = load_fish(), caught() | caught(SKIP_FILE)
    score = {k: sum(1 for f in _fish_of(k, fish) if active(f, now) and f["name"].lower() not in have)
             for k in present}
    # os peixes que faltam valem o dia todo: um tipo por vez, trocando a cada HOLE_ROTATE s, para todos terem chance
    wanted = [k for k in present if score[k] > 0]
    if wanted:
        first = wanted[int(now.timestamp() // HOLE_ROTATE) % len(wanted)]
        return [first] + sorted((k for k in present if k != first), key=lambda k: -score[k]), score
    return list(present), score


def stand_point(frame, hole, holes):
    """Tile de chão livre ao lado do buraco para o boneco ficar."""
    for dx, dy in NEIGHBORS:
        x, y = hole[0] + dx, hole[1] + dy
        if not (0 <= x < frame.shape[1] and 0 <= y < frame.shape[0]):
            continue
        if any(abs(x - hx) < 10 and abs(y - hy) < 6 for _, (hx, hy) in holes):
            continue
        patch = frame[y - 1:y + 2, x - 1:x + 2].astype(np.int16)
        if (np.abs(patch - FLOOR).max(axis=2) <= 18).all():
            return x, y
    return None


if __name__ == "__main__":
    for path in sys.argv[1:]:
        f = cv2.imread(path)
        holes = find_holes(f)
        kinds = sorted({k for k, _ in holes})
        order, score = best_kinds(kinds) if kinds else ([], {})
        print(path, {k: sum(1 for kk, _ in holes if kk == k) for k in kinds}, "faltando agora:", score)
        for kind, c in holes[:5]:
            print("  ", kind, c, "ficar em", stand_point(f, c, holes))

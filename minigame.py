"""Minigame "Hook Havoc - Hold the Line": manter o ponteiro no meio com Q/E até a barra verde encher.

Tudo é medido em proporção à barra verde/vermelha, então funciona em qualquer zoom.
Teste numa imagem: python minigame.py print.png
"""
import sys

import cv2
import numpy as np

KEY_LEFT = "q"   # tecla que empurra o ponteiro para a esquerda (se estiver invertido, troque)
KEY_RIGHT = "e"
DEAD_ZONE = 6     # graus de inclinação do ponteiro tolerados sem apertar nada


def _bar(hsv):
    """Barra de progresso: faixa larga com verde à esquerda e vermelho escuro à direita."""
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    green = (h >= 45) & (h <= 75) & (s > 150) & (v > 100)
    red = ((h <= 8) | (h >= 170)) & (s > 150) & (v > 50) & (v < 190)
    n, _, stats, _ = cv2.connectedComponentsWithStats((green | red).astype(np.uint8))
    best = None
    for x, y, w, bh, area in stats[1:]:
        if w >= 40 and w > 5 * bh and area > 0.6 * w * bh and (best is None or w > best[2]):
            # verde tem que começar no canto esquerdo da barra (ou ela estar toda vermelha)
            row = y + bh // 2
            if green[row, x:x + 3].any() or not green[row, x:x + w].any():
                best = (x, y, w, bh)
    if best is None:
        return None, 0.0
    x, y, w, bh = best
    progress = float(green[y + bh // 2, x:x + w].mean())
    return best, progress


def find_minigame(frame):
    """Devolve None ou {"progress": 0..1, "offset": ângulo do ponteiro em graus, "dial": (x,y,w,h)}."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    bar, progress = _bar(hsv)
    if bar is None:
        return None
    bx, by, bw, bh = bar

    # o mostrador fica logo abaixo da barra (medido no vídeo: de 0.25 a 1.05 larguras de barra)
    y0, y1 = by + bh + int(0.25 * bw), by + bh + int(1.05 * bw)
    x0, x1 = bx, bx + bw
    roi = hsv[y0:y1, x0:x1]
    if roi.size == 0:
        return None

    blue = (roi[..., 0] >= 95) & (roi[..., 0] <= 115) & (roi[..., 1] > 100) & (roi[..., 2] > 120)
    ys, xs = np.nonzero(blue)
    if len(xs) < 0.02 * roi.shape[0] * roi.shape[1]:
        return None
    dx0, dx1, dy0, dy1 = xs.min(), xs.max(), ys.min(), ys.max()
    dial_w = dx1 - dx0 + 1

    # ponteiro: pixels quase brancos dentro do miolo azul (a borda cinza do mostrador fica de fora)
    inner = roi[dy0:dy1, dx0 + dial_w // 8:dx1 - dial_w // 8]
    if inner.size == 0:  # mancha azul de uma linha só (falso positivo)
        return None
    white = ((inner[..., 1] < 60) & (inner[..., 2] > 225)).astype(np.uint8)
    # só a maior mancha branca: pedaços do aro cinza claro também passam no filtro
    n, labels, stats, _ = cv2.connectedComponentsWithStats(white)
    if n < 2:
        return None
    wy, wx = np.nonzero(labels == 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if len(wx) < 3:
        return None
    # inclinação = ponta (30% de cima) menos base (30% de baixo, junto ao pino central)
    span = wy.max() - wy.min()
    if span < 3:
        return None
    tip = wy <= wy.min() + 0.3 * span
    base = wy >= wy.max() - 0.3 * span
    angle = np.degrees(np.arctan2(wx[tip].mean() - wx[base].mean(), wy[base].mean() - wy[tip].mean()))

    return {
        "progress": progress,
        "offset": float(angle),  # graus: 0 = em pé, + = direita, - = esquerda
        "dial": (x0 + dx0, y0 + dy0, dial_w, dy1 - dy0 + 1),
    }


LOOKAHEAD = 0.4   # s à frente: o ponteiro tem inércia e passava do centro com a tecla ainda apertada
VEL_WINDOW = 0.3  # s de histórico para medir a velocidade
_history = []     # (t, ângulo)


def key_for(state, now=None):
    """Qual tecla apertar para trazer o ponteiro de volta ao meio (ou None), pelo ângulo previsto."""
    import time
    now = time.time() if now is None else now
    _history.append((now, state["offset"]))
    while _history and now - _history[0][0] > 1:
        _history.pop(0)
    old = [h for h in _history if now - h[0] >= VEL_WINDOW]
    t0, o0 = old[-1] if old else _history[0]
    vel = (state["offset"] - o0) / (now - t0) if now > t0 else 0.0
    predicted = state["offset"] + vel * LOOKAHEAD
    if predicted > DEAD_ZONE:
        return KEY_LEFT
    if predicted < -DEAD_ZONE:
        return KEY_RIGHT
    return None


if __name__ == "__main__":
    for path in sys.argv[1:]:
        st = find_minigame(cv2.imread(path))
        print(path, "sem minigame" if st is None else
              f"progresso={st['progress']:.0%} angulo={st['offset']:+.0f} tecla={key_for(st)}")

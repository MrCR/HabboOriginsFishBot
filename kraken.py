"""Evento do Kraken.

Fase 1 "Caçada: acerte o olho vermelho dele!": clicar no olho, que fica preso abaixo do texto "Ponto fraco!".
Fase 2 "Puxe-o para cima!": janela "TODOS JUNTOS"; o próprio jogo mostra SEGURE (seta >) ou SOLTE (seta <)
para o Espaço. Teste numa captura: python kraken.py print.png
"""
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EYE_OFFSET = (4, 43)        # olho em relação ao centro do texto "Ponto fraco!" (medido: ±3 px)
ARROW_OFFSET = (-47, 130)   # seta SEGURE/SOLTE em relação ao centro do título "TODOS JUNTOS"
_tpl = {}


def _t(name):
    if name not in _tpl:
        _tpl[name] = cv2.imread(os.path.join(HERE, "nav", f"{name}.png"))
    return _tpl[name]


def _best(img, tpl, method=cv2.TM_CCOEFF_NORMED):
    if img.shape[0] < tpl.shape[0] or img.shape[1] < tpl.shape[1]:
        return 0.0, (0, 0)
    _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(img, tpl, method))
    return score, loc


def _red_text(img):
    # o texto "Ponto fraco!" é vermelho-escuro: compara só essa cor, o fundo (água, píer, Kraken) varia
    return (np.abs(img.astype(np.int16) - (0x30, 0x3e, 0xa2)).max(axis=2) <= 28).astype(np.uint8) * 255


def event_active(frame):
    """Banner do evento (barra "Ondas") na tela."""
    return _best(frame[:200], _t("ondas"))[0] >= 0.85


def weak_spot(frame):
    """Onde clicar no olho do Kraken, ou None."""
    t = _t("ponto_fraco")
    score, (x, y) = _best(_red_text(frame), _red_text(t), cv2.TM_CCORR_NORMED)
    if score < 0.8:
        return None
    return x + t.shape[1] // 2 + EYE_OFFSET[0], y + t.shape[0] // 2 + EYE_OFFSET[1]


def pull_action(frame):
    """('hold' | 'release', posição da seta) na janela TODOS JUNTOS, ou None se ela não está aberta."""
    t = _t("todos_juntos")
    score, (x, y) = _best(frame, t)
    if score < 0.85:
        return None
    ax, ay = x + t.shape[1] // 2 + ARROW_OFFSET[0], y + t.shape[0] // 2 + ARROW_OFFSET[1]
    region = frame[max(0, ay - 30):ay + 30, max(0, ax - 30):ax + 30]
    hold, _ = _best(region, _t("segure"))
    release, _ = _best(region, _t("solte"))
    if max(hold, release) < 0.7:
        return None
    return ("hold" if hold > release else "release"), (ax, ay)


if __name__ == "__main__":
    for path in sys.argv[1:]:
        f = cv2.imread(path)
        print(path, "evento" if event_active(f) else "-", "olho:", weak_spot(f), "puxar:", pull_action(f))

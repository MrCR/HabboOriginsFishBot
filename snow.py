"""Evento da neve: pega bola no "Monte de Neve" e arremessa no "Boneco de Neve".

Monte e boneco só você vê e o boneco troca de skin a cada acerto, então o bot não reconhece
o desenho: procura manchas cor de neve e clica nelas. O painel do canto inferior
direito diz o que é. O boneco revida em quem acertou: antes da bola chegar aparece um
quadrado vermelho no chão, e o bot sai de cima dele.
"""
import time

import cv2
import numpy as np

from navigator import find

SCENE_BOTTOM = 480          # acima da barra de ferramentas
WALK_TIME = 3               # s andando até o lado do monte/boneco
HOVER_WAIT = 0.4            # s para o painel trocar depois de passar o mouse
TILE = (32, 16)             # um piso na diagonal isométrica


def event_active(frame):
    return find(frame, "neve_icone", 0.8) is not None


def _blobs(mask, min_area):
    n, _, st, c = cv2.connectedComponentsWithStats(mask)
    return [(st[i], c[i]) for i in range(1, n) if st[i][4] >= min_area]


def candidates(frame):
    """Manchas cor de neve (monte, boneco e o que mais for branco-azulado), maiores primeiro."""
    hsv = cv2.cvtColor(frame[:SCENE_BOTTOM], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (85, 8, 190), (125, 80, 255))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))  # o boneco é pontilhado
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))   # tira os flocos
    mask[370:, 780:] = 0  # painel de informação (canto inferior direito)
    mask[:65, :200] = 0   # ícones dos eventos (clicar leva para o quarto do evento, fora daqui)
    card = find(frame, "neve_icone", 0.8)
    if card and card[0] > 600:  # cartão "Blizzard Flurry!" no canto direito (tem botão "Ir")
        mask[:card[1] + 120, card[0] - 40:] = 0
    found = [(int(c[0]), int(c[1]), int(st[1] + st[3]), int(st[4])) for st, c in _blobs(mask, 80)]
    return sorted(found, key=lambda b: -b[3])


def danger_tile(frame):
    """Centro do quadrado vermelho onde a bola do boneco vai cair, ou None."""
    hsv = cv2.cvtColor(frame[:SCENE_BOTTOM], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (0, 150, 180), (10, 255, 255)) | cv2.inRange(hsv, (170, 150, 180), (180, 255, 255))
    for st, c in _blobs(mask, 120):
        # piso em losango (~45% da caixa); o prédio vermelho cortado no topo da tela tem o mesmo tamanho
        if 25 <= st[2] <= 40 and 10 <= st[3] <= 22 and st[1] > 0 and st[4] >= 0.4 * st[2] * st[3]:
            return int(c[0]), int(c[1])
    return None


def _is_water(frame, x, y):
    h, s, v = cv2.cvtColor(frame[y:y + 1, x:x + 1], cv2.COLOR_BGR2HSV)[0, 0]
    return 90 <= h <= 130 and s >= 60


def _floor_near(frame, x, y, avoid=None):
    """Um piso vizinho de (x, y) que não é água nem o quadrado vermelho."""
    H, W = frame.shape[:2]
    for dx, dy in ((TILE[0] // 2, TILE[1] // 2), (-TILE[0] // 2, TILE[1] // 2),
                   (TILE[0] // 2, -TILE[1] // 2), (-TILE[0] // 2, -TILE[1] // 2),
                   (TILE[0], TILE[1]), (-TILE[0], TILE[1]), (TILE[0], -TILE[1]), (-TILE[0], -TILE[1])):
        px, py = x + dx, y + dy
        if not (0 <= px < W and 0 <= py < SCENE_BOTTOM) or _is_water(frame, px, py):
            continue
        if avoid and abs(px - avoid[0]) < 20 and abs(py - avoid[1]) < 12:
            continue
        return px, py
    return None


holding = False  # bola na mão
last_ok = None  # último lugar confirmado pelo painel (clicar de novo nele não muda o painel)
not_target = {}  # (x//20, y//20) -> quando o painel disse que não era monte/boneco
SKIP_FOR = 300    # s sem passar o mouse de novo nessas manchas (barco, decoração)


def _grab(game):
    w, h = game.size()
    return game.grab(0, 0, w, h)


def step(game, frame):
    """Uma jogada do evento. Bloqueia alguns segundos."""
    global holding, last_ok
    tile = holding and danger_tile(frame)  # sem bola na mão a bolada só atordoa: não vale perder tempo desviando
    if tile:
        dest = _floor_near(frame, tile[0], tile[1], avoid=tile)
        if dest:
            dest = _floor_near(frame, *dest, avoid=tile) or dest  # dois pisos de distância
            print("Neve: desviando da bola em", tile)
            game.click(*dest)
            time.sleep(1)
        else:
            holding = False  # sem para onde fugir: vai levar a bolada e perder a bola da mão
        return

    want = "boneco_neve" if holding else "monte_neve"
    for x, y, bottom, _ in candidates(frame):
        key = (x // 20, y // 20, want)
        if time.time() - not_target.get(key, 0) < SKIP_FOR:
            continue
        before = _grab(game)[370:, 780:]
        game.click(x, y)  # o painel de informação mostra o item selecionado (clique), não o do mouse em cima
        time.sleep(HOVER_WAIT)
        after = _grab(game)
        # painel não mudou (clique caiu no chão/num usuário/bot do derby): o nome nele é de um clique antigo
        if (key != last_ok and cv2.absdiff(before, after[370:, 780:]).max() < 40) or not find(after, want, 0.8):
            not_target[key] = time.time()
            continue
        last_ok = key
        stand = not holding and _floor_near(frame, x, bottom - TILE[1] // 2)  # arremesso vale de qualquer lugar
        if stand:
            game.click(*stand)
            time.sleep(WALK_TIME)
        game.double_click(x, y)
        time.sleep(1.5)
        if holding:
            # se levou bolada antes, a mão estava vazia e o duplo clique não fez nada: de todo jeito
            # volta para o monte, então uma bola perdida custa só essa tentativa
            print("Neve: bola no boneco em", (x, y))
            holding = False
        else:
            # pegou a bola se o monte sumiu
            holding = not any(abs(cx - x) < 10 and abs(cy - y) < 10 for cx, cy, _, _ in candidates(_grab(game)))
            print("Neve: " + ("peguei bola no monte em" if holding else "não consegui pegar no monte em"), (x, y))
        return
    if holding:
        holding = False  # nenhum boneco à vista: talvez a bola nem esteja na mão; recomeça pelo monte

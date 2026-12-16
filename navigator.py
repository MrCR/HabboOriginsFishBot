"""Troca de quarto pelo navegador do jogo, procurando os itens da lista por imagem (pasta nav/).

Teste: python navigator.py GARDEN
"""
import os
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
NAV_ICON = (720, 513)   # botão do navegador na barra inferior
HOTEL_NAV_ICON = (523, 505)  # o mesmo botão na tela do hotel (fora de quarto)
SCROLL_CLICKS = 3       # cliques na seta por tentativa (o jogo rola enquanto segura; cada clique desce um pouco)
MAX_SCROLLS = 15
LIST_BOTTOM = 370      # y onde termina a lista do navegador (abaixo fica a prévia do quarto)

# quarto -> passos; (modelo, dx) clica dx px à direita do item (ex: o "Abrir" da categoria)
ROUTES = {
    "INFOBUS_PARK": ["tab_publicos", "infobus_park"],
    "GARDEN": ["tab_publicos", "jardim_flutuante"],
    "SNOUTHILL_PIER": ["tab_publicos", ("fora_do_hotel", 220), "snouthill_pier"],
    "MEU_QUARTO": ["tab_hospedes", "meus", "pesca"],  # o seu quarto "Pesca", com os buracos de pesca
}
# nome do quarto no site (fish_data.json) -> quarto do bot
SITE_ROOMS = {"Infobus Park": "INFOBUS_PARK", "Port Hana": "GARDEN", "Snouthill Pier": "SNOUTHILL_PIER",
              # buracos de pesca (mobis) no seu quarto
              "Glukko Hole": "MEU_QUARTO", "Deepgrove Hole": "MEU_QUARTO", "Guest Room": "MEU_QUARTO"}

TEXT = {"infobus_park", "jardim_flutuante", "fora_do_hotel", "snouthill_pier", "public_rooms", "fechar",
        "tab_hospedes", "tab_publicos", "meus", "pesca", "discovered"}
_tpl = {}


def _dark(img):
    # texto escuro: o fundo do item muda (cinza/verde/selecionado), as letras não
    return (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) < 110).astype(np.uint8) * 255


def find(frame, name, threshold=0.85):
    """Centro do item na tela, ou None."""
    if name not in _tpl:
        _tpl[name] = cv2.imread(os.path.join(HERE, "nav", f"{name}.png"))
    t = _tpl[name]
    if name in TEXT:
        # só a lista: o painel de prévia embaixo repete o nome do quarto selecionado
        res = cv2.matchTemplate(_dark(frame[:LIST_BOTTOM]), _dark(t), cv2.TM_CCORR_NORMED)
    else:
        res = cv2.matchTemplate(frame, t, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(res)
    return (x + t.shape[1] // 2, y + t.shape[0] // 2) if score >= threshold else None


def _grab(game):
    w, h = game.size()
    return game.grab(0, 0, w, h)


def _seek(game, name, back=True):
    """Acha o item na lista: volta para "Public Rooms" se estiver numa subcategoria e desce a lista."""
    frame = _grab(game)
    pos = find(frame, name)
    if pos:
        return pos
    back = back and find(frame, "public_rooms")
    if back:
        game.click(back[0] - 26, back[1])  # só a seta "◀◀" volta; clicar no texto não faz nada
        time.sleep(2)
        pos = find(_grab(game), name)
        if pos:
            return pos
    for _ in range(MAX_SCROLLS):
        arrow = find(_grab(game), "scroll_down")
        if not arrow:
            return None
        for _ in range(SCROLL_CLICKS):
            game.click(*arrow)
        time.sleep(0.3)
        pos = find(_grab(game), name)
        if pos:
            return pos
    return None


def _nav_open(frame):
    # as abas sempre aparecem com o navegador aberto ("Ir" e "Public Rooms" dependem da tela dentro dele)
    return bool(find(frame, "tab_publicos") or find(frame, "tab_hospedes"))


def _open_nav(game):
    for icon in (NAV_ICON, HOTEL_NAV_ICON):
        if _nav_open(_grab(game)):
            return True
        game.click(*icon)
        for _ in range(16):  # jogo lento (1 QPS) leva uns 5 s para abrir o navegador
            time.sleep(0.5)
            if _nav_open(_grab(game)):
                return True
    return False


def navigate(game, room, detect_room, timeout=20):
    """Vai para o quarto. Devolve True quando o reconhecimento de quarto confirmar a chegada."""
    if room not in ROUTES:
        print(f"Sem caminho no navegador para {room}")
        return False

    if not _open_nav(game):
        print("Navegador: não abriu")
        return False

    steps = ROUTES[room]
    last = steps[-1] if isinstance(steps[-1], str) else steps[-1][0]
    if find(_grab(game), last):  # o navegador lembra a subcategoria aberta: vai direto ao quarto
        steps = steps[-1:]
    # com lag a lista se mexe e às vezes abre a categoria errada (Habbo Club): refaz o caminho do começo
    for attempt in range(2):
        dx = 0
        for step in steps:
            opened = dx  # depois de clicar em "Abrir" não volta para Public Rooms (fecharia a categoria abrindo)
            name, dx = step if isinstance(step, tuple) else (step, 0)
            pos = _seek(game, name, back=not opened)
            for _ in range(4):  # com o jogo lento (1 QPS) a lista demora vários segundos a abrir depois do clique anterior
                if pos:
                    break
                time.sleep(3)
                pos = _seek(game, name, back=False)  # voltar fecharia a categoria que ainda está abrindo
            if pos is None:
                print(f"Navegador: não achei '{name}'")
                break
            # com lag a lista ainda rola depois dos cliques na seta: confere a posição de novo antes de clicar
            # (clicar no lugar velho abria a categoria de baixo, "Corredores do Hotel")
            # (as miniaturas do topo da lista carregam atrasadas e empurram as linhas): espera a posição parar
            for _ in range(6):
                time.sleep(1.5)
                new = find(_grab(game), name)
                if new == pos:
                    break
                pos = new or pos
            game.click(pos[0] + dx, pos[1])
            time.sleep(1.2)
        else:
            break
        steps = ROUTES[room]
    else:
        return False

    ir = find(_grab(game), "ir")
    for _ in range(10):  # jogo lento: o "Ir" demora a aparecer depois do clique no quarto
        if ir:
            break
        time.sleep(1)
        ir = find(_grab(game), "ir")
    if ir is None:
        print("Navegador: não achei o botão Ir")
        os.makedirs(os.path.join(HERE, "captures"), exist_ok=True)
        cv2.imwrite(os.path.join(HERE, "captures", f"nav_sem_ir_{time.strftime('%Y%m%d_%H%M%S')}.png"), _grab(game))
        return False
    game.click(*ir)

    end = time.time() + timeout
    while time.time() < end:
        time.sleep(1)
        if detect_room(_grab(game))[0] == room:
            print(f"Entrou em {room}")
            return True
    print(f"Navegador: {room} não carregou em {timeout}s")
    return False


if __name__ == "__main__":
    from rooms import detect_room
    from window_utils import WINDOW_TITLE, GameWindow

    if len(sys.argv) != 2 or sys.argv[1] not in ROUTES:
        sys.exit(f"Uso: python navigator.py <{'|'.join(ROUTES)}>")
    sys.exit(0 if navigate(GameWindow(WINDOW_TITLE), sys.argv[1], detect_room) else 1)

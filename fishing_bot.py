import cv2
import numpy as np
import os
import sys
import time
from collections import deque
from window_utils import WINDOW_TITLE, GameWindow
from rooms import detect_room, load_areas, load_spots
from navigator import SITE_ROOMS, navigate, find as find_ui
from fish_map import best_room, CAUGHT_FILE, caught
from chat_ocr import find_catch_bubbles, read as read_bubble, catch_name
from minigame import find_minigame, key_for


# HSV da água
LOWER_WATER = np.array([90,60,40])
UPPER_WATER = np.array([130,255,255])




game = GameWindow(WINDOW_TITLE)

RECLICK_EVERY = 4     # s entre cliques no peixe enquanto anda até ele
FISH_LOST_AFTER = 6   # s sem ver o peixe perto do alvo = desistiu dele
MOVE_TIMEOUT = 40     # s máximos tentando chegar e lançar a linha
FOLLOW_RADIUS = 60    # px que o peixe pode ter nadado entre uma detecção e outra
BOBBER_RADIUS = 70    # px do alvo onde a nossa boia cai ao lançar
BOBBER_GONE_AFTER = 3 # s sem ver a nossa boia = pesca terminou

KEY_INTERVAL = 0.08   # s mínimos entre teclas no minigame

WALK_TIME = 8         # s para o boneco chegar no ponto de espera ao entrar no quarto
AUTO_ROOM = "--auto-room" in sys.argv
AUTO_ROOM_EVERY = 600 # s entre checagens do melhor quarto para os peixes que faltam

CAPTURE_AFTER_CATCH = 6  # s de telas salvas em captures/ quando a linha sai da água (balão "Você pegou...")
CAPTURES_DIR = "captures"

TOOLBAR_HEIGHT = 55  # barra inferior do cliente, fora da busca

ROOM_NAME = None
AREAS = None      # áreas de pesca do quarto atual [(x, y, w, h), ...]
AREA_MASK = None  # as mesmas áreas como máscara da tela inteira

prev_gray = None
motion_history = deque(maxlen=6)

state = "SEARCHING"

target_pos = None

search_start_time = time.time()

last_room_check = 0
recent_bubbles = {}  # texto -> quando foi visto (o balão sobe por vários segundos)
capture_until = 0
last_capture = 0
last_close = 0

in_minigame = False
last_key = 0
minigame_seen = 0

# DEBUG
debug_mode = "--no-debug" not in sys.argv


def toggle_debug():
    global debug_mode
    debug_mode = not debug_mode

    if not debug_mode:
        cv2.destroyAllWindows()

    print("DEBUG:", debug_mode)


if sys.platform == "win32":
    import keyboard  # no Linux a lib exige root; lá o debug fecha com ESC na janela
    keyboard.add_hotkey("F1", toggle_debug)


def update_room(frame):
    """Detecta o quarto e monta a máscara das áreas de pesca; sem quarto conhecido usa a tela toda."""
    global ROOM_NAME, AREAS, AREA_MASK
    name, score = detect_room(frame)
    if name == ROOM_NAME and AREA_MASK is not None:
        return
    h, w = frame.shape[:2]
    areas = load_areas().get(name)
    if not areas:
        areas = [(0, 0, w, h - TOOLBAR_HEIGHT)]
        print(f"Quarto: {name or 'desconhecido'} (score {score:.2f}) sem áreas marcadas, usando a tela toda")
    else:
        print(f"Quarto: {name} (score {score:.2f}), {len(areas)} área(s) de pesca")
    entered = name != ROOM_NAME
    ROOM_NAME, AREAS = name, areas
    AREA_MASK = np.zeros((h, w), np.uint8)
    for x, y, aw, ah in areas:
        AREA_MASK[y:y + ah, x:x + aw] = 255
    reset_motion()

    spot = load_spots().get(name)
    if entered and spot:
        global target_pos
        print("Andando até o ponto de espera", spot)
        game.click(*spot)
        time.sleep(WALK_TIME)
        target_pos = tuple(spot)  # o peixe mais perto daqui é o primeiro alvo


def reset_motion():

    global prev_gray, motion_history

    prev_gray = None
    motion_history.clear()


def find_bobbers(frame):
    """Boias na água: contorno preto, 2 px vermelhos com 2 px bege em cima (sprite igual em todo quarto)."""
    f = frame.astype(np.int16)
    near = lambda bgr: np.abs(f - np.array(bgr, np.int16)).max(axis=2) <= 14
    red, beige, black = near((0x36, 0x35, 0xd9)), near((0xb7, 0xd8, 0xeb)), f.max(axis=2) < 30
    W = red.shape[1]
    m = np.zeros(red.shape, bool)
    m[1:, 1:W-2] = (red[1:, 1:W-2] & red[1:, 2:W-1] & black[1:, :W-3] & black[1:, 3:]
                    & beige[:-1, 1:W-2] & beige[:-1, 2:W-1])
    ys, xs = np.nonzero(m)
    return [(int(x) + 1, int(y)) for y, x in zip(ys, xs)]


def dist(a, b):
    return ((a[0] - b[0])**2 + (a[1] - b[1])**2) ** 0.5


def detect_fish(frame):

    global prev_gray

    hsv = cv2.cvtColor(frame,cv2.COLOR_BGR2HSV)
    water_mask = cv2.bitwise_and(cv2.inRange(hsv,LOWER_WATER,UPPER_WATER), AREA_MASK)

    gray = cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)

    # peixe = sombra mais escura que a água; boias/respingos de outros jogadores são mais claros.
    # água escura (GARDEN): a sombra perde brilho (V); água quase branca (INFOBUS): a sombra
    # tem o mesmo V mas é mais saturada, então só aparece em tons de cinza
    if not water_mask.any():
        return None
    water = water_mask > 0
    v = hsv[...,2]
    darker = (v < np.median(v[water]) - 15) | (gray < np.median(gray[water]) - 15)
    shadow_mask = cv2.bitwise_and(water_mask, darker.astype(np.uint8) * 255)

    if prev_gray is None:
        prev_gray = gray
        return None

    diff = cv2.absdiff(gray,prev_gray)

    motion = cv2.threshold(diff,8,255,cv2.THRESH_BINARY)[1]
    motion = cv2.bitwise_and(motion,shadow_mask)

    kernel = np.ones((3,3),np.uint8)
    motion = cv2.dilate(motion,kernel)

    motion_history.append(motion)

    if len(motion_history) < motion_history.maxlen:
        prev_gray = gray
        return None

    accum = np.sum(motion_history,axis=0).astype(np.uint8)

    contours,_ = cv2.findContours(
        accum,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    prev_gray = gray

    fishes = []

    for c in contours:

        area = cv2.contourArea(c)

        # sombra de peixe é pequena; anéis de respingo das boias passam de 120 (medido no GARDEN)
        if 50 < area < 120:

            x,y,w,h = cv2.boundingRect(c)

            fishes.append((x + w//2, y + h//2))

    return fishes


def nearest(points, ref):
    return min(points, key=lambda p: (p[0] - ref[0])**2 + (p[1] - ref[1])**2)


def click_lake(cx,cy):

    game.click(cx, cy)



print("Fishing bot iniciado")
print("Pressione F1 para abrir o DEBUG")
# Aguarde 10 segundos para o usuário se preparar
print("Aguardando 10 segundos para preparação...")
time.sleep(10)

while True:

    w, h = game.size()
    frame = game.grab(0, 0, w, h)

    if AREA_MASK is None or AREA_MASK.shape != frame.shape[:2]:
        update_room(frame)

    # telas depois de pescar: material para ler o balão "Você pegou um ...!"
    if time.time() < capture_until and time.time() - last_capture > 0.5:
        os.makedirs(CAPTURES_DIR, exist_ok=True)
        cv2.imwrite(f"{CAPTURES_DIR}/catch_{time.strftime('%Y%m%d_%H%M%S')}_{int(time.time() * 10) % 10}.png", frame)
        last_capture = time.time()

    # balão "Você pegou um X!": registra o peixe em caught.txt
    for (bx, by), band in find_catch_bubbles(frame):
        text = read_bubble(band)
        if time.time() - recent_bubbles.get(text, 0) < 20:
            continue
        recent_bubbles[text] = time.time()
        name = catch_name(text)
        if name:
            new = name.lower() not in caught()
            print(f"Pegou: {name}" + ("  << NOVO PEIXE!" if new else ""))
            if new:
                with open(CAUGHT_FILE, "a") as f:
                    f.write(name + "\n")
        elif "?" in text and "pegou" in text.lower():
            # letra que a fonte ainda não conhece: guarda para ensinar depois
            os.makedirs(CAPTURES_DIR, exist_ok=True)
            cv2.imwrite(f"{CAPTURES_DIR}/bubble_{time.strftime('%Y%m%d_%H%M%S')}.png", band)
            print("Balão de captura com letra desconhecida, salvo em captures/:", text)

    # a mão (inventário) abre sozinha quando entra peixe e cobre parte do lago: fecha
    if not in_minigame and time.time() - last_close > 2:
        close_btn = find_ui(frame, "fechar")
        if close_btn:
            os.makedirs(CAPTURES_DIR, exist_ok=True)
            cv2.imwrite(f"{CAPTURES_DIR}/hand_{time.strftime('%Y%m%d_%H%M%S')}.png", frame)
            print("Fechando a mão")
            game.click(*close_btn)
            last_close = time.time()
            continue

    # troca para o quarto com mais peixes faltando agora (só entre uma pesca e outra)
    if AUTO_ROOM and state == "SEARCHING" and not in_minigame and time.time() - last_room_check > AUTO_ROOM_EVERY:
        last_room_check = time.time()
        best = best_room(SITE_ROOMS)
        if best and best != ROOM_NAME:
            print(f"Melhor quarto agora: {best}, indo pelo navegador")
            if navigate(game, best, detect_room):
                frame = game.grab(0, 0, w, h)
                update_room(frame)
                search_start_time = time.time()


    # ---------------- MINIGAME (Q/E) ----------------
    # aparece por cima de qualquer estado; enquanto ele está aberto as teclas vão todas para ele

    mg = find_minigame(frame)

    if mg:

        minigame_seen = time.time()

        if not in_minigame:
            print("Minigame! Equilibrando o ponteiro")
            in_minigame = True

        key = key_for(mg)

        if key and time.time() - last_key > KEY_INTERVAL:
            game.press(key)
            last_key = time.time()

        if debug_mode:
            x, y, dw, dh = mg["dial"]
            cv2.rectangle(frame, (x, y), (x + dw, y + dh), (0, 255, 255), 2)
            cv2.putText(frame, f"angulo {mg['offset']:+.0f} tecla {key or '-'} barra {mg['progress']:.0%}",
                        (x, y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)

    elif in_minigame and time.time() - minigame_seen < 1:

        pass  # falha de detecção em um ou dois frames não encerra o minigame

    elif in_minigame:

        print("Minigame terminou")
        in_minigame = False

        reset_motion()
        time.sleep(2)
        state = "SEARCHING"
        search_start_time = time.time()

    # ---------------- SEARCHING ----------------

    elif state == "SEARCHING":

        if time.time() - search_start_time > 20:

            print("20s sem encontrar peixe — resetando busca")

            reset_motion()

            update_room(frame)

            search_start_time = time.time()

            continue


        fishes = detect_fish(frame)

        if fishes:

            # o boneco costuma estar perto do último alvo: escolhe o peixe mais próximo dele
            target_pos = nearest(fishes, target_pos) if target_pos else fishes[0]

            print("Peixe detectado em", target_pos, "- clicando")

            # boias que já estão na água (de outros jogadores): a nossa vai ser uma nova
            old_bobbers = find_bobbers(frame)

            click_lake(*target_pos)

            state = "MOVING"

            move_time = last_click = last_seen = time.time()

            if debug_mode:
                cv2.circle(frame,target_pos,10,(0,255,0),2)


    # ---------------- MOVING ----------------
    # anda até o peixe e lança a linha: reclica no peixe até a NOSSA boia aparecer,
    # sem depender da distância (cada clique enquanto anda só corrige o caminho)

    elif state == "MOVING":

        now = time.time()

        fishes = [f for f in (detect_fish(frame) or [])
                  if abs(f[0] - target_pos[0]) < FOLLOW_RADIUS and abs(f[1] - target_pos[1]) < FOLLOW_RADIUS]

        if fishes:
            target_pos = nearest(fishes, target_pos)
            last_seen = now

        mine = [b for b in find_bobbers(frame)
                if dist(b, target_pos) < BOBBER_RADIUS and all(dist(b, o) > 6 for o in old_bobbers)]

        if mine:

            # parar de clicar: clique com a linha na água conta como auto click e trava o estado pescando
            my_bobber = nearest(mine, target_pos)
            bobber_seen = now

            print("Linha na água em", my_bobber, "- esperando o peixe")

            state = "FISHING"

        elif now - last_seen > FISH_LOST_AFTER:

            print("Peixe sumiu, procurando outro")

            reset_motion()

            state = "SEARCHING"
            search_start_time = now

        elif now - move_time > MOVE_TIMEOUT:

            print("Não conseguiu pescar a tempo, reiniciando")

            reset_motion()

            state = "SEARCHING"
            search_start_time = now

        elif now - last_click > RECLICK_EVERY:

            print("Clicando de novo no peixe em", target_pos)

            old_bobbers = find_bobbers(frame)

            click_lake(*target_pos)

            last_click = now

        if debug_mode:
            cv2.circle(frame,target_pos,10,(0,255,255),2)


    # ---------------- FISHING ----------------

    elif state == "FISHING":

        near_mine = [b for b in find_bobbers(frame) if dist(b, my_bobber) < 10]  # a boia balança um pouco

        if near_mine:

            my_bobber = nearest(near_mine, my_bobber)
            bobber_seen = time.time()

            if debug_mode:
                cv2.circle(frame, my_bobber, 8, (0, 0, 255), 2)

        elif time.time() - bobber_seen > BOBBER_GONE_AFTER:

            print("Linha saiu da água")

            capture_until = time.time() + CAPTURE_AFTER_CATCH

            reset_motion()

            time.sleep(2)

            state = "SEARCHING"
            search_start_time = time.time()


    # ---------------- DEBUG WINDOW ----------------

    if debug_mode:

        for x, y, aw, ah in AREAS:
            cv2.rectangle(frame, (x, y), (x + aw, y + ah), (255, 200, 0), 1)

        cv2.putText(
            frame,
            f"STATE: {state}",
            (10,20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255,255,255),
            2
        )

        cv2.imshow("Fishing Debug",frame)

        if cv2.waitKey(1) == 27:  # ESC fecha o debug
            toggle_debug()


    time.sleep(0.03)
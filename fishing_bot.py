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
from chat_ocr import find_catch_bubbles, read as read_bubble, catch_name, catch_raw_name, is_golden, resolve_name, learn_known
from fish_map import load_fish
FISH_NAMES = [f["name"] for f in load_fish()]
from minigame import find_minigame, key_for
from kraken import event_active, weak_spot, pull_action
from holes import find_holes, best_kinds, stand_point
import snow


# HSV da água
LOWER_WATER = np.array([90,60,40])
UPPER_WATER = np.array([130,255,255])




game = GameWindow(WINDOW_TITLE)

RECLICK_EVERY = 4     # s entre cliques no peixe enquanto anda até ele
FISH_LOST_AFTER = 6   # s sem ver o peixe perto do alvo = desistiu dele
MOVE_TIMEOUT = 40     # s máximos tentando chegar e lançar a linha
FOLLOW_RADIUS = 60    # px que o peixe pode ter nadado entre uma detecção e outra
BOBBER_RADIUS = 70    # px do alvo onde a nossa boia cai ao lançar
BOBBER_GONE_AFTER = 5 # s sem ver a nossa boia (nem o balão de pescando) = pesca terminou
MIN_CAST_TIME = 1.0   # s mínimos do 1º clique até a nossa boia cair (andar + lançar)
BOBBER_TRACK_R = 30   # px que a boia anda entre leituras (cai em arco e assenta mais adiante)
AVATAR_MASK_R = 80        # px em volta do boneco sem procurar peixe: a sombra dele na beira do píer,
                          # a linha e o peixe pendurado na vara parecem sombra de peixe

KEY_INTERVAL = 0.08   # s mínimos entre teclas no minigame

WALK_TIME = 8         # s para o boneco chegar no ponto de espera ao entrar no quarto
AUTO_ROOM = "--auto-room" in sys.argv
AUTO_ROOM_EVERY = 600 # s entre checagens do melhor quarto para os peixes que faltam

CAPTURE_AFTER_CATCH = 6  # s de telas salvas em captures/ quando a linha sai da água (balão "Você pegou...")
CAPTURES_DIR = "captures"

HOLE_ROOM = "MEU_QUARTO"  # quarto com buracos de pesca (mobis): pesca por duplo clique, não por sombra
HOLE_WAIT = 20            # s esperando peixe depois do duplo clique antes de desistir do buraco
HOLE_COOLDOWN = 120       # s sem voltar a um buraco vazio ou bloqueado

MINIGAME_LOG = "minigames.csv"   # um minigame por linha, para ver quantos jogou/ganhou/perdeu
MINIGAME_SHOTS = 0.25             # s entre telas gravadas do minigame (captures/minigames/<hora>/)
MINIGAME_RESULT_WAIT = 8          # s depois do fim esperando o balão "Você pegou..." (= ganhou)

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
last_room_seen = 0
room_pending = None
recent_bubbles = {}  # texto -> quando foi visto (o balão sobe por vários segundos)
capture_until = 0
last_capture = 0
last_close = 0

avatar_pos = None  # onde o boneco está: ponto de espera, ou ao lado da última boia
hole_target = None
hole_busy_until = 0
FISHING_BUBBLE = cv2.imread("nav/fishing_bubble.png")
hole_started = 0
hole_cool = {}
last_catch = 0

in_minigame = False
mg_log = None          # minigame em andamento
mg_pending = None      # minigame terminado esperando o resultado
mg_record_until = 0
mg_last_shot = 0
in_kraken = False
in_snow = False
last_retry = 0
RETRY_LOST = 120  # s entre tentativas de reconectar com o hotel fora do ar
RETRY_LOGIN = 60  # s entre cliques no "Entrar" da Steam
space_down = False
last_throw = 0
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

    global target_pos, avatar_pos
    if entered:
        avatar_pos = None  # posição do quarto anterior não vale aqui
    spot = load_spots().get(name)
    if entered and spot:
        print("Andando até o ponto de espera", spot)
        game.click(*spot)
        time.sleep(WALK_TIME)
        target_pos = tuple(spot)  # o peixe mais perto daqui é o primeiro alvo
        avatar_pos = tuple(spot)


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


def minigame_record(frame):
    """Grava a tela do minigame (amostragem para calibrar)."""
    global mg_last_shot
    if mg_log and time.time() - mg_last_shot >= MINIGAME_SHOTS:
        cv2.imwrite(os.path.join(mg_log["dir"], f"{time.time() - mg_log['start']:06.2f}.jpg"), frame,
                    [cv2.IMWRITE_JPEG_QUALITY, 90])
        mg_last_shot = time.time()


def minigame_finish(m):
    """Fecha o registro do minigame em minigames.csv e mostra o placar do dia."""
    won = bool(m.get("catch")) or m["last"] >= 0.9
    new = not os.path.exists(MINIGAME_LOG)
    with open(MINIGAME_LOG, "a") as f:
        if new:
            f.write("inicio,duracao_s,teclas_q,teclas_e,barra_max,barra_final,resultado,peixe,pasta\n")
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(m['start']))},{m['end'] - m['start']:.1f},"
                f"{m['q']},{m['e']},{m['max']:.2f},{m['last']:.2f},{'ganhou' if won else 'perdeu'},"
                f"{(m.get('catch') or '').replace(',', ' ')},{m['dir']}\n")
    today = time.strftime("%Y-%m-%d")
    with open(MINIGAME_LOG) as f:
        rows = [line.split(",") for line in f.read().splitlines()[1:] if line.startswith(today)]
    wins = sum(r[6] == "ganhou" for r in rows)
    print(f"Minigame {'GANHOU' if won else 'perdeu'} ({m.get('catch') or 'sem balão'}, barra final {m['last']:.0%}). "
          f"Hoje: {len(rows)} jogados, {wins} ganhos, {len(rows) - wins} perdidos")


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

    # percebe troca de quarto feita na mão (navegador): mesmo quarto novo 2x seguidas, ignorando "não sei"
    if time.time() - last_room_seen > 5 and not in_minigame and not in_kraken:
        last_room_seen = time.time()
        seen, _ = detect_room(frame)
        if seen and seen != ROOM_NAME:
            if room_pending == seen:
                update_room(frame)
                hole_target = None
                state = "SEARCHING"
                search_start_time = time.time()
            room_pending = seen
        else:
            room_pending = None

    # alguns segundos de tela depois do minigame (resultado) e fechamento do registro
    if mg_pending:
        if time.time() < mg_record_until and time.time() - mg_last_shot >= MINIGAME_SHOTS:
            cv2.imwrite(os.path.join(mg_pending["dir"], f"{time.time() - mg_pending['start']:06.2f}.jpg"), frame,
                        [cv2.IMWRITE_JPEG_QUALITY, 90])
            mg_last_shot = time.time()
        if mg_pending.get("catch") or time.time() - mg_pending["end"] > MINIGAME_RESULT_WAIT:
            minigame_finish(mg_pending)
            mg_pending = None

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
        raw = catch_raw_name(text)
        if not name and raw:
            # letra desconhecida: se só um peixe da base encaixa, usa ele e aprende as letras que faltavam
            name = resolve_name(raw, FISH_NAMES)
            if name:
                learned = learn_known(band, text.replace(raw + "!", name + "!", 1))
                print(f"Nome deduzido pela base de peixes: {raw} -> {name} ({learned} letras aprendidas)")
        # só balão de captura conta como vitória (outros balões de chat davam vitória falsa)
        is_catch = raw or "pegou" in text.lower() or text.endswith("XP)")
        if mg_log and is_catch:  # balão no fim do minigame, antes de ele ser dado como encerrado
            mg_log["catch"] = name or text
        elif is_catch and mg_pending and time.time() - mg_pending["end"] < MINIGAME_RESULT_WAIT:
            mg_pending["catch"] = name or text
        if name:
            last_catch = time.time()
            new = name.lower() not in caught()
            print(f"Pegou: {'GOLDEN ' if is_golden(text) else ''}{name}" + ("  << NOVO PEIXE!" if new else ""))
            if new:
                with open(CAUGHT_FILE, "a") as f:
                    f.write(name + "\n")
        elif "?" in text and ("pegou" in text.lower() or text.endswith("XP)")):
            last_catch = time.time()  # pegou, só não deu para ler o nome
            # letra que a fonte ainda não conhece: guarda para ensinar depois
            os.makedirs(CAPTURES_DIR, exist_ok=True)
            cv2.imwrite(f"{CAPTURES_DIR}/bubble_{time.strftime('%Y%m%d_%H%M%S')}.png", band)
            print("Balão de captura com letra desconhecida, salvo em captures/:", text)

    # aviso "New fish discovered!" fica na tela até alguém fechar: fecha no X (87 px à direita do título)
    if not in_minigame and time.time() - last_close > 2:
        disc = find_ui(frame, "discovered")
        if disc:
            os.makedirs(CAPTURES_DIR, exist_ok=True)
            cv2.imwrite(f"{CAPTURES_DIR}/newfish_{time.strftime('%Y%m%d_%H%M%S')}.png", frame)
            print("Fechando aviso de peixe novo")
            game.click(disc[0] + 87, disc[1] + 2)
            last_close = time.time()
            continue

    # janelas que abrem quando um clique cai no ícone de jogos ou no bot da loja do derby: fecha no X
    if not in_minigame and time.time() - last_close > 2:
        for name, dx, dy in (("jogos", 271, 4), ("derby_store", 155, 2)):
            win = find_ui(frame, name)
            if win:
                print(f"Fechando a janela {name}")
                game.click(win[0] + dx, win[1] + dy)
                last_close = time.time()
                break
        if win:
            continue

    # "Conexão perdida" (hotel fora do ar, ex.: manutenção): "Entrar de novo" a cada RETRY_LOST s, sem pescar
    if find_ui(frame, "conexao_perdida"):
        again = find_ui(frame, "entrar_de_novo")
        if again and time.time() - last_retry > RETRY_LOST:
            print("Conexão perdida, tentando entrar de novo")
            game.click(*again)
            last_retry = time.time()
        time.sleep(1)
        continue

    # caiu a conexão: OK no aviso, "Entrar" da Steam (conta vinculada, sem senha) e fecha o quadro de avisos
    if not in_minigame and time.time() - last_close > 2:
        ok = find_ui(frame, "desconectado") and find_ui(frame, "ok_desconectado")
        login = not ok and find_ui(frame, "steam_entrar")
        if login and time.time() - last_retry < RETRY_LOGIN:
            time.sleep(1)  # tela de login com o hotel em manutenção: espera para tentar de novo, sem pescar
            continue
        board = not ok and not login and find_ui(frame, "quadro_avisos")
        notice = not (ok or login or board) and find_ui(frame, "aviso") and find_ui(frame, "aviso_ok")
        if notice:
            print("Fechando aviso do hotel (manutenção)")
            game.click(*notice)
            last_close = time.time()
            continue
        if ok or login or board:
            os.makedirs(CAPTURES_DIR, exist_ok=True)
            cv2.imwrite(f"{CAPTURES_DIR}/reconexao_{time.strftime('%Y%m%d_%H%M%S')}.png", frame)
            if ok:
                print("Desconectado! Reconectando")
                game.click(*ok)
            elif login:
                print("Entrando pela Steam")
                game.click(login[0], login[1] + 12)  # o link "Entrar" fica embaixo do logo
                last_retry = time.time()
                time.sleep(15)
            else:
                print("Fechando o quadro de avisos")
                game.click(board[0] + 261, board[1] + 1)
            last_close = time.time()
            reset_motion()
            state = "SEARCHING"
            search_start_time = time.time()
            continue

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
    if AUTO_ROOM and state == "SEARCHING" and not in_minigame and not in_kraken and time.time() - last_room_check > AUTO_ROOM_EVERY:
        last_room_check = time.time()
        best = best_room(SITE_ROOMS)
        if best and best != ROOM_NAME:
            print(f"Melhor quarto agora: {best}, indo pelo navegador")
            if navigate(game, best, detect_room):
                frame = game.grab(0, 0, w, h)
                update_room(frame)
                search_start_time = time.time()


    # ---------------- EVENTO DO KRAKEN ----------------
    # durante o evento não pesca: acerta o olho (fase 1) e puxa com Espaço conforme a seta do jogo (fase 2)

    pull = pull_action(frame)
    kraken_on = pull is not None or event_active(frame)

    if kraken_on:
        if not in_kraken:
            print("Evento do Kraken! Pausando a pesca")
            in_kraken = True
        if pull == "hold" and not space_down:
            game.key_down("space")
            space_down = True
        elif pull != "hold" and space_down:
            game.key_up("space")
            space_down = False
        if pull is None:
            eye = weak_spot(frame)
            if eye and time.time() - last_throw > 1:
                print("Arpão no olho do Kraken em", eye)
                game.click(*eye)
                last_throw = time.time()
    else:
        if space_down:
            game.key_up("space")
            space_down = False
        if in_kraken:
            print("Evento do Kraken terminou, voltando a pescar")
            in_kraken = False
            reset_motion()
            state = "SEARCHING"
            search_start_time = time.time()

    # ---------------- MINIGAME (Q/E) ----------------
    # aparece por cima de qualquer estado; enquanto ele está aberto as teclas vão todas para ele

    mg = None if kraken_on else find_minigame(frame)

    if kraken_on:

        pass

    elif mg:

        minigame_seen = time.time()

        if not in_minigame:
            print("Minigame! Equilibrando o ponteiro")
            in_minigame = True
            if mg_pending:  # outro minigame logo em seguida: fecha o anterior com o que se sabe
                minigame_finish(mg_pending)
                mg_pending = None
            mg_log = {"start": time.time(), "q": 0, "e": 0, "max": 0.0, "last": 0.0,
                      "dir": os.path.join(CAPTURES_DIR, "minigames", time.strftime("%Y%m%d_%H%M%S"))}
            os.makedirs(mg_log["dir"], exist_ok=True)

        mg_log["max"] = max(mg_log["max"], mg["progress"])
        mg_log["last"] = mg["progress"]
        minigame_record(frame)

        key = key_for(mg)
        pressed = key and time.time() - last_key > KEY_INTERVAL

        if pressed:
            game.press(key)
            last_key = time.time()
            mg_log[key] += 1

        # leitura de cada volta do loop: para calibrar o controle depois
        with open(os.path.join(mg_log["dir"], "leituras.csv"), "a") as f:
            f.write(f"{time.time() - mg_log['start']:.2f},{mg['offset']:.1f},{mg['progress']:.2f},{key if pressed else ''}\n")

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
        if mg_log:
            mg_log["end"] = time.time()
            mg_pending, mg_log = mg_log, None
            mg_record_until = time.time() + 3  # tela do resultado logo depois

        reset_motion()
        time.sleep(2)
        state = "SEARCHING"
        search_start_time = time.time()

    # ---------------- EVENTO DA NEVE ----------------
    # a neve atrapalha a pesca: joga o evento (monte -> bola -> boneco) até o contador sumir

    elif snow.event_active(frame):

        if not in_snow:
            print("Evento da neve! Jogando bola no boneco em vez de pescar")
            in_snow = True
        snow.step(game, frame)

    elif in_snow:

        print("Evento da neve terminou, voltando a pescar")
        in_snow = False
        snow.holding = False
        reset_motion()
        state = "SEARCHING"
        search_start_time = time.time()

    # ---------------- BURACOS DE PESCA (quarto próprio) ----------------
    # anda até um tile vizinho (o duplo clique não faz andar), duplo clique no buraco, espera o balão de captura

    elif ROOM_NAME == HOLE_ROOM:

        now = time.time()

        # balão de "pescando" em cima do boneco = linha no buraco: não desiste enquanto ele estiver lá
        if hole_target and cv2.minMaxLoc(cv2.matchTemplate(frame, FISHING_BUBBLE, cv2.TM_CCOEFF_NORMED))[1] >= 0.8:
            hole_busy_until = now + HOLE_WAIT

        if hole_target and (last_catch > hole_started or (now - hole_started > HOLE_WAIT and now > hole_busy_until)):
            caught_here = last_catch > hole_started
            key = (hole_target[0] // 8, hole_target[1] // 8)
            if not caught_here:
                print("Buraco sem peixe ou bloqueado, tentando outro")
                hole_cool[key] = now + HOLE_COOLDOWN
            hole_target = None

        if hole_target is None:
            holes = find_holes(frame)
            order, score = best_kinds(sorted({k for k, _ in holes})) if holes else ([], {})
            pick = None
            for kind in order:
                free = [c for k, c in holes if k == kind and hole_cool.get((c[0] // 8, c[1] // 8), 0) < now]
                if free:
                    pick = (kind, nearest(free, target_pos) if target_pos else free[0])
                    break
            if pick:
                kind, hole = pick
                spot = stand_point(frame, hole, holes)
                if spot and (target_pos is None or dist(spot, target_pos) > 4):
                    game.click(*spot)
                    time.sleep(2 + (dist(spot, target_pos) / 60 if target_pos else 3))
                    target_pos = spot
                print(f"Pescando no buraco {kind[5:]} em {hole} ({score[kind]} peixes faltando ativos nesse tipo)")
                game.double_click(*hole)
                hole_target, hole_started = hole, time.time()

    # ---------------- SEARCHING ----------------

    elif state == "SEARCHING":

        if time.time() - search_start_time > 20:

            print("20s sem encontrar peixe — resetando busca")

            reset_motion()

            update_room(frame)

            search_start_time = time.time()

            continue


        fishes = detect_fish(frame)

        if fishes and avatar_pos:
            fishes = [f for f in fishes if dist(f, avatar_pos) > AVATAR_MASK_R]

        if fishes:
            # respingo/linha de outro jogador mexe a água igual a peixe: ignora o que está em cima de uma boia
            others = find_bobbers(frame)
            fishes = [f for f in fishes if all(dist(f, b) > BOBBER_TRACK_R for b in others)]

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
                  if abs(f[0] - target_pos[0]) < FOLLOW_RADIUS and abs(f[1] - target_pos[1]) < FOLLOW_RADIUS
                  and not (avatar_pos and dist(f, avatar_pos) <= AVATAR_MASK_R)]

        if fishes:
            target_pos = nearest(fishes, target_pos)
            last_seen = now

        # a nossa boia só cai depois de andar e lançar: uma que surge logo após o 1º clique é de outro jogador
        if now - move_time <= MIN_CAST_TIME:
            old_bobbers = old_bobbers + find_bobbers(frame)
        mine = [b for b in find_bobbers(frame)
                if dist(b, target_pos) < BOBBER_RADIUS and all(dist(b, o) > 6 for o in old_bobbers)]

        if mine:

            # parar de clicar: clique com a linha na água conta como auto click e trava o estado pescando
            my_bobber = nearest(mine, target_pos)
            bobber_seen = now
            avatar_pos = my_bobber  # o boneco está na beira, do lado da boia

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

        near_mine = [b for b in find_bobbers(frame) if dist(b, my_bobber) < BOBBER_TRACK_R]

        # balão de "pescando" em cima do boneco, logo acima da boia: ainda pescando mesmo sem ver a boia
        bx, by = my_bobber
        area = frame[max(0, by - 150):max(0, by + 10), max(0, bx - 90):bx + 90]
        bubble = (area.shape[0] >= FISHING_BUBBLE.shape[0] and area.shape[1] >= FISHING_BUBBLE.shape[1] and
                  cv2.minMaxLoc(cv2.matchTemplate(area, FISHING_BUBBLE, cv2.TM_CCOEFF_NORMED))[1] >= 0.8)

        if near_mine or bubble:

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
        if avatar_pos:
            cv2.circle(frame, avatar_pos, AVATAR_MASK_R, (0, 0, 255), 1)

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
import cv2
import numpy as np
import os
import re
import sys
import time
from collections import deque
from window_utils import WINDOW_TITLE, GameWindow
from rooms import detect_room, load_areas, load_spots
from navigator import SITE_ROOMS, navigate, find as find_ui
from fish_map import best_room, CAUGHT_FILE, caught
from chat_ocr import find_catch_bubbles, read as read_bubble, catch_name, catch_raw_name, is_golden, resolve_name, learn_known
from fish_map import load_fish
from derby import derby_time, registration_time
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
BOBBER_RADIUS = 45    # px do último clique onde a nossa boia cai (95% das vezes a até 40 px)
BUBBLE_GONE_AFTER = 1.5  # s sem o balão de "pescando" = parou de pescar (entre um peixe e outro ele pisca)
BOBBER_GONE_AFTER = 5 # s sem ver a nossa boia (nem o balão de pescando) = pesca terminou
BOBBER_MEMORY = 60    # s que uma boia vista continua contando como de outro jogador
LOOK_AROUND = 3       # s esperando um peixe visto perto (enquanto pescava) mexer de novo antes de andar até um longe
SPOT_KEEP = 4         # s que um peixe visto enquanto pescava continua valendo
WALK_FIRST_DIST = 120 # px: boneco mais longe que isso do peixe anda até perto antes de clicar
WALK_NEAR_WAIT = 2.5  # s andando até o chão do lado do peixe
STUCK_AFTER = 10      # s clicando sem lançar: anda até perto de novo
FLOOR_LOW = np.array([8, 120, 80])    # HSV da madeira do píer
FLOOR_HIGH = np.array([20, 200, 200])
SCENE_BOTTOM = 480    # y da barra de baixo
MIN_CAST_TIME = 0.4   # s mínimos do 1º clique até a nossa boia cair (andar + lançar)
BOBBER_TRACK_R = 30   # px que a boia anda entre leituras (cai em arco e assenta mais adiante)
AVATAR_STEP_R = 25        # px: seguindo o peixe escolhido só ignora o pé do boneco (andou até do lado do peixe)
AVATAR_MASK_R = 80        # px em volta do boneco sem procurar peixe: a sombra dele na beira do píer,
                          # a linha e o peixe pendurado na vara parecem sombra de peixe

KEY_INTERVAL = 0.08   # s mínimos entre teclas no minigame

WALK_TIME = 8         # s para o boneco chegar no ponto de espera ao entrar no quarto
AUTO_ROOM = "--auto-room" in sys.argv
NAV_LEFT_OPEN = 15    # s com o navegador aberto sem o bot estar navegando = esquecido, fecha
SNOW_EVENT = False    # jogar o evento da neve (erra muito pegar a bola; vale mais seguir pescando)
HOTEL_VIEW_SCORE = 0.3 # score do reconhecimento abaixo disso = tela do hotel (fora de quarto)
ROOM_LOST_AFTER = 30  # s sem reconhecer o quarto = está fora dele (tela do hotel depois de reconectar)
XP_ROOM = "SNOUTHILL_PIER"  # sem peixe faltando ao alcance: vai juntar XP onde os peixes valem mais
AUTO_ROOM_EVERY = 600 # s entre checagens do melhor quarto para os peixes que faltam

CAPTURE_AFTER_CATCH = 6  # s de telas salvas em captures/ quando a linha sai da água (balão "Você pegou...")
CAPTURES_DIR = "captures"
XP_LOG = "xp.csv"     # data,peixe,xp de cada captura

HOLE_ROOM = "MEU_QUARTO"  # quarto com buracos de pesca (mobis): pesca por duplo clique, não por sombra
HOLE_WAIT = 20            # s esperando peixe depois do duplo clique antes de desistir do buraco
HOLE_BUBBLE_GONE = 4      # s sem o peixinho em cima da cabeça = parou de pescar
HOLE_COOLDOWN = 120       # s sem voltar a um buraco vazio ou bloqueado

MINIGAME_LOG = "minigames.csv"   # um minigame por linha, para ver quantos jogou/ganhou/perdeu
MINIGAME_SHOTS = 0.25             # s entre telas gravadas do minigame (captures/minigames/<hora>/)
MINIGAME_RESULT_WAIT = 8          # s depois do fim esperando o balão "Você pegou..." (= ganhou)

TOOLBAR_HEIGHT = 55  # barra inferior do cliente, fora da busca

ROOM_NAME = None
AREAS = None      # áreas de pesca do quarto atual [(x, y, w, h), ...]
AREA_MASK = None  # as mesmas áreas como máscara da tela inteira

prev_gray = None
prev_flake = 0  # flocos de neve do quadro anterior (detect_fish)
motion_history = deque(maxlen=6)

state = "SEARCHING"

target_pos = None

search_start_time = time.time()

last_room_check = 0
last_room_seen = 0
last_room = None  # último quarto reconhecido, para voltar depois de cair
room_unknown_since = None
nav_open_since = None
room_pending = None
spotted = []  # (posição, hora) dos peixes vistos enquanto pescava: já sabe para onde ir quando a linha sai
recent_bubbles = {}  # texto -> (última vez visto, y mais baixo) dos balões de captura na tela
BUBBLE_GONE = 25     # s sem ver um balão = saiu da tela (ele sobe ~20 s; o bot pode ficar uns s sem olhar)
capture_until = 0
last_capture = 0
last_close = 0
derby_tried = 0       # última tentativa de inscrição no Derby
INSCREVER = cv2.imread(os.path.join(os.path.dirname(os.path.abspath(__file__)), "nav", "inscrever_se.png"))
DERBY_RETRY = 90  # s entre tentativas enquanto o ícone de inscrição estiver no canto

avatar_pos = None  # onde o boneco está: ponto de espera, ou ao lado da última boia
hole_target = None
hole_busy_until = 0
hole_fishing = False  # já apareceu o peixinho de pescando neste buraco
hole_kind = "?"       # tipo do buraco onde está pescando ("?" = bot acabou de abrir, não sabe)
hole_rotate_check = 0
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
space_down = False  # segurando o botão da seta do Kraken (fase 2)
bubble_seen = None  # quando viu o balão de pescando pela última vez (None = ainda não viu nesta pesca)
kraken_shots_until = 0  # prints da tela depois do Kraken: ver qual é a recompensa
last_eye = None     # onde o olho do Kraken estava: clica lá mesmo quando ele não está vermelho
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


bobber_memory = {}  # posição -> quando foi vista: as boias de outros jogadores piscam no detector


def remember_bobbers(bobbers):
    now = time.time()
    for b in bobbers:
        bobber_memory[b] = now
    for b in [b for b, t in bobber_memory.items() if now - t > BOBBER_MEMORY]:
        del bobber_memory[b]
    return bobbers


def seen_bobber(b):
    return any(dist(b, p) <= 10 for p in bobber_memory)


def dist(a, b):
    return ((a[0] - b[0])**2 + (a[1] - b[1])**2) ** 0.5


def detect_fish(frame):

    global prev_gray, prev_flake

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
    # floco de neve caindo (branco, sem cor) mexe a água escura da beira como se fosse peixe: ignora onde ele passa
    flake = cv2.dilate(((hsv[..., 1] < 70) & (hsv[..., 2] > 190)).astype(np.uint8), np.ones((9, 9), np.uint8))
    motion[(flake > 0) | (prev_flake > 0)] = 0
    prev_flake = flake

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


def floor_near(frame, pos, r=90):
    """Ponto de chão (não água, longe das bordas finas) mais perto de pos, ou None."""
    x, y = pos
    x0, y0 = max(0, x - r), max(0, y - r)
    hsv = cv2.cvtColor(frame[y0:min(y + r, SCENE_BOTTOM), x0:x + r], cv2.COLOR_BGR2HSV)
    # madeira do píer / chão de terra (as duas cores das tábuas têm o mesmo tom); fecha as frestas entre tábuas
    land = cv2.morphologyEx(cv2.inRange(hsv, FLOOR_LOW, FLOOR_HIGH), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    # longe da beirada: um clique na beira da tábua cai fora do piso andável e o boneco nem sai do lugar
    inner = cv2.erode(land, np.ones((17, 17), np.uint8))
    land = inner if inner.any() else cv2.erode(land, np.ones((7, 7), np.uint8))
    ys, xs = np.nonzero(land)
    if not len(xs):
        return None
    i = np.argmin((xs + x0 - x) ** 2 + (ys + y0 - y) ** 2)
    return int(xs[i] + x0), int(ys[i] + y0)


def my_feet(frame):
    """Pé do boneco pelo balão de "pescando" (só o nosso aparece na tela), ou None se não está pescando."""
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(frame[:SCENE_BOTTOM], FISHING_BUBBLE, cv2.TM_CCOEFF_NORMED))
    return (x + FISHING_BUBBLE.shape[1] // 2, y + FISHING_BUBBLE.shape[0] // 2 + 50) if score >= 0.8 else None


def walk_near(frame, pos):
    """Anda até o chão ao lado do peixe antes de clicar nele (de longe o clique na água às vezes não lança)."""
    global avatar_pos
    floor = floor_near(frame, pos)
    if floor:
        print("Andando até perto do peixe, em", floor)
        game.click(*floor)
        wait_stopped(floor, avatar_pos)
        avatar_pos = floor


def wait_stopped(floor, start, max_wait=20):  # jogo lento: o boneco leva até uns 15 s para atravessar o píer
    """Espera o boneco chegar e parar: clicar no peixe andando lança no meio do caminho e o passo seguinte tira a linha.
    Olha o caminho (de onde estava até o destino) e só o chão de madeira: a água mexe sozinha."""
    pts = [floor] + ([start] if start else [])
    x0 = max(0, min(p[0] for p in pts) - 120); x1 = max(p[0] for p in pts) + 120
    y0 = max(0, min(p[1] for p in pts) - 150); y1 = min(SCENE_BOTTOM, max(p[1] for p in pts) + 60)
    if not start:  # sem saber de onde sai: a cena toda
        x0, y0, x1, y1 = 0, 0, w, SCENE_BOTTOM

    def look():
        f = game.grab(0, 0, w, h)[y0:y1, x0:x1]
        wood = cv2.dilate(cv2.inRange(cv2.cvtColor(f, cv2.COLOR_BGR2HSV), FLOOR_LOW, FLOOR_HIGH), np.ones((9, 9), np.uint8))
        return cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.int16), wood > 0

    time.sleep(0.6)
    prev, still, end = look(), 0, time.time() + max_wait
    while time.time() < end and still < 5:  # jogo lento: o boneco para um instante entre um passo e outro
        time.sleep(0.3)
        cur = look()
        moving = ((np.abs(cur[0] - prev[0]) > 30) & (cur[1] | prev[1])).sum()
        still = still + 1 if moving < 40 else 0
        prev = cur
    time.sleep(0.3)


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
        seen, room_score = detect_room(frame)
        # depois de cair e reconectar o jogo volta na tela do hotel: sem quarto conhecido por um tempo, volta.
        # a tela do hotel dá score ~0.1; dentro do quarto com algo na frente fica ~0.45
        if seen or room_score >= HOTEL_VIEW_SCORE:
            last_room, room_unknown_since = seen or last_room, None
        elif room_unknown_since is None:
            room_unknown_since = time.time()
        elif time.time() - room_unknown_since > ROOM_LOST_AFTER and ROOM_NAME:
            print("Fora do quarto (caiu e reconectou?)")
            update_room(frame)
            last_room_check = 0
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
    if time.time() < kraken_shots_until and time.time() - last_capture > 3:
        os.makedirs("prints", exist_ok=True)
        cv2.imwrite(f"prints/kraken_fim_{time.strftime('%Y%m%d_%H%M%S')}.png", frame)
        last_capture = time.time()
    if time.time() < capture_until and time.time() - last_capture > 0.5:
        os.makedirs(CAPTURES_DIR, exist_ok=True)
        cv2.imwrite(f"{CAPTURES_DIR}/catch_{time.strftime('%Y%m%d_%H%M%S')}_{int(time.time() * 10) % 10}.png", frame)
        last_capture = time.time()

    # balão "Você pegou um X!": registra o peixe em caught.txt
    # o balão fica muitos segundos na tela subindo no chat: acompanha cada texto pela posição mais baixa dele.
    # novo = texto que não estava na tela ou um igual que surgiu mais embaixo (balões novos entram por baixo)
    bubbles = [(by, band, read_bubble(band)) for (bx, by), band in find_catch_bubbles(frame)]
    lowest = {}
    for by, _, text in bubbles:
        lowest[text] = max(by, lowest.get(text, -1))
    fresh = set()
    for text, y in lowest.items():
        seen_t, seen_y = recent_bubbles.get(text, (0, 0))
        if time.time() - seen_t > BUBBLE_GONE or y > seen_y + 8:
            fresh.add(text)
        recent_bubbles[text] = (time.time(), y)
    for by, band, text in bubbles:
        if text not in fresh or by != lowest[text]:
            continue
        fresh.discard(text)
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
            xp = re.search(r"\+(\d+) ?E?XP", text)
            if xp:  # soma de XP para acompanhar o nível (xp_level.py)
                with open(XP_LOG, "a") as f:
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')},{name},{xp[1]}\n")
            if new:
                with open(CAUGHT_FILE, "a") as f:
                    f.write(name + "\n")
        elif "?" in text and ("pegou" in text.lower() or text.endswith("XP)")) \
                and not any(t.startswith(text.split("?")[0]) for t, (ts, _) in recent_bubbles.items() if "?" not in t and time.time() - ts < BUBBLE_GONE):
            # (balão já lido que subiu e ficou cortado atrás do contador do Derby não conta de novo)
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

    # navegador esquecido aberto cobre o quarto (e o reconhecimento acha que saiu): fecha depois de NAV_LEFT_OPEN s
    tab = find_ui(frame, "tab_publicos") or find_ui(frame, "tab_hospedes")
    if not tab:
        nav_open_since = None
    elif nav_open_since is None:
        nav_open_since = time.time()
    elif time.time() - nav_open_since > NAV_LEFT_OPEN:
        print("Fechando o navegador esquecido aberto")
        game.click(924, 32)
        nav_open_since = None
        room_unknown_since = None
        continue

    # inscrição no Derby: o ícone (placa FISH) aparece no canto; clica no peixe da cabeça do Bob e em "Abrir Loja"
    if state == "SEARCHING" and not in_minigame and not in_kraken and time.time() - derby_tried > DERBY_RETRY \
            and registration_time() and find_ui(frame, "derby_icone"):
        bob = find_ui(frame, "bob_peixe")
        if bob:
            derby_tried = time.time()
            print("Derby aberto: inscrevendo pelo Bob")
            game.click(*bob)
            clicked = time.time()
            for _ in range(30):  # jogo lento: com lag a loja leva mais de 10s para abrir
                time.sleep(1)
                f = game.grab(0, 0, w, h)
                btn = find_ui(f, "abrir_loja")
                if btn and time.time() - clicked > 8:  # não clica de novo enquanto a loja carrega
                    game.click(*btn)
                    clicked = time.time()
                elif find_ui(f, "derby_store"):
                    # dois botões "Inscrever-se": Padrão (peso) em cima e Frenético (mais peixes) embaixo; o bot vai no Frenético
                    for _ in range(5):  # com lag a loja abre vazia e os botões aparecem depois: sem eles não é "já inscrito"
                        res = cv2.matchTemplate(f, INSCREVER, cv2.TM_CCOEFF_NORMED)
                        if res.max() >= 0.85:
                            break
                        time.sleep(1)
                        f = game.grab(0, 0, w, h)
                    ys, xs = np.nonzero(res >= 0.85)
                    if len(ys):
                        i = np.argmax(ys)
                        game.click(int(xs[i]) + INSCREVER.shape[1] // 2, int(ys[i]) + INSCREVER.shape[0] // 2)
                        print("Clicou em Inscrever-se no Derby Frenético")
                        for _ in range(20):  # vale o balão "registration was successful" ou a loja sem os botões (com lag o balão escapa)
                            time.sleep(1)
                            f = game.grab(0, 0, w, h)
                            if find_ui(f, "derby_ok") or (find_ui(f, "derby_store")
                                                           and cv2.matchTemplate(f, INSCREVER, cv2.TM_CCOEFF_NORMED).max() < 0.85):
                                print("Inscrição no Derby confirmada")
                                derby_tried = time.time() + 30 * 60  # não tenta de novo neste derby
                                break
                        else:
                            print("Sem confirmação da inscrição no Derby, tento de novo depois")
                    else:
                        print("Loja do Derby sem botão de inscrição (já inscrito)")
                        derby_tried = time.time() + 30 * 60
                    break
                elif time.time() - clicked > 8:  # o 1º clique às vezes não pega (boneco pescando/andando): clica no Bob de novo
                    bob = find_ui(f, "bob_peixe") or bob
                    game.click(*bob)
                    clicked = time.time()
            else:
                print("A loja do Derby não abriu, tento de novo depois")
            continue

    # janelas que abrem quando um clique cai no ícone de jogos ou no bot da loja do derby: fecha no X
    if not in_minigame and time.time() - last_close > 2:
        for name, dx, dy in (("jogos", 271, 4), ("derby_store", 155, 2), ("porta_moeda", 112, 2)):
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
        server = not ok and find_ui(frame, "enter_hotel")  # jogo reaberto: escolha de servidor (já vem marcado)
        if server:
            print("Escolhendo o servidor: Enter Hotel")
            game.click(*server)
            time.sleep(10)
            continue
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
    # na hora do Derby vai logo para o quarto público (o Bob da inscrição fica lá)
    derby_now = AUTO_ROOM and derby_time() and ROOM_NAME != XP_ROOM
    if state == "SEARCHING" and not in_minigame and not in_kraken \
            and (time.time() - last_room_check > AUTO_ROOM_EVERY or derby_now and time.time() - last_room_check > 30) \
            and (AUTO_ROOM or not ROOM_NAME):
        last_room_check = time.time()
        best = (AUTO_ROOM and ((XP_ROOM if derby_time() else best_room(SITE_ROOMS)) or XP_ROOM)) or (None if ROOM_NAME else last_room)
        if best and best != ROOM_NAME:
            print(f"{'Melhor quarto agora' if AUTO_ROOM else 'Voltando para'}: {best}, indo pelo navegador")
            if navigate(game, best, detect_room):
                frame = game.grab(0, 0, w, h)
                update_room(frame)
                search_start_time = time.time()
            else:
                last_room_check = time.time() - AUTO_ROOM_EVERY + 30  # falhou (jogo lento?): tenta de novo em 30 s


    # ---------------- EVENTO DO KRAKEN ----------------
    # durante o evento não pesca: acerta o olho (fase 1) e puxa com Espaço conforme a seta do jogo (fase 2)

    pull, arrow = pull_action(frame) or (None, None)
    kraken_on = pull is not None or event_active(frame)

    if kraken_on:
        if not in_kraken:
            print("Evento do Kraken! Pausando a pesca")
            in_kraken = True
        # fase 2 (linha frouxa): segura o botão da seta enquanto pede SEGURE, solta quando pede SOLTE
        if pull == "hold" and not space_down:
            game.mouse_down(*arrow)
            space_down = True
        elif pull != "hold" and space_down:
            game.mouse_up()
            space_down = False
        join = find_ui(frame, "kraken_entrar")
        if join and time.time() - last_throw > 3:
            print("Entrando no evento do Kraken")
            game.click(*join)
            last_throw = time.time()
        if pull is None:
            eye = weak_spot(frame)
            if eye:
                last_eye = eye
            eye = eye or last_eye  # sem o "Ponto fraco!" (olho não vermelho): clica onde ele estava
            if eye and time.time() - last_throw > 1:
                print("Arpão no olho do Kraken em", eye)
                game.click(*eye)
                last_throw = time.time()
    else:
        if space_down:
            game.mouse_up()
            space_down = False
        last_eye = None
        if in_kraken:
            print("Evento do Kraken terminou, voltando a pescar")
            in_kraken = False
            kraken_shots_until = time.time() + 20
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

    elif SNOW_EVENT and snow.event_active(frame) and not find_ui(frame, "frenesi_icone", 0.8):  # frenesi vale mais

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

        # o peixinho em cima da cabeça do boneco = pescando no buraco (a pesca se repete sozinha, peixe após peixe):
        # fica até ele sumir; se nem aparecer em HOLE_WAIT s, o buraco está vazio ou ocupado
        fishing_now = cv2.minMaxLoc(cv2.matchTemplate(frame, FISHING_BUBBLE, cv2.TM_CCOEFF_NORMED))[1] >= 0.8
        if hole_target:
            if fishing_now:
                hole_fishing, hole_busy_until = True, now + HOLE_BUBBLE_GONE
            if now - hole_rotate_check > 60:  # virou a hora do rodízio de tipos: sai mesmo pescando
                hole_rotate_check = now
                kinds = sorted({k for k, _ in find_holes(frame)})
                want = best_kinds(kinds)[0][:1] if kinds else []
                if want and want[0] != hole_kind:
                    print(f"Hora de trocar de buraco: {want[0][5:]}")
                    hole_target, hole_kind = None, None
            if hole_target is None:
                pass
            elif hole_fishing and now > hole_busy_until:
                print("Parou de pescar no buraco, escolhendo de novo")
                hole_target = None
            elif not hole_fishing and now - hole_started > HOLE_WAIT:
                print("Buraco sem peixe ou bloqueado, tentando outro")
                hole_cool[(hole_target[0] // 8, hole_target[1] // 8)] = now + HOLE_COOLDOWN
                hole_target = None

        if hole_target is None:
            holes = find_holes(frame)
            order, score = best_kinds(sorted({k for k, _ in holes})) if holes else ([], {})
            pick = None
            if fishing_now and hole_kind in ("?", order[0] if order else None):
                # já pescando (bot reiniciado, ou o tipo da hora é o mesmo): clicar para andar interromperia
                hole_target, hole_started, hole_fishing, hole_busy_until = (0, 0), now, True, now + HOLE_BUBBLE_GONE
                hole_kind = order[0] if hole_kind == "?" and order else hole_kind
                order = []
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
                hole_target, hole_started, hole_fishing, hole_kind = hole, time.time(), False, kind

    # ---------------- SEARCHING ----------------

    elif state == "SEARCHING":

        if time.time() - search_start_time > 20:

            print("20s sem encontrar peixe — resetando busca")

            reset_motion()

            update_room(frame)

            search_start_time = time.time()

            continue


        fishes = detect_fish(frame)
        others = remember_bobbers(find_bobbers(frame))

        if fishes and avatar_pos:
            fishes = [f for f in fishes if dist(f, avatar_pos) > AVATAR_MASK_R]

        if fishes:
            # respingo/linha de outro jogador mexe a água igual a peixe: ignora o que está em cima de uma boia
            fishes = [f for f in fishes if all(dist(f, b) > BOBBER_TRACK_R for b in others)]

        if fishes:

            # o mais perto do boneco: menos caminhada
            target_pos = nearest(fishes, avatar_pos or target_pos or fishes[0])
            # peixe só aparece quando mexe: se enquanto pescava viu um mais perto que o achado agora
            # (inclusive o da própria boia, quando a linha só escapou), espera ele mexer de novo em vez de atravessar o quarto
            if avatar_pos and time.time() - search_start_time < LOOK_AROUND and any(
                    time.time() - t < SPOT_KEEP and dist(p, avatar_pos) < dist(target_pos, avatar_pos) - FOLLOW_RADIUS
                    for p, t in spotted):
                continue

            print("Peixe detectado em", target_pos, "- clicando")

            if not avatar_pos or dist(avatar_pos, target_pos) > WALK_FIRST_DIST:
                walk_near(frame, target_pos)
                # o peixe nadou enquanto o boneco andava: clica onde ele está agora
                near = [f for f in (detect_fish(game.grab(0, 0, w, h)) or []) if dist(f, target_pos) < FOLLOW_RADIUS * 2]
                if near:
                    target_pos = nearest(near, target_pos)
            click_lake(*target_pos)
            click_pos = target_pos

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
                  and not (avatar_pos and dist(f, avatar_pos) <= AVATAR_STEP_R and f[1] < avatar_pos[1])]  # corpo do boneco fica acima do pé

        if fishes:
            target_pos = nearest(fishes, target_pos)
            last_seen = now

        # a nossa é uma boia nova perto do clique; as já vistas (mesmo piscando) são de outros jogadores,
        # e a que surge logo após o 1º clique também (a nossa só cai depois de andar e lançar)
        bobbers = find_bobbers(frame)
        mine = [] if now - move_time <= MIN_CAST_TIME else [
            b for b in bobbers if dist(b, click_pos) < BOBBER_RADIUS and not seen_bobber(b)]
        if not mine:  # perto do clique, no começo, pode ser a nossa caindo rápido (boneco já parado): não marca como de outro
            remember_bobbers([b for b in bobbers if now - move_time > MIN_CAST_TIME or dist(b, click_pos) >= BOBBER_RADIUS])

        if not mine and now - move_time > MIN_CAST_TIME:  # boia não achada mas o balão de pescando já está no boneco
            if my_feet(frame):
                mine = [click_pos]

        if mine:

            # parar de clicar: clique com a linha na água conta como auto click e trava o estado pescando
            my_bobber = nearest(mine, target_pos)
            bobber_seen = now
            avatar_pos = my_bobber  # o boneco está na beira, do lado da boia

            print("Linha na água em", my_bobber, "- esperando o peixe")
            bubble_seen = None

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
            if now - move_time > STUCK_AFTER:
                walk_near(frame, target_pos)  # não chega lançar daqui (gente no caminho?): anda até o píer do lado

            click_lake(*target_pos)
            click_pos = target_pos

            last_click = now

        if debug_mode:
            cv2.circle(frame,target_pos,10,(0,255,255),2)


    # ---------------- FISHING ----------------

    elif state == "FISHING":

        # o balão de "pescando" (só o nosso aparece) manda: sumiu = parou de pescar; a boia só vale antes dele aparecer
        feet = my_feet(frame)
        if feet:
            avatar_pos, bubble_seen = feet, time.time()
        spotted = [(p, t) for p, t in spotted if time.time() - t < SPOT_KEEP] + \
                  [(f, time.time()) for f in detect_fish(frame) or [] if avatar_pos and dist(f, avatar_pos) > AVATAR_MASK_R]
        near_mine = [] if bubble_seen else [b for b in find_bobbers(frame) if dist(b, my_bobber) < BOBBER_TRACK_R]
        bubble_gone = bubble_seen and time.time() - bubble_seen > BUBBLE_GONE_AFTER

        if bubble_gone:

            print("Linha saiu da água")
            capture_until = time.time() + CAPTURE_AFTER_CATCH
            reset_motion()
            time.sleep(0.5)
            state = "SEARCHING"
            search_start_time = time.time()

        elif near_mine or feet:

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
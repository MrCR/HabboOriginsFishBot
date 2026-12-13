"""Mapa de peixes (dados de br.habbofishing.com/fishopedia, horários em UTC).

    python fish_map.py update   # baixa os dados de novo para fish_data.json
    python fish_map.py          # mapa por quarto
    python fish_map.py agora    # peixes que faltam e estão ativos agora (lista dos que você tem: caught.txt)
"""
import html
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(HERE, "fish_data.json")
CAUGHT_FILE = os.path.join(HERE, "caught.txt")
SKIP_FILE = os.path.join(HERE, "desistir.txt")  # peixes que não saem: o melhor quarto ignora (um por linha)
URL = "https://br.habbofishing.com/fishopedia"
LEVEL_FILE = os.path.join(HERE, "fishing_level.json")  # nível de pesca (xp_level.py)
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _unwrap(x):
    # o Livewire embrulha listas/objetos como [valor, {"s": "arr"}]
    if isinstance(x, list) and len(x) == 2 and isinstance(x[1], dict) and "s" in x[1]:
        return _unwrap(x[0])
    if isinstance(x, list):
        return [_unwrap(i) for i in x]
    if isinstance(x, dict):
        return {k: _unwrap(v) for k, v in x.items()}
    return x


def update():
    """A Fishopedia carrega a lista por lazy load do Livewire: repete a chamada que o navegador faz."""
    with tempfile.TemporaryDirectory() as tmp:
        jar = os.path.join(tmp, "jar")
        page = subprocess.run(["curl", "-sfL", "-c", jar, URL], capture_output=True, text=True, check=True).stdout
        snapshot = html.unescape(re.search(r'wire:snapshot="([^"]+)"', page).group(1))
        arg = re.search(r"__lazyLoad\(&#039;([^&]+)&#039;\)", page).group(1)
        csrf = re.search(r'data-csrf="([^"]+)"', page).group(1)
        body = json.dumps({"_token": csrf, "components": [
            {"snapshot": snapshot, "updates": {}, "calls": [{"path": "", "method": "__lazyLoad", "params": [arg]}]}]})
        resp = subprocess.run(["curl", "-sf", "-b", jar, "-H", "Content-Type: application/json", "-H", "X-Livewire: 1",
                               "-H", f"Referer: {URL}", "--data-binary", "@-", URL.rsplit("/", 1)[0] + "/livewire/update"],
                              input=body, capture_output=True, text=True, check=True).stdout
    fish = _unwrap(json.loads(json.loads(resp)["components"][0]["snapshot"])["data"]["allFish"])
    if not fish or "name" not in fish[0]:
        sys.exit("Formato do site mudou, nada salvo")
    with open(DATA_FILE, "w") as f:
        json.dump({"source": URL, "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   "hours_timezone": "UTC", "fish": fish}, f, ensure_ascii=False, indent=1)
    print(f"{len(fish)} peixes salvos em fish_data.json")


def load_fish():
    with open(DATA_FILE) as f:
        return json.load(f)["fish"]


def active(fish, now):
    """Peixe aparece agora? (horas em UTC; janela pode virar a meia-noite)."""
    hours, days = fish.get("active_hours"), fish.get("active_days")
    if not hours or not days or not fish.get("location"):
        return False
    h = now.hour
    in_hours = hours["from"] <= h < hours["to"] if hours["from"] < hours["to"] else (h >= hours["from"] or h < hours["to"])
    # shortcut: janela que vira a meia-noite usa o dia de início dela, não o do dia seguinte
    return in_hours and DAYS[now.weekday()] in days


def fishing_level():
    """Peixe com nível acima do nosso não morde; sem o arquivo, não filtra."""
    if not os.path.exists(LEVEL_FILE):
        return 99
    with open(LEVEL_FILE) as f:
        return json.load(f)["level"]


def _level(fish):
    """Nível mínimo de pesca do peixe; "?" ou vazio (buracos, eventos) conta como 0."""
    lv = str(fish.get("level") or "")
    return int(lv) if lv.isdigit() else 0


def missing_now(fish, now, have):
    """Peixes que faltam e aparecem agora (sem Derby nem eventos)."""
    return [f for f in fish if active(f, now) and not f.get("event") and f["location"] != "All locations"
            and f["name"].lower() not in have | caught(SKIP_FILE) and _level(f) <= fishing_level()]


def best_room(site_rooms, now=None):
    """Quarto do bot com mais peixes faltando agora, entre os que ele sabe navegar (ou None)."""
    now = now or datetime.now(timezone.utc)
    counts = {}
    for f in missing_now(load_fish(), now, caught()):
        room = site_rooms.get(f["location"])
        if room:  # empate: quarto com peixe de nível mais alto (mais XP)
            n, lvl = counts.get(room, (0, 0))
            counts[room] = (n + 1, max(lvl, _level(f)))
    return max(counts, key=counts.get) if counts else None


def caught(path=CAUGHT_FILE):
    if not os.path.exists(path):
        return set()
    with open(path) as f:
        return {line.strip().lower() for line in f if line.strip()}


def _when(fish):
    hours, days = fish.get("active_hours"), fish.get("active_days")
    if not hours:
        return "?"
    h = "o dia todo" if (hours["from"], hours["to"]) == (0, 24) else f"{hours['from']:02d}-{hours['to']:02d}h UTC"
    d = "todo dia" if days and len(days) == 7 else ",".join(days or [])
    return f"{h}, {d}"


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "update":
        update()
        sys.exit()

    fish = load_fish()
    if cmd == "agora":
        now = datetime.now(timezone.utc)
        have = caught()
        todo = missing_now(fish, now, have)
        print(f"{now:%a %H:%M} UTC — {len(todo)} peixes que faltam estão ativos agora:")
        for f in sorted(todo, key=lambda f: (f["location"], -f.get("rarity", 0))):
            print(f"  {f['location']:<16} {f['name']:<22} raridade {f.get('rarity')}  captura {f.get('catch_rate')}%  nível {f.get('level')}")
    else:
        by_room = {}
        for f in fish:
            by_room.setdefault(f.get("location") or "(sem local no site)", []).append(f)
        for room, items in sorted(by_room.items()):
            print(f"\n== {room} ({len(items)})")
            for f in sorted(items, key=lambda f: str(f.get("level"))):
                print(f"  {f['name']:<22} nível {str(f.get('level')):<3} {_when(f)}")

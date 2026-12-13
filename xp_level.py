"""Nível de pesca: o real pela API oficial do Habbo Origins (nome do jogador em origins_player.txt) e o limite do
próximo nível pela tabela do br.habbofishing.com/levels; sem internet, estima pela soma do XP dos balões (xp.csv)
a partir da última leitura, guardada em fishing_level.json.

Uso: python xp_level.py            mostra o nível (e grava o real em fishing_level.json)
     python xp_level.py 83 4436747 4666226   grava uma leitura nova à mão (nível, XP total, XP do próximo nível)
"""
import csv
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
LEVEL_FILE = os.path.join(HERE, "fishing_level.json")
XP_LOG = os.path.join(HERE, "xp.csv")


def load():
    with open(LEVEL_FILE) as f:
        return json.load(f)


def save(d):
    with open(LEVEL_FILE, "w") as f:
        json.dump(d, f, indent=1)


def gained_since(since):
    if not os.path.exists(XP_LOG):
        return 0, 0
    rows = [r for r in csv.reader(open(XP_LOG)) if len(r) == 3 and r[0] >= since and r[2].isdigit()]
    return sum(int(r[2]) for r in rows), len(rows)


API = "https://origins.habbo.com.br/api/public"
PLAYER_FILE = os.path.join(HERE, "origins_player.txt")


def _json(url):
    return json.loads(subprocess.run(["curl", "-sf", "--max-time", "15", url], capture_output=True, text=True,
                                     check=True).stdout)


def official():
    """(nível, XP) de pesca pela API oficial."""
    with open(PLAYER_FILE) as f:
        name = f.read().strip()
    uid = _json(f"{API}/users?name={urllib.parse.quote(name)}")["uniqueId"]
    d = _json(f"{API}/skills/{uid}?skillType=FISHING")
    return d["level"], d["experience"]


def next_level_xp(level):
    """XP total que o nível level+1 pede, pela tabela de níveis do HabboFishing."""
    page = subprocess.run(["curl", "-sfL", "--max-time", "15", "https://br.habbofishing.com/levels"],
                          capture_output=True, text=True, check=True).stdout
    m = re.search(rf">\s*{level + 1}\s*<.*?>\s*([\d,]+) XP\s*<", page, re.S)
    return int(m.group(1).replace(",", "")) if m else None


def status():
    try:
        level, xp = official()
    except Exception as e:
        return f"(API fora: {e}) " + estimate()
    old = load() if os.path.exists(LEVEL_FILE) else {}
    nxt = old.get("next") if old.get("level") == level and old.get("next") else None
    if not nxt:
        try:
            nxt = next_level_xp(level)
        except Exception:
            pass
    save({"level": level, "xp": xp, "next": nxt, "since": time.strftime("%Y-%m-%d %H:%M:%S")})
    up = f"SUBIU para o nível {level}! " if old.get("level") and level > old["level"] else ""
    left = f", faltam {nxt - xp:,} para o {level + 1}" if nxt else ""
    return f"{up}Nível {level}: XP {xp:,} (oficial){left}"


def estimate():
    d = load()
    xp, n = gained_since(d["since"])
    total = d["xp"] + xp
    if d.get("next") and total >= d["next"]:
        # subiu: o limite do nível seguinte só aparece na Loja de Pesca
        d.update(level=d["level"] + 1, xp=total, next=None, since=time.strftime("%Y-%m-%d %H:%M:%S"))
        save(d)
        return f"SUBIU para o nível {d['level']}! (XP {total:,}). Veja o próximo limite na Loja de Pesca."
    left = f", faltam {d['next'] - total:,} para o {d['level'] + 1}" if d.get("next") else ", próximo limite desconhecido"
    return f"Nível {d['level']}: XP {total:,} (+{xp:,} em {n} capturas desde {d['since']}){left}"


if __name__ == "__main__":
    if len(sys.argv) == 4:
        save({"level": int(sys.argv[1]), "xp": int(sys.argv[2]), "next": int(sys.argv[3]),
              "since": time.strftime("%Y-%m-%d %H:%M:%S")})
        print(estimate())
    else:
        print(status())

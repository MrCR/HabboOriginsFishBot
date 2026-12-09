"""Nível de pesca estimado pela soma do XP dos balões de captura (xp.csv), a partir da última
leitura na Loja de Pesca (placa FISH do Snouthill Pier > Estatísticas), guardada em fishing_level.json.

Uso: python xp_level.py            mostra o nível e sobe o nível no arquivo se passou do limite
     python xp_level.py 83 4436747 4666226   grava uma leitura nova (nível, XP total, XP do próximo nível)
"""
import csv
import json
import os
import sys
import time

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


def status():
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
    print(status())

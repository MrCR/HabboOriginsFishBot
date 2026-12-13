"""Derby de pesca pelo br.habbofishing.com/derbies (horários do site em UTC; aqui mostra no horário local).

    python derby.py            # derby ao vivo, próximos derbies e classificação do Frenzy
    python derby.py standard   # classificação do modo Standard (peso)
"""
import html
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

URL = "https://br.habbofishing.com/derbies"
EVERY = timedelta(hours=4)  # um derby a cada 4 h (00:30, 04:30, ... UTC)


def _get(url, jar):
    return subprocess.run(["curl", "-sfL", "-c", jar, "-b", jar, url], capture_output=True, text=True, check=True).stdout


def _text(page):
    t = re.sub(r"<(script|style).*?</\1>", "", page, flags=re.S)
    t = html.unescape(re.sub(r"<[^>]+>", "\n", t))
    return [l.strip() for l in t.splitlines() if l.strip()]


def _utc(s, year):
    return datetime.strptime(f"{s} {year}", "%d %b %H:%M %Y").replace(tzinfo=timezone.utc)


def schedule(page):
    """Derby ao vivo (ou None) e início dos últimos derbies, do mais novo ao mais velho."""
    lines = _text(page)
    starts = [datetime.strptime(lines[i + 1], "%d %b %Y %H:%M").replace(tzinfo=timezone.utc)
              for i, l in enumerate(lines) if l == "Derby" and re.match(r"\d+ \w+ \d{4} \d\d:\d\d$", lines[i + 1])]
    live = None
    if "Inscrição" in lines and "Ativo" in lines:
        def window(label):
            i = lines.index(label)  # "13 Dec 12:30", "–", "12:40 UTC"
            a = _utc(lines[i + 1], starts[0].year if starts else datetime.now().year)
            b = a.replace(hour=int(lines[i + 3][:2]), minute=int(lines[i + 3][3:5]))
            return a, b if b > a else b + timedelta(days=1)
        url = re.search(r'href="([^"]+)"[^>]*>\s*Ver derby ao vivo', page)
        status = lines[lines.index("Status") + 1] if "Status" in lines else "?"
        live = {"status": status, "inscricao": window("Inscrição"), "ativo": window("Ativo"),
                "url": url.group(1) if url else None}
    return live, starts


def next_derbies(starts, now=None, n=3):
    """Próximos inícios (abertura da inscrição) seguindo o ritmo de 4 h do último derby listado."""
    now = now or datetime.now(timezone.utc)
    t = starts[0]
    while t <= now:
        t += EVERY
    return [t + EVERY * i for i in range(n)]


def derby_time(now=None):
    """Inscrição ou derby rolando agora? (xx:30-xx:55 UTC das horas 0, 4, 8, ...; sem internet)"""
    now = now or datetime.now(timezone.utc)
    return now.hour % 4 == 0 and 30 <= now.minute < 55


def registration_time(now=None):
    """Inscrição aberta agora? (xx:30-xx:40 UTC das horas 0, 4, 8, ...)"""
    now = now or datetime.now(timezone.utc)
    return now.hour % 4 == 0 and 30 <= now.minute < 40


def ranking(derby_url, mode, jar):
    """Classificação do derby (modo 'standard' ou 'frenzy'): o site troca de aba por Livewire."""
    page = _get(derby_url, jar)
    snap = next(html.unescape(s) for s in re.findall(r'wire:snapshot="([^"]+)"', page) if "derby-leaderboard" in s)
    csrf = re.search(r'data-csrf="([^"]+)"', page).group(1)
    body = json.dumps({"_token": csrf, "components": [{"snapshot": snap, "updates": {},
                       "calls": [{"path": "", "method": "setParticipantMode", "params": [mode]}]}]})
    resp = subprocess.run(["curl", "-sf", "-b", jar, "-H", "Content-Type: application/json", "-H", "X-Livewire: 1",
                           "-H", f"Referer: {derby_url}", "--data-binary", "@-", URL.rsplit("/", 1)[0] + "/livewire/update"],
                          input=body, capture_output=True, text=True, check=True).stdout
    lines = _text(json.loads(resp)["components"][0]["effects"]["html"])
    rows = []
    for i, l in enumerate(lines):
        if l.isdigit() and i + 2 < len(lines) and lines[i + 2].startswith(("Weight", "Score")):
            rows.append((int(l), lines[i + 1], " ".join(x.lstrip("- ") for x in lines[i + 2:i + 5])))
    return rows


def local(t):
    return t.astimezone().strftime("%d/%m %H:%M")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "frenzy"
    with tempfile.TemporaryDirectory() as tmp:
        jar = os.path.join(tmp, "jar")
        live, starts = schedule(_get(URL, jar))
        if live:
            (ia, ib), (aa, ab) = live["inscricao"], live["ativo"]
            print(f"Derby {live['status']}: inscrição {local(ia)}-{ib.astimezone():%H:%M}, "
                  f"ativo {local(aa)}-{ab.astimezone():%H:%M}")
        if starts:
            print("Próximos (abre a inscrição):", ", ".join(local(t) for t in next_derbies(starts)))
        if live and live["url"]:
            rows = ranking(live["url"], mode, jar)
            print(f"Classificação {mode}:" if rows else f"Classificação {mode}: ninguém ainda")
            for pos, name, info in rows[:10]:
                print(f"  {pos}. {name} - {info}")

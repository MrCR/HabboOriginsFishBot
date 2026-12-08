"""Leitura da fonte pixelada dos balões do jogo, letra por letra, com uma fonte aprendida de exemplos.

Ensinar com um balão de texto conhecido:  python chat_ocr.py learn balao.png "Você pegou um Tuna! (+305 EXP)"
Ler:                                      python chat_ocr.py read balao.png
"""
import json
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_FILE = os.path.join(HERE, "font.json")
SPACE_GAP = 4  # colunas vazias seguidas que contam como espaço


def _ink(img):
    """Texto preto sobre o branco do balão."""
    return (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) < 100).astype(np.uint8)


def _interior(img):
    """Só o miolo branco do balão: a borda escura viraria 'letra'."""
    white = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) > 200
    rows = np.nonzero(white.mean(axis=1) > 0.5)[0]
    if len(rows) == 0:
        return img[:0]
    img = img[rows.min():rows.max() + 1]
    cols = np.nonzero((cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) > 200).mean(axis=0) > 0.3)[0]
    return img[:, cols.min():cols.max() + 1] if len(cols) else img[:, :0]


MAX_LINE = 13  # px de altura de uma linha com acento e descendente
LINE_GAP = 3  # linhas vazias que separam duas linhas de texto (acento fica a 1-2 px da letra)


def _lines(ink):
    """Faixas (y0, y1) de cada linha de texto: nomes compridos quebram o balão em duas."""
    rows = np.nonzero(ink.any(axis=1))[0]
    if len(rows) == 0:
        return []
    out, start, prev = [], rows[0], rows[0]
    for r in rows[1:]:
        if r - prev > LINE_GAP:
            out.append((start, prev + 1))
            start = r
        prev = r
    out.append((start, prev + 1))
    # descendentes (g, p) quase encostam na linha de baixo: faixa alta demais = 2 linhas, corta na fileira mais vazia
    split = []
    for y0, y1 in out:
        if y1 - y0 > MAX_LINE:
            counts = ink[y0 + 8:y1 - 5].sum(axis=1)
            cut = y0 + 8 + int(np.argmin(counts))
            split += [(y0, cut), (cut + 1, y1)]
        else:
            split.append((y0, y1))
    return split


def glyphs(img):
    """Lista de (bitmap da letra, espaço antes?, topo) da esquerda para a direita, linha por linha."""
    img = _interior(img)
    if img.size == 0:
        return []
    ink = _ink(img)
    out = []
    for n, (y0, y1) in enumerate(_lines(ink)):
        line = _glyphs_line(ink[y0:y1])
        if n and line:  # quebra de linha conta como espaço
            bm, _, top = line[0]
            line[0] = (bm, True, top)
        # topo relativo à linha: as duas linhas usam a mesma régua
        base = min(t for _, _, t in line) if line else 0
        out += [(bm, sp, t - base) for bm, sp, t in line]
    return out


def _glyphs_line(ink):
    cols = ink.any(axis=0)
    out, x, gap = [], 0, 0
    W = ink.shape[1]
    while x < W:
        if not cols[x]:
            gap += 1
            x += 1
            continue
        x0 = x
        while x < W and cols[x]:
            x += 1
        g = ink[:, x0:x]
        rows = np.nonzero(g.any(axis=1))[0]
        out.append((g[rows.min():rows.max() + 1], gap >= SPACE_GAP and bool(out), rows.min()))
        gap = 0
    return out


def _key(bitmap, top):
    # topo relativo entra na chave: vírgula e apóstrofo têm o mesmo desenho em alturas diferentes
    return f"{top}:{bitmap.shape[1]}:" + "".join("".join(map(str, r)) for r in bitmap)


def load_font():
    if os.path.exists(FONT_FILE):
        with open(FONT_FILE) as f:
            return json.load(f)
    return {}


def _baseline_top(gs):
    return 0  # glyphs() já devolve o topo relativo à própria linha


def learn(img, text):
    """Ensina as letras de um balão cujo texto é conhecido. Devolve quantas letras novas aprendeu."""
    gs = glyphs(img)
    chars = [c for c in text if c != " "]
    if len(gs) != len(chars):
        raise ValueError(f"{len(gs)} letras na imagem e {len(chars)} no texto: recorte só o texto do balão")
    base = _baseline_top(gs)
    font = load_font()
    new = 0
    for (bm, _, top), ch in zip(gs, chars):
        k = _key(bm, top - base)
        if font.get(k) not in (None, ch):
            raise ValueError(f"letra já ensinada como {font[k]!r}, agora {ch!r}")
        new += k not in font
        font[k] = ch
    with open(FONT_FILE, "w") as f:
        json.dump(font, f, ensure_ascii=False)
    return new


MAX_DIFF = 1  # pixels diferentes tolerados (compressão/borda); acima disso a letra é desconhecida


def _match(font, bm, top):
    k = _key(bm, top)
    if k in font:
        return font[k]
    # mais parecida com o mesmo tamanho e altura
    prefix = f"{top}:{bm.shape[1]}:"
    bits = np.frombuffer(k[len(prefix):].encode(), np.uint8)
    best, best_d = "?", MAX_DIFF + 1
    for fk, ch in font.items():
        # letras pequenas (l, !, i, ., ') diferem por 1 pixel: só aceita igual
        if fk.startswith(prefix) and len(fk) == len(k) and bm.sum() >= 10:
            d = int((np.frombuffer(fk[len(prefix):].encode(), np.uint8) != bits).sum())
            if d < best_d:
                best, best_d = ch, d
    return best


def read(img, font=None):
    """Texto do balão; letras desconhecidas viram '?'."""
    font = font if font is not None else load_font()
    gs = glyphs(img)
    base = _baseline_top(gs)
    return "".join((" " if space else "") + _match(font, bm, top - base) for bm, space, top in gs)


def resolve_name(name, known):
    """'?ellow Perish' -> 'Yellow Perish' se só um nome conhecido encaixa nas letras lidas, senão None."""
    fits = [k for k in known if len(k) == len(name) and all(a == "?" or a == b for a, b in zip(name, k))]
    return fits[0] if len(fits) == 1 else None


def learn_known(img, text):
    """Ensina só as letras que não são '?' (ex: nome resolvido, mas dígito do XP ainda desconhecido)."""
    gs = glyphs(img)
    chars = [c for c in text if c != " "]
    if len(gs) != len(chars):
        return 0
    font = load_font()
    new = 0
    for (bm, _, top), ch in zip(gs, chars):
        k = _key(bm, top)
        if ch != "?" and k not in font:
            font[k] = ch
            new += 1
    with open(FONT_FILE, "w") as f:
        json.dump(font, f, ensure_ascii=False)
    return new


def find_catch_bubbles(frame):
    """Recortes dos balões "Você pegou um ...": a cápsula azul-escura com o ícone do peixe fica à esquerda."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    capsule = cv2.inRange(hsv, (100, 150, 110), (112, 255, 190))
    n, _, stats, _ = cv2.connectedComponentsWithStats(capsule)
    out = []
    for x, y, w, h, area in stats[1:]:
        if 18 <= w <= 45 and 10 <= h <= 40 and area >= 60:  # até 40: balão de duas linhas
            band = frame[max(0, y - 3):y + h + 3, x + w:min(frame.shape[1], x + w + 320)]
            if not band.size:
                continue
            # o balão acaba onde a faixa do meio deixa de ser só branco/preto (começa o cenário)
            g = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
            mid = g[g.shape[0] // 2 - 3:g.shape[0] // 2 + 3]
            ok = (((mid > 200) | (mid < 100)).mean(axis=0) > 0.8).tolist() + [False] * 3
            end = next(i for i in range(len(ok) - 2) if not (ok[i] or ok[i + 1] or ok[i + 2]))
            if end > 20:
                out.append(((int(x), int(y)), band[:, :end]))
    return out


def catch_raw_name(text):
    """Trecho do nome (pode ter '?'): "Você pegou um Tuna! ..." ou, no peixe dourado, "GOLDEN Mahi Mahi! ..."."""
    import re
    m = re.search(r"(?:pegou um|GOLDEN) (.+?)!", text)
    return m.group(1) if m else None


def catch_name(text):
    """Nome do peixe sem letras desconhecidas, ou None."""
    raw = catch_raw_name(text)
    return raw if raw and "?" not in raw else None


def is_golden(text):
    return text.startswith("GOLDEN")


if __name__ == "__main__":
    cmd, path = sys.argv[1], sys.argv[2]
    img = cv2.imread(path)
    if cmd == "learn":
        print(learn(img, sys.argv[3]), "letras novas")
    print(read(img))

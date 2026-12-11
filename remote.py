"""Controle remoto web (celular): ver e clicar no jogo, digitar, ligar/desligar o bot, abrir/fechar o jogo.

    python remote.py            # escuta em 0.0.0.0:8765 e mostra a URL com o token

Escuta em todos os IPs: o acesso exige o token de remote_token.txt (gerado na 1ª vez).
"""
import hmac
import http.server
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse

import cv2

from window_utils import WINDOW_TITLE, GameWindow

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("REMOTE_PORT", 8765))
TOKEN_FILE = os.path.join(HERE, "remote_token.txt")
LOG_FILE = os.path.join(HERE, "bot.log")
STEAM_APP = "steam://rungameid/3809900"
GAME_PROCESS = "habbo-origins-windows-x86_64"  # trecho do caminho do jogo nos processos do Proton

if not os.path.exists(TOKEN_FILE):
    with open(TOKEN_FILE, "w") as f:
        f.write(secrets.token_urlsafe(24))
    os.chmod(TOKEN_FILE, 0o600)
with open(TOKEN_FILE) as f:
    TOKEN = f.read().strip()

lock = threading.Lock()  # o Xlib não é thread-safe
_game = None
bot = None


def game():
    global _game
    if _game is None:
        _game = GameWindow(WINDOW_TITLE)
    return _game


def with_game(fn):
    """Roda fn(game) e reconecta uma vez se o jogo foi reaberto."""
    global _game
    with lock:
        try:
            return fn(game())
        except Exception:
            _game = None
            return fn(game())


def bot_running():
    return subprocess.run(["pgrep", "-f", "fishing_bot.py"], capture_output=True).returncode == 0


def start_bot(auto_room):
    global bot
    if bot_running():
        return "o bot já está rodando (talvez pelo painel)"
    args = [sys.executable, "-u", "fishing_bot.py", "--no-debug"] + (["--auto-room"] if auto_room else [])
    # direto no arquivo (não por pipe): o bot continua vivo se o remoto for reiniciado
    bot = subprocess.Popen(args, cwd=HERE, stdout=open(LOG_FILE, "a"), stderr=subprocess.STDOUT,
                           start_new_session=True)
    return "bot iniciado"


def stop_bot():
    subprocess.run(["pkill", "-f", "fishing_bot.py"])
    return "bot parado"


def open_game():
    try:
        with_game(lambda g: g.size())
        return "o jogo já está aberto"
    except Exception:
        pass
    try:
        from Xlib import display
        display.Display(":99").close()
    except Exception:
        subprocess.Popen([os.path.join(HERE, "game_display.sh")], cwd=HERE, start_new_session=True)
        time.sleep(3)
    subprocess.Popen(["steam", STEAM_APP], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "abrindo o jogo pela Steam"


def close_game():
    stop_bot()
    subprocess.run(["pkill", "-f", GAME_PROCESS])
    return "jogo fechado"


def log_tail(n=150):
    if not os.path.exists(LOG_FILE):
        return ""
    with open(LOG_FILE, "rb") as f:
        f.seek(max(0, os.path.getsize(LOG_FILE) - 20000))
        return b"\n".join(f.read().splitlines()[-n:]).decode(errors="replace")


PAGE = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>FishBot</title><style>
body{font-family:sans-serif;margin:0;background:#111;color:#ddd}
#scr{width:100%;display:block;touch-action:manipulation}
.bar{display:flex;flex-wrap:wrap;gap:6px;padding:6px}
button,input{font-size:16px;padding:8px;border-radius:6px;border:0}
button{background:#2a6;color:#fff}button.r{background:#a33}button.g{background:#555}
input[type=text]{flex:1;min-width:120px}
pre{font-size:13px;white-space:pre-wrap;padding:6px;margin:0;height:55vh;overflow:auto;background:#000}
#st{padding:0 6px;font-size:14px}
</style></head><body>
<img id="scr" alt="jogo" style="display:none">
<div id="st"></div>
<div class="bar">
<button class="g" id="view" onclick="toggleView()">Mostrar jogo</button>
<button onclick="post('bot_start',{auto:document.getElementById('auto').checked})">▶ Bot</button>
<label><input type="checkbox" id="auto" checked> trocar de quarto</label>
<button class="r" onclick="post('bot_stop')">■ Bot</button>
<button class="g" onclick="post('game_open')">Abrir jogo</button>
<button class="r" onclick="confirm('Fechar o jogo?')&&post('game_close')">Fechar jogo</button>
</div>
<div class="bar">
<input type="text" id="txt" placeholder="texto para o jogo">
<button class="g" onclick="post('type',{text:txt.value,enter:true});txt.value=''">Enviar</button>
<button class="g" onclick="post('key',{key:'q'})">Q</button>
<button class="g" onclick="post('key',{key:'e'})">E</button>
<button class="g" onclick="post('special',{key:'Escape'})">Esc</button>
</div>
<pre id="log"></pre>
<script>
const T=new URLSearchParams(location.search).get('t');
const scr=document.getElementById('scr');
function post(a,b){return fetch('/api/'+a+'?t='+T,{method:'POST',body:JSON.stringify(b||{})})
 .then(r=>r.text()).then(m=>{document.getElementById('st').textContent=m})}
scr.onclick=e=>{const r=scr.getBoundingClientRect();
 post('click',{x:Math.round((e.clientX-r.left)*scr.naturalWidth/r.width),
               y:Math.round((e.clientY-r.top)*scr.naturalHeight/r.height)})};
let showing=false,looping=false;
function toggleView(){showing=!showing;scr.style.display=showing?'block':'none';
 document.getElementById('view').textContent=showing?'Esconder jogo':'Mostrar jogo';if(showing&&!looping)frame()}
// só baixa imagens com o jogo à mostra (economiza dados na VPN); um laço por vez
function frame(){looping=showing;if(!showing)return;const i=new Image();
 i.onload=()=>{scr.src=i.src;setTimeout(frame,400)};
 i.onerror=()=>setTimeout(frame,2000);i.src='/frame.jpg?t='+T+'&'+Date.now()}
function status(){fetch('/api/status?t='+T).then(r=>r.json()).then(s=>{
 const L=document.getElementById('log');
 // rola para o fim, a não ser que você tenha subido para ler
 const atEnd=L.scrollTop+L.clientHeight>=L.scrollHeight-20;
 if(L.textContent!==s.log){L.textContent=s.log;if(atEnd)L.scrollTop=L.scrollHeight}
 document.getElementById('st').textContent=(s.bot?'Bot rodando':'Bot parado');
 document.title=(s.bot?'▶ ':'■ ')+'FishBot'}).finally(()=>setTimeout(status,2000))}
frame();status();
</script></body></html>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _authorized(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return hmac.compare_digest(q.get("t", [""])[0], TOKEN)

    def _send(self, code, body, ctype="text/plain; charset=utf-8"):
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._authorized():
            return self._send(403, "token inválido")
        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if path == "/frame.jpg":
            try:
                img = with_game(lambda g: g.grab(0, 0, *g.size()))
            except Exception:
                return self._send(503, "jogo fechado")
            return self._send(200, cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes(), "image/jpeg")
        if path == "/api/status":
            return self._send(200, json.dumps({"bot": bot_running(), "log": log_tail()}), "application/json")
        self._send(404, "não existe")

    def do_POST(self):
        if not self._authorized():
            return self._send(403, "token inválido")
        action = urllib.parse.urlparse(self.path).path.removeprefix("/api/")
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        try:
            if action == "click":
                with_game(lambda g: g.click(int(body["x"]), int(body["y"])))
                msg = f"clique em {body['x']},{body['y']}"
            elif action == "type":
                text = str(body.get("text", ""))[:200]
                with_game(lambda g: (g.type_text(text), body.get("enter") and g.press_special("Return")))
                msg = "texto enviado"
            elif action == "key" and body.get("key") in ("q", "e"):
                with_game(lambda g: g.press(body["key"]))
                msg = f"tecla {body['key']}"
            elif action == "special" and body.get("key") in ("Escape", "Return", "BackSpace"):
                with_game(lambda g: g.press_special(body["key"]))
                msg = f"tecla {body['key']}"
            elif action == "bot_start":
                msg = start_bot(bool(body.get("auto")))
            elif action == "bot_stop":
                msg = stop_bot()
            elif action == "game_open":
                msg = open_game()
            elif action == "game_close":
                msg = close_game()
            else:
                return self._send(404, "ação desconhecida")
        except Exception as e:
            msg = f"erro: {e}"
        self._send(200, msg)


STUCK_AFTER = 20 * 60  # s sem captura com o bot rodando = travado (ex.: quarto sem o boneco depois de cair)
XP_LOG = os.path.join(HERE, "xp.csv")


def watchdog():
    """Reinicia jogo e bot quando o bot roda mas não pega nada há STUCK_AFTER."""
    last_fix = time.time()
    while True:
        time.sleep(60)
        try:
            last_catch = os.path.getmtime(XP_LOG) if os.path.exists(XP_LOG) else 0
            if not bot_running() or time.time() - max(last_catch, last_fix) < STUCK_AFTER:
                continue
            last_fix = time.time()
            with open(LOG_FILE, "a") as f:
                f.write(f"[vigia] {STUCK_AFTER // 60} min sem captura: reiniciando o jogo e o bot\n")
            close_game()
            time.sleep(5)
            open_game()
            for _ in range(36):  # até 3 min para a janela aparecer
                time.sleep(5)
                try:
                    with_game(lambda g: g.size())
                    break
                except Exception:
                    pass
            time.sleep(15)
            start_bot(True)
        except Exception as e:
            print("vigia:", e)


if __name__ == "__main__":
    threading.Thread(target=watchdog, daemon=True).start()
    ips = subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout.split()
    print("Controle remoto escutando em todos os IPs, porta", PORT)
    for ip in ips:
        print(f"  http://{ip}:{PORT}/?t={TOKEN}")
    http.server.ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()

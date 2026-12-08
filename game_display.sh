#!/bin/sh
# Abre um servidor X separado (:99) numa janela própria. O jogo roda dentro dele,
# então o bot captura e clica ali sem usar seu mouse, e a janela pode ser minimizada.
# Rode ANTES de abrir o jogo.

# O jogo reabre na última posição salva; fora de (0,0) ele fica fora do display de 960x540.
# Mover a janela depois não serve: o Wine continua achando que ela está na posição antiga e o mouse desalinha.
PREFS="$HOME/.local/share/Steam/steamapps/compatdata/3809900/pfx/drive_c/users/steamuser/AppData/Roaming/Habbo/Origins/prefs.json"
[ -f "$PREFS" ] && sed -i -E 's/("window\.(x|y)": )-?[0-9]+/\10/' "$PREFS"

exec Xwayland :99 -geometry 960x540 -decorate

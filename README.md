# 🎣 HabboOriginsFishBot

Bot de autopesca para o Jardim Flutuante do Habbo Hotel: Origins utilizando visão computacional com OpenCV.

- 🎬 Vídeo: https://youtu.be/dTrKskl54Vw
- 🎬 Demo Linux (painel, controle remoto, troca de quarto): [demo.mp4](demo.mp4)

## 📋 Descrição

Este bot automatiza o processo de pesca no Habbo Origins, detectando peixes através da análise de movimento na água e acompanhando a própria boia na água. Utiliza técnicas de Computer Vision para identificar:
- Movimento de peixes na área da água (através de máscaras HSV)
- Balão de pesca (template matching)
- Estados do jogo (procurando, movendo, esperando, pescando)

## ✨ Features

- ✅ Detecção automática de peixes usando análise de movimento acumulado
- ✅ Reconhece a própria boia (só a que aparece depois do clique, perto do peixe) e para de clicar com a linha na água
- ✅ Máquina de estados para gerenciar o ciclo completo de pesca
- ✅ Modo debug visual (F1) para acompanhar a detecção em tempo real
- ✅ Sistema de timeout e recuperação automática de falhas
- ✅ Captura otimizada de tela com MSS
- ✅ Integração com janela do cliente Habbo

## 🛠️ Tecnologias Utilizadas

- **Python 3.x**
- **OpenCV** - Processamento de imagem e detecção
- **NumPy** - Operações numéricas e matriciais
- **PyAutoGUI** - Automação de mouse
- **MSS** - Captura rápida de tela
- **Keyboard** - Hotkeys para controle
- **PyWin32** - Manipulação de janelas do Windows
- **PyGetWindow** - Listagem de janelas

## 📦 Instalação

1. Clone o repositório:
```bash
git clone https://github.com/seu-usuario/HabboOriginsFishBot.git
cd HabboOriginsFishBot
```

2. Instale as dependências:
```bash
pip install -r requirements.txt
```

## 🎮 Como Usar

### 1️⃣ Configure o Cliente Habbo Origins

Abra o cliente do Habbo Origins **sem marcar a opção "XL"**. É importante que a janela esteja no tamanho padrão para que as coordenadas funcionem corretamente.

![Cliente Habbo Origins](prints/2.png)

### 2️⃣ Posicione-se no Jardim Flutuante

- Entre no Jardim Flutuante do Habbo Origins
- Posicione seu personagem próximo ao lago de pesca
- Certifique-se de que a área do lago está visível na tela

### 3️⃣ Execute o Bot

```bash
python fishing_bot.py
```

![Bot em execução](prints/1.png)

> ⚠️ **Aviso:** no Windows a janela do jogo não pode ser minimizada durante a pesca (no Linux pode, veja abaixo).

### 🐧 Linux (Steam/Proton) — com a janela minimizada

No Linux o jogo roda num servidor X separado (`:99`). O bot captura e clica ali dentro,
sem usar o seu mouse, e a janela pode ser minimizada.

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
./game_display.sh &          # abre a janela do display :99
```

Na Steam: Habbo Hotel Origins → Propriedades → Opções de inicialização: `DISPLAY=:99 %command%`.
Abra o jogo (ele aparece dentro da janela do `:99`), entre no quarto e rode:

```bash
GAME_DISPLAY=:99 .venv/bin/python fishing_bot.py
```

Para colar texto (ex: senha) no jogo: copie no desktop, rode `.venv/bin/python clip99.py` e dê Ctrl+V no jogo.

O debug no Linux fecha com **ESC** na janela de debug (F1 global só funciona no Windows).
Os scripts `debug_*.py` / `calibrate_*.py` continuam só para Windows.

### 🎛️ Painel de controle

`.venv/bin/python control.py` abre um painel (sempre no topo) com: abrir o jogo (já no `:99`), esconder/mostrar o jogo (KDE),
iniciar/parar o bot, ligar a janela de debug, salvar/detectar quarto, enviar a área de
transferência ao jogo e ver os logs. Ele fica no seu desktop, fora do `:99`, para não
aparecer na captura do bot.

### 📱 Controle remoto (celular)

`.venv/bin/python remote.py` sobe um servidor web em todos os IPs (porta 8765) e mostra a URL
com o token. Pelo celular (na VPN): ver a tela do jogo e clicar nela, digitar no chat, Q/E/Esc,
ligar/desligar o bot (com ou sem troca de quarto) e abrir/fechar o jogo. Sem o token
(`remote_token.txt`, gerado na 1ª vez) tudo responde 403. O log do bot iniciado pelo remoto fica
em `bot.log`.

### 🗺️ Reconhecimento de quarto

O bot detecta sozinho em qual quarto você está, comparando a tela com uma referência
salva em `rooms/`. Salve uma vez por quarto (no quarto, câmera na posição padrão):

```bash
python rooms.py capture GARDEN
python rooms.py capture SNOUTHILL_PIER
python rooms.py            # mostra qual quarto foi detectado
```

Para um quarto novo (ex: parque do Infobus), digite o nome no painel e use
**Marcar áreas de pesca do quarto**: arraste um retângulo em cada parte da água e aperte ENTER
em cada um; ESC termina. As áreas ficam em `rooms/areas.json` (pode ter várias por quarto).
Quarto sem áreas marcadas usa a tela toda.

Pelo terminal: `python rooms.py areas INFOBUS_PARK`.

### 🧭 Troca de quarto e peixes que faltam

- `fish_map.py`: base de peixes do br.habbofishing.com (`fish_data.json`, horários em UTC).
  `python fish_map.py agora` lista os que faltam e estão ativos; os que você tem ficam em `caught.txt`.
- `navigator.py`: entra num quarto pelo navegador do jogo, achando os itens da lista por imagem
  (`nav/`). Teste: `python navigator.py GARDEN`. Quartos com caminho: Infobus Park, Jardim
  Flutuante (= Port Hana no site) e Snouthill Pier.
- Ao entrar num quarto o bot anda até o **ponto de espera** perto da água (o boneco longe não
  anda no clique do peixe). Ajuste pelo painel: **Marcar ponto de espera do quarto**.
- Com **Trocar de quarto sozinho** marcado no painel (`--auto-room`), a cada 10 min o bot vai
  para o quarto com mais peixes faltando naquele horário.

### 🕳️ Buracos de pesca no seu quarto

Rota `MEU_QUARTO` no navegador (Quartos de Hóspedes → Meu(s) → Pesca). No quarto, o bot acha os
buracos por tipo (`holes.py`: gelo/Arctic, Glukko, Deepgrove, areia/Sandy), escolhe o tipo com mais
peixes faltando no horário, anda até um tile vizinho livre (o duplo clique não faz o boneco andar)
e pesca com duplo clique. Sem peixe em 20s, considera o buraco vazio/bloqueado e tenta outro.

### 🐙 Evento do Kraken

Com o banner do evento na tela o bot para de pescar. Fase "acerte o olho": clica no olho, logo
abaixo do texto "Ponto fraco!". Fase "TODOS JUNTOS": segura/solta Espaço conforme a seta
SEGURE/SOLTE do próprio jogo (`kraken.py`). Não desvia das zonas vermelhas no píer.

### ❄️ Evento da neve

Com o ícone de floco no canto superior esquerdo o bot para de pescar e joga o evento
(`snow.py`): duplo clique num "Monte de Neve" para pegar a bola, duplo clique no "Boneco de
Neve" para arremessar. Como o boneco troca de skin a cada acerto, o bot clica nas
manchas cor de neve e confere o nome no painel de informação. Quando aparece o quadrado
vermelho (a bola de volta do boneco), sai de cima dele.

### 4️⃣ Modo Debug (Opcional)

Pressione **F1** para ativar/desativar o modo debug. No modo debug, você verá:
- Estado atual do bot (SEARCHING, MOVING, WAITING_BITE, FISHING)
- Detecção de peixes em tempo real (círculos verdes)
- Boia na água
- Visualização do processamento de imagem

![Detecção de peixes com OpenCV](prints/3.png)

*A imagem acima mostra como o OpenCV detecta os peixes através da análise de movimento na área da água.*

## 🔧 Arquivos Auxiliares

O projeto inclui scripts de debug e calibração:

- `debug_fish.py` - Testa a detecção de peixes
- `debug_balloon.py` - Testa a detecção do balão
- `debug_water.py` - Testa a máscara de água
- `debug_roi.py` - Visualiza a região de interesse
- `calibrate_x.py` / `calibrate_y.py` - Calibração de coordenadas
- `get_mouse_pos.py` - Obtém posição do mouse
- `list_windows.py` - Lista janelas abertas

## ⚙️ Como Funciona

### Estados do Bot

1. **SEARCHING** - Procura por peixes usando análise de movimento (prefere o mais perto do último alvo)
2. **MOVING** - Segue o peixe e reclica nele a cada 4s até a nossa boia cair na água; desiste se o peixe sumir
3. **FISHING** - Linha na água: não clica mais (o anti auto click trava o estado pescando); termina quando a boia some

### Detecção de Peixes

O bot utiliza:
- Conversão para HSV e máscara de água (tons de azul/ciano)
- Diferença entre frames consecutivos para detectar movimento
- Acumulação de movimento em 6 frames
- Só conta movimento de sombras mais escuras que a água (ignora boias e respingos de outros jogadores)
- Filtragem por área de contorno (50-120 pixels)

### Minigame Q/E (Hook Havoc)

Quando o minigame aparece (em qualquer estado), o bot acha a barra verde/vermelha, mede o ângulo
do ponteiro e aperta **Q** se ele pende para a direita e **E** se pende para a esquerda, até a barra
encher. Tudo é proporcional à barra, então funciona em qualquer zoom.

![Minigame Q/E em andamento: o bot mantém o ponteiro no meio enquanto a barra verde enche](prints/minigame.png)

No fim, o balão de captura confirma o peixe (no evento Pesca Frenética todo peixe é dourado e
vem com minigame). Cada partida vai para `minigames.csv` (jogados/ganhos/perdidos) e a tela é
gravada em `captures/minigames/` para calibrar.

![Balão de captura do peixe dourado](prints/minigame_golden.png)

Se as teclas estiverem
invertidas, troque `KEY_LEFT`/`KEY_RIGHT` no `minigame.py`. Para testar numa captura:
`python minigame.py print.png`.

### Timeouts

- 20s sem encontrar peixe → reinicia busca
- 6s sem ver o peixe perseguido → procura outro
- 40s tentando chegar e lançar → reinicia ciclo

## 📄 Licença

Este projeto está sob a licença MIT. Veja o arquivo [LICENSE](LICENSE) para mais detalhes.

## ⚠️ Aviso

Este bot é apenas para fins educacionais. O uso de bots pode violar os termos de serviço do Habbo Hotel. Use por sua conta e risco.

---

## Créditos

 - MrCR - Desenvolvedor entusiasta
 - cori01 - Apareceu no print :D
 - Claude (Anthropic) - Par de programação: port para Linux, Derby, Kraken e API oficial
 - [habbofishing.com](https://br.habbofishing.com) - Agenda e ranking do Derby, tabela de níveis e quartos
 - [API pública do Habbo Origins](https://www.habbo.com.br/api/public/api-docs/) - Nível e XP de pesca oficiais

**Desenvolvido com ❤️ para a comunidade Habbo Origins**

# Headphone Bluetooth Control

Ouça as respostas das suas IAs (Claude, Codex, Antigravity), acompanhe todas as mensagens num lugar só e responda
falando, pelos botões do fone de ouvido, pelo teclado ou pelo mouse. Funciona com ou sem fone.

Cada fone manda comandos diferentes, e o app **aprende** o que o seu sabe fazer: um toque, dois, segurar, volume.
Depois você decide o que cada gesto faz: falar um texto, abrir um programa, apertar um atalho, avisar um agente de IA.

> **Estágio atual:** em teste no dia a dia, para Windows 11. Ainda não há instalador. Veja o
> [ROADMAP.md](ROADMAP.md) para os próximos passos.

Feito em Python 3.13 + Tkinter. Roda com o Smart App Control do Windows ligado. Única dependência externa: `comtypes`.
Licença [MIT](LICENSE).

## Rodar

Dois cliques em `iniciar.cmd`, ou:

```powershell
pythonw app.py --capturar
```

O app abre uma vez só: se você abrir de novo, ele só traz a janela que já está aberta para a frente.

**Abrir sozinho com o Windows** (minimizado, já com a captura ligada):

```powershell
python iniciar_com_windows.py
```

Para desligar: `python iniciar_com_windows.py desligar`. Para saber se está ligado: `... status`.

Primeira vez em outra máquina:

```powershell
python -m pip install comtypes
```

Testes (não tocam som nem abrem janelas):

```powershell
python -m unittest discover -p "test_*.py"
```

## Arquivos

| Arquivo | O que é |
|---|---|
| `core.py` | **Núcleo portável**: motor de gestos + regras. Não depende do SO. |
| `bandeja.py` | Ícone perto do relógio (menu) e atalhos de teclado globais, só com ctypes. |
| `win_input.py` | **Adaptador Windows**: gancho de teclado, Raw Input, volume, teclas, voz, programa em foco. |
| `input_service.py` | **Serviço de escuta** em processo separado. Com o Tkinter no mesmo processo, o Windows não chama o gancho de teclado. |
| `app.py` | Interface (Tkinter), ações, log e perfil. |
| `respostas.py` | Transforma a resposta da IA em texto para ouvir (tira código, links, tabelas). Portátil. |
| `fala.py` | Porta de entrada da leitura: manda mensagens e comandos ao painel e guarda as configurações. |
| `balao.py` | **O painel**: a lista de mensagens, em quatro aparências. Também é o processo que fala e que abre as janelas. |
| `mensagens.py` | As regras da lista: quem fala agora, quem espera, o que sai. Sem tela e sem som. |
| `historico.py` | Guarda as mensagens neste computador (SQLite) pelo tempo que você escolher. |
| `visual.py` | O padrão visual: temas, cores, ícones, botões, barras e janelas. Todas as telas usam. |
| `telas.py` | Abre, atualiza e fecha as janelas do painel. |
| `janela_mensagens.py` | A tela **Mensagens**: tudo o que está guardado, com busca e filtros. |
| `janela_texto.py` | A tela **Texto**: a resposta por escrito, com leitura do trecho escolhido. |
| `configuracoes.py` | A tela **Configurações**. |
| `tocador.py` | Junta os pedaços de voz numa linha do tempo só: pausar, continuar, pular e mudar a velocidade. |
| `som_windows.py` | Toca os áudios com o tocador do próprio Windows, que acelera sem afinar a voz. |
| `som_em_uso.py` | Percebe microfone em uso e outro programa tocando som. Não grava áudio nenhum. |
| `janela_sem_foco.py` | Janela por cima de tudo que não rouba o foco. |
| `abrir_conversa.py` | O botão "Ir para a conversa": leva até a conversa no Claude, no Codex ou no Antigravity. |
| `notificacoes.py` | Lê os avisos que os programas mandam ao Windows (Codex, Antigravity e os que você ligar). |
| `sons.py` | Sinais sonoros baixinhos, gerados na hora. |
| `vozes.py` | As vozes (Windows e vozes naturais) e a velocidade. |
| `iniciar_com_windows.py` | Liga/desliga a abertura automática do app ao entrar no Windows. |
| `ditado.py` | Apertar para falar: liga/desliga o ditado do programa em foco e envia, pela acessibilidade. |
| `amostras_de_voz.py` | Toca amostras para escolher a voz e a velocidade. |
| `gancho_claude.py` | Chamado pelo Claude Code, pelo Codex ou pelo Antigravity quando uma resposta termina. |
| `mapeamento.txt` | Suas regras (criado na primeira execução e recarregado ao salvar). |
| `logs/` | Log CSV de cada sessão e perfis exportados. |
| `csharp-legado/` | Primeira versão em C#. O Smart App Control bloqueia o .exe sem assinatura. |

## Uso do dia a dia

- **Janela principal**: mostra se os botões do fone estão ativos, o sinal e em qual saída o som está indo. Leva às
  **Mensagens** e às **Configurações**. Eventos, gestos e perfil do fone ficam em "Detalhes técnicos".
- **Ícone perto do relógio**: tem a cor do sinal. Clique abre a janela; o botão direito abre o menu.
- **Fechar no X**: pergunta se esconde perto do relógio (continua funcionando) ou encerra os botões e o ditado.
  As respostas ainda chegam no painel; para não ouvir nada, escolha **Silenciar**. A escolha pode ser lembrada.
- **Pausar**: o fone volta a ser só play/pausa, até você ativar de novo.
- **Durante a leitura**: um toque no play pausa; outro toque continua de onde parou. Próxima ou anterior
  param a leitura (aí o play já começa um comando novo).

| Atalho | O que faz |
|---|---|
| Ctrl+Alt+F | Falar com o Claude (liga o ditado; de novo, envia) |
| Ctrl+Alt+S | Parar a leitura |
| Ctrl+Alt+L | Trocar o sinal: Falar, Esperar, Silenciar |
| Ctrl+Alt+R | Repetir a última resposta |
| Ctrl+Alt+A | Ativar ou pausar os botões do fone |

## Falar com a IA pelo fone (apertar para falar)

Com o app aberto (pelo `iniciar.cmd`, que já liga a captura) e a janela do Claude na frente:

1. **Um toque no play**: toca um sinal curto e o ditado do próprio Claude liga. Fale.
2. **Outro toque no play**: o ditado desliga, o app espera o texto aparecer no campo e envia. Toca um sinal de
   "enviado". Se nenhum texto chegar, toca o sinal de aviso e nada é enviado.
3. Se o app estiver lendo uma resposta, o play pausa a leitura. Para encerrar e falar, toque em próxima ou anterior.
4. **Quer conferir antes?** Durante o ditado, aperte qualquer outro botão (próxima, volume…). O ditado para sem
   enviar, toca um sinal grave e o texto é lido para você. Um toque no play envia. Se você mudar o texto, o
   play volta a ser "começar a falar".

**Várias conversas abertas:** o app lembra de qual conversa veio o último aviso que você ouviu. Se você tocar
o play nos 5 minutos seguintes e outra conversa estiver aberta na tela, ele primeiro abre a conversa que avisou
(três notas rápidas) e só então liga o ditado. Depois de enviar, diz "Enviado para <título>". Fora desse prazo,
ou se você já estiver nela, o ditado vai para a conversa aberta na tela. A janela do Claude precisa estar na
frente: o app não puxa o Claude para a frente sozinho.

Nos outros programas, o play continua sendo play/pausa. A regra é `{claude} PLAY_PAUSE.x1 = ditado` no
`mapeamento.txt`. Use `ditado: sem enviar` para revisar antes de mandar, ou `ditado: cancelar`.

O app aciona o botão de ditado pela acessibilidade do Windows (UI Automation), como um leitor de tela faria.
Ele nunca clica em posições da tela.

## Ouvir as respostas da IA no fone

Quando o Claude Code termina uma resposta, você ouve um sinal suave, o nome do projeto e a resposta (sem
código, links e tabelas). Quando ele pede permissão, toca outro sinal
e avisa qual projeto está esperando. Não precisa de foco na janela nem do app aberto.

### O painel

O painel aparece perto do relógio, com **uma linha para cada mensagem** e o nome de onde ela veio. Ele fica por cima
de tudo e não tira o foco de onde você está digitando ou ditando.

- **Play / pausa** em cada linha. Dá para ouvir outra e voltar: a leitura continua de onde parou.
- **Linha do tempo:** clique num ponto para pular até ele. Enquanto uma mensagem está sendo lida, aparecem no fim da barra
  os botões de **voltar e avançar 10 segundos**.
- **Parou no meio?** A mensagem fica marcada no ponto onde parou, até você tirar ou ouvir o resto.
- **Velocidade:** no rodapé, `−0,1 [ 1× 1,5× 2× 2,5× ] +0,1`. Vale na hora, no áudio que está tocando, sem afinar a voz.
- **Já ouvidas** saem da lista em 5 segundos. As respostas continuam na tela Mensagens; os avisos de outros programas, só
  se você escolher guardar. O tempo muda em Configurações → Tempos e histórico. Com o mouse mexendo no painel ou o texto
  dela aberto, a linha espera.
- **Em sequência** (no sinal Falar): ligado, ao terminar uma mensagem começa a próxima. **Ouvir N** toca todas as que esperam.
- **Rolagem:** quando há mais mensagens do que cabem, a lista rola com a roda do mouse ou pela barra.
- **Ler o texto**, **ir para a conversa** e **tirar da lista** em cada linha.
- Sem ninguém mexer, ele encolhe para um botão pequeno. Arraste pela parte de cima para mudar de lugar.

**Quatro aparências** (Configurações → Aparência): **Completa**, **Reduzida** (cabem mais mensagens), **Básica** (uma
faixa só) e **Texto** (só letras, como um prompt de comando). Há também três temas (escuro, claro e alto contraste),
cor de destaque, tamanho das letras e quantas mensagens aparecem.

**O sinal** (clique nele para trocar):

| Sinal | Quando chega uma mensagem |
|---|---|
| Verde: **Falar** | Lê na hora, uma de cada vez |
| Amarelo: **Esperar** | O painel aparece e espera o seu play |
| Vermelho: **Silenciar** | Não fala nem aparece; fica guardada |

No verde, ele **espera sozinho** enquanto o microfone está em uso (chamada, ditado) ou outro programa toca som, e
só fala quando você der play. As duas esperas podem ser desligadas nas Configurações.

**Pelo fone:** com o amarelo escolhido e algo esperando, o play lê a próxima. Para ditar nessa hora, use Ctrl+Alt+F.

### A tela Texto

Mostra a resposta inteira por escrito e destaca o trecho que está sendo lido. Dá para copiar, **ouvir só o que você
selecionou**, ouvir de um ponto em diante, trocar a voz, a velocidade e o tamanho das letras, e deixar a janela sempre
no topo. Os controles ficam no rodapé, numa linha só; pare o mouse num ícone para ver o nome. **Abrir no editor** usa o
Bloco de Notas ou outro programa que você escolher. Em Configurações → Texto da resposta, dá para abrir direto no editor.

### A tela Mensagens

Todas as mensagens guardadas, inclusive as já ouvidas, com busca, filtros, texto, play e excluir (com Desfazer).

### Tempos e o que fica guardado

Em **Configurações → Tempos e histórico** você escolhe quando o painel encolhe e some, quando cada tipo de mensagem sai
dele, as pausas da leitura e por quantos dias as mensagens ficam guardadas (padrão: 7; dá para não guardar).

O histórico fica **só neste computador**, em `.fala/`, sem senha: quem usa a sua conta do Windows consegue ler. Avisos de
outros programas não são guardados, a não ser que você ligue. "Apagar histórico" limpa tudo.

Ações para o `mapeamento.txt`: `fala: ouvir`, `fala: repetir`, `fala: parar`, `fala: ligar` (verde),
`fala: esperar` (amarelo), `fala: desligar` (vermelho), `fala: curta` (só avisa que terminou), `fala: completa`
(volta a ler a resposta inteira).

### Ligar no Claude Code

Para ligar, acrescente em `%USERPROFILE%\.claude\settings.json` (troque os caminhos pelos seus):

```json
"hooks": {
  "Stop": [{ "hooks": [{ "type": "command", "timeout": 15,
    "command": "C:/caminho/Python313/python.exe",
    "args": ["C:/caminho/headphone-bluetooth-control/gancho_claude.py"] }] }],
  "Notification": [{ "hooks": [{ "type": "command", "timeout": 15,
    "command": "C:/caminho/Python313/python.exe",
    "args": ["C:/caminho/headphone-bluetooth-control/gancho_claude.py"] }] }]
}
```

Use `command` + `args` (o programa é chamado direto). No app do Claude para Windows, a forma com uma linha só de
comando exige o Git Bash e falha com "requires bash but Git Bash was not found".

### Escolher quais programas são lidos

Em **Configurações → Programas**, ligue ou desligue cada um. Claude, Codex e Antigravity já vêm ligados. Os outros
vêm desligados e aparecem na lista depois do primeiro aviso que mandarem ao Windows. No navegador, cada site tem a
sua própria chave (ex.: ligar o WhatsApp sem ligar o resto).

- Funciona com o app aberto (pode estar escondido perto do relógio).
- Avisos de outros programas são lidos sempre pela voz do Windows: o texto não vai para a internet.
- Se os avisos do programa ou do site estiverem desligados no Windows, não há o que ler.

**Avançado:** o Windows guarda os avisos num banco SQLite do próprio usuário (`wpndatabase.db`). O app abre esse banco
só para leitura, uma vez por segundo, sem instalar nada. O formato não é documentado e pode mudar numa atualização do
Windows. O aviso do Codex traz a resposta; o do Antigravity só diz qual conversa terminou, e a resposta vem do arquivo
da conversa.

### Avisar direto do Codex e do Antigravity (opcional, em teste)

Os dois também têm um gancho `Stop`, que avisa mesmo com o app fechado. Se o gancho e o aviso do Windows chegarem
juntos, a resposta entra uma vez só. Crie o arquivo com o seu caminho (sem espaços):

- Codex, em `%USERPROFILE%\.codex\hooks.json`; depois aprove o gancho em Settings > Hooks:

```json
{"hooks": {"Stop": [{"hooks": [{"type": "command", "timeout": 15,
  "command": "C:\\caminho\\Python313\\python.exe C:\\caminho\\headphone-bluetooth-control\\gancho_claude.py --app codex"}]}]}}
```

- Antigravity, em `%USERPROFILE%\.gemini\config\hooks.json`:

```json
{"balaozinho": {"Stop": [{"type": "command", "timeout": 10,
  "command": "C:/caminho/Python313/python.exe C:/caminho/headphone-bluetooth-control/gancho_claude.py --app antigravity"}]}}
```

As respostas deles são lidas pela voz do Windows, sem internet, até você escolher outra nas Configurações.

`logs/gancho.log` mostra cada aviso recebido (só os nomes dos campos, nunca o texto).

### Escolher a voz

O jeito mais fácil é a tela **Configurações**. Ela mostra todas as vozes do Windows instaladas neste computador
(funcionam sem internet e começam a falar na hora) e as vozes naturais online. Para ganhar mais vozes offline:
Configurações do Windows → Hora e idioma → Fala → Adicionar vozes. Elas aparecem sozinhas na lista.

As vozes naturais dependem da velocidade do serviço da Microsoft: às vezes demoram alguns segundos para começar.
O app prepara até 3 trechos ao mesmo tempo para evitar pausas no meio da leitura.

```
python amostras_de_voz.py              (ouve as 6 vozes, numeradas)
python amostras_de_voz.py escolher 3   (passa a usar a voz 3)
python amostras_de_voz.py velocidade   (ouve a voz escolhida em 100%, 120% e 140%)
python amostras_de_voz.py escolher 3 1.2
```

| Nº | Voz | Como é |
|---|---|---|
| 1 | Maria | do Windows; funciona sem internet, mais robótica |
| 2 | Francisca | natural, feminina |
| 3 | Thalita | natural, feminina; lê bem palavras em inglês |
| 4 | Antônio | natural, masculina |
| 5 | Andrew | natural, masculina, multilíngue |
| 6 | Ava | natural, feminina, multilíngue |

As vozes naturais (2 a 6) são as do "Ler em voz alta" do Microsoft Edge (pacote `edge-tts`, instale com
`python -m pip install edge-tts`). **Elas precisam de internet, e o texto lido é enviado à Microsoft para virar
áudio.** Sem internet, a leitura volta sozinha para a voz do Windows. Pelo fone: `fala: trocar voz`,
`fala: mais rápido` e `fala: mais devagar`.

## Como descobrir o que o seu fone faz

1. Abra o app sem marcar nenhuma captura (modo observação: o player continua funcionando).
2. Aperte cada botão, um gesto por vez: 1x, 2x, 3x, segurar. Deixe uma pausa de 1 segundo entre os gestos.
3. Veja os três painéis:
   - **Eventos brutos**: o que chegou ao Windows e de qual dispositivo.
     - `HOOK`: tecla de mídia vista pelo gancho de teclado (é o que dá prioridade ao app).
     - `RAW-HID` / `RAW-KBD`: o mesmo evento, mas com o **nome do fone** (ex.: `A9 Pro (Bluetooth AVRCP)`).
     - `VOLUME`: o volume mudou sem tecla. São os fones com *volume absoluto*.
     - `APPCMD`: comando de app que nenhum programa tratou.
   - **Gestos reconhecidos**: ex. `PLAY_PAUSE.x2`, com a ação executada.
   - **Perfil do fone**: tabela de gestos por fone.
4. **Exportar perfil** gera linhas prontas para o `mapeamento.txt`.

### O que esperar

- O fone **interpreta os próprios toques** no firmware. Num fone que faz "2 toques = próxima faixa", o Windows
  recebe `NEXT`, não "play duas vezes". O perfil mostra o que cada fone realmente envia.
- Num fone que manda `PLAY_PAUSE` a cada toque, os gestos 2x/3x/segurar são detectados pelo próprio app.
- O botão de volume de muitos fones Bluetooth não gera tecla: ele muda o volume direto. Marque
  **"Volume absoluto do fone vira gatilho"** para usá-lo como botão (o app desfaz a mudança de volume).
- **Segurar para chamar o assistente / atender ligação** usa o perfil HFP (telefonia). O Windows trata isso
  sozinho e quase nunca repassa aos apps.
- **Fone P2**: depende do driver de áudio. O driver genérico "High Definition Audio" deste PC geralmente
  não repassa o botão do fone com fio. Um fone USB-C costuma funcionar.

## Modo captura (prioridade)

Ao marcar **Capturar mídia**, o app intercepta play/pause/next/prev antes do player:
- gesto com ação mapeada → só a ação executa;
- gesto sem regra, ou com `pass` → o app repassa o comando ao player.

Custo: o app espera a janela de multi-toque (padrão 400 ms) antes de repassar, para saber se o gesto foi 1x ou 2x.

## mapeamento.txt

```
PLAY_PAUSE.x2    = say: toque duplo
PLAY_PAUSE.hold  = hotkey: win+h                    # ditado por voz do Windows
[A9 Pro] NEXT.x1 = post: http://localhost:8787/gesto
VOLABS_UP.x2     = run: start https://claude.ai
NEXT.x1          = pass && say: próxima
```

Ações: `pass`, `block`, `beep`, `say:`, `run:`, `hotkey:`, `post: URL | {json}`
(variáveis `{gesture} {key} {taps} {device} {time}`). Use `&&` para encadear.

## Arquitetura (pensando em Linux/Android)

```
[Adaptador de entrada por SO] -> GestureEngine.feed(tecla, down, t)
        -> [GestureEngine] -> [RuleSet] -> [Ações]     (core.py: igual em qualquer SO)
```

| SO | Prioridade sobre o player | Identificar o fone | Volume absoluto |
|----|---------------------------|--------------------|-----------------|
| Windows | `WH_KEYBOARD_LL` | Raw Input + árvore de dispositivos | Core Audio |
| Linux | `evdev` + `EVIOCGRAB` (ou MPRIS/D-Bus) | `/dev/input/by-id`, BlueZ | PipeWire/PulseAudio |
| Android | `MediaSession` (`onMediaButtonEvent`) | `InputDevice` / BluetoothDevice | `AudioManager` |

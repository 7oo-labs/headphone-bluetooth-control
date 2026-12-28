# Roteiro

Objetivo: usar os botões de **qualquer fone** (Bluetooth ou com fio) para comandar o computador e conversar com
assistentes de IA, **sem precisar olhar para a tela**. Acessível desde o início: texto ≥ 12pt, bom contraste,
linguagem simples, sinais sonoros e respostas faladas.

## Princípios

1. **Não ficar preso a um fone.** Cada fone manda comandos diferentes, e o app *aprende* cada um.
2. **Não ficar preso a um modelo de IA.** As ações são genéricas (atalho, comando, webhook, ganchos dos apps)
   e funcionam com Claude, ChatGPT, Gemini ou um modelo local.
3. **Nunca clicar às cegas.** Nada de gravar coordenadas do mouse. Sempre a forma mais confiável primeiro:
   1. integração oficial do app (ganchos, linha de comando, API);
   2. atalho de teclado;
   3. botão encontrado **pelo nome**, via API de acessibilidade do Windows (UI Automation);
   4. leitura da tela (OCR);
   5. IA olhando a tela, de preferência local. Só como último recurso.

   Antes de agir, confere se o programa certo está aberto. Se não estiver, avisa por voz em vez de clicar.
4. **Sinais sonoros discretos** para cada estado (pronto, ouvindo, enviado, terminou, erro).

## O que já sabemos (teste com o fone M10)

| Gesto no fone | O que chega ao Windows |
|---|---|
| 1 toque | Play/pausa. Chega como tecla "injetada" pelo Windows, **só com o aperto, sem a soltura** |
| 2 toques direito / esquerdo | Volume +6% / −6%. Volume absoluto, **sem tecla**, com notificação duplicada |
| Segurar direito / esquerdo | Próxima / anterior (o próprio fone já interpreta o "segurar") |

Com um player do YouTube aberto, o gancho de teclado deixou de receber os comandos, mas o Raw Input continuou
recebendo. **Causa encontrada:** com o laço do Tkinter no mesmo processo, o Windows não chama o gancho (0 de 4 teclas;
sem Tkinter, 4 de 4). Agora a escuta roda num processo separado (`input_service.py`). O Raw Input continua como reserva,
e um aviso mostra qual programa estava em primeiro plano se o gancho for pulado.

## Etapas

- [x] **0. POC**: captura, identificação do fone, gestos, mapeamento por arquivo.
- [x] **1. Organização**: repositório público, licença MIT.
- [x] **2. Confiabilidade**: escuta em processo separado, toques sem soltura, reserva via Raw Input, fone
      identificado pela saída de áudio (só quando ela é um fone), filtro do volume duplicado, diagnóstico do
      programa em foco. *Falta confirmar com o M10 de verdade.*
- [~] **3. Visual acessível**: [x] painel simples (estado, pausar, leitura, configurações) com o log técnico
      escondido em "detalhes técnicos"; [x] tela de configurações. Falta: 12pt+, "Meus fones" (um cartão por fone), assistente "Aprender um fone novo"
      ("aperte uma vez… agora duas…"), "O que fazer quando…" com listas de escolha, log técnico em "Avançado".
- [~] **4. Conversa por voz (apertar para falar)**: feito para o app do Claude (`ditado.py`, botão de ditado
  acionado por UI Automation; regras `{programa}`). Falta: Codex e Antigravity (o Antigravity tem os botões
  "Record voice memo" e "Start Voice mode"), e anunciar para qual conversa a mensagem vai.
  - [x] toque no play → sinal sonoro → liga o **ditado do próprio app em foco**, que transcreve melhor que o Windows;
  - [x] toque no play de novo → para o ditado e envia → sinal sonoro. *Confirmado no fone.*
  - [x] regras por programa em foco: o mesmo botão faz play/pausa no YouTube e "falar" no Claude;
  - [x] **conferir antes de enviar**: durante o ditado, qualquer outro botão (próxima, volume…) para sem enviar,
    toca um sinal grave e lê o texto em voz alta; um toque no play envia; se você editar o texto, nada é enviado.
  - [x] **várias conversas**: o play responde à conversa que avisou por último (até 5 min), abrindo-a pela
    lista lateral do Claude; "Enviado para <título>" no fim.
  - [ ] trazer a janela do Claude para a frente por um gesto (ex.: segurar o play), quando você está em outro programa;
  - [ ] outras formas de conferir/desistir, para escolher nas configurações:
    - prazo para desistir: depois do play, alguns segundos para cancelar com outro botão;
    - sempre conferir: o play só para; a leitura do texto vem antes, e outro play envia;
    - escolher qual botão faz o quê (ex.: "próxima" cancela de vez, "volume" confere).
- [~] **5. Ouvir a resposta sem olhar a tela**:
  - [x] Claude Code: ganchos `Stop` / `Notification` → `gancho_claude.py` → narrador (`fala.py`) fala no fone,
    com o nome do projeto, sinal sonoro suave, fila, "parar" (toque no play) e "repetir". *Confirmado no fone.*
  - [x] **painel de mensagens** (`balao.py`): uma linha por mensagem, com play/pausa, linha do tempo, ir para a
    conversa e limpar; sinal verde/amarelo/vermelho; espera sozinho com o microfone em uso ou outro som tocando;
  - [x] painel com rolagem, velocidade, leitura em sequência, ponto onde parou e quatro aparências (completa, reduzida,
    básica e texto), com temas, cor de destaque e tamanho das letras;
  - [x] velocidade que vale na hora, sem afinar a voz (até 3×), voltar e avançar 10 segundos, e a linha já ouvida saindo
    da lista em 5 segundos (tempo configurável);
  - [x] tela **Texto**: a resposta por escrito, ouvir a seleção, trocar voz e velocidade, sempre no topo, abrir no editor;
  - [x] tela **Mensagens**: tudo o que está guardado, com busca e filtros; todos os tempos configuráveis;
  - [~] Codex e Antigravity: lidos pelos avisos do Windows (`notificacoes.py`) e, como segundo caminho, pelo gancho
    `Stop` (`gancho_claude.py --app ...`), sem mexer no `notify` do Codex. Falta confirmar no uso real;
  - [ ] painel em outro formato: um botão flutuante pequeno, com poucos comandos (como o Wispr Flow);
  - [~] **leitor geral de notificações**: avisos de outros programas e de cada site do navegador, com uma chave para
    cada um em Configurações → Programas (desligados até a pessoa ligar). Falta testar no uso real;
  - [ ] avisos: regra por pessoa ou grupo, e trocar o banco do Windows pela porta oficial quando houver instalador;
  - outros apps: ler o texto pela API de acessibilidade;
  - [x] escolha de voz: Windows (offline) ou 5 vozes naturais (online), velocidade ajustável, troca pelo fone;
  - [x] lê a resposta inteira; respostas longas começam com "Resposta longa, cerca de N minutos";
  - [ ] configurável: limite de tamanho, ou perguntar "quer continuar?" depois de um trecho, dizendo quanto falta;
  - [x] vozes offline: lista automática de todas as vozes do Windows instaladas (inclui as do Narrador, ex. Daniel);
  - [x] vozes online: até 3 trechos gerados em paralelo e próximo áudio aberto antes, contra pausas;
  - [ ] voz natural local (ex. Piper), para quem não quer enviar o texto à internet;
  - [x] tudo isso nas configurações da tela, não só em arquivo.
- [~] **6. Em segundo plano**: [x] iniciar com o Windows, minimizado (`iniciar_com_windows.py`);
      [x] uma cópia só (abrir de novo traz a janela); [x] ícone perto do relógio, com menu (pausar, leitura,
      calar, configurações, encerrar); [x] fechar no X pergunta: esconder ou encerrar (as respostas ainda chegam);
      [x] atalhos de teclado globais (Ctrl+Alt+F/S/L/R/A).
  - [x] perceber o microfone em uso (chamada, modo de voz ao vivo) e esperar o play. *Falta confirmar no modo ao vivo;*
  - [x] uso leve: vazamento de memória corrigido e telas mais rápidas de abrir;
  - [~] **semana de teste do painel novo**: 28/12/2026 a 04/01/2027. Anotar o que falhar e conferir o que falta
        provar no [PLANO-TELINHA.md](PLANO-TELINHA.md);
  - [ ] **lançar o instalador**, se a semana de teste der certo:
    - instalar sem precisar ter o Python nem abrir janela de comandos, com atalho e opção de abrir com o Windows;
    - funcionar com o Smart App Control ligado, sem pedir para desligar: um programa sem assinatura digital pode ser
      barrado, então comparar assinatura digital, Microsoft Store e um pacote com o Python oficial já assinado;
    - ligar o Claude, o Codex e o Antigravity por um botão, mostrando o que muda e pedindo confirmação;
    - escolher o nome definitivo antes de lançar; desinstalar sem deixar sobras; número de versão e lista de novidades.
- [ ] **6b. Outros controles, com ou sem fone**:
  - [x] ler as respostas "sempre" ou "só com fone conectado" (configurações);
  - [~] modo "sem fone": já há atalhos de teclado; falta escolher as teclas na tela;
  - [ ] escolher as teclas de atalho na tela, com um campo que "grava" a combinação apertada (Ctrl+Alt+L também é
    usado pelo Codex para copiar o link da conversa);
  - controles de jogo (Xbox e similares, via XInput) e joysticks genéricos (via Raw Input/HID), com os mesmos
    gestos (1x, 2x, segurar) e as mesmas ações, escolhidas na tela (ex.: botão A = falar, B = calar).
- [ ] **7. IA local olhando a tela**: só para telas imprevistas (OCR + modelo de visão leve, ex. via Ollama).
- [ ] **8. Outros sistemas**: Linux (evdev/MPRIS) e Android (MediaSession), reaproveitando o `core.py`.
- [ ] **9. Leitor de tela por botões** (inspirado no TalkBack, o leitor de tela do Android): navegar pelos
      elementos da janela com os botões do fone ou do controle (próximo/anterior elemento, ativar, ler tudo),
      usando a mesma acessibilidade (UI Automation) que o ditado já usa, e a mesma voz do narrador.

## Nome do projeto

O nome atual fala em "fone Bluetooth", mas o projeto virou uma **central de mensagens das IAs**: junta, lê em voz alta,
mostra o texto e deixa responder falando, com ou sem fone. Escolher o nome novo é a primeira tarefa da próxima
atualização, antes do instalador. O GitHub redireciona o endereço antigo depois de renomear.

Ideias para avaliar (falta conferir se estão livres): **Recado**, **Ouvidoria**, **Vez & Voz**, **Fala, IA**.

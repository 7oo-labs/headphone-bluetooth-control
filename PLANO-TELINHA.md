# Balãozinho de respostas: o que existe e o que falta provar

Situação em 22/12/2026: **feito e em teste de uso**. Como usar está em "O balãozinho", no [README](README.md).

Regra para quem usa: **"Se ficou esperando, só fala quando você apertar play."**

## Falta provar no uso real

- [ ] Botão "Abrir" no Claude, no Codex e no Antigravity (os endereços existem, mas nenhum foi aberto ainda).
- [ ] Codex e Antigravity lidos no uso real, pelos avisos do Windows (`notificacoes.py`) ou pelo gancho `Stop`.
  Há relatos públicos de ganchos que não disparam.
- [ ] Avisos de outros programas e sites (ex.: WhatsApp no Chrome) ligados em Configurações → Programas.
- [ ] Uma chamada de verdade (WhatsApp, Meet) e o modo de voz ao vivo do Claude.
- [ ] O balãozinho visto pela Lupa do Windows.
- [ ] Play do fone com respostas esperando.

## Avançado: decisões e motivos

- **Um processo só** (`balao.py`) cuida da tela, do som e da vigia do microfone. É separado do app porque as respostas
  chegam também com o app fechado. Com o app aberto, ele fica pronto e escondido.
- **Mensagens e comandos são arquivos** em `.fala/`, tratados juntos em ordem de chegada. Assim "calar" seguido de
  "avisar" não apaga o aviso.
- **Um só dono da lista:** os ganchos e o app só criam arquivos; quem decide e apaga é o balão.
- **Não roubar o foco:** gancho CBT na criação das janelas, `WS_EX_NOACTIVATE` e `MA_NOACTIVATE`. Ao abrir a primeira
  janela, o Windows ainda tira o foco de quem estava na frente; o balão o devolve logo em seguida.
- **Não usar `WDA_EXCLUDEFROMCAPTURE`** sem testar: a janela some também da API de ampliação da tela.
- **Retomada automática só depois do nosso ditado.** Depois de uma chamada ou de outro som, espera o play.
- **O ditado pode acabar fora do app** (Enter, mouse, silêncio longo): o app confere o botão de tempos em tempos.
- **"Abrir" usa o número da conversa, nunca só o título:** `claude://code/continue?session=local_…` (não documentado),
  `codex://threads/<id>` (documentado) e, no Antigravity, o item da lista lateral que termina em `/c/<id>`.
- **Codex:** o gancho fica em arquivo próprio, sem tocar no `notify`, e precisa ser aprovado uma vez no programa.
- **Avisos do Windows:** lidos do banco `wpndatabase.db`, só para leitura. A porta oficial
  (`UserNotificationListener`) depende da permissão da pessoa e, ao que parece, de um programa empacotado.
- **Avisos de outros programas** nunca usam a voz online e vêm desligados: podem trazer mensagens particulares.
- **Voz:** Codex e Antigravity usam a voz do Windows (sem internet) até a pessoa escolher outra.
- **Microfone em uso não prova uma chamada.** Por isso o balão só espera; nunca descarta nada.

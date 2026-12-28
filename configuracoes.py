"""Configurações: páginas à esquerda, opções à direita, e cada mudança vale na hora.

Abre pelo painel de mensagens, pelo ícone perto do relógio ou pelo app. Sozinha: pythonw configuracoes.py
Todas as cores, letras e peças vêm do visual.py.
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog

import fala
import iniciar_com_windows
import notificacoes
import visual
import vozes
from visual import Botao, Escolha, Opcao, Passo, cartao, explicacao

PAGINAS = [("respostas", "Respostas", "mensagens"), ("aparencia", "Aparência", "cores"), ("voz", "Voz", "voz"),
           ("texto", "Texto da resposta", "texto"), ("programas", "Programas", "programas"),
           ("tempos", "Tempos e histórico", "relogio"), ("fone", "Fone e teclado", "fone"), ("iniciar", "Iniciar e fechar", "ligar")]
SINAIS = [("verde", "Falar: lê assim que a resposta chega"), ("amarelo", "Esperar: mostra e espera o seu play"),
          ("vermelho", "Silenciar: só guarda, sem mostrar nem falar")]
APARENCIAS = [("completa", "Completa", "Tudo à mão em cada mensagem"),
              ("reduzida", "Reduzida", "Linhas baixas: cabem mais mensagens"),
              ("basica", "Básica", "Uma faixa só, com a mensagem da vez"),
              ("texto", "Texto", "Só letras, como um prompt de comando")]
LUGARES = [("direita-baixo", "Embaixo, à direita (perto do relógio)"), ("direita-cima", "Em cima, à direita"),
           ("esquerda-baixo", "Embaixo, à esquerda"), ("esquerda-cima", "Em cima, à esquerda"),
           ("livre", "Onde eu arrastar com o mouse")]
ATALHOS = [("Ctrl + Alt + F", "Falar com o Claude; de novo, enviar"), ("Ctrl + Alt + S", "Parar a leitura"),
           ("Ctrl + Alt + L", "Trocar o sinal: Falar, Esperar, Silenciar"), ("Ctrl + Alt + R", "Repetir a última resposta"),
           ("Ctrl + Alt + A", "Ativar ou pausar os botões do fone")]


def _plural(n, um: str, varios: str) -> str:
    return f"{str(n).replace('.', ',')} {um if n == 1 else varios}"


def _segundos(*v) -> list:
    return [(n, _plural(n, "segundo", "segundos") if 0 < n < 60 else _plural(n // 60, "minuto", "minutos") if n else "Nenhum") for n in v]


def _minutos(*v) -> list:
    return [(n, "Na hora" if n == 0 else _plural(n, "minuto", "minutos") if n < 60 else _plural(n // 60, "hora", "horas")) for n in v]


def _dias(*v) -> list:
    return [(n, _plural(n, "dia", "dias") if n else "Não guardar") for n in v]


# (campo, título, valores, explicação)
TEMPOS_PAINEL = [
    ("encolher_seg", "Encolher o painel depois de", [*_segundos(5, 8, 12, 20, 30, 60, 120), (-1, "Nunca")],
     "Sem ninguém mexer, ele vira um botão pequeno enquanto houver mensagem esperando."),
    ("sumir_seg", "Esconder o painel depois de", [*_segundos(3, 6, 10, 20, 30, 60, 300), (-1, "Nunca")],
     "Quando não há mais nada para ouvir."),
    ("limpar_ouvidas_min", "Tirar do painel as já ouvidas", [*_minutos(0, 1, 5, 15, 30, 60, 240), (-1, "Só quando eu tirar")], ""),
    ("limpar_paradas_min", "Tirar do painel as que parei no meio", [*_minutos(5, 15, 30, 60, 240, 1440), (-1, "Só quando eu tirar")],
     "O ponto onde você parou fica marcado."),
    ("esperar_horas", "Tirar do painel as que não ouvi", [*[(h, _plural(h, "hora", "horas")) for h in (1, 4, 12, 24, 48)],
                                                          (168, "7 dias"), (-1, "Só quando eu tirar")], "")]
TEMPOS_LEITURA = [
    ("pausa_entre_seg", "Silêncio entre uma mensagem e outra", _segundos(0, 1, 2, 3, 5, 10), "Quando elas tocam em sequência."),
    ("fim_som_seg", "Esperar depois que outro som para", _segundos(1, 2, 4, 6, 10, 20),
     "Um vídeo ou uma música fica em silêncio por instantes; isso evita falar no meio."),
    ("fim_microfone_seg", "Esperar depois que o microfone fecha", _segundos(1, 2, 3, 5, 10), ""),
    ("duracao_longa_seg", "Avisar “Resposta longa” a partir de", [*_segundos(30, 60, 120, 180, 300), (-1, "Nunca")], "")]


class Configuracoes(visual.Janela):
    NOME, TITULO, TAMANHO, MINIMO = "configuracoes", "Configurações", (1000, 740), (780, 480)

    def __init__(self, telas) -> None:
        self.pagina = "respostas"
        super().__init__(telas)

    def receber(self, pagina: str = "", **_) -> None:
        if pagina in [p for p, *_ in PAGINAS]:
            self._ir(pagina)

    # ------------------------------------------------------------------ estrutura
    def montar(self) -> None:
        c = self.c
        self.cfg = fala.config()
        lado = tk.Frame(self, bg=c["fundo"], padx=12, pady=16)
        lado.pack(side="left", fill="y")
        self._lado = lado
        tk.Label(lado, text="Configurações", font=(visual.FORTE, 18), fg=c["texto"], bg=c["fundo"], anchor="w").pack(fill="x", padx=8)
        tk.Label(lado, text="Tudo vale na hora", font=(visual.FAMILIA, 12), fg=c["dica"], bg=c["fundo"], anchor="w").pack(fill="x", padx=8, pady=(0, 12))
        self.menu = visual.Menu(lado, PAGINAS, self.pagina, self._ir, c)
        self.menu.pack(fill="x")
        tk.Frame(self, bg=c["linha"], width=1).pack(side="left", fill="y")
        self.corpo = tk.Frame(self, bg=c["fundo"])
        self.corpo.pack(side="left", fill="both", expand=True)
        lado.update_idletasks()
        self._paginas: dict[str, visual.Rolagem] = {}
        self._ir(self.pagina)

    def _ir(self, chave: str) -> None:
        """Cada página é montada na primeira vez que alguém entra nela."""
        self.pagina = chave
        self.menu.atual = chave
        self.menu.desenhar()
        for r in self._paginas.values():
            r.pack_forget()
        if chave == "programas" and chave in self._paginas:   # a lista muda enquanto a janela está aberta
            self._paginas.pop(chave).destroy()
        r = self._paginas.get(chave)
        if r is None:
            r = self._paginas[chave] = self.rolagem(self.corpo)
            self.rolagens = [x for x in self.rolagens if x.winfo_exists()]
            r.dentro.configure(padx=22, pady=18)
            r.dentro.larg = self.larg - self._lado.winfo_reqwidth() - r.barra.winfo_reqwidth() - 46
            tk.Label(r.dentro, text=next(n for k, n, _ in PAGINAS if k == chave), font=(visual.FORTE, 20), fg=self.c["texto"],
                     bg=self.c["fundo"], anchor="w").pack(fill="x", pady=(0, 12))
            getattr(self, "_pagina_" + chave)(r.dentro)
        r.pack(fill="both", expand=True)

    def atualizar(self) -> None:
        """O que também muda pelo painel, pelos atalhos ou pelo fone: a tela acompanha."""
        novo = self.caixa.cfg
        for nome, campo in (("var_sinal", "sinal"), ("var_lugar", "balao_lugar"), ("var_seq", "sequencia"), ("var_voz", "voz"),
                            ("var_topo", "texto_topo")):
            v = getattr(self, nome, None)
            if v is not None and v.get() != novo[campo] and self.cfg.get(campo) != novo[campo]:
                v.set(novo[campo])
        if hasattr(self, "lbl_vel") and self.lbl_vel.winfo_exists():
            self.lbl_vel.configure(text=visual.vezes(novo["velocidade"]))
        if hasattr(self, "es_outros") and self.es_outros.winfo_exists() and self.cfg["voz_outros"] != novo["voz_outros"]:
            self.es_outros.definir(novo["voz_outros"])
        if hasattr(self, "es_avisos") and self.es_avisos.winfo_exists() and self.cfg["voz_avisos"] != novo["voz_avisos"]:
            self.es_avisos.definir(novo["voz_avisos"])
        self.cfg = novo

    # ------------------------------------------------------------------ peças
    def _salvar(self, **mudancas) -> None:
        fala.salvar_config(**mudancas)
        self.caixa.executar("sinal")   # o painel relê e se ajusta na hora
        self.cfg = self.caixa.cfg

    def _opcoes(self, pai, campo: str, opcoes, tipo=tk.StringVar, ao_mudar=None, cores: dict | None = None):
        var = tipo(self, value=self.cfg[campo])
        for valor, texto in opcoes:
            Opcao(pai, var, texto, ao_mudar or (lambda: self._salvar(**{campo: var.get()})), valor, self.c,
                  (cores or {}).get(valor, "")).pack(fill="x")
        return var

    def _chave(self, pai, campo: str, texto: str):
        var = tk.BooleanVar(self, value=bool(self.cfg[campo]))
        Opcao(pai, var, texto, lambda: self._salvar(**{campo: var.get()}), c=self.c).pack(fill="x")
        return var

    def _passos(self, pai, lista) -> None:
        for i, (campo, titulo, valores, explica) in enumerate(lista):
            Passo(pai, titulo, valores, self.cfg[campo], lambda v, k=campo: self._salvar(**{k: v}), explica, self.c, i > 0).pack(fill="x")

    # ------------------------------------------------------------------ páginas
    def _pagina_respostas(self, p) -> None:
        c = self.c
        b = cartao(p, "Quando chega uma resposta", c, "mensagens")
        self.var_sinal = self._opcoes(b, "sinal", SINAIS, cores={s: c[s] for s, _ in SINAIS})
        explicacao(b, "O mesmo sinal fica no painel, no ícone perto do relógio e no atalho Ctrl + Alt + L.", c)
        b = cartao(p, "Várias respostas", c, "sequencia")
        self.var_seq = self._chave(b, "sequencia", "Tocar em sequência: ao terminar uma, começa a próxima")
        explicacao(b, "Vale para o sinal Falar. No Esperar, cada play lê uma, e o botão Ouvir lê todas.", c)
        b = cartao(p, "O que ler", c, "voz")
        self._opcoes(b, "conteudo", [("completa", "A resposta inteira"), ("curta", "Só avisar que terminou")])
        b = cartao(p, "Esperar o meu play quando…", c, "pausa")
        self._chave(b, "esperar_microfone", "o microfone estiver em uso (chamada, ditado)")
        self._chave(b, "esperar_som", "outro programa estiver tocando som")
        explicacao(b, "O app só vê quem está usando o microfone e o som. Ele não grava nada.", c)
        b = cartao(p, "Onde ouvir", c, "fone")
        self._opcoes(b, "ler_sem_fone", [(True, "Sempre (fone ou caixa de som)"), (False, "Só com um fone conectado")], tk.BooleanVar)

    def _pagina_aparencia(self, p) -> None:
        c = self.c
        b = cartao(p, "Painel de mensagens", c, "lista")
        self.var_aparencia = tk.StringVar(self, value=self.cfg["aparencia"])
        grade = tk.Frame(b, bg=c["cartao"])
        grade.pack(fill="x")
        for i, (valor, nome, desc) in enumerate(APARENCIAS):
            grade.grid_columnconfigure(i % 2, weight=1, uniform="a")
            self._amostra(grade, valor, nome, desc).grid(row=i // 2, column=i % 2, sticky="nsew", padx=4, pady=4)
        Botao(b, "Ver o painel agora", lambda: self.caixa.executar("mostrar"), "olho", c=c).pack(anchor="w", pady=(8, 0))
        b = cartao(p, "Cores", c, "cores")
        self._opcoes(b, "tema", visual.NOMES_TEMAS.items())
        explicacao(b, "Cor dos botões principais (no Alto contraste ela é sempre amarela):", c, 10)
        linha = tk.Frame(b, bg=c["cartao"])
        linha.pack(anchor="w", pady=(6, 0))
        for valor, nome in visual.NOMES_DESTAQUES.items():
            q = tk.Label(linha, text=("✓ " if self.cfg["destaque"] == valor else "") + nome, bg=visual.DESTAQUES[valor][0], fg="#000000",
                         font=(visual.FORTE if self.cfg["destaque"] == valor else visual.FAMILIA, 13), padx=16, pady=7, cursor="hand2",
                         takefocus=True, highlightthickness=2, highlightbackground=c["cartao"], highlightcolor=c["texto"])
            q.pack(side="left", padx=(0, 8))
            for ev in ("<Button-1>", "<Return>", "<space>"):
                q.bind(ev, lambda e, v=valor: self._salvar(destaque=v))
        b = cartao(p, "Tamanho", c, "letra")
        self._passos(b, [("tamanho", "Tamanho do painel", [(v / 100, f"{v}%") for v in (100, 110, 125, 150, 175, 200)], ""),
                         ("linhas", "Mensagens à mostra", [(n, _plural(n, "mensagem", "mensagens")) for n in range(2, 11)],
                          "Quando há mais do que isso, a lista rola.")])
        b = cartao(p, "Lugar na tela", c, "computador")
        self.var_lugar = self._opcoes(b, "balao_lugar", LUGARES, ao_mudar=self._mudou_lugar)
        explicacao(b, "Para mudar de lugar, arraste o painel pela parte de cima.", c)

    def _amostra(self, pai, valor: str, nome: str, desc: str) -> tk.Canvas:
        """Uma miniatura de cada aparência, para escolher vendo."""
        c, e = self.c, self.escala
        t = tk.Canvas(pai, bg=c["cartao"], height=round(136 * e), width=10, highlightthickness=0, bd=0, cursor="hand2", takefocus=True)

        def desenhar(_e=None) -> None:
            p = lambda v: round(v * e)  # noqa: E731
            W, H = t.winfo_width(), t.winfo_height()
            t.delete("all")
            sel = self.var_aparencia.get() == valor
            foco = visual.tem_foco(t)
            t.create_rectangle(1, 1, W - 2, H - 2, fill=c["ativo"] if sel else c["cartao"], outline=c["realce"] if sel or foco else c["linha"], width=2 if sel or foco else 1)
            t.create_text(p(14), H - p(48), text=("✓  " if sel else "") + nome, font=(visual.FORTE, 13), fill=c["texto"], anchor="w")
            t.create_text(p(14), H - p(20), text=desc, font=(visual.FAMILIA, 12), fill=c["dica"], anchor="w", width=W - p(22))
            x0, x1, y = p(14), min(W - p(14), p(230)), p(10)
            cor, tri = c["destaque"], c["trilho"]
            linha = lambda a, b, y_, k, g=3: t.create_line(a, y_, b, y_, fill=k, width=p(g), capstyle="round")  # noqa: E731
            if valor == "completa":
                for i in range(2):
                    t.create_oval(x0, y + p(3), x0 + p(20), y + p(23), fill=cor if not i else tri, width=0)
                    linha(x0 + p(30), x1 - p(40), y + p(8), c["texto"])
                    linha(x0 + p(30), x1 - p(30), y + p(18), tri, 2)
                    y += p(28)
            elif valor == "reduzida":
                for i in range(4):
                    t.create_oval(x0 + p(4), y, x0 + p(12), y + p(8), fill=cor if i < 2 else tri, width=0)
                    linha(x0 + p(22), x1 - p(20 + 14 * (i % 3)), y + p(4), c["texto"] if i < 2 else tri)
                    y += p(14)
            elif valor == "basica":
                visual.caixa_redonda(t, x0, y + p(12), x1, y + p(44), p(8), c["passar"], c["cartao"], c["linha"])
                t.create_oval(x0 + p(10), y + p(18), x0 + p(30), y + p(38), fill=cor, width=0)
                linha(x0 + p(42), x1 - p(30), y + p(23), c["texto"])
                linha(x0 + p(42), x1 - p(16), y + p(33), tri, 2)
            else:
                t.create_rectangle(x0, y, x1, y + p(54), fill="#0C0C0C", outline=c["linha"])
                for i, (s, k) in enumerate((("> claude: resposta", "#5BD37F"), ("  [ouvir] [texto]", "#DADADA"))):
                    t.create_text(x0 + p(8), y + p(16 + 22 * i), text=s, font=(visual.MONO, -p(16)), fill=k, anchor="w")
        t.bind("<Configure>", desenhar)

        def escolher(_e=None) -> None:
            self.var_aparencia.set(valor)
            self._salvar(aparencia=valor)
            self.caixa.executar("mostrar")
        for ev in ("<Button-1>", "<Return>", "<space>"):
            t.bind(ev, escolher)
        for ev in ("<FocusIn>", "<FocusOut>"):
            t.bind(ev, desenhar)
        traco = self.var_aparencia.trace_add("write", lambda *_: desenhar())
        t.bind("<Destroy>", lambda e_, v=self.var_aparencia: v.trace_remove("write", traco))
        return t

    def _mudou_lugar(self) -> None:
        mudar = {"balao_lugar": self.var_lugar.get()}
        if mudar["balao_lugar"] == "livre" and not self.cfg.get("balao_xy"):
            mudar["balao_xy"] = [400, 300]
        self._salvar(**mudar)
        self.caixa.executar("mostrar")

    def _pagina_voz(self, p) -> None:
        c = self.c
        b = cartao(p, "Velocidade", c, "relogio")
        linha = tk.Frame(b, bg=c["cartao"])
        linha.pack(fill="x")
        Botao(linha, "Devagar", lambda: self._velocidade(-0.1), "menos", c=c).pack(side="left")
        self.lbl_vel = tk.Label(linha, text=visual.vezes(self.cfg["velocidade"]), fg=c["texto"], bg=c["cartao"], width=6, font=(visual.FORTE, 20))
        self.lbl_vel.pack(side="left", padx=4)
        Botao(linha, "Rápido", lambda: self._velocidade(0.1), "mais", c=c).pack(side="left")
        Botao(linha, "Ouvir um exemplo", self._exemplo, "play", "principal", c=c).pack(side="right")
        b = cartao(p, "Voz do Claude", c, "voz")
        lista = vozes.catalogo()
        self.var_voz = self._opcoes(b, "voz", [(v, f"{n}  ·  {d}") for v, n, d in lista], ao_mudar=self._mudou_voz)
        self.var_voz.set(vozes.no_catalogo(self.cfg["voz"], lista))
        explicacao(b, "Com uma voz natural, o texto vai pela internet para a Microsoft virar fala. As vozes do Windows funcionam "
                      "só no seu computador.", c)
        b = cartao(p, "Voz do Codex e do Antigravity", c, "programas")
        itens = [("igual", "A mesma voz do Claude"), None, *((v, f"{n}  ·  {d}") for v, n, d in lista)]
        self.es_outros = Escolha(b, itens, vozes.no_catalogo(self.cfg["voz_outros"], lista), lambda v: self._salvar(voz_outros=v), c,
                                 "Escolher a voz", 13, 60)
        self.es_outros.pack(anchor="w")
        b = cartao(p, "Voz dos avisos de outros programas", c, "sino")
        itens = [(v, f"{n}  ·  {d}") for v, n, d in lista if not v.startswith("edge:")]
        self.es_avisos = Escolha(b, itens, vozes.no_catalogo(self.cfg["voz_avisos"], lista), lambda v: self._salvar(voz_avisos=v), c,
                                 "Escolher a voz", 13, 60)
        self.es_avisos.pack(anchor="w")
        explicacao(b, "Só vozes do Windows: o texto não sai do computador.", c)

    def _velocidade(self, d: float) -> None:
        v = min(vozes.VELOCIDADE_MAX, max(vozes.VELOCIDADE_MIN, round(self.cfg["velocidade"] + d, 1)))
        self._salvar(velocidade=v)
        self.lbl_vel.configure(text=visual.vezes(v))

    def _mudou_voz(self) -> None:
        self._salvar(voz=self.var_voz.get())
        self._exemplo()

    def _exemplo(self) -> None:
        if self.caixa.atual and self.caixa.atual.tipo != "info":
            return   # já dá para ouvir a mudança na própria leitura
        self.caixa.executar("calar_aviso")
        fala.anunciar(f"Olá, eu sou {vozes.nome_da_voz(self.cfg['voz'])}. É assim que vou ler as respostas para você.")

    def _pagina_texto(self, p) -> None:
        c = self.c
        b = cartao(p, "Ao clicar em Texto", c, "texto")
        self._opcoes(b, "texto_onde", [("janela", "Abrir na janela do app: ouvir trechos, copiar, mudar a voz"), ("editor", "Abrir direto no editor de texto")])
        b = cartao(p, "Janela do app", c, "computador")
        self.var_topo = self._chave(b, "texto_topo", "Manter sempre por cima das outras janelas")
        self._chave(b, "texto_acompanhar", "Destacar o trecho que está sendo lido")
        tk.Frame(b, bg=c["linha"], height=1).pack(fill="x", pady=7)
        self._passos(b, [("texto_letra", "Tamanho da letra", [(n, str(n)) for n in (12, 13, 14, 16, 18, 20, 24, 28, 32)], "")])
        b = cartao(p, "Editor de texto", c, "editar")
        self.lbl_editor = tk.Label(b, font=(visual.FAMILIA, 13), fg=c["texto"], bg=c["cartao"], anchor="w")
        self.lbl_editor.pack(fill="x", pady=(0, 8))
        linha = tk.Frame(b, bg=c["cartao"])
        linha.pack(fill="x")
        Botao(linha, "Escolher outro…", self._escolher_editor, "programas", c=c).pack(side="left")
        Botao(linha, "Usar o Bloco de Notas", lambda: self._editor(""), "repetir", c=c).pack(side="left", padx=8)
        self._editor(self.cfg["editor"], salvar=False)

    def _editor(self, caminho: str, salvar: bool = True) -> None:
        if salvar:
            self._salvar(editor=caminho)
        nome = os.path.splitext(os.path.basename(caminho))[0] if caminho else "Bloco de Notas do Windows"
        self.lbl_editor.configure(text="Agora: " + nome)

    def _escolher_editor(self) -> None:
        caminho = filedialog.askopenfilename(parent=self, title="Escolha o editor de texto", filetypes=[("Programas", "*.exe")],
                                             initialdir=os.environ.get("ProgramFiles", "C:\\"))
        if caminho:
            self._editor(os.path.normpath(caminho))

    def _pagina_programas(self, p) -> None:
        c = self.c
        b = cartao(p, "Inteligências artificiais", c, "mensagens")
        for chave, texto in (("claude", "Claude"), ("codex", "Codex"), ("antigravity", "Antigravity")):
            self._programa(b, chave, texto)
        explicacao(b, "Quando uma delas termina, a resposta entra no painel.", c)
        b = cartao(p, "Avisos de outros programas", c, "programas")
        vistos = notificacoes.programas_vistos()
        vistos.sort(key=lambda v: not fala.programa_ligado(v[0]))  # os ligados primeiro; no mais, os recentes
        for chave, nome, _ in vistos:
            onde = notificacoes.onde_aparece(chave)
            self._programa(b, chave, f"{nome}  ·  {onde}" if onde else nome)
        explicacao(b, ("Um programa novo aparece aqui depois do primeiro aviso dele. " if vistos else
                       "Nenhum programa mandou aviso ainda. Assim que um mandar, ele aparece aqui. ")
                   + "No navegador, cada site tem a sua chave.", c)
        explicacao(b, "São os avisos que aparecem no canto do Windows. Se estiverem desligados lá, não há o que ler. "
                      "Eles são lidos pela voz do Windows: o texto não sai do seu computador.", c)

    def _programa(self, pai, chave: str, texto: str) -> None:
        var = tk.BooleanVar(self, value=fala.programa_ligado(chave))
        Opcao(pai, var, texto if len(texto) <= 60 else texto[:20] + "…" + texto[-39:],
              lambda: (fala.ligar_programa(chave, var.get()), self.caixa.executar("sinal")), c=self.c).pack(fill="x")

    def _pagina_tempos(self, p) -> None:
        c = self.c
        self._passos(cartao(p, "Painel", c, "lista"), TEMPOS_PAINEL)
        self._passos(cartao(p, "Leitura", c, "voz"), TEMPOS_LEITURA)
        b = cartao(p, "Histórico", c, "historico")
        self._passos(b, [("historico_dias", "Guardar as mensagens por", [*_dias(0, 1, 3, 7, 15, 30, 90), (-1, "Até eu apagar")],
                          "Elas ficam só neste computador, na tela Mensagens.")])
        self._chave(b, "historico_avisos", "Guardar também os avisos de outros programas")
        explicacao(b, "Eles podem ter conversas particulares; por isso começa desligado.", c, 0)
        explicacao(b, "Ao diminuir o prazo ou desligar os avisos, o que passou do limite é apagado em 10 segundos.", c)
        Botao(b, "Abrir a tela Mensagens", lambda: self.telas.abrir("mensagens"), "mensagens", c=c).pack(anchor="w", pady=(10, 0))

    def _pagina_fone(self, p) -> None:
        c = self.c
        b = cartao(p, "Botões do fone", c, "fone")
        for tecla, acao in (("Play", "Pausa e continua a leitura. Sem leitura, começa a falar com o Claude; de novo, envia"),
                            ("Próxima ou anterior", "Para a leitura. Durante a fala, para sem enviar e lê para você conferir")):
            visual.Tecla(b, tecla, acao, c).pack(fill="x")
        b = cartao(p, "Responder à conversa que ouvi", c, "microfone")
        self._passos(b, [("prazo_conversa", "Abrir aquela conversa até", [(0, "Nunca trocar"), *[(m, f"{m} minutos depois") for m in (2, 5, 10, 20, 30)]],
                          "Depois de ouvir uma resposta do Claude, o play para falar abre a conversa dela. Passado o prazo, vale a que está na tela.")])
        b = cartao(p, "Atalhos do teclado", c, "teclado")
        for tecla, acao in ATALHOS:
            visual.Tecla(b, tecla, acao, c).pack(fill="x")

    def _pagina_iniciar(self, p) -> None:
        c = self.c
        b = cartao(p, "Ao ligar o computador", c, "ligar")
        self.var_inicio = tk.BooleanVar(self, value=os.path.exists(iniciar_com_windows.ATALHO))
        Opcao(b, self.var_inicio, "Abrir o app sozinho, escondido perto do relógio", self._mudou_inicio, c=c).pack(fill="x")
        b = cartao(p, "Ao fechar a janela no X", c, "x")
        self._opcoes(b, "ao_fechar", [("perguntar", "Perguntar o que fazer"), ("bandeja", "Esconder perto do relógio"), ("encerrar", "Encerrar o app")])
        explicacao(b, "Com o app encerrado, as respostas do Claude ainda aparecem no painel. Para silêncio total, use Silenciar.", c)

    def _mudou_inicio(self) -> None:
        try:
            iniciar_com_windows.ligar() if self.var_inicio.get() else iniciar_com_windows.desligar()
        except Exception:  # noqa: BLE001
            self.var_inicio.set(os.path.exists(iniciar_com_windows.ATALHO))


if __name__ == "__main__":
    fala.abrir_tela("configuracoes")

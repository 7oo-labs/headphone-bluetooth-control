"""Tela de configurações: visual limpo, alto contraste, letras de 12pt para cima e linguagem simples.

Abre pelo botão "Configurações" do app, ou sozinha: pythonw configuracoes.py
Cada mudança vale na hora (o balãozinho relê as configurações a cada segundo).
"""
from __future__ import annotations

import os
import tkinter as tk

import fala
import iniciar_com_windows
import notificacoes
import vozes

FAMILIA = "Segoe UI"
F_CABECALHO = (FAMILIA, 20, "bold")
F_SUB = (FAMILIA, 12)
F_TITULO = (FAMILIA, 15, "bold")
F_TEXTO = (FAMILIA, 13)
F_DICA = (FAMILIA, 12)
F_NUMERO = (FAMILIA, 22, "bold")

FUNDO = "#15161A"        # fundo da janela
CARTAO = "#202229"       # fundo de cada bloco
LINHA = "#30333C"        # borda dos blocos
TEXTO = "#F2F2F2"
DICA = "#B9BDC7"         # texto secundário (contraste > 8:1 sobre o cartão)
SELECIONADO = "#2F5DA8"  # opção escolhida (texto branco por cima, contraste > 6:1)
PASSAR = "#2A2D36"       # opção sob o mouse
DESTAQUE = "#FFC940"     # botões principais (texto preto por cima)

TITULO = "Configurações dos botões do fone"
SINAIS = [("verde", "●  Verde: falar assim que a resposta chega"),
          ("amarelo", "●  Amarelo: mostrar e esperar o meu play"),
          ("vermelho", "●  Vermelho: não falar, só guardar")]
CORES_SINAL = {"verde": "#A5EDBA", "amarelo": "#FFD873", "vermelho": "#FFC2B8"}
LUGARES = [("direita-baixo", "Embaixo, à direita (perto do relógio)"), ("direita-cima", "Em cima, à direita"),
           ("esquerda-baixo", "Embaixo, à esquerda"), ("esquerda-cima", "Em cima, à esquerda"),
           ("livre", "Onde eu arrastar com o mouse")]
TEMPOS = [(0, "Na hora"), (5, "Depois de 5 minutos"), (30, "Depois de 30 minutos"), (-1, "Só quando eu limpar")]


ABA_PROGRAMAS = 1
ALTURA_PROGRAMAS = 330  # a lista rola por dentro: a janela não cresce com muitos programas


def _encurtar(texto: str, maximo: int = 44) -> str:
    """Um endereço enorme não pode alargar a janela; o fim (de que site é) continua à vista."""
    return texto if len(texto) <= maximo else texto[:14] + "…" + texto[-(maximo - 15):]


class Configuracoes(tk.Toplevel):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.title(TITULO)
        self.configure(bg=FUNDO)
        self.resizable(False, False)
        self.c = fala.config()

        topo = tk.Frame(self, bg=FUNDO)
        topo.pack(fill="x", padx=28, pady=(20, 4))
        tk.Label(topo, text="Configurações", font=F_CABECALHO, fg=TEXTO, bg=FUNDO).pack(anchor="w")
        tk.Label(topo, text="Tudo o que você muda aqui vale na hora.", font=F_SUB, fg=DICA, bg=FUNDO).pack(anchor="w")

        faixa = tk.Frame(self, bg=FUNDO)
        faixa.pack(fill="x", padx=28, pady=(8, 0))
        corpo = tk.Frame(self, bg=FUNDO)
        corpo.pack(fill="both", expand=True, padx=20, pady=(6, 0))
        corpo.grid_columnconfigure(0, weight=1)
        self.var_aba = tk.IntVar(value=0)
        self._abas: list[tk.Frame] = []
        for i, (nome, montar) in enumerate((("Respostas", self._aba_respostas), ("Programas", self._aba_programas),
                                            ("Balãozinho", self._aba_balao),
                                            ("Voz", self._aba_voz), ("Fone e conversa", self._aba_fone))):
            tk.Radiobutton(faixa, text=nome, variable=self.var_aba, value=i, indicatoron=False, font=F_TITULO,
                           command=self._mostrar_aba, fg=TEXTO, bg=CARTAO, selectcolor=SELECIONADO,
                           activebackground=PASSAR, activeforeground=TEXTO, relief="flat", offrelief="flat", bd=0,
                           padx=18, pady=8, highlightthickness=2, highlightbackground=FUNDO,
                           highlightcolor=DESTAQUE, cursor="hand2").pack(side="left", padx=(0, 6))
            aba = tk.Frame(corpo, bg=FUNDO)
            aba.grid(row=0, column=0, sticky="nsew")   # todas no mesmo lugar: a janela não muda de tamanho
            montar(*self._colunas(aba))
            self._abas.append(aba)
        self._mostrar_aba()

        rodape = tk.Frame(self, bg=FUNDO)
        rodape.pack(fill="x", padx=28, pady=(10, 20))
        tk.Label(rodape, text="Esc fecha esta janela", font=F_DICA, fg=DICA, bg=FUNDO).pack(side="left")
        self._botao(rodape, "Fechar", self.destroy).pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())
        self._acompanhar()

    @staticmethod
    def _colunas(aba: tk.Frame) -> tuple[tk.Frame, tk.Frame]:
        cols = []
        for i in range(2):
            f = tk.Frame(aba, bg=FUNDO)
            f.grid(row=0, column=i, sticky="new", padx=8)
            aba.grid_columnconfigure(i, weight=1, uniform="col", minsize=470)
            cols.append(f)
        return cols[0], cols[1]

    def _mostrar_aba(self) -> None:
        self._abas[self.var_aba.get()].tkraise()
        if self.var_aba.get() == ABA_PROGRAMAS and len(self._abas) > ABA_PROGRAMAS:
            self._listar_programas()

    def _acompanhar(self) -> None:
        """O sinal e o lugar também mudam pelo balãozinho e pelos atalhos: a tela acompanha."""
        c = fala.config()
        if self.var_sinal.get() != c["sinal"]:
            self.var_sinal.set(c["sinal"])
        if self.var_lugar.get() != c["balao_lugar"]:
            self.var_lugar.set(c["balao_lugar"])
        self.after(1000, self._acompanhar)

    # ------------------------------------------------------------------ abas
    def _aba_respostas(self, esq: tk.Frame, dir_: tk.Frame) -> None:
        c = self.c
        bloco = self._cartao(esq, "Quando chega uma resposta")
        self.var_sinal = tk.StringVar(value=c["sinal"])
        for valor, texto in SINAIS:
            self._opcao(bloco, self.var_sinal, valor, texto, lambda: fala.definir_sinal(self.var_sinal.get()),
                        CORES_SINAL[valor])
        self._dica(bloco, "Também dá para trocar no balãozinho, no ícone perto do relógio ou com Ctrl+Alt+L.")

        bloco = self._cartao(esq, "O que ler")
        self.var_conteudo = tk.StringVar(value=c["conteudo"])
        for valor, texto in (("completa", "A resposta inteira"), ("curta", "Só avisar que terminou")):
            self._opcao(bloco, self.var_conteudo, valor, texto,
                        lambda: fala.salvar_config(conteudo=self.var_conteudo.get()))

        bloco = self._cartao(dir_, "No verde, esperar sozinho quando…")
        self._chave(bloco, "esperar_microfone", "o microfone estiver em uso (chamada, ditado)")
        self._chave(bloco, "esperar_som", "outro programa estiver tocando som")
        self._dica(bloco, "A resposta aparece no balãozinho e espera o seu play, para não falar por cima. "
                          "O app só vê quem está usando o microfone e o som: ele não grava nada.")

        bloco = self._cartao(dir_, "Ler as respostas")
        self.var_sem_fone = tk.BooleanVar(value=bool(c["ler_sem_fone"]))
        for valor, texto in ((True, "Sempre (fone ou caixa de som)"), (False, "Só com um fone conectado")):
            self._opcao(bloco, self.var_sem_fone, valor, texto,
                        lambda: fala.salvar_config(ler_sem_fone=self.var_sem_fone.get()))

    def _aba_programas(self, esq: tk.Frame, dir_: tk.Frame) -> None:
        bloco = self._cartao(esq, "Inteligências artificiais")
        for chave, texto in (("claude", "Claude"), ("codex", "Codex"), ("antigravity", "Antigravity")):
            self._programa(bloco, chave, texto)
        self._dica(bloco, "Quando uma delas termina, a resposta entra no balãozinho.")

        bloco = self._cartao(esq, "Como funciona")
        self._dica(bloco, "Os avisos que aparecem no canto do Windows podem ser lidos aqui. No navegador, cada site "
                          "tem a sua chave.", topo=False)
        self._dica(bloco, "Eles são lidos pela voz do Windows: o texto não sai do seu computador.")

        bloco = self._cartao(dir_, "Avisos de outros programas")
        area = tk.Frame(bloco, bg=CARTAO)
        area.pack(fill="x")
        alto = round(ALTURA_PROGRAMAS * self.winfo_fpixels("1i") / 96)
        self._rolagem = tk.Canvas(area, bg=CARTAO, height=alto, width=100, highlightthickness=0, bd=0)
        self._barra = tk.Scrollbar(area, orient="vertical", command=self._rolagem.yview)
        self._rolagem.configure(yscrollcommand=self._barra.set)
        self._rolagem.pack(side="left", fill="both", expand=True)
        self._lista = tk.Frame(self._rolagem, bg=CARTAO)
        quadro = self._rolagem.create_window(0, 0, window=self._lista, anchor="nw")
        self._rolagem.bind("<Configure>", lambda e: self._rolagem.itemconfigure(quadro, width=e.width))
        self._lista.bind("<Configure>", lambda e: self._ajustar_rolagem())
        self.bind("<MouseWheel>", self._rolar)

    def _programa(self, pai, chave: str, texto: str) -> None:
        var = tk.BooleanVar(value=fala.programa_ligado(chave))
        self._vars_programas = getattr(self, "_vars_programas", {})
        self._vars_programas[chave] = var
        b = self._marcar(pai, var, _encurtar(texto), lambda: fala.ligar_programa(chave, var.get()))
        b.bind("<FocusIn>", lambda e: self._mostrar_linha(b), add="+")

    def _ajustar_rolagem(self) -> None:
        self._rolagem.configure(scrollregion=(0, 0, 1, self._lista.winfo_reqheight()))
        if self._lista.winfo_reqheight() > self._rolagem.winfo_reqheight():
            self._barra.pack(side="right", fill="y")
        else:
            self._barra.pack_forget()
            self._rolagem.yview_moveto(0)

    def _rolar(self, e) -> None:
        if self.var_aba.get() == ABA_PROGRAMAS and self._barra.winfo_manager():
            self._rolagem.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def _mostrar_linha(self, b) -> None:
        """Quem anda pelo teclado sempre vê a linha em que está."""
        if b.master is not self._lista or not self._barra.winfo_manager():
            return
        total, visto = max(1, self._lista.winfo_reqheight()), self._rolagem.winfo_height()
        topo = self._rolagem.canvasy(0)
        if b.winfo_y() < topo:
            self._rolagem.yview_moveto(b.winfo_y() / total)
        elif b.winfo_y() + b.winfo_height() > topo + visto:
            self._rolagem.yview_moveto((b.winfo_y() + b.winfo_height() - visto) / total)

    def _listar_programas(self) -> None:
        for velho in self._lista.winfo_children():
            velho.destroy()
        vistos = notificacoes.programas_vistos()
        vistos.sort(key=lambda p: not fala.programa_ligado(p[0]))  # os ligados primeiro; no mais, os recentes
        for chave, nome, _ in vistos:
            onde = notificacoes.onde_aparece(chave)
            self._programa(self._lista, chave, f"{nome}  ·  {onde}" if onde else nome)
        self._dica(self._lista, "Um programa novo aparece nesta lista depois do primeiro aviso dele." if vistos else
                   "Nenhum programa mandou aviso ainda. Assim que um mandar, ele aparece aqui.")
        self._dica(self._lista, "Se os avisos dele estiverem desligados no Windows, não há o que ler.")

    def _aba_balao(self, esq: tk.Frame, dir_: tk.Frame) -> None:
        c = self.c
        bloco = self._cartao(esq, "Onde ele aparece")
        self.var_lugar = tk.StringVar(value=c["balao_lugar"])
        for valor, texto in LUGARES:
            self._opcao(bloco, self.var_lugar, valor, texto, self._mudou_lugar)
        self._dica(bloco, "Para mudar de lugar, arraste o balãozinho pela parte de cima.")

        bloco = self._cartao(dir_, "Tirar da lista as que já ouvi")
        self.var_limpar = tk.IntVar(value=int(c["limpar_ouvidas_min"]))
        for valor, texto in TEMPOS:
            self._opcao(bloco, self.var_limpar, valor, texto,
                        lambda: fala.salvar_config(limpar_ouvidas_min=self.var_limpar.get()))
        self._dica(bloco, "As que você não ouviu ficam guardadas neste computador por até 24 horas.")
        self._botao(dir_, "Ver o balãozinho agora", fala.mostrar_balao).pack(anchor="w", pady=8)

    def _aba_voz(self, esq: tk.Frame, dir_: tk.Frame) -> None:
        c = self.c
        bloco = self._cartao(esq, "Voz que lê as respostas")
        self.var_voz = tk.StringVar(value=c["voz"])
        for vid, nome, desc in vozes.catalogo():
            self._opcao(bloco, self.var_voz, vid, f"{nome}  ·  {desc}", self._mudou_voz)

        bloco = self._cartao(dir_, "Velocidade da fala")
        linha = tk.Frame(bloco, bg=CARTAO)
        linha.pack(fill="x", pady=(2, 0))
        self.var_vel = tk.DoubleVar(value=c["velocidade"])
        self._botao(linha, "−  Devagar", lambda: self._passo(-0.1), secundario=True).pack(side="left")
        self.lbl_vel = tk.Label(linha, fg=TEXTO, bg=CARTAO, width=5, font=F_NUMERO)
        self.lbl_vel.pack(side="left", padx=6)
        self._botao(linha, "+  Rápido", lambda: self._passo(+0.1), secundario=True).pack(side="left")
        self._botao(bloco, "▶  Ouvir exemplo", self._exemplo).pack(anchor="w", pady=(10, 0))
        self._mostrar_vel()

        bloco = self._cartao(dir_, "Voz dos outros programas")
        self.var_outros = tk.StringVar(value=c["voz_outros"])
        for valor, texto in (("windows:Maria", "Voz do Windows (não usa a internet)"), ("igual", "A mesma voz do Claude")):
            self._opcao(bloco, self.var_outros, valor, texto, lambda: fala.salvar_config(voz_outros=self.var_outros.get()))
        self._dica(bloco, "Com uma voz natural, o texto da resposta vai pela internet para a Microsoft virar fala. "
                          "As vozes do Windows funcionam só no seu computador.")

    def _aba_fone(self, esq: tk.Frame, dir_: tk.Frame) -> None:
        c = self.c
        bloco = self._cartao(esq, "Responder à conversa que ouvi")
        self._dica(bloco, "Se você tocar o play para falar logo depois de ouvir uma resposta do Claude, o app abre "
                          "aquela conversa. Depois do prazo, você fala na conversa aberta.", topo=False)
        self.var_prazo = tk.IntVar(value=int(c["prazo_conversa"]))
        for m in (0, 2, 5, 10):
            self._opcao(bloco, self.var_prazo, m, "Nunca trocar de conversa" if m == 0 else f"Até {m} minutos depois",
                        lambda: fala.salvar_config(prazo_conversa=self.var_prazo.get()))

        bloco = self._cartao(dir_, "Ao fechar a janela no X")
        self.var_fechar = tk.StringVar(value=c["ao_fechar"])
        for valor, texto in (("perguntar", "Perguntar o que fazer"), ("bandeja", "Esconder perto do relógio"),
                             ("encerrar", "Encerrar o app")):
            self._opcao(bloco, self.var_fechar, valor, texto, lambda: fala.salvar_config(ao_fechar=self.var_fechar.get()))

        bloco = self._cartao(dir_, "Ao ligar o computador")
        self.var_inicio = tk.BooleanVar(value=os.path.exists(iniciar_com_windows.ATALHO))
        self._marcar(bloco, self.var_inicio, "Abrir este app sozinho, escondido", self._mudou_inicio)

    def _mudou_lugar(self) -> None:
        mudar = {"balao_lugar": self.var_lugar.get()}
        if mudar["balao_lugar"] == "livre" and not fala.config().get("balao_xy"):
            mudar["balao_xy"] = [400, 300]
        fala.salvar_config(**mudar)
        fala.mostrar_balao()

    def _chave(self, pai, campo: str, texto: str) -> None:
        var = tk.BooleanVar(value=bool(self.c[campo]))
        setattr(self, "var_" + campo, var)
        self._marcar(pai, var, texto, lambda: fala.salvar_config(**{campo: var.get()}))

    def _marcar(self, pai, var, texto: str, ao_mudar) -> tk.Checkbutton:
        """Liga e desliga: quadrado grande com ✓ e a faixa azul quando ligado (a caixinha do sistema é pequena demais)."""
        b = tk.Checkbutton(pai, variable=var, command=ao_mudar, indicatoron=False, anchor="w", justify="left",
                           font=F_TEXTO, fg=TEXTO, bg=CARTAO, selectcolor=SELECIONADO, activebackground=PASSAR,
                           activeforeground=TEXTO, relief="flat", offrelief="flat", bd=0, padx=12, pady=7,
                           highlightthickness=0, cursor="hand2", takefocus=True)

        def mostrar(*_):
            if b.winfo_exists():
                b.config(text=("☑   " if var.get() else "☐   ") + texto)
        var.trace_add("write", mostrar)
        mostrar()
        b.pack(fill="x", pady=1)
        b.bind("<Enter>", lambda e: b.config(bg=PASSAR))
        b.bind("<Leave>", lambda e: b.config(bg=CARTAO))
        return b

    # ------------------------------------------------------------------
    def _cartao(self, pai, titulo: str) -> tk.Frame:
        borda = tk.Frame(pai, bg=LINHA)
        borda.pack(fill="x", pady=8)
        dentro = tk.Frame(borda, bg=CARTAO, padx=16, pady=12)
        dentro.pack(fill="both", padx=1, pady=1)
        tk.Label(dentro, text=titulo, font=F_TITULO, fg=TEXTO, bg=CARTAO, anchor="w").pack(fill="x", pady=(0, 6))
        return dentro

    def _dica(self, pai, texto: str, topo: bool = True) -> None:
        tk.Label(pai, text=texto, font=F_DICA, fg=DICA, bg=CARTAO, anchor="w", justify="left",
                 wraplength=round(440 * self.winfo_fpixels("1i") / 96)).pack(fill="x", pady=(8, 0) if topo else (0, 8))

    def _opcao(self, pai, var: tk.Variable, valor, texto: str, ao_mudar, cor: str = TEXTO) -> None:
        """Opção que parece uma faixa clicável: a escolhida fica azul."""
        b = tk.Radiobutton(pai, text=texto, variable=var, value=valor, command=ao_mudar, indicatoron=False,
                           anchor="w", font=F_TEXTO, fg=cor, bg=CARTAO, selectcolor=SELECIONADO,
                           activebackground=PASSAR, activeforeground=cor, relief="flat", offrelief="flat",
                           bd=0, padx=12, pady=7, highlightthickness=0, cursor="hand2", takefocus=True)
        b.pack(fill="x", pady=1)
        b.bind("<Enter>", lambda e: b.config(bg=PASSAR))
        b.bind("<Leave>", lambda e: b.config(bg=CARTAO))

    def _botao(self, pai, texto, cmd, secundario: bool = False) -> tk.Button:
        cor, letra, ativo = (PASSAR, TEXTO, LINHA) if secundario else (DESTAQUE, "#000000", "#FFD873")
        return tk.Button(pai, text=texto, command=cmd, font=F_TEXTO, fg=letra, bg=cor, activebackground=ativo,
                         activeforeground=letra, relief="flat", bd=0, padx=14, pady=6, cursor="hand2",
                         takefocus=True)

    def _mostrar_vel(self) -> None:
        self.lbl_vel.config(text=f"{self.var_vel.get():.1f}×".replace(".", ","))

    def _passo(self, d: float) -> None:
        v = min(vozes.VELOCIDADE_MAX, max(vozes.VELOCIDADE_MIN, round(self.var_vel.get() + d, 1)))
        self.var_vel.set(v)
        fala.salvar_config(velocidade=v)
        self._mostrar_vel()

    def _mudou_voz(self) -> None:
        fala.salvar_config(voz=self.var_voz.get())
        self._exemplo()

    def _exemplo(self) -> None:
        fala.parar()
        self.after(300, lambda: fala.anunciar(
            f"Olá, eu sou {vozes.nome_da_voz(self.var_voz.get())}. É assim que vou ler as respostas para você."))

    def _mudou_inicio(self) -> None:
        try:
            iniciar_com_windows.ligar() if self.var_inicio.get() else iniciar_com_windows.desligar()
        except Exception:  # noqa: BLE001
            self.var_inicio.set(os.path.exists(iniciar_com_windows.ATALHO))


def abrir(master: tk.Misc) -> Configuracoes:
    return Configuracoes(master)


if __name__ == "__main__":
    import ctypes
    import sys
    aberta = ctypes.windll.user32.FindWindowW(None, TITULO)
    if aberta:  # já está aberta (pelo app ou pelo balãozinho): só traz para a frente
        ctypes.windll.user32.ShowWindow(aberta, 9)
        ctypes.windll.user32.SetForegroundWindow(aberta)
        sys.exit(0)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except OSError:
        pass
    raiz = tk.Tk()
    raiz.withdraw()
    janela = Configuracoes(raiz)
    janela.protocol("WM_DELETE_WINDOW", raiz.destroy)
    janela.bind("<Destroy>", lambda e: raiz.destroy() if e.widget is janela else None)
    raiz.mainloop()

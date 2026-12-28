"""Todas as mensagens guardadas: as que esperam, as que pararam no meio e as já ouvidas, com busca e filtros.

A lista é desenhada só na parte que aparece: centenas de mensagens pesam o mesmo que dez.
"""
from __future__ import annotations

import time
import tkinter as tk
from dataclasses import asdict
from tkinter import font as tkfont

import visual
from historico import simples
from mensagens import NOVA, OUVIDA, PARADA, Mensagem
from visual import Botao, Escolha, Fluxo, caixa_redonda, quando, tempo

FILTROS = [("", "Todas"), (NOVA, "Esperando"), (PARADA, "Paradas no meio"), (OUVIDA, "Ouvidas")]
ESTADOS = {NOVA: "Esperando", PARADA: "Parou em {}", OUVIDA: "Ouvida"}


class JanelaMensagens(visual.Janela):
    NOME, TITULO, TAMANHO, MINIMO = "mensagens", "Mensagens", (900, 700), (620, 420)
    ALT = 88

    def __init__(self, telas) -> None:
        self.filtro, self.programa = "", ""
        self.itens: list[Mensagem] = []
        self.escolhida, self.rolagem = 0, 0.0
        self._foto, self._confirmar_ate, self._desfazer_ate = None, 0.0, 0.0
        self._apagadas: list[tuple[dict, bool]] = []   # (mensagem, estava no painel), para o Desfazer
        self._programas = [("", "Todos os programas")]
        self._no_painel: set[str] = set()
        self.busca = tk.StringVar(telas.raiz)
        self._traco = self.busca.trace_add("write", lambda *_: self._mudou_filtro())
        super().__init__(telas)

    def destroy(self) -> None:
        if self._traco:   # sem isto, cada janela fechada continuaria na memória
            self.busca.trace_remove("write", self._traco)
            self._traco = None
        super().destroy()

    # ------------------------------------------------------------------ tela
    def montar(self) -> None:
        c = self.c
        e = lambda px: -round(px * self.escala)  # noqa: E731
        self.f_forte = tkfont.Font(self, family=visual.FORTE, size=e(18))
        self.f_texto = tkfont.Font(self, family=visual.FAMILIA, size=e(16))
        self.f_icone = tkfont.Font(self, family=visual.familia_icones(self) or visual.FAMILIA, size=e(20))
        topo = tk.Frame(self, bg=c["fundo"], padx=18, pady=14)
        topo.pack(fill="x")
        cab = tk.Frame(topo, bg=c["fundo"])
        cab.pack(fill="x")
        tk.Label(cab, text="Mensagens", font=(visual.FORTE, 20), fg=c["texto"], bg=c["fundo"]).pack(side="left")
        Botao(cab, "Configurações", lambda: self.telas.abrir("configuracoes", pagina="tempos"), "configuracoes", c=c, tamanho=12,
              dica="Por quanto tempo guardar").pack(side="right")
        self.bt_todas = Botao(cab, "Ouvir as que esperam", self._ouvir_todas, "play", "principal", c=c, tamanho=12)
        self.bt_todas.pack(side="right", padx=8)

        f = Fluxo(topo)
        f.pack(fill="x", pady=(12, 0))
        caixa = tk.Frame(f, bg=c["fundo"])
        tk.Label(caixa, text=visual.icone(self, "buscar"), font=visual.fonte_icone(self, 14), fg=c["dica"], bg=c["fundo"]).pack(side="left", padx=(0, 6))
        self.entrada = visual.campo(caixa, c, self.busca, 22)
        self.entrada.pack(side="left", ipady=5)
        f.por(caixa)
        self.bts = {}
        for valor, nome in FILTROS:
            self.bts[valor] = f.por(Botao(f, nome, lambda v=valor: self._filtrar(v), c=c, tamanho=12, ligado=valor == self.filtro))
        self.bt_programa = f.por(Escolha(f, self._programas, self.programa, self._filtrar_programa, c, tamanho=12))

        rod = tk.Frame(self, bg=c["fundo"], padx=18, pady=10)
        rod.pack(side="bottom", fill="x")
        self.lbl = tk.Label(rod, font=(visual.FAMILIA, 12), fg=c["dica"], bg=c["fundo"], anchor="w")
        self.lbl.pack(side="left")
        self.bt_apagar = Botao(rod, "Apagar histórico", self._apagar_tudo, "lixeira", c=c, tamanho=12)
        self.bt_apagar.pack(side="right")
        self.bt_desfazer = Botao(rod, "Desfazer", self._desfazer, "repetir", c=c, tamanho=12)

        area = tk.Frame(self, bg=c["linha"])
        area.pack(fill="both", expand=True)
        dentro = tk.Frame(area, bg=c["cartao"])
        dentro.pack(fill="both", expand=True, pady=1)
        self.lista = t = tk.Canvas(dentro, bg=c["cartao"], highlightthickness=0, bd=0, takefocus=True, width=100, height=100)
        self.barra = visual.Barra(dentro, self._pela_barra, c, 16)
        self.barra.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        self._mouse, self._botoes = None, []
        t.bind("<Configure>", lambda ev: self._desenhar())
        t.bind("<Motion>", self._moveu)
        t.bind("<Leave>", lambda ev: self._passar(None))
        t.bind("<ButtonRelease-1>", self._clicou)
        t.bind("<Double-Button-1>", self._abrir_texto)
        t.bind("<Key>", self._tecla)
        for ev in ("<FocusIn>", "<FocusOut>"):
            t.bind(ev, lambda e_: self._desenhar(), add="+")
        self._foto = None
        self.atualizar()
        t.focus_set()

    # ------------------------------------------------------------------ dados
    def _buscar(self) -> None:
        c = self.caixa
        h = c.historico
        guardadas = h.listar(self.busca.get(), "", self.programa) if h else []
        vivas = {m.id: m for m in c.msgs if m.tipo != "trecho"}
        self._no_painel = set(vivas)
        por_id = {d["id"]: vivas.pop(d["id"], None) or Mensagem.de(d, d["id"]) for d in guardadas}
        # o que está no painel e não vai para o histórico (avisos de outros programas) também aparece aqui
        palavras = simples(self.busca.get()).split()
        for m in vivas.values():
            tudo = simples(f"{m.titulo} {m.projeto or ''} {m.nome_app} {m.original or m.texto}")
            if (not self.programa or m.app == self.programa) and all(p in tudo for p in palavras):
                por_id[m.id] = m
        todas = sorted(por_id.values(), key=lambda m: (m.criado, m.id), reverse=True)
        # quem saiu do painel sem ser ouvida não está mais esperando
        self.itens = [m for m in todas if not self.filtro or m.estado == self.filtro and (m.estado != NOVA or m.id in self._no_painel)]
        programas = {m.app: m.nome_app for m in todas}
        if not self.programa and not self.busca.get():
            self._programas = self.bt_programa.itens = [("", "Todos os programas"),
                                                        *sorted(programas.items(), key=lambda p: p[1].lower())]
        self.escolhida = max(0, min(self.escolhida, len(self.itens) - 1))

    def _assinatura(self) -> tuple:
        c = self.caixa
        return (self.filtro, self.programa, self.busca.get(), tuple((m.id, m.estado) for m in c.msgs if m.tipo != "trecho"), self._versao)

    _versao = 0

    def atualizar(self) -> None:
        a, agora = self._assinatura(), time.time()
        if a != self._foto:
            self._foto = a
            self._buscar()
            self._desenhar()
            self._vivo = None
        atual = self.caixa.atual
        vivo = (atual and atual.id, self.tocador.pausado, int(self.tocador.pos))
        if vivo != getattr(self, "_vivo", None):
            self._vivo = vivo
            self._desenhar()
        n = len(self.caixa.novas)
        self.bt_todas.mudar(vale=n > 0, texto=f"Ouvir as que esperam ({n})" if n else "Nada esperando")
        dias = self.caixa.cfg["historico_dias"]
        prazo = "o histórico está desligado" if dias == 0 else "guardadas até você apagar" if dias < 0 else \
            f"guardadas por {dias:g} dia" + ("s" if dias != 1 else "")
        q = len(self.itens)
        n = len(self._apagadas)
        self.lbl.configure(text=("Mensagem apagada." if n == 1 else f"{n} mensagens apagadas.") if agora < self._desfazer_ate else f"{q} mensage" + ("m" if q == 1 else "ns") + f"  ·  {prazo}")
        if agora < self._desfazer_ate:
            self.bt_desfazer.pack(side="left", padx=12)
        elif self._apagadas:
            self._apagadas = []
            self.bt_desfazer.pack_forget()
        self.bt_apagar.mudar(texto="Clique de novo para apagar tudo" if agora < self._confirmar_ate else "Apagar histórico",
                             icone="aviso" if agora < self._confirmar_ate else "lixeira")

    def _mudou_filtro(self) -> None:
        self.rolagem, self.escolhida = 0.0, 0
        if self._foto is not None:
            self.atualizar()

    def _filtrar(self, valor: str) -> None:
        self.filtro = valor
        for v, b in self.bts.items():
            b.mudar(ligado=v == valor)
        self._mudou_filtro()

    def _filtrar_programa(self, app: str) -> None:
        self.programa = app
        self._mudou_filtro()

    # ------------------------------------------------------------------ desenho
    @property
    def _h(self) -> int:
        return round(self.ALT * self.escala)

    def _alcance(self) -> float:
        return max(0, len(self.itens) * self._h - self.lista.winfo_height())

    def _desenhar(self) -> None:
        t, c, h = self.lista, self.c, self._h
        if not t.winfo_exists():
            return
        t.delete("all")
        self._botoes = []
        W, H = t.winfo_width(), t.winfo_height()
        self.rolagem = max(0.0, min(self.rolagem, self._alcance()))
        todo = max(1, len(self.itens) * h)
        self.barra.set(self.rolagem / todo, min(1.0, (self.rolagem + H) / todo))
        if not self.itens:
            t.create_text(W // 2, H // 2, text="Nenhuma mensagem com esse filtro." if self.filtro or self.programa or self.busca.get()
                          else "As mensagens que chegarem ficam guardadas aqui.", font=self.f_texto, fill=c["dica"])
            return
        foco = visual.tem_foco(t)
        for i in range(int(self.rolagem // h), min(len(self.itens), int((self.rolagem + H) // h) + 1)):
            self._linha(i, round(i * h - self.rolagem), W, h, foco)

    def _linha(self, i: int, y: int, W: int, h: int, foco: bool) -> None:
        t, c, m = self.lista, self.c, self.itens[i]
        p = lambda v: round(v * self.escala)  # noqa: E731
        atual = self.caixa.atual is not None and self.caixa.atual.id == m.id
        if atual or i == self.escolhida:
            t.create_rectangle(0, y, W, y + h, fill=c["ativo"], width=0)
        if i == self.escolhida and foco:
            t.create_rectangle(p(2), y + p(2), W - p(3), y + h - p(3), outline=c["realce"], width=p(2))
        elif i:
            t.create_line(p(16), y, W - p(16), y, fill=c["linha"])
        fundo = c["ativo"] if atual or i == self.escolhida else c["cartao"]
        tocando = atual and not self.tocador.pausado
        cheio = m.estado != OUVIDA or atual
        cx, cy, r = p(40), y + h // 2, p(21)
        em = self._botao(0, y, p(72), y + h, lambda: self._play(i), ("play", i))
        t.create_oval(cx - r, cy - r, cx + r, cy + r, width=0 if cheio else p(2), outline=c["dica"],
                      fill=(c["destaque_claro"] if em else c["destaque"]) if cheio else (c["passar"] if em else fundo))
        t.create_text(cx + (0 if tocando else p(1)), cy, text=visual.icone(self, "pausa" if tocando else "play"), font=self.f_icone,
                      fill=c["sobre_destaque"] if cheio else c["texto"])
        x = W - p(10)
        for nome, acao in (("lixeira", lambda: self._apagar(i)), ("abrir", lambda: self._ir(i)), ("texto", lambda: self._texto(i))):
            em = self._botao(x - p(42), y + p(8), x, y + h - p(8), acao, (nome, i))
            if em:
                caixa_redonda(t, x - p(40), cy - p(19), x - p(2), cy + p(19), p(8), c["passar"], fundo)
            t.create_text(x - p(21), cy, text=visual.icone(self, nome), font=self.f_icone, fill=c["realce"] if em else c["texto"])
            x -= p(42)
        x0, larg = p(76), x - p(76 + 12)
        titulo = {"aviso": "Precisa de você. "}.get(m.tipo, "") + m.titulo
        t.create_text(x0, y + p(21), text=self._cortar(titulo, self.f_forte, larg), font=self.f_forte, fill=c["texto"], anchor="w")
        pos, total = (self.tocador.pos, self.tocador.total) if atual else (m.pos, m.total)
        guardado = "Não ouvida" if m.estado == NOVA and m.id not in self._no_painel else ESTADOS.get(m.estado, "").format(tempo(pos))
        estado = f"{'Pausada' if self.tocador.pausado else 'Lendo'} {tempo(pos)}" if atual else guardado
        info = "  ·  ".join((m.nome_app, quando(m.criado, time.time()), tempo(total), estado))
        t.create_text(x0, y + p(45), text=self._cortar(info, self.f_texto, larg), font=self.f_texto,
                      fill=c["realce"] if atual or m.estado == PARADA else c["dica"], anchor="w")
        previa = " ".join((m.original or m.texto).replace("*", "").replace("#", "").replace("`", "").split())[:220]
        t.create_text(x0, y + p(67), text=self._cortar(previa, self.f_texto, larg), font=self.f_texto, fill=c["dica"], anchor="w")

    def _cortar(self, texto: str, fonte, larg: int) -> str:
        if fonte.measure(texto) <= larg:
            return texto
        a, b = 0, len(texto)
        while a < b:
            m = (a + b + 1) // 2
            a, b = (m, b) if fonte.measure(texto[:m].rstrip() + "…") <= larg else (a, m - 1)
        return texto[:a].rstrip() + "…"

    def _botao(self, x0, y0, x1, y1, acao, chave) -> bool:
        self._botoes.append((x0, y0, x1, y1, acao, chave))
        return self._mouse == chave

    # ------------------------------------------------------------------ mouse, rolagem e teclado
    def _achar(self, e):
        return next((b for b in reversed(self._botoes) if b[0] <= e.x < b[2] and b[1] <= e.y < b[3]), None)

    def _passar(self, chave) -> None:
        if chave != self._mouse:
            self._mouse = chave
            self._desenhar()

    def _moveu(self, e) -> None:
        b = self._achar(e)
        self.lista.configure(cursor="hand2" if b else "arrow")
        self._passar(b[5] if b else None)

    def _na_linha(self, e) -> int | None:
        i = int((e.y + self.rolagem) // self._h)
        return i if 0 <= i < len(self.itens) else None

    def _clicou(self, e) -> None:
        self.lista.focus_set()
        i = self._na_linha(e)
        if i is None:
            return
        self.escolhida = i
        b = self._achar(e)
        if b:
            b[4]()
        self._desenhar()

    def _abrir_texto(self, e) -> None:
        if not self._achar(e) and self._na_linha(e) is not None:
            self._texto(self._na_linha(e))

    def _pela_barra(self, _cmd, f) -> None:
        self.rolagem = float(f) * len(self.itens) * self._h
        self._desenhar()

    def _rolou(self, e) -> None:
        self.rolagem -= e.delta / 120 * self._h
        self._desenhar()

    def _tecla(self, e):
        n, pagina = len(self.itens), max(1, self.lista.winfo_height() // self._h - 1)
        andar = {"Up": -1, "Down": 1, "Prior": -pagina, "Next": pagina, "Home": -n, "End": n}.get(e.keysym)
        if andar is not None and n:
            self.escolhida = max(0, min(n - 1, self.escolhida + andar))
            y = self.escolhida * self._h
            self.rolagem = max(y + self._h - self.lista.winfo_height(), min(self.rolagem, y))
            self._desenhar()
            return "break"
        acao = {"space": self._play, "Return": self._texto, "Delete": self._apagar}.get(e.keysym)
        if acao and n:
            acao(self.escolhida)
            return "break"
        return None

    # ------------------------------------------------------------------ ações
    def _play(self, i: int) -> None:
        m = self.itens[i]
        if self.caixa.atual and self.caixa.atual.id == m.id:
            self.caixa.play(m.id)
        else:
            self.telas.ouvir(m)

    def _texto(self, i: int) -> None:
        self.telas.abrir("texto", id=self.itens[i].id)

    def _ir(self, i: int) -> None:
        if self.telas.balao:
            self.telas.balao._abrir(self.itens[i])

    def _ouvir_todas(self) -> None:
        self.caixa.tocar_todas()

    def _apagar(self, i: int) -> None:
        m = self.itens[i]
        if any(d["id"] == m.id for d, _ in self._apagadas):
            return   # a tecla repetiu antes de a lista se atualizar
        no_painel = self.caixa.achar(m.id) is not None
        self.caixa.apagar(m.id)
        self._apagadas.append((asdict(m), no_painel))
        self._desfazer_ate = time.time() + 8
        self._versao += 1

    def _desfazer(self) -> None:
        for d, no_painel in self._apagadas:
            self.caixa.desfazer_apagar(d, no_painel)
        self._apagadas = []
        self.bt_desfazer.pack_forget()
        self._desfazer_ate = 0.0
        self._versao += 1

    def _apagar_tudo(self) -> None:
        if time.time() < self._confirmar_ate:
            self._confirmar_ate = self._desfazer_ate = 0.0
            self.caixa.apagar_historico()
            self._versao += 1
        else:
            self._confirmar_ate = time.time() + 5

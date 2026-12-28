"""O texto completo de uma resposta: ler na tela, copiar, ouvir tudo ou só um trecho, e ajustar a voz.

O texto é mostrado com a formatação que a IA usou (títulos, negrito, listas, tabelas). "Copiar tudo" copia o original.
"""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import font as tkfont

import fala
import visual
import vozes
from historico import simples
from mensagens import campo_da_voz
from respostas import limpar_para_fala
from visual import Botao, Escolha, Fluxo, quando, tempo

_PARTES = re.compile(r"`([^`\n]+)`|\*\*(.+?)\*\*|__(.+?)__|\[([^\]\n]+)\]\([^)\s]+\)|(?<![\w*])\*([^*\n]+)\*(?![\w*])")


def _na_linha(texto: str, base: str) -> list[tuple[str, tuple]]:
    saida, i = [], 0
    for m in _PARTES.finditer(texto):
        if m.start() > i:
            saida.append((texto[i:m.start()], (base,)))
        codigo, forte1, forte2, link, italico = m.groups()
        if codigo is not None:
            saida.append((codigo, (base, "mono")))
        elif link is not None:
            saida.append((link, (base, "link")))
        elif italico is not None:
            saida.append((italico, (base, "italico")))
        else:
            saida += [(t, (*tags, "forte")) for t, tags in _na_linha(forte1 or forte2, base)]
        i = m.end()
    if i < len(texto):
        saida.append((texto[i:], (base,)))
    return saida


def _tabela(linhas: list[str]) -> list[tuple[str, tuple]]:
    celulas = [[re.sub(r"[*`]", "", c).strip() for c in l.strip().strip("|").split("|")] for l in linhas]
    celulas = [l for l in celulas if not all(re.fullmatch(r":?-+:?", c or "-") for c in l)]
    if not celulas:
        return []
    n = max(map(len, celulas))
    celulas = [l + [""] * (n - len(l)) for l in celulas]
    larg = [max(len(l[i]) for l in celulas) for i in range(n)]
    if sum(larg) + 3 * n > 84:   # larga demais para alinhar: uma linha por item, com o nome da coluna em negrito
        cab, saida = celulas[0], []
        for l in celulas[1:]:
            for i, c in enumerate(l):
                saida += [(("•  " if i == 0 else "    ") + (f"{cab[i]}: " if cab[i] else ""), ("item", "forte")), (c + "\n", ("item",))]
        return saida or [("  ·  ".join(cab) + "\n", ("item",))]
    linha = lambda l: "   ".join(c.ljust(w) for c, w in zip(l, larg)).rstrip() + "\n"  # noqa: E731
    return [(linha(celulas[0]), ("tabela", "forte_mono")), ("─" * (sum(larg) + 3 * (n - 1)) + "\n", ("tabela", "apagado")),
            *((linha(l), ("tabela",)) for l in celulas[1:])]


def formatar(original: str) -> list[tuple[str, tuple]]:
    """Markdown simples -> [(texto, estilos)]."""
    saida, codigo, tabela = [], False, []
    for l in (original or "").replace("\r\n", "\n").split("\n"):
        if not codigo and re.match(r"\s*\|.*\|\s*$", l):
            tabela.append(l)
            continue
        if tabela:
            saida += _tabela(tabela)
            tabela = []
        if re.match(r"\s*(```|~~~)", l):
            codigo = not codigo
            continue
        if codigo:
            saida.append((l + "\n", ("codigo",)))
            continue
        if m := re.match(r"\s*(#{1,6})\s+(.*?)\s*#*$", l):
            saida += _na_linha(m[2], "t1" if len(m[1]) == 1 else "t2" if len(m[1]) == 2 else "t3")
        elif re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", l):
            saida.append(("─" * 30, ("apagado",)))
        elif m := re.match(r"(\s*)[-*+]\s+(\[[ xX]\]\s+)?(.*)", l):
            marca = "•" if not m[2] else "☐" if m[2][1] == " " else "☑"
            saida.append(("    " * min(3, len(m[1].expandtabs(4)) // 2) + marca + "  ", ("item",)))
            saida += _na_linha(m[3], "item")
        elif m := re.match(r"(\s*\d+[.)]\s+)(.*)", l):
            saida.append((m[1], ("item", "forte")))
            saida += _na_linha(m[2], "item")
        elif m := re.match(r"\s*>\s?(.*)", l):
            saida += _na_linha(m[1], "citacao")
        else:
            saida += _na_linha(l, "corpo")
        saida.append(("\n", ("corpo",)))
    return saida + _tabela(tabela)


class Mapa:
    """Acha na tela o pedaço que está sendo falado, mesmo com a pontuação e os símbolos diferentes."""

    def __init__(self, texto: str, dobro: bool) -> None:
        self.letras, self.onde = [], []
        i = 0
        for ch in texto:
            for s in simples(ch):
                if s.isalnum():
                    self.letras.append(s)
                    self.onde.append(i)
            i += 2 if dobro and ord(ch) > 0xFFFF else 1   # o Tk conta um emoji como duas letras
        self.letras = "".join(self.letras)

    def achar(self, pedaco: str, desde: int = 0) -> tuple[int, int, int] | None:
        """(início, fim) na tela e o ponto de onde continuar procurando."""
        p = "".join(ch for ch in simples(pedaco) if ch.isalnum())
        for pulo in (0, 12, 30, 60):    # o começo pode ter sido acrescentado ("Codex terminou.")
            alvo = p[pulo:pulo + 24]
            if len(alvo) < min(8, len(p)) or not alvo:
                break
            a = self.letras.find(alvo, desde)
            if a < 0 and desde:
                a = self.letras.find(alvo)
            if a >= 0:
                cauda = p[-16:]
                b = self.letras.find(cauda, a, a + len(p) * 2 + 40)
                b = b + len(cauda) if b >= 0 else min(len(self.letras), a + len(p) - pulo)
                return self.onde[a], self.onde[b - 1] + 1, a
        return None


class JanelaTexto(visual.Janela):
    NOME, TITULO, TAMANHO, MINIMO = "texto", "Texto da resposta", (940, 700), (560, 420)
    LETRA_MIN, LETRA_MAX = 12, 32
    LADO = 12   # margem do rodapé

    def __init__(self, telas) -> None:
        self.msg, self._pintado, self._mapa, self._desde, self._trecho = None, None, None, 0, None
        super().__init__(telas)

    def receber(self, msg=None) -> None:
        if msg is not None and (self.msg is None or msg.id != self.msg.id):
            self.msg, self._trecho = msg, None
            self.remontar()

    # ------------------------------------------------------------------ tela
    def montar(self) -> None:
        c, m, cfg = self.c, self.msg, self.caixa.cfg
        self.attributes("-topmost", bool(cfg["texto_topo"]))
        topo = tk.Frame(self, bg=c["fundo"], padx=18, pady=10)
        topo.pack(fill="x")
        titulo = f"{m.nome_app}: {m.titulo}" if m else ""
        self.title(titulo or self.TITULO)
        rot = tk.Label(topo, text=titulo, font=(visual.FORTE, 16), fg=c["texto"], bg=c["fundo"], anchor="w", justify="left")
        rot.pack(fill="x")
        visual.quebrar(rot, self.larg - 44)
        self.lbl_info = tk.Label(topo, font=(visual.FAMILIA, 12), fg=c["dica"], bg=c["fundo"], anchor="w")
        self.lbl_info.pack(fill="x", pady=(2, 0))
        self._montar_rodape()   # antes do texto: numa janela baixa, quem encolhe é o texto
        self._montar_texto()
        self._selecionou()
        self.atualizar()
        self.txt.focus_set()

    def _montar_rodape(self) -> None:
        """A barra de tempo e, embaixo dela, todos os controles numa linha só."""
        c, cfg = self.c, self.caixa.cfg
        rod = tk.Frame(self, bg=c["fundo"], padx=self.LADO, pady=8)
        rod.pack(side="bottom", fill="x")
        linha = tk.Frame(rod, bg=c["fundo"])
        linha.pack(fill="x", pady=(0, 6))
        n = visual.SALTO
        self.bts_salto = (
            Botao(linha, str(n), lambda: self._saltar(visual.SALTO), "avancar", c=c, tamanho=12, icone_no_fim=True, dica=f"Avançar {n} segundos"),
            Botao(linha, str(n), lambda: self._saltar(-visual.SALTO), "voltar", c=c, tamanho=12, dica=f"Voltar {n} segundos"))
        for b in self.bts_salto:
            b.pack(side="right", padx=(8, 0))
        self.barra = tk.Canvas(linha, height=self.bts_salto[0].h, bg=c["fundo"], highlightthickness=0, bd=0, cursor="hand2")
        self.barra.pack(side="left", fill="x", expand=True)
        self.barra.bind("<Button-1>", self._pular)

        f = self.controles = Fluxo(rod, espaco=4)
        f.pack(fill="x")

        def so_icone(nome: str, acao, dica: str, antes: int = 0, **k) -> Botao:
            return f.por(Botao(f, icone_=nome, cmd=acao, c=c, tamanho=12, dica=dica, **k), antes)
        self.bt_play = so_icone("play", self._play, "Ouvir tudo", tipo="principal")
        self.bt_parar = so_icone("parar", self.caixa.encerrar, "Parar")
        self.bt_trecho = f.por(Botao(f, "Ouvir daqui", self._ouvir_trecho, "voz", c=c, tamanho=12, reserva="Ouvir seleção",
                                     dica=self._dica_trecho))
        self.bt_voz = f.por(Escolha(f, self._vozes(), self._voz_atual(), self._mudou_voz, c, "Trocar a voz", 12, 16, curto=True), 6)
        self._larg_trecho, self._cabe_em = self.bt_trecho.w, None
        self.vel = f.por(visual.Velocidade(f, cfg["velocidade"], self._velocidade, c))
        so_icone("letra_menos", lambda: self._letra(-1), "Letra menor", 6)
        so_icone("letra_mais", lambda: self._letra(1), "Letra maior")
        self.bt_copiar = so_icone("copiar", self._copiar, "Copiar tudo", 6)
        so_icone("editar", lambda: self.telas.abrir_no_editor(self.msg), "Abrir no editor de texto")
        so_icone("abrir", self._ir, "Ir para a conversa")
        self.bt_fixar = so_icone("fixar", self._fixar, "Manter esta janela por cima das outras", ligado=bool(cfg["texto_topo"]))

    def _montar_texto(self) -> None:
        c, m = self.c, self.msg
        area = tk.Frame(self, bg=c["linha"])
        area.pack(fill="both", expand=True)
        dentro = tk.Frame(area, bg=c["cartao"])
        dentro.pack(fill="both", expand=True, pady=1)
        t = self.txt = tk.Text(dentro, wrap="word", bg=c["cartao"], fg=c["texto"], relief="flat", bd=0, padx=22, pady=16,
                               insertbackground=c["realce"], insertwidth=3, selectbackground=c["selecionado"],
                               selectforeground=c["sobre_selecionado"], inactiveselectbackground=c["selecionado"],
                               highlightthickness=0, width=10, height=5, undo=False)
        rol = visual.Barra(dentro, t.yview, c, 16)
        rol.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        t.configure(yscrollcommand=rol.set)
        self._estilos()
        texto = ""
        for pedaco, tags in formatar((m.original or m.texto) if m else ""):
            t.insert("end", pedaco, tags)
            texto += pedaco
        t.mark_set("insert", "1.0")
        t.insert("end", "🙂")            # como este Tk conta um emoji?
        dobro = t.count("end-1c linestart", "end-1c", "chars")
        t.delete("end-1c linestart", "end-1c")
        dobro = dobro[0] if isinstance(dobro, tuple) else dobro
        self._mapa, self._desde, self._pintado = Mapa(texto, dobro == 2), 0, None
        t.bind("<Key>", self._tecla)
        t.bind("<<PasteSelection>>", lambda e: "break")
        t.bind("<<Selection>>", lambda e: self._selecionou())
        t.bind("<Button-3>", self._menu)
        t.bind("<Control-MouseWheel>", lambda e: (self._letra(1 if e.delta > 0 else -1), "break")[1])

    def _estilos(self) -> None:
        t, c = self.txt, self.c
        n = min(self.LETRA_MAX, max(self.LETRA_MIN, int(self.caixa.cfg["texto_letra"])))
        F, S, M = visual.FAMILIA, visual.FORTE, visual.MONO
        t.configure(font=(F, n), spacing1=2, spacing2=round(n * 0.25), spacing3=round(n * 0.25))
        recuo = tkfont.Font(self, family=F, size=n).measure("•  ")
        for tag, k in {"corpo": {}, "t1": dict(font=(S, round(n * 1.5)), spacing1=n, spacing3=n // 2),
                       "t2": dict(font=(S, round(n * 1.3)), spacing1=n, spacing3=n // 2),
                       "t3": dict(font=(S, round(n * 1.12)), spacing1=n // 2), "item": dict(lmargin2=recuo),
                       "citacao": dict(lmargin1=recuo, lmargin2=recuo, foreground=c["dica"]),
                       "codigo": dict(font=(M, max(12, n - 1)), background=c["ativo"], lmargin1=recuo, lmargin2=recuo),
                       "tabela": dict(font=(M, max(12, n - 1))), "forte_mono": dict(font=(M, max(12, n - 1), "bold")),
                       "forte": dict(font=(S, n)), "mono": dict(font=(M, max(12, n - 1)), background=c["ativo"]),
                       "italico": dict(font=(F, n, "italic")), "link": dict(foreground=c["realce"], underline=True),
                       "apagado": dict(foreground=c["trilho"]), "lendo": dict(background=visual.misturar(c["cartao"], c["destaque"], 0.28))}.items():
            t.tag_configure(tag, **k)
        t.tag_raise("lendo")
        t.tag_raise("sel")

    # ------------------------------------------------------------------ acompanhar a leitura
    def _daqui(self) -> bool:
        """O que está tocando é desta janela?"""
        a = self.caixa.atual
        return bool(a and self.msg and (a.id == self.msg.id or a.id == self._trecho))

    def atualizar(self) -> None:
        m, cfg = self.msg, self.caixa.cfg
        if m is None:
            return
        viva = self.caixa.achar(m.id)
        if viva is not None:
            self.msg = m = viva
        toca = self._daqui()
        trecho = toca and self.caixa.atual.id == self._trecho
        pausado = self.tocador.pausado
        if toca:
            self.bt_play.mudar(dica="Continuar" if pausado else "Pausar", icone="play" if pausado else "pausa")
        else:
            self.bt_play.mudar(dica=f"Continuar de {tempo(m.pos)}" if m.pos > 1 else "Ouvir tudo", icone="play")
        self.bt_parar.mudar(vale=toca)
        for b in self.bts_salto:   # ficam no lugar mesmo sem leitura: sumindo, o próximo clique cairia na barra
            b.mudar(vale=toca)
        self.vel.definir(cfg["velocidade"])
        self._caber()
        if self._voz_vista != cfg[self._campo_voz()]:
            self.bt_voz.definir(self._voz_atual())
        pos, total = (self.tocador.pos, self.tocador.total) if toca else (m.pos, m.total)
        estado = ("Preparando a voz…" if self.tocador.preparando else "Pausado" if pausado else "Lendo o trecho" if trecho else "Lendo") if toca \
            else {"nova": "Ainda não ouvida", "parada": f"Parou em {tempo(m.pos)}", "ouvida": "Ouvida"}.get(m.estado, "")
        foto = (estado, int(pos), int(total), self.barra.winfo_width())
        if foto != getattr(self, "_foto", None) or not self.barra.find_all():
            self._foto = foto
            import time as _t
            self.lbl_info.configure(text="  ·  ".join(p for p in (estado, quando(m.criado, _t.time()), m.projeto or "") if p))
            self._desenhar_barra(pos, total)
        self._destacar(toca)

    def _desenhar_barra(self, pos: float, total: float) -> None:
        b, c = self.barra, self.c
        b.delete("all")
        W, H = b.winfo_width(), b.winfo_height()
        fim = W - round(120 * self.escala)
        y, r = H // 2, round(7 * self.escala)
        x = r + (fim - 2 * r) * min(1.0, pos / total if total else 0)
        b.create_line(r, y, fim - r, y, fill=c["trilho"], width=round(5 * self.escala), capstyle="round")
        if pos > 0:
            b.create_line(r, y, x, y, fill=c["realce"], width=round(5 * self.escala), capstyle="round")
        b.create_oval(x - r, y - r, x + r, y + r, fill=c["texto"], width=0)
        b.create_text(W - 4, y, text=f"{tempo(pos)} / {tempo(total)}", font=(visual.FAMILIA, 12), fill=c["dica"], anchor="e")
        self._trilho = (r, fim - r)

    def _saltar(self, segundos: float) -> None:
        if self._daqui():
            self.caixa.saltar(self.caixa.atual.id, segundos)

    def _pular(self, e) -> None:
        a, b = getattr(self, "_trilho", (0, 1))
        f = max(0.0, min(1.0, (e.x - a) / max(1, b - a)))
        if self._daqui():
            self.caixa.ir_para(self.caixa.atual.id, f * self.tocador.total)
        elif self.msg:
            self.msg = self.telas.ouvir(self.msg, f * self.msg.total)

    def _destacar(self, toca: bool) -> None:
        t = self.txt
        if not toca or self.tocador.preparando or not self.caixa.cfg["texto_acompanhar"]:
            if self._pintado is not None and not toca:
                t.tag_remove("lendo", "1.0", "end")
                self._pintado = None
            return
        pedacos, i = self.tocador.pedaco_atual(self.caixa.atual.id)
        if not pedacos or (self.caixa.atual.id, i) == self._pintado or i >= len(pedacos):
            return
        if self._pintado is None or self._pintado[0] != self.caixa.atual.id or i < self._pintado[1]:
            self._desde = self._comeco_do_trecho if self.caixa.atual.id == self._trecho else 0
        self._pintado = (self.caixa.atual.id, i)
        achado = self._mapa.achar(pedacos[i], self._desde)
        t.tag_remove("lendo", "1.0", "end")
        if achado:
            a, b, self._desde = achado
            t.tag_add("lendo", f"1.0+{a}c", f"1.0+{b}c")
            if not t.tag_ranges("sel") or self.caixa.atual.id == self._trecho:   # não puxa a tela de quem está selecionando
                t.see(f"1.0+{b}c")
                t.see(f"1.0+{a}c")

    # ------------------------------------------------------------------ ações
    def _play(self) -> None:
        if self._daqui():
            self.caixa.play(self.caixa.atual.id)
        elif self.msg:
            self.msg = self.telas.ouvir(self.msg)

    def _selecao(self) -> str:
        return self.txt.get("sel.first", "sel.last") if self.txt.tag_ranges("sel") else ""

    def _selecionou(self) -> None:
        texto = "Ouvir seleção" if self._selecao().strip() else "Ouvir daqui"
        self.bt_trecho.mudar(texto="" if self._so_icone else texto, dica=self._dica_trecho if not self._so_icone else texto)

    _so_icone, _dica_trecho = False, "Clique num ponto do texto, ou selecione um trecho, e ouça a partir dele"

    def _caber(self) -> None:
        """Numa janela estreita o botão com texto fica só com o ícone, para os controles não passarem de uma linha."""
        larg = self.controles.winfo_width() if self.winfo_ismapped() else self.larg - 2 * self.LADO
        if (larg, self.bt_voz.w) != self._cabe_em:
            self._cabe_em = larg, self.bt_voz.w
            self._so_icone = self.controles.total() - self.bt_trecho.w + self._larg_trecho > larg
            self._selecionou()

    def _ouvir_trecho(self) -> None:
        self._ouvir_selecao() if self._selecao().strip() else self._ouvir_daqui()

    def _ouvir_selecao(self) -> None:
        if self._selecao().strip():
            self._ler("sel.first", "sel.last")

    def _ouvir_daqui(self, onde: str = "insert") -> None:
        self._ler(f"{onde} wordstart" if self.txt.get(onde).isalnum() else onde, "end-1c")

    def _ler(self, a: str, b: str) -> None:
        bruto = self.txt.get(a, b)
        n = self.txt.count("1.0", a, "chars")
        n = (n[0] if isinstance(n, tuple) else n) or 0
        self._comeco_do_trecho = next((i for i, o in enumerate(self._mapa.onde) if o >= n), 0)
        m = self.caixa.ler_trecho(self.msg, limpar_para_fala(bruto), bruto)
        if m:
            self._trecho = m.id

    def _copiar(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self.msg.original or self.msg.texto)
        self.bt_copiar.mudar(icone="certo", ligado=True)
        self.after(1500, lambda: self.bt_copiar.winfo_exists() and self.bt_copiar.mudar(icone="copiar", ligado=False))

    def _ir(self) -> None:
        if self.telas.balao:
            self.telas.balao._abrir(self.msg)

    def _fixar(self) -> None:
        novo = not self.caixa.cfg["texto_topo"]
        fala.salvar_config(texto_topo=novo)
        self.caixa.executar("sinal")
        self.attributes("-topmost", novo)
        self.bt_fixar.mudar(ligado=novo)

    def _letra(self, d: int) -> None:
        n = min(self.LETRA_MAX, max(self.LETRA_MIN, int(self.caixa.cfg["texto_letra"]) + d))
        fala.salvar_config(texto_letra=n)
        self.caixa.executar("sinal")
        self._estilos()

    def _velocidade(self, v: float) -> None:
        fala.salvar_config(velocidade=v)
        self.caixa.executar("sinal")

    def _campo_voz(self) -> str:
        return "voz" if self.msg is None else campo_da_voz(self.msg)

    def _voz_atual(self) -> str:
        self._voz_vista = self.caixa.cfg[self._campo_voz()]
        return self._voz_vista if self._voz_vista == "igual" else vozes.no_catalogo(self._voz_vista)

    def _vozes(self) -> list:
        if self._campo_voz() == "voz_avisos":   # aviso particular: só vozes que não usam a internet
            return [(v, f"{n} · {d}") for v, n, d in vozes.catalogo() if not v.startswith("edge:")]
        lista = [(v, f"{n} · {d}") for v, n, d in vozes.catalogo()]
        return lista if self._campo_voz() == "voz" else [("igual", "Igual ao Claude · a mesma voz"), None, *lista]

    def _mudou_voz(self, voz: str) -> None:
        fala.salvar_config(**{self._campo_voz(): voz})
        self.caixa.executar("sinal")

    # ------------------------------------------------------------------ teclado e menu
    def _tecla(self, e):
        """O texto é só para ler: anda, seleciona e copia, mas não muda."""
        ctrl = bool(e.state & 0x4)
        if e.keysym == "Escape":
            return None
        if ctrl and e.keysym.lower() == "a":
            self.txt.tag_add("sel", "1.0", "end-1c")
            return "break"
        if ctrl and e.keysym in ("plus", "equal", "KP_Add", "minus", "KP_Subtract"):
            self._letra(1 if e.keysym in ("plus", "equal", "KP_Add") else -1)
            return "break"
        if e.keysym == "space":
            self._play()
            return "break"
        if e.keysym == "Return":
            self._ouvir_trecho()
            return "break"
        if e.keysym == "Tab" and not ctrl:
            e.widget.tk_focusNext().focus_set()
            return "break"
        if e.keysym in ("Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next") or (ctrl and e.keysym.lower() in ("c", "insert")):
            return None
        return "break"

    _aberto = None

    def _menu(self, e) -> None:
        c, onde = self.c, f"@{e.x},{e.y}"
        if self._aberto:
            self._aberto.destroy()
        self._aberto = m = tk.Menu(self, tearoff=False, font=(visual.FAMILIA, 13), bg=c["cartao"], fg=c["texto"], bd=0,
                    activebackground=c["selecionado"], activeforeground=c["sobre_selecionado"], disabledforeground=c["trilho"])
        tem = "normal" if self._selecao().strip() else "disabled"
        m.add_command(label="Ouvir a seleção", command=self._ouvir_selecao, state=tem)
        m.add_command(label="Ouvir daqui em diante", command=lambda: self._ouvir_daqui(onde))
        m.add_separator()
        m.add_command(label="Copiar a seleção", command=lambda: self.txt.event_generate("<<Copy>>"), state=tem)
        m.add_command(label="Selecionar tudo", command=lambda: self.txt.tag_add("sel", "1.0", "end-1c"))
        m.tk_popup(e.x_root, e.y_root)
        m.grab_release()

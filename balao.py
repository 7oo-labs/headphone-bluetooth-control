"""Painel de mensagens: um só, perto do relógio, com uma linha para cada mensagem que chegou.

Tem quatro aparências (completa, reduzida, básica e texto), rola quando não cabe e traz o controle de velocidade.
Em cima fica o sinal: verde fala ao chegar, amarelo espera o play, vermelho não fala.

Com o app do fone aberto, ele fica pronto e escondido (abre mais rápido e não mexe no foco). Sem o app, é aberto
pelo fala.py quando chega alguma coisa e fecha sozinho quando a lista esvazia. Junta tudo num
programa só: a lista (mensagens.py), o som (tocador.py), o vigia do microfone (som_em_uso.py) e as janelas
(telas.py: configurações, mensagens e texto da resposta).
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from dataclasses import asdict

import fala
import janela_sem_foco as jsf
import visual
from mensagens import voz_de
from visual import caixa_redonda, tempo, vezes

MARGEM = 12
MOTIVOS = {"microfone": "Microfone em uso: esperando o seu play",
           "som": "Outro som tocando: esperando o seu play",
           "ditado": "Você está ditando: leio depois",
           "fone": "Sem fone: esperando o seu play"}
# largura, altura do topo, do aviso, de cada linha e do rodapé (em pixels, a 100%)
ESTILOS = {"completa": (460, 52, 30, 78, 50), "reduzida": (428, 48, 30, 46, 46), "texto": (568, 40, 28, 60, 40),
           "basica": (480, 0, 0, 66, 0)}


class Balao:
    def __init__(self, raiz, caixa, tocador, telas=None) -> None:
        import tkinter as tk
        from tkinter import font as tkfont
        self.tk, self._tkfont = tk, tkfont
        self.raiz, self.caixa, self.tocador, self.telas = raiz, caixa, tocador, telas
        self.encolhido = False
        self.fechado = True              # a pessoa ainda não precisa ver nada
        self._ids: list[str] = []
        self.rolagem = self.alvo = 0.0   # em pixels; o alvo é para onde a lista está indo
        self.aviso, self._aviso_ate = "", 0.0
        self.mexeu_em = time.time()
        self._assinatura = None
        self._botoes: list[tuple] = []   # (x0, y0, x1, y1, ação, chave)
        self._corte = None               # parte da tela onde os cliques das linhas valem
        self._dicas: dict = {}
        self._tempos: dict = {}
        self._mouse_em = None
        self._mouse_desde = self._mouse_andou = 0.0
        self._arrasto = None
        self._escala = 0.0
        self._visto = 0                  # altura da lista na tela
        self._abrindo = self._animando = False
        self._letras = ""

        def criar():
            j = tk.Toplevel(raiz)
            j.withdraw()
            j.overrideredirect(True)
            self.tela = tk.Canvas(j, highlightthickness=0, bd=0)
            self.tela.pack(fill="both", expand=True, padx=1, pady=1)
            return j
        self.sf = jsf.SemFoco(criar)
        self.janela = self.sf.janela
        t = self.tela
        t.bind("<ButtonPress-1>", self._apertou)
        t.bind("<B1-Motion>", self._arrastou)
        t.bind("<ButtonRelease-1>", self._soltou)
        t.bind("<Motion>", self._moveu)
        t.bind("<Leave>", lambda e: self._passar_por(None))
        t.bind("<MouseWheel>", self._rolou)

    # ------------------------------------------------------------------ quando aparece e quando some
    @property
    def estilo(self) -> str:
        e = self.caixa.cfg.get("aparencia")
        return e if e in ESTILOS else "completa"

    def _medidas(self) -> tuple[int, ...]:
        return tuple(self._p(v) for v in ESTILOS[self.estilo])

    def _alcance(self) -> float:
        """Até onde a lista pode rolar."""
        return max(0, len(self.caixa.msgs) * self._medidas()[3] - self._linhas() * self._medidas()[3])

    def _linhas(self) -> int:
        try:
            n = int(self.caixa.cfg["linhas"])
        except (TypeError, ValueError):
            n = 4
        return max(2, min(n, 10))

    def atualizar(self) -> None:
        c, agora = self.caixa, time.time()
        self._acompanhar_saidas()
        if c.mostrar:
            c.mostrar = False
            self.fechado = self.encolhido = False
            self.mexeu_em = agora
            if self._escala:
                h, visto = self._medidas()[3], self._linhas() * self._medidas()[3]
                if c.atual in c.msgs:  # mexe na lista só o necessário para a linha que está sendo lida aparecer
                    y = c.msgs.index(c.atual) * h
                    self._rolar_para(max(y + h - visto, min(self.alvo, y)))
                else:
                    self._rolar_para(self._alcance())  # a mais nova aparece
        if self.aviso and agora > self._aviso_ate:
            self.aviso = ""
        if self._mouse_em is not None and not self._mouse_dentro():
            self._passar_por(None)  # o Windows nem sempre avisa quando o mouse sai de uma janela sem foco
        if self._arrasto:  # no meio de um clique nada muda de lugar
            if jsf.botao_do_mouse_apertado() or agora - self._arrasto["quando"] < 1.5:
                return
            self._arrasto = None  # o aviso de "soltou" se perdeu
        lendo = c.atual is not None and c.atual.tipo != "info"
        ocupado = lendo and not self.tocador.pausado
        parado = agora - max(self.mexeu_em, c.mudou_em)
        encolher, sumir = c.cfg["encolher_seg"], c.cfg["sumir_seg"]
        if not self.fechado and not ocupado and self._mouse_em is None and not self.aviso:
            if c.sinal == "vermelho" and not lendo:
                self.fechado = agora - self.mexeu_em > max(3, sumir)  # no vermelho ele só aparece se a pessoa pedir
            elif c.novas or lendo:
                self.encolhido = self.encolhido or (encolher >= 0 and parado > encolher)
            elif sumir >= 0 and parado > sumir:
                self.fechado = True
        if self.fechado or jsf.tela_cheia():
            if self.sf.visivel:
                self.sf.esconder()
                self._assinatura = None
            return
        assinatura = self._foto()
        if assinatura != self._assinatura:
            self._assinatura = assinatura
            self._desenhar()
        elif ocupado:
            self._andar_tempo()

    def _acompanhar_saidas(self) -> None:
        """Saiu uma linha de cima da parte visível: a lista desce junto, para o que a pessoa vê não sair do lugar."""
        ids = [m.id for m in self.caixa.msgs]
        if ids != self._ids and self._escala:
            h = self._medidas()[3]
            sairam = len(set(self._ids[:round(self.alvo / h)]).difference(ids)) * h
            self.alvo, self.rolagem = max(0.0, self.alvo - sairam), max(0.0, self.rolagem - sairam)
        self._ids = ids

    def _mouse_dentro(self) -> bool:
        x, y = self.janela.winfo_pointerxy()
        r = jsf.wt.RECT()
        jsf.u32.GetWindowRect(self.sf.hwnd, ctypes.byref(r))
        return r.left <= x < r.right and r.top <= y < r.bottom

    def segurar(self) -> bool:
        """O mouse está mexendo no painel? Então nenhuma linha some agora, para o clique não cair na de baixo."""
        return self.sf.visivel and time.time() - self._mouse_andou < 6 and self._mouse_dentro()

    def _com_dica(self) -> bool:
        return self._mouse_em in self._dicas and time.time() - self._mouse_desde > 0.4

    def _foto(self) -> tuple:
        c = self.caixa
        g = c.cfg
        return (self.encolhido, c.sinal, c.motivo, c.atual and c.atual.id, self.tocador.pausado,
                self.tocador.preparando, round(self.rolagem), self.aviso, self._mouse_em, self._com_dica(), self._lugar_base(),
                self.estilo, g["tema"], g["destaque"], g["tamanho"], self._linhas(), g["velocidade"], g["sequencia"],
                tuple((m.id, m.estado, m.titulo, m.erro, m.sozinha, int(m.pos), int(m.total)) for m in c.msgs))

    def _lugar_base(self) -> tuple:
        cfg = self.caixa.cfg
        xy = cfg.get("balao_xy") if cfg["balao_lugar"] == "livre" else None
        return (cfg["balao_lugar"], *(xy or (0, 0)))

    def avisar(self, texto: str, segundos: float = 7.0) -> None:
        self.aviso, self._aviso_ate = texto, time.time() + segundos
        self.fechado = False

    # ------------------------------------------------------------------ desenho: as peças
    def _fontes(self, escala: float) -> None:
        if escala == self._escala:
            return
        if self._escala:   # mudou o tamanho: a lista continua no mesmo ponto
            self.rolagem = self.alvo = self.rolagem * escala / self._escala
        self._escala = escala
        F = self._tkfont.Font
        tam = lambda px: -round(px * escala)  # noqa: E731
        self.f_texto = F(family=visual.FAMILIA, size=tam(16))           # 12pt
        self.f_forte = F(family=visual.FORTE, size=tam(17))             # 13pt
        self.f_mono = F(family=visual.MONO, size=tam(16))
        familia = visual.familia_icones(self.raiz) or visual.FAMILIA
        self.f_icone, self.f_icone_p = F(family=familia, size=tam(19)), F(family=familia, size=tam(16))

    def _desenhar(self) -> None:
        base = self._lugar_base()
        *_, escala = jsf.area_util(base[1], base[2])
        try:
            tamanho = min(2.0, max(1.0, float(self.caixa.cfg["tamanho"])))
        except (TypeError, ValueError):
            tamanho = 1.0
        self._fontes(escala * tamanho)
        c = self.c = visual.cores(self.caixa.cfg)
        if self.estilo == "texto" and self.caixa.cfg["tema"] == "escuro":
            c.update(cartao="#0C0C0C", ativo="#1B1B1B", passar="#262626", linha="#2E2E2E", texto="#DADADA", dica="#A8A8A8")
        self.fundo = c["cartao"]
        t = self.tela
        t.configure(bg=self.fundo)
        self.janela.configure(bg=c["linha"])
        t.delete("all")
        self._botoes, self._tempos, self._dicas, self._corte = [], {}, {}, None
        if self.encolhido:
            larg, alt = self._desenhar_pilula()
        elif self.estilo == "basica":
            larg, alt = self._desenhar_basica()
        else:
            larg, alt = self._desenhar_lista()
        if self._com_dica() and self.estilo != "basica" and not self.encolhido:
            self._desenhar_dica(larg, alt)
        x, y = self._onde(larg + 2, alt + 2)
        self.sf.mostrar(x, y, larg + 2, alt + 2)
        n = len(self.caixa.novas)
        self.sf.nome(f"Mensagens: {n} esperando" if n else "Mensagens")

    def _onde(self, larg: int, alt: int) -> tuple[int, int]:
        lugar, bx, by = self._lugar_base()
        x0, y0, x1, y1, e = jsf.area_util(bx, by)
        m = round(MARGEM * e)
        if lugar == "livre":
            x, y = bx, by
            if y > (y0 + y1) / 2:     # na metade de baixo da tela ele cresce para cima
                y -= alt
        else:
            x = x0 + m if lugar.startswith("esquerda") else x1 - larg - m
            y = y0 + m if lugar.endswith("cima") else y1 - alt - m
        return round(max(x0, min(x, x1 - larg))), round(max(y0, min(y, y1 - alt)))

    def _p(self, v: float) -> int:
        return round(v * self._escala)

    def _botao(self, x0, y0, x1, y1, acao, chave, dica: str = "") -> bool:
        """Registra uma área clicável; devolve True se o mouse está em cima."""
        if self._corte:   # a parte da linha que está escondida atrás do topo ou do rodapé não recebe clique
            y0, y1 = max(y0, self._corte[0]), min(y1, self._corte[1])
        if y1 <= y0:
            return False
        self._botoes.append((x0, y0, x1, y1, acao, chave))
        if dica:
            self._dicas[chave] = (dica, x0, y0, x1, y1)
        return self._mouse_em == chave

    def _icone(self, x0, y0, x1, y1, nome: str, acao, chave, dica: str, ligado: bool = False, pequeno: bool = False,
               cor: str = "") -> None:
        """Botão só com o desenho; o nome aparece ao passar o mouse."""
        em = self._botao(x0, y0, x1, y1, acao, chave, dica)
        cx, cy, r = (x0 + x1) / 2, (y0 + y1) / 2, min(x1 - x0, y1 - y0) / 2 - self._p(2)
        base = self.c["selecionado"] if ligado else (self.c["passar"] if em else "")
        if base:
            caixa_redonda(self.tela, cx - r, cy - r, cx + r, cy + r, self._p(8), base, self.fundo)
        letra = self.c["sobre_selecionado"] if ligado else cor or (self.c["realce"] if em else self.c["texto"])
        self.tela.create_text(cx, cy, text=visual.icone(self.raiz, nome), font=self.f_icone_p if pequeno else self.f_icone, fill=letra)

    def _rotulo(self, x0, y0, h, texto: str, acao, chave, icone: str = "", ligado: bool = False, forte: bool = False,
                dica: str = "", medir: bool = False) -> int:
        """Botão com texto (e desenho). Devolve onde ele termina."""
        p, t, c = self._p, self.tela, self.c
        li = self.f_icone_p.measure(visual.icone(self.raiz, icone)) + p(7) if icone else 0
        x1 = x0 + li + self.f_texto.measure(texto) + p(22)
        if medir:
            return x1
        em = self._botao(x0, y0, x1, y0 + h, acao, chave, dica)
        if forte:
            cor, letra = c["destaque_claro"] if em else c["destaque"], c["sobre_destaque"]
        elif ligado:
            cor, letra = c["selecionado"], c["sobre_selecionado"]
        else:
            cor, letra = c["passar"] if em else c["ativo"], c["texto"]
        caixa_redonda(t, x0, y0, x1, y0 + h, p(9), cor, self.fundo)
        if icone:
            t.create_text(x0 + p(11), y0 + h / 2, text=visual.icone(self.raiz, icone), font=self.f_icone_p, fill=letra, anchor="w")
        t.create_text(x0 + p(11) + li, y0 + h / 2, text=texto, font=self.f_texto, fill=letra, anchor="w")
        return x1

    def _cortar(self, texto: str, fonte, larg: int) -> str:
        texto = texto.replace("\n", " ")
        if fonte.measure(texto) <= larg:
            return texto
        a, b = 0, len(texto)
        while a < b:
            m = (a + b + 1) // 2
            if fonte.measure(texto[:m].rstrip() + "…") <= larg:
                a = m
            else:
                b = m - 1
        return texto[:a].rstrip() + "…"

    def _bola_play(self, cx, cy, r, m, cheio: bool, em: bool) -> None:
        t, c = self.tela, self.c
        tocando = m is self.caixa.atual and not self.tocador.pausado
        t.create_oval(cx - r, cy - r, cx + r, cy + r, width=0 if cheio else self._p(2), outline=c["dica"],
                      fill=(c["destaque_claro"] if em else c["destaque"]) if cheio else (c["passar"] if em else self.fundo))
        t.create_text(cx + (0 if tocando else self._p(1)), cy, text=visual.icone(self.raiz, "pausa" if tocando else "play"),
                      font=self.f_icone, fill=c["sobre_destaque"] if cheio else c["texto"])

    def _desenhar_dica(self, larg: int, alt: int) -> None:
        texto, x0, y0, x1, y1 = self._dicas[self._mouse_em]
        t, p, c = self.tela, self._p, self.c
        w, h = self.f_texto.measure(texto) + p(18), p(28)
        x = max(p(4), min((x0 + x1) / 2 - w / 2, larg - w - p(4)))
        y = y1 + p(2) if y1 + h + p(4) <= alt else y0 - h - p(2)
        caixa_redonda(t, x, y, x + w, y + h, p(6), c["texto"], self.fundo)
        t.create_text(x + w / 2, y + h / 2, text=texto, font=self.f_texto, fill=c["fundo"])

    # ------------------------------------------------------------------ desenho: encolhido
    def _desenhar_pilula(self) -> tuple[int, int]:
        t, p, c, cor = self.tela, self._p, self.caixa, self.c
        m = c.atual if c.atual is not None and c.atual.tipo != "info" else None
        pausado = self.tocador.pausado
        texto = f"{len(c.novas)} esperando" if m is None else ("Pausado" if pausado else "Lendo")
        w, h = p(16 + 14 + 10) + self.f_forte.measure(texto) + p(14 + 40 + 8), p(48)
        r = p(7)
        t.create_oval(p(23) - r, h // 2 - r, p(23) + r, h // 2 + r, fill=cor[c.sinal_agora], width=0)
        t.create_text(p(40), h // 2, text=texto, font=self.f_forte, fill=cor["texto"], anchor="w")
        self._botao(0, 0, w - p(50), h, self._crescer, "crescer")
        if m is None:
            em = self._botao(w - p(50), 0, w, h, lambda: self._mexer(lambda: c.executar("ouvir")), "ouvir")
        else:
            em = self._botao(w - p(50), 0, w, h, lambda: self._mexer(lambda: c.play(m.id)), "pausa")
        self._bola_play(w - p(28), h // 2, p(18), m, True, em)
        return w, h

    # ------------------------------------------------------------------ desenho: lista (completa, reduzida e texto)
    def _desenhar_lista(self) -> tuple[int, int]:
        c, p, t, cor = self.caixa, self._p, self.tela, self.c
        W, topo, alt_motivo, h, rodape = self._medidas()
        y0 = topo + (alt_motivo if c.motivo else 0)
        total = len(c.msgs)
        rola = total > self._linhas()
        self._visto = visto = (self._linhas() if rola else max(1, total)) * h
        self.alvo = max(0.0, min(self.alvo, self._alcance()))
        self.rolagem = max(0.0, min(self.rolagem, self._alcance()))
        util = W - (p(14) if rola else 0)
        # as linhas vêm primeiro; o topo e o rodapé cobrem o que sobrou delas
        self._corte = (y0, y0 + visto)
        for i, m in enumerate(c.msgs):
            y = y0 + i * h - round(self.rolagem)
            if y + h > y0 and y < y0 + visto:
                getattr(self, "_linha_" + self.estilo)(m, i, y, util, h)
        self._corte = None
        if not total:
            t.create_text(p(18), y0 + h // 2, text="Nenhuma mensagem agora.", fill=cor["dica"], anchor="w",
                          font=self.f_mono if self.estilo == "texto" else self.f_texto)
        t.create_rectangle(0, 0, W, y0, fill=self.fundo, width=0)
        y = y0 + visto
        aviso = self._cortar_em_linhas(self.aviso, W - p(32)) if self.aviso else []
        fim = y + rodape + (len(aviso) * p(24) + p(8) if aviso else 0)
        t.create_rectangle(0, y, W, fim + h, fill=self.fundo, width=0)
        if rola:
            self._barra_de_rolagem(W, y0, visto)
        (self._topo_texto if self.estilo == "texto" else self._topo)(W, topo)
        if c.motivo:
            t.create_text(p(18), topo + alt_motivo // 2 - p(2), text=self._cortar(MOTIVOS[c.motivo], self.f_texto, W - p(30)),
                          font=self.f_texto, fill=cor["amarelo"], anchor="w")
        for linha in (y0, y):
            t.create_line(0, linha, W, linha, fill=cor["linha"])
        (self._rodape_texto if self.estilo == "texto" else self._rodape)(W, y, rodape)
        for i, linha in enumerate(aviso):
            t.create_text(p(18), y + rodape + i * p(24), text=linha, font=self.f_texto, fill=cor["amarelo"], anchor="nw")
        return W, fim

    def _cortar_em_linhas(self, texto: str, larg: int) -> list[str]:
        linhas, atual = [], ""
        for palavra in texto.split():
            if atual and self.f_texto.measure(f"{atual} {palavra}") > larg:
                linhas.append(atual)
                atual = palavra
            else:
                atual = f"{atual} {palavra}".strip()
        return (linhas + [atual])[:4]

    def _barra_de_rolagem(self, W: int, y0: int, visto: int) -> None:
        p, t, c = self._p, self.tela, self.c
        todo = visto + self._alcance()
        tam = max(p(30), visto * visto / todo)
        y = y0 + (visto - tam) * (self.rolagem / max(1.0, self._alcance()))
        em = self._botao(W - p(16), y0, W, y0 + visto, ("barra", y0, visto, tam), "barra")
        t.create_line(W - p(8), y0 + p(4), W - p(8), y0 + visto - p(4), fill=c["linha"], width=p(2))
        caixa_redonda(t, W - p(11), y + p(3), W - p(4), y + tam - p(3), p(4), c["dica"] if em else c["trilho"], self.fundo)

    def _topo(self, W: int, h: int) -> None:
        t, p, c, cor = self.tela, self._p, self.caixa, self.c
        nome = fala.NOMES_SINAIS[c.sinal]
        fim = p(38) + self.f_forte.measure(nome) + p(14)
        em = self._botao(p(8), p(7), fim, h - p(7), self._trocar_sinal, "sinal", "Trocar entre Falar, Esperar e Silenciar")
        caixa_redonda(t, p(8), p(7), fim, h - p(7), p(9), cor["passar"] if em else cor["ativo"], self.fundo)
        r = p(7)
        t.create_oval(p(24) - r, h // 2 - r, p(24) + r, h // 2 + r, fill=cor[c.sinal_agora], width=0)
        t.create_text(p(38), h // 2, text=nome, font=self.f_forte, fill=cor["texto"], anchor="w")
        x = W - p(6)
        for nome, acao, dica in (("fechar", self._fechar, "Esconder o painel"), ("configuracoes", lambda: self._tela("configuracoes"), "Configurações"),
                                 ("mensagens", lambda: self._tela("mensagens"), "Todas as mensagens"),
                                 ("limpar", self._limpar, "Tirar as já ouvidas da lista")):
            self._icone(x - p(42), p(5), x, h - p(5), nome, acao, nome, dica, pequeno=nome == "fechar")
            x -= p(42)

    def _rodape(self, W: int, y: int, h: int) -> None:
        t, p, c, cor = self.tela, self._p, self.caixa, self.c
        a, b = y + p(6), y + h - p(6)
        medidas = {"lado": 40, "casa": 36} if self.estilo == "reduzida" else {}
        x = p(6)
        for x0, x1, chave, nova, dica in visual.pintar_velocidades(t, x, a, b, c.cfg["velocidade"], cor, self.fundo, self.f_texto, p,
                                                                   self._mouse_em, **medidas):
            passo = {"devagar": -0.1, "rapido": 0.1}.get(chave)   # a conta é no clique: dois cliques rápidos valem dois passos
            self._botao(x0, a, x1, b, (lambda d=passo: self._velocidade(d)) if passo else (lambda nova=nova: self._por_velocidade(nova)),
                        chave, dica)
            x = max(x, x1)
        x += p(6)
        if c.sinal == "verde":
            self._icone(x, a, x + p(38), b, "sequencia", self._sequencia, "sequencia", self._dica_sequencia(),
                        ligado=bool(c.cfg["sequencia"]), pequeno=True)
        n = self._para_todas()
        if n:
            texto = f"Ouvir {n}"
            larg = self._rotulo(0, a, b - a, texto, None, None, "play", medir=True)
            self._rotulo(W - p(8) - larg, a, b - a, texto, lambda: self._mexer(c.tocar_todas), "todas", "play", forte=True,
                         dica="Ouvir todas as que esperam, em seguida")

    def _dica_sequencia(self) -> str:
        return "Em sequência: ao terminar uma, começa a próxima" if self.caixa.cfg["sequencia"] else "Em sequência desligado: lê uma e para"

    def _para_todas(self) -> int:
        """Quantas ainda esperam o play (as que já vão tocar sozinhas não contam)."""
        soltas = [m for m in self.caixa.novas if not m.sozinha]
        return len(soltas) if len(soltas) > 1 or (soltas and self.caixa.atual) else 0

    # ------------------------------------------------------------------ uma linha por mensagem
    def _titulo(self, m) -> str:
        # numa chamada a tela pode estar compartilhada: esconde o nome
        titulo = m.nome_app if self.caixa.motivo == "microfone" else f"{m.nome_app}: {m.titulo}"
        return {"aviso": "Precisa de você. ", "trecho": "Trecho. "}.get(m.tipo, "") + titulo

    def _texto_do_tempo(self, m, pos: float, total: float) -> str:
        atual = m is self.caixa.atual
        if atual and self.tocador.preparando:
            return "preparando…"
        if m.erro and not atual:
            return "não consegui ler"
        if m.estado == "parada" and not atual:
            return f"parou em {tempo(pos)}"
        return f"{tempo(pos)} / {tempo(total)}" if atual or pos > 0 else tempo(total)

    def _agora_em(self, m) -> tuple[float, float]:
        return (self.tocador.pos, self.tocador.total) if m is self.caixa.atual else (m.pos, m.total)

    def _linha_do_tempo(self, m, x0: int, x1: int, yb: int, clique: tuple[int, int], cheio: bool, g: int):
        """A barra com o cursor. O cursor fica à mostra na que toca e em quem parou no meio."""
        t, c, p = self.tela, self.c, self._p
        t.create_line(x0, yb, x1, yb, fill=c["trilho"], width=g, capstyle="round")
        barra = t.create_line(x0, yb, x0, yb, fill=c["realce"] if cheio else c["dica"], width=g, capstyle="round")
        bola = t.create_oval(0, 0, 0, 0, fill=c["texto"], outline=self.fundo, width=p(1))
        self._botao(x0 - p(6), clique[0], x1 + p(6), clique[1], ("tempo", m.id, x0, x1), ("tempo", m.id))

        def pintar(pos: float, total: float) -> None:
            x = x0 + (x1 - x0) * min(1.0, pos / total if total else 0.0)
            t.coords(barra, x0, yb, x, yb)
            t.itemconfigure(barra, state="normal" if pos > 0 else "hidden")
            r = p(7)
            t.coords(bola, x - r, yb - r, x + r, yb + r)
            t.itemconfigure(bola, state="normal" if m is self.caixa.atual or (m.estado == "parada" or m.erro) and pos > 0 else "hidden")
        return pintar

    def _saltos(self, m, x: int, y0: int, y1: int) -> int:
        """Voltar e avançar 10 segundos, no fim da barra da que está sendo lida. Terminam em `x`; devolve onde começam."""
        t, p, c = self.tela, self._p, self.c
        if m is not self.caixa.atual:
            return x
        n = visual.SALTO
        for nome, d, dica in (("avancar", n, f"Avançar {n} segundos"), ("voltar", -n, f"Voltar {n} segundos")):
            em = self._botao(x - p(44), y0, x, y1, lambda d=d: self._mexer(lambda: self.caixa.saltar(m.id, d)), (nome, m.id), dica)
            if em:
                caixa_redonda(t, x - p(43), y0 + p(2), x - p(1), y1 - p(2), p(8), c["passar"], self.fundo)
            desenho, numero = (visual.icone(self.raiz, nome), self.f_icone_p), (str(n), self.f_forte)
            pecas = (desenho, numero) if d < 0 else (numero, desenho)
            larg = [fonte.measure(texto) for texto, fonte in pecas]
            xi = x - p(22) - (sum(larg) + p(3)) / 2
            for (texto, fonte), w in zip(pecas, larg):
                t.create_text(xi, (y0 + y1) / 2, text=texto, font=fonte, fill=c["realce"] if em else c["texto"], anchor="w")
                xi += w + p(3)
            x -= p(44)
        return x

    def _linha_completa(self, m, i: int, y: int, W: int, h: int) -> None:
        t, p, c, cor = self.tela, self._p, self.caixa, self.c
        atual = m is c.atual
        cheio = m.estado != "ouvida" or atual
        if atual:
            t.create_rectangle(0, y, W, y + h, fill=cor["ativo"], width=0)
            t.create_rectangle(0, y, p(4), y + h, fill=cor["realce"], width=0)
        elif i:
            t.create_line(p(14), y, W - p(14), y, fill=cor["linha"])
        em = self._botao(0, y, p(66), y + h, lambda: self._mexer(lambda: c.play(m.id)), ("play", m.id))
        self._bola_play(p(36), y + h // 2, p(21), m, cheio, em)
        x = W - p(4)
        for nome, acao, dica in (("x", lambda: self._mexer(lambda: c.dispensar(m.id)), "Tirar da lista"),
                                 ("abrir", lambda: self._abrir(m), "Ir para a conversa"),
                                 ("texto", lambda: self._texto(m), "Ler o texto na tela")):
            self._icone(x - p(36), y + p(4), x, y + p(38), nome, acao, (nome, m.id), dica, pequeno=True,
                        cor=cor["dica"] if nome == "x" else "")
            x -= p(36)
        t.create_text(p(70), y + p(23), text=self._cortar(self._titulo(m), self.f_forte, x - p(4 + 70)), font=self.f_forte,
                      fill=cor["texto"] if cheio else cor["dica"], anchor="w")
        x = self._saltos(m, W - p(4), y + p(39), y + p(73))
        yb = y + p(56)
        id_tempo = t.create_text(x - p(4), yb, text="", font=self.f_texto, fill=cor["dica"], anchor="e")
        fixo = max(self.f_texto.measure(self._texto_do_tempo(m, *self._agora_em(m))), self.f_texto.measure("0:00 / 00:00"))
        barra = self._linha_do_tempo(m, p(76), x - p(4) - fixo - p(14), yb, (y + p(40), y + h), cheio, p(5))
        self._guardar_tempo(m, lambda pos, total: (barra(pos, total), t.itemconfigure(id_tempo, text=self._texto_do_tempo(m, pos, total))))

    def _linha_reduzida(self, m, i: int, y: int, W: int, h: int) -> None:
        t, p, c, cor = self.tela, self._p, self.caixa, self.c
        atual = m is c.atual
        cheio = m.estado != "ouvida" or atual
        if atual:
            t.create_rectangle(0, y, W, y + h, fill=cor["ativo"], width=0)
        elif i:
            t.create_line(p(12), y, W - p(12), y, fill=cor["linha"])
        em = self._botao(0, y, p(48), y + h - p(8), lambda: self._mexer(lambda: c.play(m.id)), ("play", m.id))
        self._bola_play(p(26), y + h // 2 - p(1), p(16), m, cheio, em)
        x = W - p(4)
        for nome, acao, dica in (("x", lambda: self._mexer(lambda: c.dispensar(m.id)), "Tirar da lista"),
                                 ("texto", lambda: self._texto(m), "Ler o texto na tela")):
            self._icone(x - p(34), y + p(4), x, y + h - p(6), nome, acao, (nome, m.id), dica, pequeno=True, cor=cor["dica"])
            x -= p(34)
        x = self._saltos(m, x, y + p(4), y + h - p(6))
        curto = lambda pos, total: "…" if atual and self.tocador.preparando else tempo(total - pos if atual else pos or total)  # noqa: E731
        id_tempo = t.create_text(x - p(4), y + h // 2 - p(1), text="", font=self.f_texto, anchor="e",
                                 fill=cor["realce"] if m.estado == "parada" else cor["dica"])
        fim = x - p(4) - self.f_texto.measure("00:00") - p(8)
        t.create_text(p(50), y + h // 2 - p(1), text=self._cortar(self._titulo(m), self.f_texto, fim - p(50)), font=self.f_texto,
                      fill=cor["texto"] if cheio else cor["dica"], anchor="w")
        barra = self._linha_do_tempo(m, p(52), x - p(8), y + h - p(5), (y + h - p(11), y + h), cheio, p(3)) \
            if atual or m.estado == "parada" else lambda pos, total: None
        self._guardar_tempo(m, lambda pos, total: (barra(pos, total), t.itemconfigure(id_tempo, text=curto(pos, total))))

    def _guardar_tempo(self, m, pintar) -> None:
        self._tempos[m.id] = pintar
        pintar(*self._agora_em(m))

    def _andar_tempo(self) -> None:
        m = self.caixa.atual
        if m is not None and m.id in self._tempos:
            self._tempos[m.id](*self._agora_em(m))

    # ------------------------------------------------------------------ aparência "texto": como um prompt de comando
    def _palavra(self, x: int, y: int, texto: str, acao, chave, cor: str = "", ancora: str = "w", dica: str = "") -> int:
        """Um comando escrito, que fica realçado ao passar o mouse. Devolve onde ele termina (ou começa)."""
        larg = self.f_mono.measure(texto)
        x0 = x if ancora == "w" else x - larg
        em = self._botao(x0 - self._p(3), y - self._p(14), x0 + larg + self._p(3), y + self._p(14), acao, chave, dica)
        id_ = self.tela.create_text(x0, y, text=texto, font=self.f_mono, anchor="w",
                                    fill=self.c["fundo"] if em else cor or self.c["texto"])
        if em:
            fundo = self.tela.create_rectangle(x0 - self._p(2), y - self._p(12), x0 + larg + self._p(2), y + self._p(12),
                                               fill=self.c["realce"], width=0)
            self.tela.tag_lower(fundo, id_)
        return x0 + larg if ancora == "w" else x0

    def _topo_texto(self, W: int, h: int) -> None:
        p, c, cor = self._p, self.caixa, self.c
        x = self._palavra(p(12), h // 2, f"[{fala.NOMES_SINAIS[c.sinal].lower()}]", self._trocar_sinal, "sinal", cor[c.sinal_agora])
        n = len(c.novas)
        self.tela.create_text(x + p(12), h // 2, text=f"{n} esperando" if n else "", font=self.f_mono, fill=cor["dica"], anchor="w")
        x = W - p(12)
        for texto, acao in (("[x]", self._fechar), ("[config]", lambda: self._tela("configuracoes")),
                            ("[todas]", lambda: self._tela("mensagens")), ("[limpar]", self._limpar)):
            x = self._palavra(x, h // 2, texto, acao, texto, ancora="e") - p(8)

    def _linha_texto(self, m, i: int, y: int, W: int, h: int) -> None:
        t, p, c, cor = self.tela, self._p, self.caixa, self.c
        atual = m is c.atual
        cheio = m.estado != "ouvida" or atual
        t.create_text(p(12), y + p(18), text=">", font=self.f_mono, fill=cor["verde"] if cheio else cor["dica"], anchor="w")
        t.create_text(p(32), y + p(18), text=self._cortar(self._titulo(m), self.f_mono, W - p(44)), font=self.f_mono,
                      fill=cor["realce"] if atual else (cor["texto"] if cheio else cor["dica"]), anchor="w")
        x = p(32)
        tocando = atual and not self.tocador.pausado
        for texto, acao, chave in (("[pausar]" if tocando else "[ouvir]", lambda: self._mexer(lambda: c.play(m.id)), "play"),
                                   ("[texto]", lambda: self._texto(m), "texto"), ("[ir]", lambda: self._abrir(m), "abrir"),
                                   ("[x]", lambda: self._mexer(lambda: c.dispensar(m.id)), "x")):
            x = self._palavra(x, y + p(43), texto, acao, (chave, m.id), cor["texto"] if cheio else cor["dica"]) + p(8)
        fim = W - p(12)
        if atual:
            for nome, d in (("avancar", visual.SALTO), ("voltar", -visual.SALTO)):
                fim = self._palavra(fim, y + p(43), f"[{d:+}s]", lambda d=d: self._mexer(lambda: c.saltar(m.id, d)), (nome, m.id), ancora="e") - p(8)
        id_tempo = t.create_text(fim, y + p(43), text="", font=self.f_mono, fill=cor["dica"], anchor="e")
        fim -= self.f_mono.measure("00:00") + p(8)
        n = max(0, min(8, (fim - x) // self.f_mono.measure("█")))   # a barra encolhe se os comandos precisarem do lugar
        larg = self.f_mono.measure("█") * n
        id_barra = t.create_text(fim - larg, y + p(43), text="", font=self.f_mono, fill=cor["realce"] if cheio else cor["dica"], anchor="w")
        if n:
            self._botao(fim - larg, y + p(30), fim, y + h - p(4), ("tempo", m.id, fim - larg, fim), ("tempo", m.id))

        def pintar(pos: float, total: float) -> None:
            k = round(n * min(1.0, pos / total)) if total else 0
            t.itemconfigure(id_barra, text="█" * k + "░" * (n - k))
            t.itemconfigure(id_tempo, text="..." if atual and self.tocador.preparando else tempo(total - pos if atual else pos or total))
        self._guardar_tempo(m, pintar)

    def _rodape_texto(self, W: int, y: int, h: int) -> None:
        p, c, cor, m = self._p, self.caixa, self.c, y + h // 2
        v = c.cfg["velocidade"]
        x = self._palavra(p(12), m, "-0,1", lambda: self._velocidade(-0.1), "devagar", dica="Um pouco mais devagar") + p(8)
        self.tela.create_text(x, m, text="[", font=self.f_mono, fill=cor["dica"], anchor="w")
        valores, a = sorted({*visual.VELOCIDADES, v}), x + self.f_mono.measure("[")
        zona = self.f_mono.measure("1,5×") * 5 + p(8) * 5   # sempre do mesmo tamanho: o "+0,1" não foge do mouse
        for i, valor in enumerate(valores):
            texto = vezes(valor)
            meio = a + zona * (2 * i + 1) // (2 * len(valores)) - self.f_mono.measure(texto) // 2
            self._palavra(meio, m, texto, lambda valor=valor: self._por_velocidade(valor), ("velocidade", valor), cor["realce"] if valor == v else cor["dica"])
        self.tela.create_text(a + zona, m, text="]", font=self.f_mono, fill=cor["dica"], anchor="w")
        x = self._palavra(a + zona + self.f_mono.measure("]") + p(8), m, "+0,1", lambda: self._velocidade(0.1), "rapido",
                          dica="Um pouco mais rápido") + p(14)
        if c.sinal == "verde":
            self._palavra(x, m, "[seq:" + ("sim]" if c.cfg["sequencia"] else "não]"), self._sequencia, "sequencia", dica=self._dica_sequencia())
        n = self._para_todas()
        if n:
            self._palavra(W - p(12), m, f"[ouvir {n}]", lambda: self._mexer(c.tocar_todas), "todas", cor["realce"], "e")

    # ------------------------------------------------------------------ aparência "básica": uma faixa só
    def _desenhar_basica(self) -> tuple[int, int]:
        t, p, c, cor = self.tela, self._p, self.caixa, self.c
        W, h = p(ESTILOS["basica"][0]), p(ESTILOS["basica"][3])
        m = c.atual if c.atual is not None and c.atual.tipo != "info" else None
        m = m or next(iter(c.novas), None) or next(iter(c.paradas), None) or (c.msgs[-1] if c.msgs else None)
        r = p(7)
        em = self._botao(0, 0, p(34), h, self._trocar_sinal, "sinal", "Sinal: " + fala.NOMES_SINAIS[c.sinal])
        t.create_oval(p(19) - r, h // 2 - r, p(19) + r, h // 2 + r, fill=cor[c.sinal_agora], width=p(2), outline=cor["texto"] if em else self.fundo)
        x = W - p(4)
        botoes = [("fechar", self._fechar, "Esconder o painel"), ("mensagens", lambda: self._tela("mensagens"), "Todas as mensagens")]
        if m:
            botoes += [("texto", lambda: self._texto(m), "Ler o texto na tela"),
                       ("proxima", lambda: self._proxima(m), "Pular para a próxima")]
        for nome, acao, dica in botoes:
            self._icone(x - p(36), p(6), x, h - p(6), nome, acao, nome, dica, pequeno=True)
            x -= p(36)
        fim = self._saltos(m, x, p(31), h - p(3)) if m else x   # antes da dica: a deles também aparece no lugar do título
        dica = self._dicas[self._mouse_em][0] if self._com_dica() else ""
        if m is None:
            t.create_text(p(42), h // 2, text=self._cortar(dica or self.aviso or "Nenhuma mensagem agora.", self.f_texto, x - p(46)),
                          font=self.f_texto, fill=cor["dica"], anchor="w")
            return W, h
        atual = m is c.atual
        cheio = m.estado != "ouvida" or atual
        em = self._botao(p(34), 0, p(84), h, lambda: self._mexer(lambda: c.play(m.id)), "play")
        self._bola_play(p(58), h // 2, p(20), m, cheio, em)
        outras = len([o for o in c.novas if o is not m])
        titulo = dica or self.aviso or (f"(+{outras}) " if outras else "") + self._titulo(m)
        t.create_text(p(88), p(22), text=self._cortar(titulo, self.f_forte, x - p(92)), font=self.f_forte,
                      fill=cor["amarelo"] if dica or self.aviso else cor["texto"], anchor="w")
        id_tempo = t.create_text(fim - p(4), p(47), text="", font=self.f_texto, fill=cor["dica"], anchor="e")

        def curto(pos: float, total: float) -> str:
            if atual:   # com os botões de voltar e avançar, sobra lugar só para o que falta
                return "…" if self.tocador.preparando else tempo(total - pos)
            return tempo(pos) if m.estado == "parada" else self._texto_do_tempo(m, pos, total)
        fixo = max(self.f_texto.measure(curto(*self._agora_em(m))), self.f_texto.measure("00:00" if atual else "0:00 / 00:00"))
        barra = self._linha_do_tempo(m, p(94), fim - p(4) - fixo - p(12), p(47), (p(34), h), cheio, p(5))
        self._guardar_tempo(m, lambda pos, total: (barra(pos, total), t.itemconfigure(id_tempo, text=curto(pos, total))))
        return W, h

    def _proxima(self, m) -> None:
        """Na faixa: deixa esta e vai para a seguinte que espera."""
        self.mexeu_em = time.time()
        c = self.caixa
        i = c.msgs.index(m) if m in c.msgs else -1
        outra = next((o for o in c.msgs[i + 1:] + c.msgs[:max(i, 0)] if o in c.novas), None)
        if outra:
            c.ouvir(outra.id)
        elif m is c.atual:
            c.encerrar()

    # ------------------------------------------------------------------ mouse
    def _achar(self, x, y):
        return next((b for b in reversed(self._botoes) if b[0] <= x < b[2] and b[1] <= y < b[3]), None)

    def _passar_por(self, chave) -> None:
        if chave != self._mouse_em:
            self._mouse_em, self._mouse_desde = chave, time.time()

    def _moveu(self, e) -> None:
        self._mouse_andou = time.time()
        b = self._achar(e.x, e.y)
        self._passar_por(b[5] if b else "fundo")
        self.tela.configure(cursor="hand2" if b else "arrow")

    def _apertou(self, e) -> None:
        b = self._achar(e.x, e.y)
        self._arrasto = {"botao": b, "x": e.x_root, "y": e.y_root, "jx": self.janela.winfo_rootx(),
                         "jy": self.janela.winfo_rooty(), "moveu": False, "quando": time.time()}
        if b and isinstance(b[4], tuple) and b[4][0] == "barra":
            _, y0, visto, tam = b[4]
            topo = y0 + (visto - tam) * (self.rolagem / max(1.0, self._alcance()))
            self._arrasto["pega"] = e.y - topo if topo <= e.y <= topo + tam else tam / 2
            self._arrastar_barra(b[4], e.y)

    def _arrastar_barra(self, acao, y: int) -> None:
        _, y0, visto, tam = acao
        f = (y - self._arrasto["pega"] - y0) / max(1.0, visto - tam)
        self.rolagem = self.alvo = max(0.0, min(1.0, f)) * self._alcance()
        self._desenhar()

    def _arrastou(self, e) -> None:
        a = self._arrasto
        if not a:
            return
        if a["botao"] and isinstance(a["botao"][4], tuple):
            if a["botao"][4][0] == "barra":
                self._arrastar_barra(a["botao"][4], e.y)
            return  # na linha do tempo, soltar é que vale
        dx, dy = e.x_root - a["x"], e.y_root - a["y"]
        if not a["moveu"] and abs(dx) + abs(dy) < self._p(10):
            return
        a["moveu"] = True
        jsf.u32.SetWindowPos(self.sf.hwnd, None, a["jx"] + dx, a["jy"] + dy, 0, 0, 0x1 | 0x4 | 0x10)

    def _soltou(self, e) -> None:
        a, self._arrasto = self._arrasto, None
        if not a:
            return
        self.mexeu_em = time.time()
        if a["moveu"]:
            x, y = a["jx"] + e.x_root - a["x"], a["jy"] + e.y_root - a["y"]
            x, y = self._guardar_lugar(x, y, self.janela.winfo_width(), self.janela.winfo_height())
            fala.salvar_config(balao_lugar="livre", balao_xy=[int(x), int(y)])
            self.caixa.executar("sinal")
            return
        b = a["botao"]
        solto = self._achar(e.x, e.y)
        if not b or not solto or solto[5] != b[5]:
            return
        if not isinstance(b[4], tuple):
            b[4]()
        elif b[4][0] == "tempo":
            _, id_, x0, x1 = b[4]
            m = self.caixa.achar(id_)
            if m:
                total = self.tocador.total if m is self.caixa.atual else m.total
                self.caixa.ir_para(id_, total * max(0.0, min(1.0, (e.x - x0) / max(1, x1 - x0))))

    @staticmethod
    def _guardar_lugar(x: int, y: int, larg: int, alt: int) -> tuple[int, int]:
        """O monitor é o que está sob o meio do balão, e o ponto guardado fica sempre dentro dele."""
        x0, y0, x1, y1, _ = jsf.area_util(x + larg // 2, y + alt // 2)
        x, y = max(x0, min(x, x1 - larg)), max(y0, min(y, y1 - alt))
        if y + alt > (y0 + y1) / 2:
            y = min(y + alt, y1 - 1)  # guarda o canto de baixo: é dali que ele cresce
        return x, y

    # ------------------------------------------------------------------ rolagem
    def _rolou(self, e) -> None:
        self.mexeu_em = time.time()
        if not self.encolhido and self.estilo != "basica":
            self._rolar_para(self.alvo - e.delta / 120 * self._medidas()[3])

    def _rolar_para(self, y: float) -> None:
        self.alvo = max(0.0, min(y, self._alcance()))
        if not self.sf.visivel or self.encolhido:
            self.rolagem = self.alvo
        elif not self._animando and abs(self.alvo - self.rolagem) > 0.5:
            self._animando = True
            self._animar()

    def _animar(self) -> None:
        d = self.alvo - self.rolagem
        self.rolagem = self.alvo if abs(d) < 1.5 else self.rolagem + d * 0.4
        self._animando = self.rolagem != self.alvo and self.sf.visivel and not self.encolhido
        if self.sf.visivel and not self.encolhido:
            self._desenhar()
            self._assinatura = self._foto()
        if self._animando:
            self.raiz.after(16, self._animar)
        else:
            self.rolagem = self.alvo

    # ------------------------------------------------------------------ ações
    def _mexer(self, acao) -> None:
        self.mexeu_em = time.time()
        acao()

    def _crescer(self) -> None:
        self.encolhido, self.mexeu_em = False, time.time()

    def _fechar(self) -> None:
        """O X do painel: encolhe se ainda há algo esperando; senão, some. Nada é apagado."""
        self._mouse_em = None
        if self.caixa.atual or (self.caixa.novas and self.caixa.sinal != "vermelho"):
            self.encolhido = True
        else:
            self.fechado = True

    def _limpar(self) -> None:
        self._mexer(self.caixa.limpar)

    def _mudar(self, **mudanca) -> None:
        self.mexeu_em = time.time()
        fala.salvar_config(**mudanca)
        self.caixa.executar("sinal")   # relê as configurações agora

    def _trocar_sinal(self) -> None:
        self._mudar(sinal=fala.SINAIS[(fala.SINAIS.index(self.caixa.sinal) + 1) % 3])

    def _sequencia(self) -> None:
        self._mudar(sequencia=not self.caixa.cfg["sequencia"])

    def _velocidade(self, d: float) -> None:
        self._por_velocidade(visual.nova_velocidade(self.caixa.cfg["velocidade"], d))

    def _por_velocidade(self, v: float) -> None:
        """Vale na hora, até no que está tocando."""
        self.mexeu_em = time.time()
        if v != self.caixa.cfg["velocidade"]:
            self._mudar(velocidade=v)

    def _tela(self, qual: str, **dados) -> None:
        self.mexeu_em = time.time()
        if self.telas:
            self.telas.abrir(qual, **dados)

    def _texto(self, m) -> None:
        self._tela("texto", id=m.id)

    def _abrir(self, m) -> None:
        self.mexeu_em = time.time()
        if fala.ditando():
            self.avisar("Termine o ditado antes de abrir outra conversa.")
            return
        if self._abrindo:
            return
        self._abrindo = True

        def trabalho() -> None:
            try:
                import abrir_conversa
                erro = abrir_conversa.abrir(asdict(m))
            except Exception:  # noqa: BLE001
                erro = "Não consegui abrir essa conversa."
            self._abrindo = False
            if erro:
                self.avisar(erro)
        threading.Thread(target=trabalho, daemon=True).start()


# --------------------------------------------------------------------------- o programa

def _voz_de(msg) -> tuple[str, float]:
    c = fala.config()
    return voz_de(msg, c), c["velocidade"]


def _apagar_audios_velhos() -> None:
    import glob
    fala.apagar_textos()
    for a in glob.glob(os.path.join(fala.PASTA, "voz-*")):
        try:
            os.remove(a)
        except OSError:
            pass


def _registrar_erro() -> None:
    import traceback
    try:
        os.makedirs(os.path.join(fala.AQUI, "logs"), exist_ok=True)
        with open(os.path.join(fala.AQUI, "logs", "balao.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + traceback.format_exc() + "\n")
    except OSError:
        pass


def main() -> int:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    main._mutex = k32.CreateMutexW(None, False, fala.MUTEX)
    if ctypes.get_last_error() == 183:  # já há um aberto: ele cuida da fila
        return 0
    jsf.nitidez_por_monitor()
    import tkinter as tk

    import comtypes  # noqa: F401 — importado aqui, na thread principal
    import sons
    from historico import Historico
    from mensagens import Caixa
    from notificacoes import Leitor
    from som_em_uso import Vigia
    from telas import Telas
    from tocador import Tocador

    os.makedirs(fala.PASTA, exist_ok=True)
    _apagar_audios_velhos()
    frente = jsf.janela_da_frente()
    raiz = tk.Tk()
    raiz.withdraw()
    jsf.devolver_foco(frente)
    tocador = Tocador(fala.PASTA, _voz_de, sinal=sons.tocar)
    vigia = Vigia()
    leitor = Leitor().comecar()
    try:
        historico = Historico()
    except Exception:  # noqa: BLE001 — sem histórico (pasta sem permissão, disco cheio) o resto funciona
        historico = None
        _registrar_erro()
    caixa = Caixa(tocador, vigia, historico=historico)
    telas = Telas(raiz, caixa, tocador, _registrar_erro)
    balao = telas.balao = Balao(raiz, caixa, tocador, telas)
    caixa.segurar = lambda m: telas.mostrando(m.id) or balao.segurar()
    jsf.devolver_foco(frente)
    estado = {"vazio_desde": None, "erros": 0}

    def volta() -> None:
        try:
            caixa.passo()
            balao.atualizar()
            telas.atualizar()
            estado["erros"] = 0
        except Exception:  # noqa: BLE001 — um erro na tela não pode calar a leitura
            estado["erros"] += 1
            if estado["erros"] in (1, 50):
                _registrar_erro()
        escondido = balao.fechado and not telas.abertas
        parado = caixa.nada_a_fazer and escondido
        # nada tocando nem esperando: o vigia do microfone descansa
        vigia.sossego = not (caixa.atual or caixa.novas or caixa.infos)
        if parado and not fala.app_aberto():
            estado["vazio_desde"] = estado["vazio_desde"] or time.time()
            if time.time() - estado["vazio_desde"] > 3:
                raiz.quit()
                return
        else:
            estado["vazio_desde"] = None
        tocando = caixa.atual is not None and not tocador.pausado
        # rápido só quando há o que mover na tela; parado, quase não gasta
        raiz.after(60 if balao._mouse_em is not None else 100 if tocando else 250 if escondido else 150, volta)

    raiz.after(1, volta)
    raiz.mainloop()
    _apagar_audios_velhos()
    k32.CloseHandle(ctypes.c_void_p(main._mutex))
    # chegou algo entre a última olhada e o fechamento? abre outro
    if fala.arquivos("fila"):
        fala.abrir_balao()
    vigia.parar()
    leitor.parar()
    if historico:
        historico.fechar()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        _registrar_erro()
        raise

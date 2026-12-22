"""Balãozinho de respostas: um só, perto do relógio, com uma linha para cada mensagem que chegou.

Cada linha tem play/pausa, a linha do tempo do áudio (clique para pular), "Abrir" (vai até a conversa) e o X
(tira da lista). Em cima fica o semáforo: verde fala ao chegar, amarelo espera o play, vermelho não fala.

Com o app do fone aberto, ele fica pronto e escondido (abre mais rápido e não mexe no foco). Sem o app, é aberto
pelo fala.py quando chega alguma coisa e fecha sozinho quando a lista esvazia. Junta tudo num
programa só: a lista (mensagens.py), o som (tocador.py) e o vigia do microfone (som_em_uso.py).
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
import time
from dataclasses import asdict

import fala
import janela_sem_foco as jsf
from respostas import NOMES_APPS
from vozes import VOZ_RESERVA

LARGURA = 372
ALT_TOPO, ALT_MOTIVO, ALT_LINHA, ALT_RODAPE = 48, 28, 72, 30
LINHAS_VISIVEIS = 4
MARGEM = 12
ENCOLHER_DEPOIS = 12.0    # sem ninguém mexer, vira um botãozinho com o número de mensagens esperando
SUMIR_DEPOIS = 6.0        # se não há nada esperando, some

FUNDO, LINHA_ATUAL, BORDA = "#202229", "#2C303B", "#3A3E4A"
TEXTO, DICA, TRILHO, AMARELO = "#F2F2F2", "#B9BDC7", "#4A4F5D", "#FFC940"
CORES = {"verde": "#5BD37F", "amarelo": "#FFC940", "vermelho": "#FF7A70"}
MOTIVOS = {"microfone": "Microfone em uso: esperando o seu play",
           "som": "Outro som tocando: esperando o seu play",
           "ditado": "Você está ditando: leio depois",
           "fone": "Sem fone: esperando o seu play"}


def tempo(segundos: float) -> str:
    s = int(max(0, segundos))
    return f"{s // 60}:{s % 60:02d}"


class Balao:
    def __init__(self, raiz, caixa, tocador) -> None:
        import tkinter as tk
        from tkinter import font as tkfont
        self.tk, self._tkfont = tk, tkfont
        self.raiz, self.caixa, self.tocador = raiz, caixa, tocador
        self.encolhido = False
        self.fechado = True              # a pessoa ainda não precisa ver nada
        self.rolagem = 0
        self.aviso, self._aviso_ate = "", 0.0
        self.mexeu_em = time.time()
        self._assinatura = None
        self._botoes: list[tuple] = []   # (x0, y0, x1, y1, ação)
        self._mouse_em = None
        self._arrasto = None
        self._escala = 0.0
        self._config_proc = None
        self._abrindo = False

        def criar():
            j = tk.Toplevel(raiz)
            j.withdraw()
            j.overrideredirect(True)
            j.configure(bg=BORDA)
            self.tela = tk.Canvas(j, bg=FUNDO, highlightthickness=0, bd=0)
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
    def atualizar(self) -> None:
        c, agora = self.caixa, time.time()
        if c.mostrar:
            c.mostrar = False
            self.fechado = self.encolhido = False
            self.mexeu_em = agora
            fim = max(0, len(c.msgs) - LINHAS_VISIVEIS)
            if c.atual in c.msgs:  # mexe na lista só o necessário para a linha que está sendo lida aparecer
                i = c.msgs.index(c.atual)
                self.rolagem = max(i - LINHAS_VISIVEIS + 1, min(self.rolagem, fim, i))
            else:
                self.rolagem = fim  # a mais nova aparece
        if self.aviso and agora > self._aviso_ate:
            self.aviso = ""
        if self._mouse_em is not None and not self._mouse_dentro():
            self._mouse_em = None  # o Windows nem sempre avisa quando o mouse sai de uma janela sem foco
        if self._arrasto:  # no meio de um clique nada muda de lugar
            if jsf.botao_do_mouse_apertado() or agora - self._arrasto["quando"] < 1.5:
                return
            self._arrasto = None  # o aviso de "soltou" se perdeu
        lendo = c.atual is not None and c.atual.tipo != "info"
        ocupado = lendo and not self.tocador.pausado
        parado = agora - max(self.mexeu_em, c.mudou_em)
        if not self.fechado and not ocupado and self._mouse_em is None and not self.aviso:
            if c.sinal == "vermelho" and not lendo:
                self.fechado = agora - self.mexeu_em > SUMIR_DEPOIS  # no vermelho ele só aparece se a pessoa pedir
            elif c.novas or lendo:
                self.encolhido = self.encolhido or parado > ENCOLHER_DEPOIS
            elif parado > SUMIR_DEPOIS:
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
        elif ocupado and not self.encolhido:
            self._andar_tempo()

    def _mouse_dentro(self) -> bool:
        x, y = self.janela.winfo_pointerxy()
        r = jsf.wt.RECT()
        jsf.u32.GetWindowRect(self.sf.hwnd, ctypes.byref(r))
        return r.left <= x < r.right and r.top <= y < r.bottom

    def _foto(self) -> tuple:
        c = self.caixa
        return (self.encolhido, c.sinal, c.motivo, c.atual and c.atual.id, self.tocador.pausado,
                self.tocador.preparando, self.rolagem, self.aviso, self._mouse_em, self._lugar_base(),
                tuple((m.id, m.estado, m.titulo, m.erro, int(m.pos), int(m.total)) for m in c.msgs))

    def _lugar_base(self) -> tuple:
        cfg = self.caixa.cfg
        xy = cfg.get("balao_xy") if cfg["balao_lugar"] == "livre" else None
        return (cfg["balao_lugar"], *(xy or (0, 0)))

    def avisar(self, texto: str, segundos: float = 7.0) -> None:
        self.aviso, self._aviso_ate = texto, time.time() + segundos

    # ------------------------------------------------------------------ desenho
    def _fontes(self, escala: float) -> None:
        if escala == self._escala:
            return
        self._escala = escala
        F = self._tkfont.Font
        self.f_texto = F(family="Segoe UI", size=-round(16 * escala))               # 12pt
        self.f_forte = F(family="Segoe UI Semibold", size=-round(17 * escala))      # 13pt
        self.f_botao = F(family="Segoe UI Semibold", size=-round(16 * escala))

    def _desenhar(self) -> None:
        base = self._lugar_base()
        *_, escala = jsf.area_util(base[1], base[2])
        self._fontes(escala)
        t = self.tela
        t.delete("all")
        self._botoes, self._barras = [], {}
        larg, alt = self._desenhar_pilula() if self.encolhido else self._desenhar_lista()
        x, y = self._onde(larg + 2, alt + 2)
        self.sf.mostrar(x, y, larg + 2, alt + 2)
        n = len(self.caixa.novas)
        self.sf.nome(f"Respostas: {n} esperando" if n else "Respostas")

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

    def _botao(self, x0, y0, x1, y1, acao, chave) -> bool:
        """Registra uma área clicável; devolve True se o mouse está em cima."""
        self._botoes.append((x0, y0, x1, y1, acao, chave))
        return self._mouse_em == chave

    def _cortar(self, texto: str, fonte, larg: int) -> str:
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

    def _simbolo(self, cx, cy, qual: str, cor: str) -> None:
        t, p = self.tela, self._p
        if qual == "play":
            t.create_polygon(cx - p(5), cy - p(8), cx - p(5), cy + p(8), cx + p(9), cy, fill=cor)
        elif qual == "pausa":
            for d in (-7, 2):
                t.create_rectangle(cx + p(d), cy - p(7), cx + p(d + 5), cy + p(7), fill=cor, width=0)
        else:
            r = p(6)
            t.create_line(cx - r, cy - r, cx + r, cy + r, fill=cor, width=p(2.4), capstyle="round")
            t.create_line(cx - r, cy + r, cx + r, cy - r, fill=cor, width=p(2.4), capstyle="round")

    def _desenhar_pilula(self) -> tuple[int, int]:
        t, p, c = self.tela, self._p, self.caixa
        m = c.atual if c.atual is not None and c.atual.tipo != "info" else None
        pausado = self.tocador.pausado
        texto = f"{len(c.novas)} esperando" if m is None else ("Pausado" if pausado else "Lendo")
        w, h = p(16 + 14 + 10) + self.f_forte.measure(texto) + p(14 + 40 + 8), p(48)
        r = p(7)
        t.create_oval(p(23) - r, h // 2 - r, p(23) + r, h // 2 + r, fill=CORES[c.sinal_agora], width=0)
        t.create_text(p(40), h // 2, text=texto, font=self.f_forte, fill=TEXTO, anchor="w")
        self._botao(0, 0, w - p(50), h, self._crescer, "crescer")
        if m is None:
            em = self._botao(w - p(50), 0, w, h, lambda: self._mexer(lambda: c.executar("ouvir")), "ouvir")
        else:
            em = self._botao(w - p(50), 0, w, h, lambda: self._mexer(lambda: c.play(m.id)), "pausa")
        cx, r = w - p(28), p(18)
        t.create_oval(cx - r, h // 2 - r, cx + r, h // 2 + r, fill="#FFD873" if em else AMARELO, width=0)
        self._simbolo(cx, h // 2, "pausa" if m is not None and not pausado else "play", "#000000")
        return w, h

    def _desenhar_lista(self) -> tuple[int, int]:
        t, p, c = self.tela, self._p, self.caixa
        W = p(LARGURA)
        # --- topo: semáforo, limpar, ajustes, encolher
        h = p(ALT_TOPO)
        nome = fala.NOMES_SINAIS[c.sinal]
        fim = p(14 + 16 + 8) + self.f_forte.measure(nome) + p(12)
        em = self._botao(p(6), p(6), fim, h - p(6), self._trocar_sinal, "sinal")
        t.create_rectangle(p(6), p(6), fim, h - p(6), fill=BORDA if em else LINHA_ATUAL, width=0)
        r = p(8)
        t.create_oval(p(22) - r, h // 2 - r, p(22) + r, h // 2 + r, fill=CORES[c.sinal_agora], width=0)
        t.create_text(p(38), h // 2, text=nome, font=self.f_forte, fill=TEXTO, anchor="w")
        em = self._botao(W - p(44), 0, W, h, self._fechar, "fechar")
        self._simbolo(W - p(22), h // 2, "x", TEXTO if em else DICA)
        x = W - p(50)
        for texto, acao in (("Ajustes", self._ajustes), ("Limpar", self._limpar)):
            larg = self.f_botao.measure(texto) + p(18)
            em = self._botao(x - larg, p(4), x, h - p(4), acao, texto)
            t.create_text(x - larg // 2, h // 2, text=texto, font=self.f_botao, fill=AMARELO if em else TEXTO)
            x -= larg
        y = h
        if c.motivo:
            t.create_text(p(16), y + p(ALT_MOTIVO) // 2 - p(2), text=self._cortar(MOTIVOS[c.motivo], self.f_texto, W - p(28)),
                          font=self.f_texto, fill=AMARELO, anchor="w")
            y += p(ALT_MOTIVO)
        # --- uma linha por mensagem
        total = len(c.msgs)
        self.rolagem = max(0, min(self.rolagem, total - LINHAS_VISIVEIS))
        if not total:
            t.create_text(p(16), y + p(24), text="Nenhuma mensagem agora.", font=self.f_texto, fill=DICA, anchor="w")
            y += p(48)
        for m in c.msgs[self.rolagem:self.rolagem + LINHAS_VISIVEIS]:
            self._linha(m, y, W)
            y += p(ALT_LINHA)
        fora = total - LINHAS_VISIVEIS
        if fora > 0:
            meio = y + p(ALT_RODAPE) // 2
            for texto, passo, lado in ((f"▲ {self.rolagem} antes", -1, "w"), (f"▼ {fora - self.rolagem} depois", 1, "e")):
                if (self.rolagem if passo < 0 else fora - self.rolagem) <= 0:
                    continue
                xi = p(16) if lado == "w" else W - p(16)
                a, b = (0, W // 2) if lado == "w" else (W // 2, W)
                em = self._botao(a, y, b, y + p(ALT_RODAPE), lambda d=passo: self._rolar(d), texto)
                t.create_text(xi, meio, text=texto, font=self.f_texto, fill=TEXTO if em else DICA, anchor=lado)
            y += p(ALT_RODAPE)
        if self.aviso:
            id_ = t.create_text(p(16), y + p(4), text=self.aviso, font=self.f_texto, fill=AMARELO, anchor="nw",
                                width=W - p(32))
            y = t.bbox(id_)[3] + p(6)
        return W, y + p(4)

    def _linha(self, m, y: int, W: int) -> None:
        t, p, c = self.tela, self._p, self.caixa
        atual = m is c.atual
        h = p(ALT_LINHA)
        if atual:
            t.create_rectangle(0, y, W, y + h, fill=LINHA_ATUAL, width=0)
        else:
            t.create_line(p(12), y, W - p(12), y, fill=BORDA)
        nova = m.estado == "nova"
        # play / pausa
        cx, cy, r = p(32), y + h // 2, p(20)
        em = self._botao(0, y, p(60), y + h, lambda: self._mexer(lambda: c.play(m.id)), ("play", m.id))
        cheio = nova or atual
        t.create_oval(cx - r, cy - r, cx + r, cy + r, width=0 if cheio else p(2), outline=DICA,
                      fill=("#FFD873" if em else AMARELO) if cheio else (BORDA if em else FUNDO))
        tocando = atual and not self.tocador.pausado
        self._simbolo(cx, cy, "pausa" if tocando else "play", "#000000" if cheio else TEXTO)
        # nome: de onde veio
        em_chamada = c.motivo == "microfone"  # numa chamada a tela pode estar compartilhada: esconde o nome
        titulo = m.nome_app if em_chamada else f"{m.nome_app}: {m.titulo}"
        if m.tipo == "aviso":
            titulo = "Precisa de você. " + titulo
        t.create_text(p(64), y + p(21), text=self._cortar(titulo, self.f_forte, W - p(64 + 44)), font=self.f_forte,
                      fill=TEXTO if cheio else DICA, anchor="w")
        em = self._botao(W - p(44), y, W, y + p(38), lambda: self._mexer(lambda: c.dispensar(m.id)), ("x", m.id))
        self._simbolo(W - p(22), y + p(21), "x", TEXTO if em else DICA)
        # linha do tempo, tempo e "Abrir"
        yb = y + p(51)
        larg = self.f_botao.measure("Abrir") + p(16)
        em = self._botao(W - p(8) - larg, y + p(38), W - p(4), y + h, lambda: self._abrir(m), ("abrir", m.id))
        t.create_text(W - p(8) - larg // 2, yb, text="Abrir", font=self.f_botao, fill=AMARELO if em else TEXTO)
        x1 = W - p(8) - larg - p(4)
        id_tempo = t.create_text(x1, yb, text="", font=self.f_texto, fill=DICA, anchor="e")
        x0, x1 = p(66), x1 - self.f_texto.measure("00:00/00:00") - p(8)
        g = p(5)
        t.create_line(x0, yb, x1, yb, fill=TRILHO, width=g, capstyle="round")
        id_barra = t.create_line(x0, yb, x0, yb, fill=AMARELO if cheio else DICA, width=g, capstyle="round")
        id_bola = t.create_oval(0, 0, 0, 0, fill=TEXTO, width=0)
        self._barras[m.id] = (id_barra, id_bola, id_tempo, x0, x1, yb)
        self._botao(x0 - p(4), y + p(38), x1 + p(6), y + h, ("tempo", m.id, x0, x1), ("tempo", m.id))
        self._pintar_tempo(m)

    def _pintar_tempo(self, m) -> None:
        if m.id not in self._barras:
            return
        barra, bola, txt, x0, x1, yb = self._barras[m.id]
        atual = m is self.caixa.atual
        pos, total = (self.tocador.pos, self.tocador.total) if atual else (m.pos, m.total)
        x = x0 + (x1 - x0) * min(1.0, pos / total if total else 0.0)
        self.tela.coords(barra, x0, yb, x, yb)
        self.tela.itemconfigure(barra, state="normal" if pos > 0 else "hidden")
        r = self._p(7)
        self.tela.coords(bola, x - r, yb - r, x + r, yb + r)
        self.tela.itemconfigure(bola, state="normal" if atual else "hidden")
        if atual and self.tocador.preparando:
            texto = "preparando"
        elif atual or pos > 0:
            texto = f"{tempo(pos)}/{tempo(total)}"
        else:
            texto = tempo(total)
        self.tela.itemconfigure(txt, text=texto)

    def _andar_tempo(self) -> None:
        self._pintar_tempo(self.caixa.atual)

    # ------------------------------------------------------------------ mouse
    def _achar(self, x, y):
        return next((b for b in reversed(self._botoes) if b[0] <= x < b[2] and b[1] <= y < b[3]), None)

    def _passar_por(self, chave) -> None:
        self._mouse_em = chave

    def _moveu(self, e) -> None:
        b = self._achar(e.x, e.y)
        self._passar_por(b[5] if b else "fundo")
        self.tela.configure(cursor="hand2" if b else "arrow")

    def _apertou(self, e) -> None:
        b = self._achar(e.x, e.y)
        self._arrasto = {"botao": b, "x": e.x_root, "y": e.y_root, "jx": self.janela.winfo_rootx(),
                         "jy": self.janela.winfo_rooty(), "moveu": False, "quando": time.time()}

    def _arrastou(self, e) -> None:
        a = self._arrasto
        if not a:
            return
        if a["botao"] and isinstance(a["botao"][4], tuple):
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
            self.caixa.cfg = fala.salvar_config(balao_lugar="livre", balao_xy=[int(x), int(y)])
            return
        b = a["botao"]
        solto = self._achar(e.x, e.y)
        if not b or not solto or solto[5] != b[5]:
            return
        if isinstance(b[4], tuple):
            _, id_, x0, x1 = b[4]
            m = self.caixa.achar(id_)
            if m:
                total = self.tocador.total if m is self.caixa.atual else m.total
                self.caixa.ir_para(id_, total * max(0.0, min(1.0, (e.x - x0) / max(1, x1 - x0))))
        else:
            b[4]()

    @staticmethod
    def _guardar_lugar(x: int, y: int, larg: int, alt: int) -> tuple[int, int]:
        """O monitor é o que está sob o meio do balão, e o ponto guardado fica sempre dentro dele."""
        x0, y0, x1, y1, _ = jsf.area_util(x + larg // 2, y + alt // 2)
        x, y = max(x0, min(x, x1 - larg)), max(y0, min(y, y1 - alt))
        if y + alt > (y0 + y1) / 2:
            y = min(y + alt, y1 - 1)  # guarda o canto de baixo: é dali que ele cresce
        return x, y

    def _rolou(self, e) -> None:
        self._rolar(-1 if e.delta > 0 else 1)

    # ------------------------------------------------------------------ ações
    def _mexer(self, acao) -> None:
        self.mexeu_em = time.time()
        acao()

    def _rolar(self, d: int) -> None:
        self.mexeu_em = time.time()
        self.rolagem = max(0, min(self.rolagem + d, len(self.caixa.msgs) - LINHAS_VISIVEIS))

    def _crescer(self) -> None:
        self.encolhido, self.mexeu_em = False, time.time()

    def _fechar(self) -> None:
        """O X do balão: encolhe se ainda há algo esperando; senão, some. Nada é apagado."""
        self._mouse_em = None
        if self.caixa.atual or (self.caixa.novas and self.caixa.sinal != "vermelho"):
            self.encolhido = True
        else:
            self.fechado = True

    def _limpar(self) -> None:
        self._mexer(self.caixa.limpar)

    def _trocar_sinal(self) -> None:
        self.mexeu_em = time.time()
        fala.salvar_config(sinal=fala.SINAIS[(fala.SINAIS.index(self.caixa.sinal) + 1) % 3])
        self.caixa.executar("sinal")

    def _ajustes(self) -> None:
        self.mexeu_em = time.time()
        if self._config_proc is not None and self._config_proc.poll() is None:
            return
        exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        self._config_proc = subprocess.Popen([exe, os.path.join(fala.AQUI, "configuracoes.py")], cwd=fala.AQUI)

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
    voz = c["voz"]
    if msg.app not in ("claude", "") and msg.tipo != "info":
        if c["voz_outros"] != "igual":
            voz = c["voz_outros"]
        if msg.app not in NOMES_APPS and not voz.startswith("windows:"):
            voz = VOZ_RESERVA  # mensagens de outras pessoas nunca vão para a internet
    return voz, c["velocidade"]


def _apagar_audios_velhos() -> None:
    import glob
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
    from mensagens import Caixa
    from notificacoes import Leitor
    from som_em_uso import Vigia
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
    caixa = Caixa(tocador, vigia)
    balao = Balao(raiz, caixa, tocador)
    jsf.devolver_foco(frente)
    estado = {"vazio_desde": None, "erros": 0}

    def volta() -> None:
        try:
            caixa.passo()
            balao.atualizar()
            estado["erros"] = 0
        except Exception:  # noqa: BLE001 — um erro na tela não pode calar a leitura
            estado["erros"] += 1
            if estado["erros"] in (1, 50):
                _registrar_erro()
        parado = caixa.nada_a_fazer and balao.fechado
        vigia.sossego = parado
        if parado and not fala.app_aberto():
            estado["vazio_desde"] = estado["vazio_desde"] or time.time()
            if time.time() - estado["vazio_desde"] > 3:
                raiz.quit()
                return
        else:
            estado["vazio_desde"] = None
        raiz.after(200 if parado else 80, volta)

    raiz.after(1, volta)
    raiz.mainloop()
    _apagar_audios_velhos()
    k32.CloseHandle(ctypes.c_void_p(main._mutex))
    # chegou algo entre a última olhada e o fechamento? abre outro
    if fala.arquivos("fila"):
        fala.abrir_balao()
    vigia.parar()
    leitor.parar()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        _registrar_erro()
        raise

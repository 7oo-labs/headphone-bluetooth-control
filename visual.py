"""O visual do app num lugar só: cores, letras, ícones e as peças (botões, opções, blocos) que todas as telas usam.

Os ícones vêm da fonte de ícones que já existe no Windows (Segoe Fluent Icons no 11, Segoe MDL2 Assets no 10):
nada para baixar, e eles ficam nítidos em qualquer tamanho. Nenhuma letra é menor que 12pt.
"""
from __future__ import annotations

import ctypes
import tkinter as tk
from tkinter import font as tkfont

import fala
from vozes import VELOCIDADE_MAX, VELOCIDADE_MIN

FAMILIA, FORTE = "Segoe UI", "Segoe UI Semibold"
MONO = "Cascadia Mono"

ICONES = {
    "configuracoes": "\uE713", "mensagens": "\uE8BD", "historico": "\uE81C", "fechar": "\uE8BB", "x": "\uE711",
    "play": "\uF5B0", "pausa": "\uF8AE", "parar": "\uE71A", "proxima": "\uE893", "lixeira": "\uE74D",
    "copiar": "\uE8C8", "abrir": "\uE8A7", "texto": "\uE8A5", "mais": "\uE710", "menos": "\uE738",
    "fixar": "\uE718", "fixado": "\uE840", "buscar": "\uE721", "letra": "\uE8D2", "letra_mais": "\uE8E8",
    "letra_menos": "\uE8E7", "cores": "\uE790", "relogio": "\uE823", "sino": "\uEA8F", "programas": "\uE71D", "teclado": "\uE765",
    "ligar": "\uE7E8", "sequencia": "\uE8FD", "voz": "\uE767", "mudo": "\uE74F", "microfone": "\uE720",
    "fone": "\uE7F6", "editar": "\uE70F", "certo": "\uE73E", "caixa": "\uE739", "caixa_cheia": "\uE73A",
    "bola": "\uECCA", "bola_cheia": "\uECCB", "baixo": "\uE70D", "cima": "\uE70E", "limpar": "\uE75C",
    "circulo": "\uEA3B", "aviso": "\uE7BA", "olho": "\uE890", "minimizar": "\uE73F", "repetir": "\uE8EE",
    "voltar": "\uEB9E", "avancar": "\uEB9D",
    "computador": "\uE7F4", "selecionar": "\uE8B3", "lista": "\uE8FD", "tocar_todas": "\uE768",
}
# Se a fonte de ícones não existir, um símbolo comum no lugar (a letra de texto sempre tem estes).
SEM_ICONES = {"play": "▶", "pausa": "II", "parar": "■", "x": "✕", "fechar": "✕", "mais": "+", "menos": "−",
              "circulo": "●", "caixa": "☐", "caixa_cheia": "☑", "bola": "○", "bola_cheia": "●", "certo": "✓",
              "baixo": "▼", "cima": "▲", "configuracoes": "⚙", "voltar": "«", "avancar": "»"}
SALTO = 10   # segundos dos botões de voltar e avançar
VELOCIDADES = (1.0, 1.5, 2.0, 2.5)   # as prontas, para escolher com um clique; de 0,1 em 0,1 nas pontas

TEMAS = {
    "escuro": dict(fundo="#15161A", cartao="#202229", linha="#363A45", texto="#F2F2F2", dica="#B9BDC7",
                   passar="#30343F", ativo="#2B2F3A", trilho="#5A6070", selecionado="#2F5DA8", sobre_selecionado="#FFFFFF",
                   verde="#5BD37F", amarelo="#FFC940", vermelho="#FF7A70", escuro=True),
    "claro": dict(fundo="#EEF0F5", cartao="#FFFFFF", linha="#C9CEDA", texto="#16181D", dica="#4A505C",
                  passar="#E3E8F3", ativo="#E8EEFA", trilho="#A9B0C0", selecionado="#1F5FBF", sobre_selecionado="#FFFFFF",
                  verde="#17793A", amarelo="#8A5D00", vermelho="#B3261E", escuro=False),
    "contraste": dict(fundo="#000000", cartao="#000000", linha="#FFFFFF", texto="#FFFFFF", dica="#FFFFFF",
                      passar="#3A3A3A", ativo="#262626", trilho="#8C8C8C", selecionado="#FFFFFF", sobre_selecionado="#000000",
                      verde="#4DFF88", amarelo="#FFE600", vermelho="#FF9A90", escuro=True),
}
NOMES_TEMAS = {"escuro": "Escuro", "claro": "Claro", "contraste": "Alto contraste"}
# (fundo de botão com letra preta, a mesma cor como letra no escuro, como letra no claro)
DESTAQUES = {"amarelo": ("#FFC940", "#FFC940", "#7A5200"), "azul": ("#7DB8FF", "#7DB8FF", "#1F5FBF"),
             "verde": ("#6FDC90", "#6FDC90", "#17793A"), "lilas": ("#C9B2FF", "#C9B2FF", "#6A3FC0")}
NOMES_DESTAQUES = {"amarelo": "Amarelo", "azul": "Azul", "verde": "Verde", "lilas": "Lilás"}


def tem_foco(w) -> bool:
    return str(w.tk.call("focus")) == str(w)   # focus_get() falha quando há um menu aberto


def cores(cfg: dict | None = None) -> dict:
    cfg = cfg or fala.config()
    c = dict(TEMAS.get(cfg.get("tema"), TEMAS["escuro"]))
    if cfg.get("tema") == "contraste":
        fundo = realce = "#FFE600"
    else:
        d = DESTAQUES.get(cfg.get("destaque"), DESTAQUES["amarelo"])
        fundo, realce = d[0], d[1] if c["escuro"] else d[2]
    return {**c, "destaque": fundo, "sobre_destaque": "#000000", "realce": realce,
            "destaque_claro": misturar(fundo, "#FFFFFF", 0.35)}


def misturar(a: str, b: str, quanto: float) -> str:
    pa, pb = ([int(x[i:i + 2], 16) for i in (1, 3, 5)] for x in (a, b))
    return "#" + "".join(f"{round(m + (n - m) * quanto):02X}" for m, n in zip(pa, pb))


def contraste(a: str, b: str) -> float:
    """Contraste entre duas cores (WCAG): 4,5 é o mínimo para ler com conforto; 7 é ótimo."""
    def luz(x):
        v = [int(x[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        v = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    x, y = sorted((luz(a), luz(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


_familia_icones: dict = {}


def familia_icones(w) -> str:
    """Nome da fonte de ícones deste Windows; vazio se não houver."""
    raiz = str(w.tk)
    if raiz not in _familia_icones:
        # perguntar por cada uma é imediato; pedir a lista de todas as fontes levava 1 segundo
        _familia_icones[raiz] = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets")
                                      if tkfont.Font(w, family=f, size=12).actual("family") == f), "")
    return _familia_icones[raiz]


def fonte_icone(w, tamanho: int) -> tuple:
    return (familia_icones(w) or FAMILIA, tamanho)


_fontes: dict = {}


def fonte_medida(w, familia: str, tamanho: int) -> tkfont.Font:
    """Uma letra que se pode medir, guardada para não ser criada de novo a cada peça."""
    chave = (str(w.tk), familia, tamanho)
    if chave not in _fontes:
        _fontes[chave] = tkfont.Font(w.winfo_toplevel()._root(), family=familia, size=tamanho)
    return _fontes[chave]


def icone(w, nome: str) -> str:
    return ICONES[nome] if familia_icones(w) else SEM_ICONES.get(nome, "•")


def caixa_redonda(tela, x0, y0, x1, y1, r, cor: str, fundo: str, borda: str = "") -> None:
    """Retângulo de cantos redondos. A borda é uma mistura com o fundo: disfarça o serrilhado."""
    r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r,
           x0, y0 + r, x0, y0]
    tela.create_polygon(pts, smooth=True, fill=cor, outline=borda or misturar(cor, fundo, 0.5), width=1)


def barra_de_titulo(janela, escura: bool) -> None:
    """Deixa a barra de título do Windows na cor do tema."""
    try:
        janela.update_idletasks()
        h = ctypes.windll.user32.GetParent(janela.winfo_id())
        v = ctypes.c_int(1 if escura else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(h), 20, ctypes.byref(v), 4)
    except (OSError, AttributeError):
        pass


# --------------------------------------------------------------------------- peças

class Dica:
    """O nome do botão, que aparece quando o mouse para em cima dele."""

    def __init__(self, w, texto: str, c: dict) -> None:
        self.w, self.texto, self.c, self.j, self.vez = w, texto, c, None, None
        w.bind("<Enter>", self._entrou, add="+")
        for ev in ("<Leave>", "<ButtonPress>", "<Destroy>"):
            w.bind(ev, self._saiu, add="+")

    def _entrou(self, _e) -> None:
        self._saiu()
        self.vez = self.w.after(450, self._mostrar)

    def _saiu(self, _e=None) -> None:
        if self.vez:
            try:
                self.w.after_cancel(self.vez)
            except tk.TclError:
                pass
            self.vez = None
        if self.j:
            self.j.destroy()
            self.j = None

    def _mostrar(self) -> None:
        self.vez = None
        if not self.texto or not self.w.winfo_exists():
            return
        j = self.j = tk.Toplevel(self.w, bg=self.c["linha"])
        j.overrideredirect(True)
        j.attributes("-topmost", True)
        tk.Label(j, text=self.texto, font=(FAMILIA, 12), fg=self.c["texto"], bg=self.c["cartao"], padx=10,
                 pady=5).pack(padx=1, pady=1)
        j.update_idletasks()
        x = self.w.winfo_rootx() + (self.w.winfo_width() - j.winfo_reqwidth()) // 2
        y = self.w.winfo_rooty() + self.w.winfo_height() + 6
        if y + j.winfo_reqheight() > self.w.winfo_screenheight() - 48:
            y = self.w.winfo_rooty() - j.winfo_reqheight() - 6
        x = max(4, min(x, self.w.winfo_screenwidth() - j.winfo_reqwidth() - 4))
        j.geometry(f"+{x}+{y}")


class Botao(tk.Canvas):
    """Botão com ícone e/ou texto. tipo: "normal", "principal" (o mais importante da tela) ou "plano" (só o ícone)."""

    def __init__(self, pai, texto: str = "", cmd=None, icone_: str = "", tipo: str = "normal", dica: str = "",
                 c: dict | None = None, tamanho: int = 13, ligado: bool = False, icone_no_fim: bool = False,
                 reserva: str = "") -> None:
        """reserva: outro texto que este botão pode mostrar; a largura já serve para os dois e nada muda de lugar."""
        self.c, self.cmd, self.tipo, self._no_fim, self._reserva = c or cores(), cmd, tipo, icone_no_fim, reserva
        self.texto, self.icone, self.ligado, self.vale = texto, icone_, ligado, True
        super().__init__(pai, bg=pai["bg"], highlightthickness=0, bd=0, cursor="hand2", takefocus=True)
        self.f_texto = fonte_medida(self, FORTE if tipo == "principal" else FAMILIA, tamanho)
        self.f_icone = fonte_medida(self, *fonte_icone(self, tamanho + (3 if not texto else 1)))
        self._mouse = self._apertado = False
        self.bind("<Enter>", lambda e: self._estado(mouse=True))
        self.bind("<Leave>", lambda e: self._estado(mouse=False, apertado=False))
        self.bind("<ButtonPress-1>", lambda e: self._estado(apertado=True))
        self.bind("<ButtonRelease-1>", self._soltou)
        self.bind("<Return>", lambda e: self._acionar())
        self.bind("<space>", lambda e: self._acionar())
        self.bind("<FocusIn>", lambda e: self._desenhar())
        self.bind("<FocusOut>", lambda e: self._desenhar())
        self.dica = Dica(self, dica, self.c) if dica else None
        self._medir()

    def mudar(self, **k) -> None:
        """texto, icone, ligado, vale ou dica: só redesenha se mudou."""
        antes = (self.texto, self.icone, self.ligado, self.vale)
        self.texto, self.icone = k.get("texto", self.texto), k.get("icone", self.icone)
        self.ligado, self.vale = k.get("ligado", self.ligado), k.get("vale", self.vale)
        if "dica" in k and self.dica:
            self.dica.texto = k["dica"]
        if antes != (self.texto, self.icone, self.ligado, self.vale):
            self.configure(cursor="hand2" if self.vale else "arrow")
            self._medir()

    def _medir(self) -> None:
        alto = self.f_texto.metrics("linespace")
        self._folga = round(alto * 0.62)
        li = self.f_icone.measure(icone(self, self.icone)) if self.icone else 0
        lt = self.f_texto.measure(self.texto) if self.texto else 0
        meio = round(alto * 0.4) if li and lt else 0
        self.h = round(alto * 1.72)
        maior = max(lt, self.f_texto.measure(self._reserva)) if self._reserva else lt
        self.w = max(self.h, li + maior + meio + 2 * self._folga) if lt else self.h + round(alto * 0.15)
        self._li, self._lt, self._meio = li, lt, meio
        self.configure(width=self.w, height=self.h)
        self._desenhar()

    def _estado(self, mouse=None, apertado=None) -> None:
        self._mouse = self._mouse if mouse is None else mouse
        self._apertado = self._apertado if apertado is None else apertado
        self._desenhar()

    def _desenhar(self) -> None:
        c, fundo = self.c, self["bg"]
        self.delete("all")
        if self.tipo == "principal":
            cor, letra = (c["destaque_claro"] if self._mouse else c["destaque"]), c["sobre_destaque"]
        elif self.ligado:
            cor, letra = c["selecionado"], c["sobre_selecionado"]
        elif self.tipo == "plano":
            cor, letra = (c["passar"] if self._mouse else fundo), (c["realce"] if self._mouse else c["texto"])
        else:
            cor, letra = (c["passar"] if self._mouse else c["ativo"]), c["texto"]
        if not self.vale:
            cor, letra = fundo, misturar(c["dica"], fundo, 0.35)
        foco = tem_foco(self)
        borda = c["realce"] if foco else (c["linha"] if self.tipo == "normal" and not self.ligado else "")
        if cor != fundo or borda:
            caixa_redonda(self, 1, 1, self.w - 2, self.h - 2, 9, cor, fundo, borda)
            if foco:
                caixa_redonda(self, 2, 2, self.w - 3, self.h - 3, 8, cor, fundo, borda)
        x, y = (self.w - self._li - self._meio - self._lt) // 2, self.h // 2 + (1 if self._apertado else 0)
        xi, xt = (x + self._lt + self._meio, x) if self._no_fim else (x, x + self._li + self._meio)
        if self.icone:
            self.create_text(xi, y, text=icone(self, self.icone), font=self.f_icone, fill=letra, anchor="w")
        if self.texto:
            self.create_text(xt, y, text=self.texto, font=self.f_texto, fill=letra, anchor="w")

    def _soltou(self, e) -> None:
        estava, self._apertado = self._apertado, False
        self._desenhar()
        if estava and 0 <= e.x < self.w and 0 <= e.y < self.h:
            self._acionar()

    def _acionar(self) -> None:
        if self.vale and self.cmd:
            self.cmd()


def nova_velocidade(v: float, passo: float) -> float:
    return min(VELOCIDADE_MAX, max(VELOCIDADE_MIN, round(v + passo, 1)))


def pintar_velocidades(t, x: int, y0: int, y1: int, v: float, c: dict, fundo: str, fonte, p, mouse=None,
                       lado: int = 42, casa: int = 40) -> list[tuple]:
    """−0,1 [ 1× 1,5× 2× 2,5× ] +0,1, com a de agora marcada. Se ela não é uma das prontas, ganha uma casa no meio
    das outras; a largura total é sempre a mesma, para o "+0,1" não fugir do mouse.
    Devolve as partes que recebem clique: (x0, x1, chave, velocidade nova, dica). A última termina no fim do desenho."""
    valores = sorted({*VELOCIDADES, v})
    a, b = x + p(lado), x + p(lado) + p(casa) * 5
    fim, meio, partes = b + p(lado), (y0 + y1) / 2, []
    for x0, x1, passo, chave, dica in ((x, a, -0.1, "devagar", "Um pouco mais devagar"), (b, fim, 0.1, "rapido", "Um pouco mais rápido")):
        nova = nova_velocidade(v, passo)
        if mouse == chave and nova != v:
            caixa_redonda(t, x0 + p(2), y0 + p(2), x1 - p(2), y1 - p(2), p(7), c["passar"], fundo)
        t.create_text((x0 + x1) / 2, meio, text=("−" if passo < 0 else "+") + "0,1", font=fonte,
                      fill=c["trilho"] if nova == v else c["texto"])
        partes.append((x0, x1, chave, nova, dica))
    caixa_redonda(t, a, y0 + p(1), b, y1 - p(1), p(9), c["ativo"], fundo, c["linha"])
    for i, valor in enumerate(valores):
        x0, x1 = a + (b - a) * i // len(valores), a + (b - a) * (i + 1) // len(valores)
        chave = ("velocidade", valor)
        if valor == v or mouse == chave:
            caixa_redonda(t, x0 + p(3), y0 + p(4), x1 - p(3), y1 - p(4), p(7), c["selecionado"] if valor == v else c["passar"], c["ativo"])
        t.create_text((x0 + x1) / 2, meio, text=vezes(valor), font=fonte, fill=c["sobre_selecionado"] if valor == v else c["texto"])
        partes.append((x0, x1, chave, valor, ""))
    return partes


class Velocidade(tk.Canvas):
    """O mesmo controle como peça de janela. No teclado, setas para os lados."""

    def __init__(self, pai, v: float, ao_mudar, c: dict, tamanho: int = 12) -> None:
        self.v, self.ao_mudar, self.c, self.mouse, self._partes = v, ao_mudar, c, None, []
        super().__init__(pai, bg=pai["bg"], highlightthickness=0, bd=0, cursor="hand2", takefocus=True)
        self.fonte = fonte_medida(self, FAMILIA, tamanho)
        self.h = round(self.fonte.metrics("linespace") * 1.72)
        self.casa = self.fonte.measure("2,5×") + 10 * self.winfo_fpixels("1i") / 96
        self.configure(height=self.h, width=round(self.casa) * 7 + 2)
        self.bind("<Motion>", lambda e: self._passar(self._achar(e)))
        self.bind("<Leave>", lambda e: self._passar(None))
        self.bind("<Button-1>", self._clicou)
        for tecla, d in (("<Left>", -0.1), ("<minus>", -0.1), ("<Right>", 0.1), ("<plus>", 0.1)):
            self.bind(tecla, lambda e, d=d: self._por(nova_velocidade(self.v, d)))
        for ev in ("<FocusIn>", "<FocusOut>"):
            self.bind(ev, lambda e: self._desenhar())
        self.dica = Dica(self, "Velocidade da fala", c)
        self._desenhar()

    def definir(self, v: float) -> None:
        if v != self.v:
            self.v = v
            self._desenhar()

    def _desenhar(self) -> None:
        self.delete("all")
        k = round(self.casa)
        self._partes = pintar_velocidades(self, 0, 0, self.h, self.v, self.c, self["bg"], self.fonte, lambda n: round(n * self.casa / 40),
                                          self.mouse, 40, 40)
        if tem_foco(self):
            self.create_rectangle(1, 1, k * 7 - 1, self.h - 1, outline=self.c["realce"], width=2)

    def _achar(self, e):
        return next((parte for parte in self._partes if parte[0] <= e.x < parte[1]), None)

    def _passar(self, parte) -> None:
        chave = parte and parte[2]
        if chave != self.mouse:
            self.mouse = chave
            self._desenhar()

    def _clicou(self, e) -> None:
        parte = self._achar(e)
        if parte:
            self._por(parte[3])

    def _por(self, v: float) -> None:
        if v != self.v:
            self.definir(v)
            self.ao_mudar(v)


def quebrar(rotulo: tk.Label, larg: int) -> None:
    """O texto quebra na largura que tem. `larg` é a largura já esperada (0 = não sei): acertar de primeira evita
    refazer a página inteira uma vez para cada texto."""
    if larg:
        rotulo.configure(wraplength=max(80, larg))
    rotulo._quebra = max(80, larg) if larg else 0

    def ajustar(e) -> None:
        cabe = max(80, e.width - 4)
        if not cabe - 48 <= rotulo._quebra <= cabe:
            rotulo._quebra = cabe - 8
            rotulo.configure(wraplength=rotulo._quebra)
    rotulo.bind("<Configure>", ajustar)


class Linha(tk.Canvas):
    """Uma linha desenhada inteira numa peça só. Cada peça do Windows demora para nascer: uma página com cem delas levava
    mais de um segundo para abrir. Quem herda escreve pintar(larg), que devolve a altura usada."""

    def __init__(self, pai, c: dict, clicavel: bool = True) -> None:
        self.c, self.mouse, self.larg, self.alto = c, None, getattr(pai, "larg", 0) or 420, 0
        super().__init__(pai, bg=pai["bg"], highlightthickness=0, bd=0, takefocus=clicavel, width=10,
                         cursor="hand2" if clicavel else "arrow")
        self.base = pai["bg"]
        self.bind("<Configure>", self._mudou_de_tamanho)
        if clicavel:
            self.bind("<Motion>", lambda e: self._passar(self.achar(e)))
            self.bind("<Leave>", lambda e: self._passar(None))
            for ev in ("<FocusIn>", "<FocusOut>"):
                self.bind(ev, lambda e: self.desenhar())

    def px(self, v: float) -> int:
        return round(v * self.winfo_fpixels("1i") / 96)

    def fonte(self, familia: str, tamanho: int) -> tkfont.Font:
        return fonte_medida(self, familia, tamanho)

    def _mudou_de_tamanho(self, e) -> None:
        if e.width != self.larg:
            self.larg = e.width
            self.desenhar()

    def desenhar(self) -> None:
        self.delete("all")
        alto = self.pintar(self.larg)
        if alto != self.alto:
            self.alto = alto
            self.configure(height=alto)

    def pintar(self, larg: int) -> int:
        raise NotImplementedError

    def texto(self, x: int, y: int, larg: int, texto: str, familia: str, tamanho: int, cor: str) -> int:
        """Escreve quebrando na largura; devolve onde o texto termina."""
        id_ = self.create_text(x, y, text=texto, font=self.fonte(familia, tamanho), fill=cor, anchor="nw", width=max(60, larg))
        return self.bbox(id_)[3]

    def achar(self, e):
        return "linha"

    def _passar(self, onde) -> None:
        if onde != self.mouse:
            self.mouse = onde
            self.desenhar()


class Opcao(Linha):
    """Uma linha para escolher. Com `valor`, é uma opção entre várias; sem, liga e desliga."""
    LIGA = object()

    def __init__(self, pai, var: tk.Variable, texto: str, ao_mudar, valor=LIGA, c: dict | None = None, cor: str = "") -> None:
        super().__init__(pai, c or cores())
        self.var, self.valor, self.ao_mudar, self.nome = var, valor, ao_mudar, texto
        self.cor = cor or self.c["texto"]
        for ev in ("<Button-1>", "<space>", "<Return>"):
            self.bind(ev, self._clicou)
        self._traco = var.trace_add("write", lambda *_: self.desenhar())
        self.bind("<Destroy>", self._sair)
        self.desenhar()

    def _sair(self, _e) -> None:
        try:
            self.var.trace_remove("write", self._traco)
        except tk.TclError:
            pass

    @property
    def ligada(self) -> bool:
        return bool(self.var.get()) if self.valor is self.LIGA else self.var.get() == self.valor

    def pintar(self, larg: int) -> int:
        c, p, ligada = self.c, self.px, self.ligada
        par = ("caixa", "caixa_cheia") if self.valor is self.LIGA else ("bola", "bola_cheia")
        x = p(40)
        fim = self.texto(x, p(7), larg - x - p(8), self.nome, FORTE if ligada else FAMILIA, 13, self.cor)
        self.create_text(p(8), p(7) + self.fonte(FAMILIA, 13).metrics("linespace") // 2, text=icone(self, par[ligada]), anchor="w",
                         font=fonte_icone(self, 15), fill=c["realce"] if ligada else c["dica"])
        alto = fim + p(7)
        foco = tem_foco(self)
        if self.mouse or foco:
            self.tag_lower(self.create_rectangle(0, 0, larg - 1, alto - 1, fill=c["passar"] if self.mouse else self.base,
                                                 outline=c["realce"] if foco else c["passar"]))
        return alto

    def _clicou(self, _e=None) -> None:
        if self.valor is self.LIGA:
            self.var.set(not self.var.get())
        elif self.ligada:
            return
        else:
            self.var.set(self.valor)
        self.ao_mudar()


class Passo(Linha):
    """Uma medida com − e +: anda por uma lista de valores com nome. No teclado, setas para os lados."""

    def __init__(self, pai, titulo: str, valores: list[tuple], atual, ao_mudar, explica: str = "",
                 c: dict | None = None, risco: bool = False) -> None:
        super().__init__(pai, c or cores())
        self.titulo, self.explica, self.ao_mudar, self.risco = titulo, explica, ao_mudar, risco
        self.valores = sorted(valores, key=lambda v: (v[0] < 0, v[0]))  # "nunca" (-1) por último
        so_valores = [v for v, _ in self.valores]
        self.i = so_valores.index(atual) if atual in so_valores else \
            min(range(len(so_valores)), key=lambda i: (abs(so_valores[i] - atual), i))
        self._areas: dict[str, tuple[int, int]] = {}
        self.bind("<Button-1>", lambda e: self._andar({"menos": -1, "mais": 1}.get(self.achar(e), 0)))
        for tecla, d in (("<Left>", -1), ("<minus>", -1), ("<Right>", 1), ("<plus>", 1), ("<space>", 1)):
            self.bind(tecla, lambda e, d=d: self._andar(d))
        self.desenhar()

    def achar(self, e):
        return next((k for k, (a, b) in self._areas.items() if a <= e.x < b and e.y < self._ate), None)

    def pintar(self, larg: int) -> int:
        c, p = self.c, self.px
        topo = p(8) if self.risco else 0
        if self.risco:
            self.create_line(0, 0, larg, 0, fill=c["linha"])
        lado, meio = p(36), p(176)
        x0 = larg - 2 * lado - meio
        self._areas, self._ate = {"menos": (x0, x0 + lado), "mais": (larg - lado, larg)}, topo + p(36)
        for nome, vale in (("menos", self.i > 0), ("mais", self.i < len(self.valores) - 1)):
            a, b = self._areas[nome]
            em = self.mouse == nome and vale
            caixa_redonda(self, a + 1, topo + 1, b - 2, topo + p(34), p(8), c["passar"] if em else c["ativo"] if vale else self.base,
                          self.base, c["linha"])
            self.create_text((a + b) // 2, topo + p(17), text=icone(self, nome), font=fonte_icone(self, 13),
                             fill=c["texto"] if vale else misturar(c["dica"], self.base, 0.35))
        self.create_text(x0 + lado + meio // 2, topo + p(17), text=self.valores[self.i][1], font=self.fonte(FORTE, 13), fill=c["texto"])
        if tem_foco(self):
            self.create_rectangle(x0 + lado + p(4), topo + p(2), larg - lado - p(5), topo + p(33), outline=c["realce"])
        fim = self.texto(0, topo + p(5), x0 - p(14), self.titulo, FAMILIA, 13, c["texto"])
        if self.explica:
            fim = self.texto(0, fim + p(1), x0 - p(14), self.explica, FAMILIA, 12, c["dica"])
        return max(fim + p(6), topo + p(40))

    def _andar(self, d: int) -> str:
        self.focus_set()
        novo = max(0, min(self.i + d, len(self.valores) - 1))
        if novo != self.i:
            self.i = novo
            self.desenhar()
            self.ao_mudar(self.valores[novo][0])
        return "break"


class Tecla(Linha):
    """Uma tecla (ou botão do fone) e o que ela faz."""

    def __init__(self, pai, tecla: str, acao: str, c: dict) -> None:
        super().__init__(pai, c, clicavel=False)
        self.tecla, self.acao = tecla, acao
        self.desenhar()

    def pintar(self, larg: int) -> int:
        c, p, w = self.c, self.px, self.px(178)
        fim = self.texto(w + p(14), p(6), larg - w - p(20), self.acao, FAMILIA, 13, c["texto"])
        caixa_redonda(self, 1, p(3), w, p(33), p(8), c["ativo"], self.base)
        self.create_text(w // 2, p(18), text=self.tecla, font=self.fonte(FORTE, 12), fill=c["texto"])
        return max(fim + p(6), p(38))


class Menu(Linha):
    """As páginas de uma janela, uma embaixo da outra. itens: [(chave, nome, ícone)]"""

    def __init__(self, pai, itens: list[tuple], atual: str, ao_mudar, c: dict) -> None:
        super().__init__(pai, c)
        self.itens, self.atual, self.ao_mudar = itens, atual, ao_mudar
        f = self.fonte(FAMILIA, 13)
        self.larg = max(f.measure(n) for _, n, _ in itens) + self.px(48 + 22)
        self.configure(width=self.larg)
        self.bind("<Button-1>", lambda e: (self.focus_set(), self.escolher(self.achar(e))))
        self.bind("<Up>", lambda e: self._andar(-1))
        self.bind("<Down>", lambda e: self._andar(1))
        self.desenhar()

    def achar(self, e):
        i = e.y // self.px(42)
        return self.itens[i][0] if 0 <= i < len(self.itens) else None

    def _andar(self, d: int) -> str:
        chaves = [k for k, *_ in self.itens]
        self.escolher(chaves[(chaves.index(self.atual) + d) % len(chaves)])
        return "break"

    def escolher(self, chave) -> None:
        if chave and chave != self.atual:
            self.atual = chave
            self.desenhar()
            self.ao_mudar(chave)

    def pintar(self, larg: int) -> int:
        c, p, h = self.c, self.px, self.px(42)
        for i, (chave, nome, icone_) in enumerate(self.itens):
            y, ativa = i * h, chave == self.atual
            if ativa or chave == self.mouse:
                caixa_redonda(self, 0, y + 1, larg - 1, y + h - p(3), p(8), c["selecionado"] if ativa else c["passar"], self.base,
                              c["realce"] if ativa and tem_foco(self) else "")
            letra = c["sobre_selecionado"] if ativa else c["texto"]
            self.create_text(p(24), y + h // 2 - 1, text=icone(self, icone_), font=fonte_icone(self, 15), fill=letra)
            self.create_text(p(48), y + h // 2 - 1, text=nome, font=self.fonte(FAMILIA, 13), fill=letra, anchor="w")
        return h * len(self.itens)


class Barra(tk.Canvas):
    """Barra de rolagem fina, na cor do tema. Some quando não precisa."""

    def __init__(self, pai, comando, c: dict, largura: int = 14) -> None:
        super().__init__(pai, width=largura, bg=pai["bg"], highlightthickness=0, bd=0)
        self.comando, self.c, self.larg = comando, c, largura
        self.a, self.b, self._pega = 0.0, 1.0, None
        self.bind("<Configure>", lambda e: self._desenhar())
        self.bind("<ButtonPress-1>", self._apertou)
        self.bind("<B1-Motion>", self._arrastou)
        self.bind("<Enter>", lambda e: self._desenhar(True))
        self.bind("<Leave>", lambda e: self._desenhar())

    def set(self, a, b) -> None:
        self.a, self.b = float(a), float(b)
        self._desenhar()

    def _desenhar(self, mouse: bool = False) -> None:
        self.delete("all")
        if self.b - self.a >= 0.999:
            return
        h = self.winfo_height()
        y0, y1 = self.a * h, max(self.b * h, self.a * h + 28)
        caixa_redonda(self, 4, y0 + 2, self.larg - 3, min(y1, h) - 2, 4, self.c["dica"] if mouse else self.c["trilho"], self["bg"])

    def _apertou(self, e) -> None:
        h = max(1, self.winfo_height())
        f = e.y / h
        if not self.a <= f <= self.b:
            self.comando("moveto", max(0.0, f - (self.b - self.a) / 2))
        self._pega = f - self.a if self.a <= f <= self.b else (self.b - self.a) / 2

    def _arrastou(self, e) -> None:
        if self._pega is not None:
            self.comando("moveto", max(0.0, e.y / max(1, self.winfo_height()) - self._pega))


class Rolagem(tk.Frame):
    """Uma área que rola quando o conteúdo não cabe. Ponha as coisas em .dentro."""

    def __init__(self, pai, c: dict, bg: str = "") -> None:
        super().__init__(pai, bg=bg or pai["bg"])
        self.tela = tk.Canvas(self, bg=self["bg"], highlightthickness=0, bd=0, width=100, height=100)
        self.barra = Barra(self, self.tela.yview, c)
        self.barra.pack(side="right", fill="y")
        self.tela.pack(side="left", fill="both", expand=True)
        self.dentro = tk.Frame(self.tela, bg=self["bg"])
        quadro = self.tela.create_window(0, 0, window=self.dentro, anchor="nw")
        self.tela.configure(yscrollcommand=self.barra.set)
        self.tela.bind("<Configure>", lambda e: (self.tela.itemconfigure(quadro, width=e.width), self._ajustar()))
        self.dentro.bind("<Configure>", lambda e: self._ajustar())

    def _ajustar(self) -> None:
        alto = max(self.dentro.winfo_reqheight(), 1)
        self.tela.configure(scrollregion=(0, 0, 1, alto))
        if alto <= self.tela.winfo_height():
            self.tela.yview_moveto(0)

    def rolar(self, e) -> None:
        if self.dentro.winfo_reqheight() > self.tela.winfo_height():
            self.tela.yview_scroll(round(-e.delta / 40), "units") if self.tela["yscrollincrement"] else \
                self.tela.yview_moveto(self.tela.yview()[0] - e.delta / 120 * 60 / max(1, self.dentro.winfo_reqheight()))

    def mostrar(self, w) -> None:
        """Quem anda pelo teclado sempre vê onde está."""
        if not str(w).startswith(str(self.dentro)):
            return
        y = w.winfo_rooty() - self.dentro.winfo_rooty()
        total, topo, visto = max(1, self.dentro.winfo_reqheight()), self.tela.canvasy(0), self.tela.winfo_height()
        if y < topo:
            self.tela.yview_moveto(max(0, y - 20) / total)
        elif y + w.winfo_height() > topo + visto:
            self.tela.yview_moveto((y + w.winfo_height() - visto + 20) / total)


def cartao(pai, titulo: str, c: dict, icone_: str = "") -> tk.Frame:
    """Um bloco com título. Devolve o espaço de dentro."""
    dentro = tk.Frame(pai, bg=c["cartao"], padx=16, pady=12, highlightthickness=1, highlightbackground=c["linha"])
    dentro.pack(fill="x", pady=(0, 14))
    if getattr(pai, "larg", 0):
        dentro.larg = pai.larg - 34
    f = fonte_medida(pai, FORTE, 15)
    alto = f.metrics("linespace") + 8
    topo = tk.Canvas(dentro, bg=c["cartao"], height=alto, width=10, highlightthickness=0, bd=0)
    topo.pack(fill="x", pady=(0, 6))
    x = 0
    if icone_:
        topo.create_text(0, alto // 2, text=icone(pai, icone_), font=fonte_icone(pai, 16), fill=c["realce"], anchor="w")
        x = fonte_medida(pai, fonte_icone(pai, 16)[0], 16).measure(icone(pai, icone_)) + 12
    topo.create_text(x, alto // 2, text=titulo, font=f, fill=c["texto"], anchor="w")
    return dentro


def explicacao(pai, texto: str, c: dict, topo: int = 6) -> tk.Label:
    l = tk.Label(pai, text=texto, font=(FAMILIA, 12), fg=c["dica"], bg=pai["bg"], anchor="w", justify="left")
    l.pack(fill="x", pady=(topo, 0))
    quebrar(l, getattr(pai, "larg", 0) and pai.larg - 8)
    return l


class Fluxo(tk.Frame):
    """Põe as peças lado a lado e passa para a linha de baixo quando não cabe."""

    def __init__(self, pai, espaco: int = 8, linha: int = 8) -> None:
        super().__init__(pai, bg=pai["bg"], height=1)
        self.espaco, self.linha, self._larg, self._pecas = espaco, linha, 0, []
        self._marcado = False
        self.bind("<Configure>", lambda e: self._depois(e.width))

    def por(self, w, antes: int = 0):
        """`antes`: folga extra à esquerda, para separar grupos."""
        self._pecas.append((w, antes))
        w.bind("<Configure>", lambda e: self._depois(self._larg), add="+")
        return w

    def total(self) -> int:
        """A largura que tudo ocupa numa linha só."""
        return sum(w.winfo_reqwidth() + antes for w, antes in self._pecas) + self.espaco * (len(self._pecas) - 1)

    def _depois(self, larg: int) -> None:
        self._larg = larg
        if not self._marcado:   # várias peças mudaram juntas: arruma uma vez só
            self._marcado = True
            self.after_idle(self._arrumar_ja)

    def _arrumar_ja(self) -> None:
        self._marcado = False
        self._arrumar(self._larg)

    def _arrumar(self, larg: int) -> None:
        if larg < 2:
            return
        self._larg = larg
        linhas, x = [[]], 0
        for w, antes in self._pecas:
            lw = w.winfo_reqwidth()
            if linhas[-1] and x + antes + lw > larg:
                linhas.append([])
                x = 0
            x += antes if linhas[-1] else 0
            linhas[-1].append((w, x))
            x += lw + self.espaco
        y = 0
        for l in linhas:
            alto = max((w.winfo_reqheight() for w, _ in l), default=0)
            for w, x in l:
                w.place(x=x, y=y + (alto - w.winfo_reqheight()) // 2)
            y += alto + self.linha
        self.configure(height=max(1, y - self.linha))


def campo(pai, c: dict, texto: tk.StringVar, largura: int = 24) -> tk.Entry:
    return tk.Entry(pai, textvariable=texto, font=(FAMILIA, 13), fg=c["texto"], bg=c["ativo"], insertbackground=c["texto"],
                    selectbackground=c["selecionado"], selectforeground=c["sobre_selecionado"], relief="flat", bd=0, width=largura,
                    highlightthickness=1, highlightbackground=c["linha"], highlightcolor=c["realce"])


class Escolha(Botao):
    """Botão que abre uma lista de escolhas. itens: [(valor, nome)]; None separa."""

    def __init__(self, pai, itens, atual, ao_mudar, c: dict, dica: str = "", tamanho: int = 13, maximo: int = 30,
                 curto: bool = False) -> None:
        """curto: no botão vai só o nome, sem a explicação que vem depois do ponto (·)."""
        self.itens, self.atual, self.ao_mudar, self.maximo, self.curto = itens, atual, ao_mudar, maximo, curto
        super().__init__(pai, self._nome(), self._abrir, "baixo", dica=dica, c=c, tamanho=tamanho)

    _aberto = None

    def _nome(self) -> str:
        n = next((i[1] for i in self.itens if i and i[0] == self.atual), str(self.atual))
        n = n.split("·")[0].strip() if self.curto else n
        return n if len(n) <= self.maximo else n[:self.maximo - 1] + "…"

    def definir(self, valor) -> None:
        self.atual = valor
        self.mudar(texto=self._nome())

    def _abrir(self) -> None:
        c = self.c
        if self._aberto:
            self._aberto.destroy()   # senão cada abertura deixaria um menu na memória
        self._aberto = m = tk.Menu(self, tearoff=False, font=(FAMILIA, 13), bg=c["cartao"], fg=c["texto"], bd=0, relief="flat",
                    activebackground=c["selecionado"], activeforeground=c["sobre_selecionado"], activeborderwidth=4)
        for item in self.itens:
            if item is None:
                m.add_separator()
                continue
            m.add_command(label=("●  " if item[0] == self.atual else "     ") + item[1], command=lambda v=item[0]: self._escolheu(v))
        x, y = self.winfo_rootx(), self.winfo_rooty() + self.winfo_height()
        if y + m.winfo_reqheight() > self.winfo_screenheight() - 48:   # no rodapé, a lista abre para cima
            y = max(0, self.winfo_rooty() - m.winfo_reqheight())
        m.tk_popup(x, y)
        m.grab_release()

    def _escolheu(self, valor) -> None:
        if valor != self.atual:
            self.definir(valor)
            self.ao_mudar(valor)


class Janela(tk.Toplevel):
    """Base das janelas do app: mesma cara, lembra o tamanho e o lugar, Esc fecha, troca de tema na hora.
    Quem herda escreve montar()."""
    NOME, TITULO, TAMANHO, MINIMO = "", "", (900, 640), (640, 420)

    def __init__(self, telas) -> None:
        super().__init__(telas.raiz)
        self.telas, self.caixa, self.tocador = telas, telas.caixa, telas.tocador
        self.withdraw()
        self.title(self.TITULO)
        self.escala = self.winfo_fpixels("1i") / 96
        self.minsize(*(round(v * self.escala) for v in self.MINIMO))
        self._por_no_lugar()
        try:
            from bandeja import arquivo_do_icone
            self.iconbitmap(arquivo_do_icone("verde"))
        except Exception:  # noqa: BLE001
            pass
        self.bind("<Escape>", lambda e: self.fechar())
        self.bind("<MouseWheel>", self._rolou)
        self.bind("<FocusIn>", self._focou)
        self.protocol("WM_DELETE_WINDOW", self.fechar)
        self.rolagens: list[Rolagem] = []
        self.remontar()

    def _por_no_lugar(self) -> None:
        l, a = (round(v * self.escala) for v in self.TAMANHO)
        lt, at = self.winfo_screenwidth(), self.winfo_screenheight()
        x, y = None, None
        g = (fala.config().get("janelas") or {}).get(self.NOME)
        if isinstance(g, list) and len(g) == 4 and all(isinstance(v, int) for v in g):
            l, a, x, y = g
        l, a = min(l, lt - 20), min(a, at - 100)
        if x is None or not (-20 <= x <= lt - 120 and 0 <= y <= at - 120):
            x, y = (lt - l) // 2, max(0, (at - a) // 2 - 30)
        self.geometry(f"{l}x{a}+{x}+{y}")
        self._larg_inicial = l

    def remontar(self) -> None:
        self.c = cores()
        self.configure(bg=self.c["fundo"])
        for w in self.winfo_children():
            w.destroy()
        self.rolagens = []
        self.montar()
        barra_de_titulo(self, self.c["escuro"])

    def montar(self) -> None:
        raise NotImplementedError

    def receber(self, **dados) -> None:
        """Dados de quem pediu para abrir (qual mensagem, qual página)."""

    def atualizar(self) -> None:
        """Chamado várias vezes por segundo enquanto a janela existe."""

    def mostrar(self) -> None:
        self.deiconify()
        if self.state() == "iconic":
            self.state("normal")
        self.lift()
        ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(ctypes.windll.user32.GetParent(self.winfo_id())))
        self.focus_force()

    def fechar(self) -> None:
        if self.state() == "normal":
            g = [self.winfo_width(), self.winfo_height(), self.winfo_x(), self.winfo_y()]
            janelas = fala.config().get("janelas")
            try:
                fala.salvar_config(janelas={**(janelas if isinstance(janelas, dict) else {}), self.NOME: g})
            except OSError:
                pass
        self.destroy()

    @property
    def larg(self) -> int:
        """Largura da janela, mesmo antes de ela aparecer."""
        return self.winfo_width() if self.winfo_ismapped() else self._larg_inicial

    def rolagem(self, pai, bg: str = "") -> Rolagem:
        r = Rolagem(pai, self.c, bg)
        self.rolagens.append(r)
        return r

    def _rolou(self, e) -> None:
        w = self.winfo_containing(e.x_root, e.y_root)
        for r in self.rolagens:
            if w is not None and str(w).startswith(str(r)) and r.winfo_ismapped():
                r.rolar(e)

    def _focou(self, e) -> None:
        for r in self.rolagens:
            if r.winfo_exists() and r.winfo_ismapped():
                r.mostrar(e.widget)


def quando(t: float, agora: float) -> str:
    """'hoje, 11:09', 'ontem, 18:30' ou '22/12, 09:15'."""
    import time as _t
    d, h = _t.localtime(t), _t.localtime(agora)
    hora = _t.strftime("%H:%M", d)
    if d[:3] == h[:3]:
        return f"hoje, {hora}"
    if d[:3] == _t.localtime(agora - 86400)[:3]:
        return f"ontem, {hora}"
    return _t.strftime("%d/%m, ", d) + hora


def tempo(segundos: float) -> str:
    s = int(max(0, segundos))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def vezes(v: float) -> str:
    """1.25 -> '1,25×'"""
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",") + "×"

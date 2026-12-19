"""Tela de configurações: visual limpo, alto contraste, letras de 12pt para cima e linguagem simples.

Abre pelo botão "Configurações" do app, ou sozinha: pythonw configuracoes.py
Cada mudança vale na hora (o narrador relê as configurações a cada mensagem).
"""
from __future__ import annotations

import os
import tkinter as tk

import fala
import iniciar_com_windows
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

MODOS = [("completa", "Ler a resposta inteira"),
         ("curta", "Só avisar que terminou"),
         ("desligada", "Não ler nada")]


class Configuracoes(tk.Toplevel):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.title("Configurações")
        self.configure(bg=FUNDO)
        self.resizable(False, False)
        c = fala.config()

        # --- Cabeçalho
        topo = tk.Frame(self, bg=FUNDO)
        topo.pack(fill="x", padx=28, pady=(22, 6))
        tk.Label(topo, text="Configurações", font=F_CABECALHO, fg=TEXTO, bg=FUNDO).pack(anchor="w")
        tk.Label(topo, text="Tudo o que você muda aqui vale na hora.", font=F_SUB, fg=DICA, bg=FUNDO).pack(anchor="w")

        corpo = tk.Frame(self, bg=FUNDO)
        corpo.pack(fill="both", padx=20, pady=(6, 0))
        esq, dir_ = tk.Frame(corpo, bg=FUNDO), tk.Frame(corpo, bg=FUNDO)
        esq.grid(row=0, column=0, sticky="n", padx=8)
        dir_.grid(row=0, column=1, sticky="n", padx=8)
        ter = tk.Frame(corpo, bg=FUNDO)
        ter.grid(row=0, column=2, sticky="n", padx=8)

        # --- Voz
        bloco = self._cartao(esq, "Voz que lê as respostas")
        self.var_voz = tk.StringVar(value=c["voz"])
        for vid, nome, desc in vozes.catalogo():
            self._opcao(bloco, self.var_voz, vid, f"{nome}  ·  {desc}", self._mudou_voz)
        self._dica(bloco, "As vozes naturais precisam de internet: o texto da resposta vai para a Microsoft "
                          "virar fala. A voz Maria funciona sem internet.")

        # --- Velocidade
        bloco = self._cartao(esq, "Velocidade da fala")
        linha = tk.Frame(bloco, bg=CARTAO)
        linha.pack(fill="x", pady=(2, 0))
        self.var_vel = tk.DoubleVar(value=c["velocidade"])
        self._botao(linha, "−  Mais devagar", lambda: self._passo(-0.1), secundario=True).pack(side="left")
        self.lbl_vel = tk.Label(linha, fg=TEXTO, bg=CARTAO, width=6, font=F_NUMERO)
        self.lbl_vel.pack(side="left", padx=10)
        self._botao(linha, "+  Mais rápido", lambda: self._passo(+0.1), secundario=True).pack(side="left")
        self._botao(linha, "▶  Ouvir exemplo", self._exemplo).pack(side="right")
        self._mostrar_vel()

        # --- Modo de leitura
        bloco = self._cartao(dir_, "Quando o Claude termina")
        self.var_modo = tk.StringVar(value=fala.modo())
        for valor, texto in MODOS:
            self._opcao(bloco, self.var_modo, valor, texto, lambda: fala.definir_modo(self.var_modo.get()))

        # --- Conversa
        bloco = self._cartao(dir_, "Responder à conversa que avisou")
        self._dica(bloco, "Se você tocar o play logo depois de um aviso, o app abre a conversa que avisou. "
                          "Depois do prazo, a resposta vai para a conversa aberta.", topo=False)
        self.var_prazo = tk.IntVar(value=int(c.get("prazo_conversa", 5)))
        for m in (0, 2, 5, 10):
            self._opcao(bloco, self.var_prazo, m, "Nunca trocar de conversa" if m == 0 else f"Até {m} minutos depois",
                        lambda: fala.salvar_config(prazo_conversa=self.var_prazo.get()))

        # --- Com ou sem fone
        bloco = self._cartao(ter, "Ler as respostas")
        self.var_sem_fone = tk.BooleanVar(value=bool(c.get("ler_sem_fone", True)))
        self._opcao(bloco, self.var_sem_fone, True, "Sempre (fone ou caixa de som)",
                    lambda: fala.salvar_config(ler_sem_fone=True))
        self._opcao(bloco, self.var_sem_fone, False, "Só quando um fone estiver conectado",
                    lambda: fala.salvar_config(ler_sem_fone=False))

        # --- Ao fechar
        bloco = self._cartao(ter, "Ao fechar a janela no X")
        self.var_fechar = tk.StringVar(value=c.get("ao_fechar", "perguntar"))
        for valor, texto in (("perguntar", "Perguntar o que fazer"), ("bandeja", "Esconder perto do relógio"),
                             ("encerrar", "Encerrar o app")):
            self._opcao(bloco, self.var_fechar, valor, texto, lambda: fala.salvar_config(ao_fechar=self.var_fechar.get()))

        # --- Iniciar com o Windows
        bloco = self._cartao(ter, "Ao ligar o computador")
        self.var_inicio = tk.BooleanVar(value=os.path.exists(iniciar_com_windows.ATALHO))
        tk.Checkbutton(bloco, text="  Abrir este app sozinho, minimizado", variable=self.var_inicio,
                       command=self._mudou_inicio, anchor="w", font=F_TEXTO, fg=TEXTO, bg=CARTAO,
                       selectcolor=SELECIONADO, activebackground=PASSAR, activeforeground=TEXTO,
                       highlightthickness=0, bd=0, padx=6, pady=6, cursor="hand2").pack(fill="x")

        # --- Rodapé
        rodape = tk.Frame(self, bg=FUNDO)
        rodape.pack(fill="x", padx=28, pady=(10, 20))
        tk.Label(rodape, text="Esc fecha esta janela", font=F_DICA, fg=DICA, bg=FUNDO).pack(side="left")
        self._botao(rodape, "Fechar", self.destroy).pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())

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
                 wraplength=420).pack(fill="x", pady=(8, 0) if topo else (0, 8))

    def _opcao(self, pai, var: tk.Variable, valor, texto: str, ao_mudar) -> None:
        """Opção que parece uma faixa clicável: a escolhida fica azul."""
        b = tk.Radiobutton(pai, text=texto, variable=var, value=valor, command=ao_mudar, indicatoron=False,
                           anchor="w", font=F_TEXTO, fg=TEXTO, bg=CARTAO, selectcolor=SELECIONADO,
                           activebackground=PASSAR, activeforeground=TEXTO, relief="flat", offrelief="flat",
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
    raiz = tk.Tk()
    raiz.withdraw()
    janela = Configuracoes(raiz)
    janela.protocol("WM_DELETE_WINDOW", raiz.destroy)
    janela.bind("<Destroy>", lambda e: raiz.destroy() if e.widget is janela else None)
    raiz.mainloop()

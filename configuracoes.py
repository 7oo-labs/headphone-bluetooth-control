"""Tela de configurações, com letras grandes e linguagem simples.

Abre pelo botão "Configurações" do app, ou sozinha: pythonw configuracoes.py
Cada mudança vale na hora (o narrador relê as configurações a cada mensagem).
"""
from __future__ import annotations

import os
import tkinter as tk

import fala
import iniciar_com_windows
import vozes

FONTE = ("Segoe UI", 16)
FONTE_TITULO = ("Segoe UI", 20, "bold")
FONTE_DICA = ("Segoe UI", 13)
FUNDO, TEXTO, DICA, DESTAQUE = "#111111", "#FFFFFF", "#D0D0D0", "#FFD54A"

MODOS = [("completa", "Ler a resposta inteira"),
         ("curta", "Só avisar que terminou"),
         ("desligada", "Não ler nada")]


class Configuracoes(tk.Toplevel):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.title("Configurações")
        self.configure(bg=FUNDO, padx=24, pady=16)
        self.option_add("*Font", FONTE)
        c = fala.config()

        esq = tk.Frame(self, bg=FUNDO)
        dir_ = tk.Frame(self, bg=FUNDO)
        esq.grid(row=0, column=0, sticky="nw", padx=(0, 32))
        dir_.grid(row=0, column=1, sticky="nw")
        alvo = [esq]

        def titulo(txt: str) -> None:
            tk.Label(alvo[0], text=txt, font=FONTE_TITULO, fg=DESTAQUE, bg=FUNDO, anchor="w").pack(fill="x", pady=(14, 4))

        def dica(txt: str) -> None:
            tk.Label(alvo[0], text=txt, font=FONTE_DICA, fg=DICA, bg=FUNDO, anchor="w", justify="left",
                     wraplength=520).pack(fill="x")

        def opcao(var: tk.Variable, valor, texto: str, ao_mudar) -> None:
            tk.Radiobutton(alvo[0], text=texto, variable=var, value=valor, command=ao_mudar, anchor="w",
                           fg=TEXTO, bg=FUNDO, selectcolor="#333333", activebackground="#222222",
                           activeforeground=TEXTO, highlightthickness=2, takefocus=True).pack(fill="x")

        # --- Voz
        titulo("Voz que lê as respostas")
        self.var_voz = tk.StringVar(value=c["voz"])
        for vid, nome, desc in vozes.CATALOGO:
            opcao(self.var_voz, vid, f"{nome} — {desc}", self._mudou_voz)
        dica("As vozes naturais precisam de internet: o texto da resposta é enviado à Microsoft para virar fala.")

        # --- Velocidade
        titulo("Velocidade da fala")
        linha = tk.Frame(esq, bg=FUNDO)
        linha.pack(fill="x", pady=4)
        self.var_vel = tk.DoubleVar(value=c["velocidade"])
        self._botao(linha, "Mais devagar", lambda: self._passo(-0.1)).pack(side="left")
        self.lbl_vel = tk.Label(linha, fg=TEXTO, bg=FUNDO, width=8, font=FONTE_TITULO)
        self.lbl_vel.pack(side="left", padx=12)
        self._botao(linha, "Mais rápido", lambda: self._passo(+0.1)).pack(side="left")
        self._botao(esq, "Ouvir um exemplo", self._exemplo).pack(anchor="w", pady=(8, 0))
        self._mostrar_vel()

        # --- Modo de leitura
        alvo[0] = dir_
        titulo("Quando o Claude termina")
        self.var_modo = tk.StringVar(value=fala.modo())
        for valor, texto in MODOS:
            opcao(self.var_modo, valor, texto, lambda: fala.definir_modo(self.var_modo.get()))

        # --- Conversa
        titulo("Responder à conversa que avisou")
        dica("Se você tocar o play logo depois de ouvir um aviso, o app abre a conversa que avisou. "
             "Depois desse prazo, o ditado vai para a conversa que estiver aberta.")
        self.var_prazo = tk.IntVar(value=int(c.get("prazo_conversa", 5)))
        for m in (0, 2, 5, 10):
            opcao(self.var_prazo, m, "Nunca trocar de conversa" if m == 0 else f"Até {m} minutos depois",
                  lambda: fala.salvar_config(prazo_conversa=self.var_prazo.get()))

        # --- Iniciar com o Windows
        titulo("Ao ligar o computador")
        self.var_inicio = tk.BooleanVar(value=os.path.exists(iniciar_com_windows.ATALHO))
        tk.Checkbutton(dir_, text="Abrir este app sozinho, minimizado", variable=self.var_inicio,
                       command=self._mudou_inicio, anchor="w", fg=TEXTO, bg=FUNDO, selectcolor="#333333",
                       activebackground="#222222", activeforeground=TEXTO, highlightthickness=2).pack(fill="x")

        self._botao(dir_, "Fechar", self.destroy).pack(anchor="e", pady=(28, 0))
        self.bind("<Escape>", lambda e: self.destroy())

    # ------------------------------------------------------------------
    def _botao(self, pai, texto, cmd) -> tk.Button:
        return tk.Button(pai, text=texto, command=cmd, fg="#000000", bg=DESTAQUE, activebackground="#FFE58A",
                         relief="flat", padx=14, pady=6, highlightthickness=2, takefocus=True)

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

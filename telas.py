"""As janelas do app (configurações, mensagens e texto da resposta), todas dentro do mesmo programa do painel.

Uma janela só de cada: pedir de novo traz a que já está aberta. Quem está fora deste programa pede por
fala.abrir_tela(...), e o pedido chega em caixa.pedidos_de_tela.
"""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import asdict

import fala
import visual
from mensagens import Mensagem


class Telas:
    def __init__(self, raiz, caixa, tocador, registrar=lambda: None) -> None:
        self.raiz, self.caixa, self.tocador, self.registrar = raiz, caixa, tocador, registrar
        self.balao = None
        self.abertas: dict[str, visual.Janela] = {}
        self._cores = None

    # ------------------------------------------------------------------ abrir
    def abrir(self, qual: str, **dados) -> None:
        if qual == "texto":
            m = self.achar(dados.get("id"))
            if m is None:
                return self.avisar("Ainda não há nenhuma mensagem para mostrar.")
            if self.caixa.cfg["texto_onde"] == "editor":
                return self.abrir_no_editor(m)
            dados = {"msg": m}
        j = self.abertas.get(qual)
        if j is None or not j.winfo_exists():
            j = self.abertas[qual] = self._classe(qual)(self)
        j.receber(**dados)
        j.mostrar()

    @staticmethod
    def _classe(qual: str):
        if qual == "texto":
            from janela_texto import JanelaTexto as J
        elif qual == "mensagens":
            from janela_mensagens import JanelaMensagens as J
        else:
            from configuracoes import Configuracoes as J
        return J

    def atualizar(self) -> None:
        pedidos, self.caixa.pedidos_de_tela = self.caixa.pedidos_de_tela, []
        for p in pedidos:
            try:
                self.abrir(p.get("qual") or "mensagens", **{k: v for k, v in p.items() if k in ("id", "pagina")})
            except Exception:  # noqa: BLE001
                self.registrar()
        self.abertas = {q: j for q, j in self.abertas.items() if j.winfo_exists()}
        if not self.abertas:
            return
        cores = (self.caixa.cfg["tema"], self.caixa.cfg["destaque"])
        for j in list(self.abertas.values()):
            if getattr(j, "cores_de", cores) != cores:
                j.remontar()
            j.cores_de = cores
            j.atualizar()

    def avisar(self, texto: str) -> None:
        if self.balao:
            self.balao.avisar(texto)

    def mostrando(self, id_: str) -> bool:
        """O texto desta mensagem está aberto numa janela?"""
        j = self.abertas.get("texto")
        return bool(j and j.winfo_exists() and j.msg and j.msg.id == id_)

    # ------------------------------------------------------------------ mensagens
    def achar(self, id_: str | None) -> Mensagem | None:
        """Na lista do painel ou no histórico. Sem id: a que está sendo lida, ou a última que chegou."""
        c = self.caixa
        if id_:
            m = c.achar(id_)
            if m is None and c.historico:
                d = c.historico.achar(id_)
                m = Mensagem.de(d, id_) if d else None
            return m
        if c.atual and c.atual.tipo != "info":
            return c.atual
        if c.msgs:
            return c.msgs[-1]
        d = c.historico.listar(limite=1) if c.historico else []
        return Mensagem.de(d[0], d[0]["id"]) if d else None

    def ouvir(self, m: Mensagem, pos: float | None = None) -> Mensagem:
        """Toca uma mensagem mesmo que ela já tenha saído do painel."""
        m = self.caixa.reabrir(asdict(m))
        self.caixa.ouvir(m.id, pos)
        return m

    def abrir_no_editor(self, m: Mensagem) -> None:
        nome = re.sub(r"[^\w\- ]+", "", f"{m.nome_app} - {m.titulo}").strip()[:60] or "mensagem"
        arq = fala._arq(os.path.join("texto", nome + ".txt"))
        try:
            os.makedirs(os.path.dirname(arq), exist_ok=True)
            with open(arq, "w", encoding="utf-8-sig") as f:
                f.write(m.original or m.texto)
            subprocess.Popen([self.caixa.cfg["editor"] or "notepad.exe", arq])
        except OSError:
            self.avisar("Não consegui abrir o editor. Escolha outro em Configurações, em Texto da resposta.")

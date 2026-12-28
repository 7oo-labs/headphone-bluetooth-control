"""Histórico das mensagens, para a tela Mensagens: um arquivo só, neste computador, com prazo de validade.

O painel mostra o que chegou agora; aqui fica também o que já foi ouvido ou dispensado, até o prazo escolhido em
Configurações → Tempos. Avisos de outros programas só entram se a pessoa pedir (podem ser particulares).
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
import unicodedata

import fala


def simples(texto: str) -> str:
    """Sem acento e em minúsculas: "Ação" é achada por "acao"."""
    return "".join(c for c in unicodedata.normalize("NFD", texto or "") if not unicodedata.combining(c)).lower()


class Historico:
    def __init__(self, caminho: str | None = None) -> None:
        self.caminho = caminho or fala._arq("historico.db")
        os.makedirs(os.path.dirname(self.caminho), exist_ok=True)
        try:
            self._abrir()
        except sqlite3.DatabaseError:   # arquivo estragado (faltou luz): guarda de lado e começa outro
            os.replace(self.caminho, f"{self.caminho}.estragado")
            self._abrir()

    def _abrir(self) -> None:
        self._con = sqlite3.connect(self.caminho, timeout=1, isolation_level=None)
        try:
            self._con.execute("pragma journal_mode=wal")
            self._con.execute("pragma synchronous=normal")   # não trava a tela esperando o disco
            self._con.execute("pragma secure_delete=on")     # o que é apagado some do arquivo de verdade
            self._con.execute("create table if not exists mensagens (id text primary key, criado real, app text, "
                              "estado text, busca text, dados text)")
            self._con.execute("create index if not exists por_data on mensagens (criado)")
        except sqlite3.DatabaseError:
            self._con.close()
            raise

    def fechar(self) -> None:
        self._con.close()

    def guardar(self, m: dict) -> None:
        busca = simples(" ".join((m.get("conversa") or "", m.get("projeto") or "", m.get("nome") or m.get("app") or "",
                                  m.get("original") or m.get("texto") or "")))
        self._con.execute("insert or replace into mensagens values (?,?,?,?,?,?)",
                          (m["id"], m.get("criado") or time.time(), m.get("app") or "", m.get("estado") or "",
                           busca, json.dumps(m, ensure_ascii=False)))

    def listar(self, busca: str = "", estado: str = "", app: str = "", limite: int = 500) -> list[dict]:
        """Da mais nova para a mais antiga. Cada palavra buscada precisa aparecer."""
        onde, valores = ["1=1"], []
        for palavra in simples(busca).split():
            onde.append("instr(busca, ?) > 0")
            valores.append(palavra)
        for campo, valor in (("estado", estado), ("app", app)):
            if valor:
                onde.append(f"{campo} = ?")
                valores.append(valor)
        linhas = self._con.execute(f"select dados from mensagens where {' and '.join(onde)} order by criado desc, id desc "
                                   "limit ?", (*valores, limite)).fetchall()
        return [json.loads(d) for (d,) in linhas]

    def achar(self, id_: str) -> dict | None:
        linha = self._con.execute("select dados from mensagens where id = ?", (id_,)).fetchone()
        return json.loads(linha[0]) if linha else None

    def total(self) -> int:
        return self._con.execute("select count(*) from mensagens").fetchone()[0]

    def apagar(self, id_: str) -> None:
        self._con.execute("delete from mensagens where id = ?", (id_,))

    def apagar_avisos(self) -> None:
        """Os avisos de outros programas, quando a pessoa deixa de querer guardar."""
        self._con.execute("delete from mensagens where json_extract(dados, '$.tipo') = 'notificacao'")

    def apagar_tudo(self) -> None:
        self._con.execute("delete from mensagens")
        self._con.execute("vacuum")
        self._con.execute("pragma wal_checkpoint(truncate)")

    def vencer(self, dias: float, agora: float | None = None) -> None:
        """Apaga o que passou do prazo. -1 = nunca vence; 0 = não guarda nada."""
        if dias >= 0:
            self._con.execute("delete from mensagens where criado < ?", ((agora or time.time()) - dias * 86400,))

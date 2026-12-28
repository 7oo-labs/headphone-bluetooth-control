"""Lê as notificações que os outros programas mandam ao Windows e as põe na lista do painel.

O Windows guarda as notificações num banco SQLite do próprio usuário. Aqui ele é aberto SÓ PARA LEITURA: nada é
apagado nem marcado como visto. A porta oficial (UserNotificationListener) pede permissão à pessoa e, ao que parece,
um programa empacotado; quando houver instalador, dá para trocar por ela sem mudar o resto.

Só entram na lista os programas que a pessoa ligou nas Configurações. Codex e Antigravity já vêm ligados:
  - Codex: a notificação traz a resposta inteira;
  - Antigravity: a notificação só diz qual conversa terminou; a resposta vem do arquivo da conversa.
"""
from __future__ import annotations

import ctypes
import os
import re
import sqlite3
import threading
import time
import xml.etree.ElementTree as ET

import fala
import respostas

BANCO = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Notifications", "wpndatabase.db")
INTERVALO = 1.0
VELHA_DEMAIS = 300        # segundos: notificação antiga (computador voltou de suspensão) não é lida
IAS = ("claude", "codex", "antigravity")
NAVEGADORES = {"Chrome": "Chrome", "MSEdge": "Edge", "Microsoft.MicrosoftEdge": "Edge", "Brave": "Brave",
               "Firefox": "Firefox"}
SITES = {"web.whatsapp.com": "WhatsApp", "mail.google.com": "Gmail", "calendar.google.com": "Google Agenda",
         "messages.google.com": "Mensagens do celular", "drive.google.com": "Google Drive",
         "chat.google.com": "Google Chat", "meet.google.com": "Google Meet", "web.telegram.org": "Telegram",
         "app.slack.com": "Slack", "teams.microsoft.com": "Teams", "outlook.office.com": "Outlook",
         "outlook.live.com": "Outlook", "www.youtube.com": "YouTube", "www.instagram.com": "Instagram",
         "www.facebook.com": "Facebook", "www.messenger.com": "Messenger", "trello.com": "Trello",
         "chatgpt.com": "ChatGPT", "claude.ai": "Claude no navegador", "gemini.google.com": "Gemini"}


# --------------------------------------------------------------------------- de quem é e como se chama

def ia_de(id_programa: str) -> str:
    """'OpenAI.Codex_xxx!App' -> 'codex'. Vazio se não é uma das IAs."""
    if id_programa.startswith("OpenAI.Codex_"):
        return "codex"
    if id_programa in ("electron.app.Antigravity", "Antigravity"):
        return "antigravity"
    return "claude" if id_programa.startswith("Claude_") else ""


def _navegador(id_programa: str) -> str:
    return next((n for p, n in NAVEGADORES.items() if id_programa.startswith(p)), "")


def chave_de(id_programa: str, site: str) -> str:
    """O que se liga e desliga: uma IA, um site dentro do navegador, ou um programa."""
    return ia_de(id_programa) or (f"{id_programa}|{site}" if site else id_programa)


def _nome_no_windows(id_programa: str) -> str:
    """O nome que aparece no menu Iniciar (já no idioma da pessoa). Vazio se o Windows não souber."""
    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]
    try:
        ctypes.windll.ole32.CoInitialize(None)
        iid = GUID(0x43826D1E, 0xE718, 0x42EE, (ctypes.c_ubyte * 8)(0xBC, 0x55, 0xA1, 0xE2, 0x61, 0xC3, 0x7B, 0xFE))
        item = ctypes.c_void_p()
        criar = ctypes.windll.shell32.SHCreateItemFromParsingName
        criar.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        if criar("shell:AppsFolder\\" + id_programa, None, ctypes.byref(iid), ctypes.byref(item)) or not item:
            return ""
        tabela = ctypes.cast(ctypes.cast(item, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        texto = ctypes.c_void_p()
        obter = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p)(tabela[5])
        nome = ""
        if obter(item, 0, ctypes.byref(texto)) == 0 and texto:   # 0 = nome para mostrar
            nome = ctypes.wstring_at(texto)
            ctypes.windll.ole32.CoTaskMemFree(texto)
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(tabela[2])(item)
        return nome.strip()
    except (OSError, AttributeError, ValueError):
        return ""


def nome_de(id_programa: str, site: str) -> str:
    ia = ia_de(id_programa)
    if ia:
        return respostas.NOMES_APPS[ia]
    if site:
        return SITES.get(site, re.sub(r"^www\.", "", site))
    do_windows = _nome_no_windows(id_programa)
    if do_windows:
        return do_windows
    if _navegador(id_programa):
        return _navegador(id_programa)
    curto = id_programa.split("!")[0].split("_")[0].split(".")[-1]
    return re.sub(r"(?<=[a-zà-ú])(?=[A-Z])", " ", curto) or id_programa


def onde_aparece(chave: str) -> str:
    """'no Chrome', quando é um site; vazio quando é um programa."""
    id_, _, site = chave.partition("|")
    return f"no {_navegador(id_) or 'navegador'}" if site else ""


# --------------------------------------------------------------------------- da notificação à mensagem

def abrir_xml(conteudo: str | bytes) -> tuple[list[str], str]:
    """Devolve (textos, site). O site só existe nas notificações de páginas abertas no navegador."""
    if len(conteudo) > 200_000:
        return [], ""
    try:
        raiz = ET.fromstring(conteudo)
    except (ET.ParseError, ValueError):
        return [], ""
    textos, site = [], ""
    for t in raiz.iter("text"):
        v = re.sub(r"[ \t\u200e\u200f\u202a-\u202e\u2066-\u2069]+", " ", t.text or "").strip()
        if t.get("placement") == "attribution":
            achou = re.fullmatch(r"(?:\S+ )?([\w-]+(?:\.[\w-]+)+(?::\d+)?)", v)  # "site.com" ou "via site.com"
            if achou:
                site = achou.group(1).lower()
        elif v and not re.fullmatch(r"\{\w+\}", v):
            textos.append(v)
    return textos, site


def tem_campo_de_resposta(conteudo: str | bytes) -> bool:
    return (b"<input" if isinstance(conteudo, bytes) else "<input") in conteudo


def _do_antigravity(textos: list[str], velocidade: float, esperar=time.sleep) -> dict | None:
    corpo = textos[-1] if textos else ""
    achou = re.match(r"(?i)agent finished:\s*(.+)$", corpo, re.S)
    if not achou:  # pedido de permissão ou outro aviso: lê como veio
        return {"tipo": "aviso", "app": "antigravity", "original": corpo,
                "texto": "Antigravity: " + respostas.limpar_para_fala(corpo)} \
            if corpo else None
    titulo = achou.group(1).strip()
    msg = respostas.fim_do_antigravity_pelo_titulo(titulo, velocidade)
    if msg is None or not msg["marca"]:  # o arquivo da conversa pode chegar um instante depois do aviso
        esperar(1.5)
        msg = respostas.fim_do_antigravity_pelo_titulo(titulo, velocidade) or msg
    return msg or {"tipo": "fim", "app": "antigravity", "conversa": titulo, "marca": "",
                   "texto": f"Antigravity terminou. {respostas.limpar_para_fala(titulo)}"}


def mensagem(id_programa: str, conteudo: str | bytes, velocidade: float = 1.0, esperar=time.sleep) -> dict | None:
    """Transforma uma notificação no que vai para a lista; None se não há o que ler."""
    textos, site = abrir_xml(conteudo)
    if not textos:
        return None
    ia = ia_de(id_programa)
    if ia == "claude":
        return None  # o Claude já avisa direto, com a resposta inteira
    if ia == "codex":
        titulo, corpo = (textos[0], "\n".join(textos[1:])) if len(textos) > 1 else ("", textos[0])
        msg = respostas.fim_do_codex_pelo_titulo(titulo, corpo, velocidade)
        # só o aviso de resposta pronta traz o campo "responder"; sem ele é um pedido (permissão, pergunta)
        if not tem_campo_de_resposta(conteudo):
            onde = f", em {msg['projeto']}" if msg["sessao"] else ""
            msg = {**msg, "tipo": "aviso", "marca": "", "texto": f"Codex avisa{onde}. {respostas.limpar_para_fala(corpo)}"}
    elif ia == "antigravity":
        msg = _do_antigravity(textos, velocidade, esperar)
    else:
        nome = nome_de(id_programa, site)
        titulo = textos[0] if len(textos) > 1 else ""
        bruto = "\n".join(textos[1:]) or textos[0]
        corpo = respostas.limpar_para_fala(bruto)
        partes = [nome] + ([respostas.limpar_para_fala(titulo)] if titulo and titulo.lower() != nome.lower() else [])
        msg = {"tipo": "notificacao", "app": chave_de(id_programa, site), "nome": nome,
               "conversa": titulo or "notificação", "original": bruto, "texto": ", ".join(p.rstrip(".") for p in partes) + ". " + corpo}
    return {**msg, "origem": "notificacao"} if msg else None


# --------------------------------------------------------------------------- o banco do Windows

def _conectar() -> sqlite3.Connection:
    return sqlite3.connect("file:" + BANCO.replace("\\", "/") + "?mode=ro", uri=True, timeout=1)


_TODAS = ("select n.Id, n.ArrivalTime, h.PrimaryId, n.Payload from Notification n "
          "join NotificationHandler h on h.RecordId = n.HandlerId where n.Type = 'toast' and n.ArrivalTime > ? "
          "order by n.ArrivalTime, n.Id")
_CHAVES = "select Id, ArrivalTime from Notification where Type = 'toast'"


def _hora(chegada: int) -> float:
    return (chegada or 0) / 1e7 - 11644473600


def _chegada(hora: float) -> int:
    return int((hora + 11644473600) * 1e7)


def programas_vistos() -> list[tuple[str, str, float]]:
    """[(chave, nome, quando)] dos programas que já mandaram notificação, do mais recente para o mais antigo."""
    vistos = fala.ler_json(fala._arq("programas.json"))
    vistos = vistos if isinstance(vistos, dict) else {}
    antes = dict(vistos)
    try:
        con = _conectar()
        try:
            linhas = con.execute(_TODAS, (0,)).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        linhas = []
    for _, chegada, id_, conteudo in linhas:
        _lembrar(vistos, id_, abrir_xml(conteudo)[1], _hora(chegada))
    if vistos != antes:
        _guardar_vistos(vistos)
    return sorted(((k, v["nome"], v["quando"]) for k, v in vistos.items() if k not in IAS), key=lambda x: -x[2])


def _lembrar(vistos: dict, id_: str, site: str, quando: float) -> None:
    k = chave_de(id_, site)
    if k in IAS:
        return
    nome = vistos[k]["nome"] if k in vistos else nome_de(id_, site)
    vistos[k] = {"nome": nome, "quando": max(quando, vistos.get(k, {}).get("quando", 0))}


def _guardar_vistos(vistos: dict) -> None:
    try:
        fala.gravar_json(fala._arq("programas.json"), vistos)
    except OSError:
        pass


class Leitor:
    """Olha o banco a cada segundo. `entregar` recebe a mensagem pronta (normalmente fala.falar)."""

    def __init__(self, entregar=fala.falar, relogio=time.time, esperar=time.sleep) -> None:
        self.entregar, self.relogio, self.esperar = entregar, relogio, esperar
        self.erro = ""
        self._con: sqlite3.Connection | None = None
        self._vistas: set | None = None
        self._versao = None
        self._recentes: dict[tuple, float] = {}
        self._fim = threading.Event()

    def comecar(self) -> "Leitor":
        threading.Thread(target=self._laco, daemon=True, name="notificacoes").start()
        return self

    def parar(self) -> None:
        self._fim.set()

    def _laco(self) -> None:
        while not self._fim.is_set():
            try:
                self.olhar()
                self.erro = ""
            except Exception as ex:  # noqa: BLE001 — o banco é do Windows: pode estar ocupado ou mudar de formato
                self.erro = f"{type(ex).__name__}: {ex}"
                self._fechar()
            self._fim.wait(INTERVALO if not self.erro else 5.0)
        self._fechar()

    def _fechar(self) -> None:
        con, self._con, self._versao = self._con, None, None
        if con:
            con.close()

    def olhar(self) -> None:
        if self._con is None:
            self._con = _conectar()
        versao = self._con.execute("pragma data_version").fetchone()[0]
        if versao == self._versao:
            return
        # O Windows reaproveita os números quando a pessoa dispensa um aviso: "maior que o último" perderia avisos.
        # Por isso guardamos quais já vimos, pelo número E pela hora de chegada.
        atuais = set(self._con.execute(_CHAVES))
        if self._vistas is None:
            self._vistas = atuais  # só o que chegar daqui para a frente
        linhas = [] if atuais <= self._vistas else \
            self._con.execute(_TODAS, (_chegada(self.relogio() - VELHA_DEMAIS),)).fetchall()
        antes, self._vistas = self._vistas, atuais | {(n[0], n[1]) for n in linhas}
        self._versao = versao
        for num, chegada, id_, conteudo in linhas:
            if (num, chegada) in antes:
                continue
            try:
                self._chegou(id_, conteudo, _hora(chegada))
            except Exception as ex:  # noqa: BLE001 — uma notificação estranha não pode segurar as outras
                self.erro = f"{type(ex).__name__}: {ex}"

    def _chegou(self, id_: str, conteudo, quando: float) -> None:
        textos, site = abrir_xml(conteudo)
        chave = chave_de(id_, site)
        if not textos or chave == "claude":
            return
        if chave not in IAS:
            vistos = fala.ler_json(fala._arq("programas.json"))
            vistos = vistos if isinstance(vistos, dict) else {}
            _lembrar(vistos, id_, site, quando)
            _guardar_vistos(vistos)
        agora = self.relogio()
        if not fala.programa_ligado(chave) or agora - quando > VELHA_DEMAIS:
            return
        # o navegador reapresenta a mesma notificação ao atualizá-la
        self._recentes = {k: t for k, t in self._recentes.items() if agora - t < 30}
        marca = (chave, *textos)
        if marca in self._recentes and chave not in IAS:
            return
        self._recentes[marca] = agora
        cfg = fala.config()
        respostas.configurar(cfg)
        msg = mensagem(id_, conteudo, cfg["velocidade"], self.esperar)
        if msg:
            self.entregar(msg)

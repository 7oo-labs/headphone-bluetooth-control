"""Botão "Abrir" do balãozinho: leva até a conversa de onde veio a mensagem.

Claude e Codex têm um link para cada conversa. No Antigravity não há link: a conversa é procurada na lista
lateral. Se não der para achar a conversa, pelo menos o programa vem para a frente, e a pessoa é avisada.
"""
from __future__ import annotations

import ctypes
import glob
import json
import os
import re
import sqlite3
import time
from ctypes import wintypes as wt

PROGRAMAS = {"claude": ("claude.exe",), "codex": ("chatgpt.exe", "codex.exe"), "antigravity": ("antigravity.exe",)}
NAVEGADORES = {"Chrome": "chrome.exe", "MSEdge": "msedge.exe", "Microsoft.MicrosoftEdge": "msedge.exe",
               "Brave": "brave.exe", "Firefox": "firefox.exe"}
NAO_ACHEI = "Não achei essa conversa. Abri só o programa."
NAO_ABERTO = "O programa dessa conversa não está aberto."
_ID = re.compile(r"[0-9a-fA-F-]{20,64}")

u32 = ctypes.WinDLL("user32", use_last_error=True)
u32.GetWindowTextLengthW.argtypes = [wt.HWND]
u32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
u32.IsWindowVisible.argtypes = [wt.HWND]
u32.IsIconic.argtypes = [wt.HWND]
u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
u32.SetForegroundWindow.argtypes = [wt.HWND]
u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
_ENUM = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def _titulo_da_janela(h) -> str:
    n = u32.GetWindowTextLengthW(h) + 1
    b = ctypes.create_unicode_buffer(n)
    u32.GetWindowTextW(h, b, n)
    return b.value


def janela_do_programa(app: str) -> int | None:
    return next(iter(janelas_do_programa(PROGRAMAS.get(app, ()))), None)


def janelas_do_programa(executaveis: tuple) -> list[int]:
    from som_em_uso import _nome_do_programa
    achadas: list[int] = []

    def ver(h, _):
        if u32.IsWindowVisible(h) and u32.GetWindowTextLengthW(h):
            pid = wt.DWORD()
            u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if _nome_do_programa(pid.value) in executaveis:
                achadas.append(h)
        return True
    u32.EnumWindows(_ENUM(ver), 0)
    return achadas


def trazer_para_frente(hwnd: int) -> None:
    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)  # SW_RESTORE
    u32.SetForegroundWindow(hwnd)


# --------------------------------------------------------------------------- qual é o link?

def _pastas_do_claude() -> list[str]:
    return [*glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Claude-Data\*\claude-code-sessions")),
            os.path.expandvars(r"%APPDATA%\Claude\claude-code-sessions")]


def sessao_do_claude(destino: str, sessao: str, pastas: list[str] | None = None) -> str | None:
    """O número da conversa no app do Claude, se ela existe e não foi arquivada."""
    for pasta in pastas if pastas is not None else _pastas_do_claude():
        for arq in glob.glob(os.path.join(pasta, "*", "*", "local_*.json")):
            if destino and os.path.basename(arq) != destino + ".json":
                continue
            try:
                with open(arq, encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            if (destino or d.get("cliSessionId") == sessao) and not d.get("isArchived"):
                return d.get("sessionId")
    return None


def _conversa_do_codex_existe(id_: str) -> bool:
    banco = os.path.join(os.path.expanduser("~"), ".codex", "state_5.sqlite")
    try:
        con = sqlite3.connect(f"file:{banco}?mode=ro", uri=True, timeout=1)
        try:
            linha = con.execute("select archived from threads where id = ?", (id_,)).fetchone()
        finally:
            con.close()
        return bool(linha) and not linha[0]
    except sqlite3.Error:
        return True  # não deu para conferir: tenta o link


def link(msg: dict) -> str | None:
    sessao, destino = msg.get("sessao") or "", msg.get("destino") or ""
    if msg.get("app") == "claude" and (sessao or destino):
        id_ = sessao_do_claude(destino, sessao) or (sessao_do_claude("", sessao) if destino and sessao else None)
        return f"claude://code/continue?session={id_}" if id_ and re.fullmatch(r"local_[0-9a-fA-F-]+", id_) else None
    if msg.get("app") == "codex" and _ID.fullmatch(sessao) and _conversa_do_codex_existe(sessao):
        return f"codex://threads/{sessao}"
    return None


def _pela_lista(hwnd: int, sessao: str, titulo: str) -> bool:
    """Antigravity: aciona a conversa na lista lateral, como um leitor de tela faria."""
    from ditado import _UIA
    uia = _UIA()
    U = uia.U
    janela = uia.uia.ElementFromHandle(hwnd)
    todos = janela.FindAll(U.TreeScope_Descendants, uia.uia.CreatePropertyCondition(
        U.UIA_ControlTypePropertyId, U.UIA_HyperlinkControlTypeId))
    alvos = []
    for i in range(todos.Length):
        e = todos.GetElement(i)
        p = e.GetCurrentPattern(U.UIA_ValuePatternId)
        valor = p.QueryInterface(U.IUIAutomationValuePattern).CurrentValue if p else ""
        if sessao and (valor or "").rstrip("/").endswith("/c/" + sessao):
            alvos = [e]
            break
        # item com o número de outra conversa não serve, mesmo com o título igual
        if titulo and (e.CurrentName or "").strip() == titulo and not (sessao and "/c/" in (valor or "")):
            alvos.append(e)
    if len(alvos) != 1:
        return False  # nenhuma, ou duas com o mesmo nome: melhor não abrir a errada
    p = alvos[0].GetCurrentPattern(U.UIA_InvokePatternId)
    if not p:
        return False
    p.QueryInterface(U.IUIAutomationInvokePattern).Invoke()
    return True


# --------------------------------------------------------------------------- abrir

def _abrir_programa(chave: str, nome: str) -> str:
    """Notificação de outro programa: traz a janela dele. Nunca abre um endereço que veio na notificação."""
    id_, _, site = chave.partition("|")
    exe = next((e for p, e in NAVEGADORES.items() if id_.startswith(p)), None)
    if exe:
        janelas = janelas_do_programa((exe,))
        hwnd = next((j for j in janelas if nome and nome.lower() in _titulo_da_janela(j).lower()), None) \
            or (janelas[0] if janelas else None)
        if not hwnd:
            return NAO_ABERTO
        trazer_para_frente(hwnd)
        return ""
    if re.fullmatch(r"[\w.\-]+![\w.\-]+", id_):  # programa da loja: o Windows sabe abrir pelo nome dele
        try:
            os.startfile("shell:AppsFolder\\" + id_)
            return ""
        except OSError:
            pass
    return "Não sei abrir esse programa. Procure por ele na barra de tarefas."


def abrir(msg: dict) -> str:
    """Devolve "" se deu certo, ou uma frase curta para mostrar à pessoa."""
    app = msg.get("app") or "claude"
    if app not in PROGRAMAS:
        u32.AllowSetForegroundWindow(0xFFFFFFFF)
        return _abrir_programa(app, msg.get("nome") or "")
    u32.AllowSetForegroundWindow(0xFFFFFFFF)  # deixa o outro programa vir para a frente
    endereco = link(msg)
    if endereco:
        try:
            os.startfile(endereco)
        except OSError:
            endereco = None
    hwnd = janela_do_programa(app)
    if hwnd:
        trazer_para_frente(hwnd)
    if endereco:
        return ""
    if not hwnd:
        return NAO_ABERTO
    if app == "antigravity":
        for _ in range(2):  # a janela pode ter acabado de sair do minimizado
            try:
                if _pela_lista(hwnd, msg.get("sessao") or "", msg.get("conversa") or ""):
                    return ""
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.6)
    return NAO_ACHEI

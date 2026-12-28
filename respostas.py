"""Transforma avisos de agentes de IA (Claude Code, Codex, Antigravity) em frases para ouvir.

Parte portátil: só texto e JSON, sem nada do Windows.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time

LIMITE_PADRAO = 0        # 0 = lê a resposta inteira (um limite opcional virá nas configurações)
PALAVRAS_POR_MINUTO = 160
AVISAR_DURACAO_ACIMA = 60  # segundos: respostas mais longas ganham um aviso de quanto tempo vai levar


NOMES_APPS = {"claude": "Claude", "codex": "Codex", "antigravity": "Antigravity"}


def frase_de_fim(app: str, projeto: str) -> str:
    if app in ("", "claude"):
        return f"{projeto} terminou."
    nome = NOMES_APPS.get(app, app)
    return f"{nome} terminou." if projeto in ("", "O agente") else f"{nome} terminou, em {projeto}."


def configurar(cfg: dict) -> None:
    global AVISAR_DURACAO_ACIMA
    AVISAR_DURACAO_ACIMA = cfg.get("duracao_longa_seg", AVISAR_DURACAO_ACIMA)


def aviso_de_duracao(texto: str, velocidade: float = 1.0) -> str:
    segundos = len(texto.split()) / (PALAVRAS_POR_MINUTO * max(velocidade, 0.1)) * 60
    if AVISAR_DURACAO_ACIMA < 0 or segundos < AVISAR_DURACAO_ACIMA:
        return ""
    minutos = round(segundos / 60)
    return "Resposta longa, cerca de um minuto." if minutos <= 1 else f"Resposta longa, cerca de {minutos} minutos."


def nome_do_projeto(cwd: str | None) -> str:
    """'C:\\...\\headphone-bluetooth-control' -> 'headphone bluetooth control'."""
    if not cwd:
        return "O agente"
    base = os.path.basename(os.path.normpath(cwd)) or cwd
    return re.sub(r"[-_.]+", " ", base).strip() or "O agente"


# --------------------------------------------------------------------------- limpeza do texto

_CODIGO = re.compile(r"```.*?(```|\Z)", re.S)
_LINK_MD = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_URL = re.compile(r"https?://\S+")
_CAMINHO_WIN = re.compile(r"(?:[A-Za-z]:)?(?:[\\/][^\\/\s`'\"<>|]+){2,}[\\/]([^\\/\s`'\"<>|]+)")
_TABELA_SEP = re.compile(r"^\s*\|?\s*:?-{2,}")


def _linha_para_fala(linha: str) -> str:
    s = linha.strip()
    if not s or _TABELA_SEP.match(s):
        return ""
    if s.startswith("|"):
        celulas = [c.strip() for c in s.strip("|").split("|") if c.strip()]
        s = ", ".join(celulas)
    s = re.sub(r"^#{1,6}\s*", "", s)                # títulos
    s = re.sub(r"^>\s*", "", s)                     # citações
    s = re.sub(r"^(?:[-*+•]|\d+[.)])\s+", "", s)    # listas
    s = re.sub(r"^\[[ xX]\]\s*", "", s)             # caixas de seleção
    return s


def limpar_para_fala(texto: str, limite: int = LIMITE_PADRAO) -> str:
    """Tira a marcação (markdown, código, links, caminhos) e deixa só o que faz sentido ouvir."""
    if not texto:
        return ""
    t = _CODIGO.sub("\n(tem um trecho de código na tela)\n", texto)
    t = _LINK_MD.sub(r"\1", t)
    t = _URL.sub("um link", t)
    t = _CAMINHO_WIN.sub(r"\1", t)
    t = t.replace("`", "")
    t = re.sub(r"(\*\*|__)(.+?)\1", r"\2", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", t)
    t = t.replace("→", ", ").replace("—", ", ").replace("–", ", ")

    frases = []
    for linha in t.splitlines():
        s = _linha_para_fala(linha)
        if not s:
            continue
        if s[-1] not in ".!?:;,":
            s += "."
        frases.append(s)
    t = " ".join(frases)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s+([.,;:!?])", r"\1", t)
    t = re.sub(r"([.,;:!?])\1+", r"\1", t)

    if limite and len(t) > limite:
        corte = t.rfind(". ", 0, limite)
        t = t[: corte + 1 if corte > limite // 2 else limite].rstrip() + " A resposta continua na tela."
    return t


# --------------------------------------------------------------------------- transcrição do Claude Code

def titulo_da_conversa(caminho: str | None) -> str | None:
    """Título que o app do Claude mostra na lista de conversas (gravado no histórico como custom-title/ai-title)."""
    if not caminho or not os.path.isfile(caminho):
        return None
    titulo = None
    try:
        with open(caminho, encoding="utf-8", errors="replace") as f:
            for linha in f:
                if '"customTitle"' not in linha and '"aiTitle"' not in linha:
                    continue
                try:
                    d = json.loads(linha)
                except ValueError:
                    continue
                titulo = d.get("customTitle") or d.get("aiTitle") or titulo
    except OSError:
        return None
    return titulo


def ultima_resposta_do_transcript(caminho: str, max_bytes: int = 4_000_000) -> str:
    """Lê o .jsonl da conversa e devolve o texto final do assistente (depois da última ferramenta)."""
    try:
        with open(caminho, "rb") as f:
            f.seek(0, os.SEEK_END)
            tam = f.tell()
            f.seek(max(0, tam - max_bytes))
            linhas = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    partes: list[str] = []
    for linha in reversed(linhas):
        try:
            item = json.loads(linha)
        except ValueError:
            continue
        tipo = item.get("type")
        if tipo == "user":
            break  # pergunta do usuário ou resultado de ferramenta: acabou a resposta final
        if tipo != "assistant":
            continue
        conteudo = (item.get("message") or {}).get("content")
        if isinstance(conteudo, str):
            partes.append(conteudo)
        elif isinstance(conteudo, list):
            textos = [c.get("text", "") for c in conteudo if isinstance(c, dict) and c.get("type") == "text"]
            partes.append("\n".join(t for t in textos if t))
    return "\n".join(p for p in reversed(partes) if p).strip()


# --------------------------------------------------------------------------- aviso -> fala

AVISOS = {
    "permission_prompt": "{p} está pedindo sua permissão.",
    "elicitation_dialog": "{p} tem uma pergunta para você.",
}


def mensagem_do_gancho(dados: dict, limite: int = LIMITE_PADRAO, tentativas: int = 4,
                       velocidade: float = 1.0) -> dict | None:
    """Recebe o JSON de um gancho (Claude Code) ou do 'notify' (Codex).

    Devolve {"tipo": "fim"|"aviso", "projeto": ..., "texto": ...} ou None se não há o que falar.
    """
    evento = dados.get("hook_event_name") or dados.get("type") or ""
    projeto = nome_do_projeto(dados.get("cwd"))
    origem = {"projeto": projeto, "conversa": titulo_da_conversa(dados.get("transcript_path")),
              "sessao": dados.get("session_id"), "app": "claude",
              "destino": os.environ.get("CLAUDE_CODE_HOST_SESSION_ID") or ""}

    if evento == "Notification":
        tipo_aviso = dados.get("notification_type") or ""
        if tipo_aviso == "idle_prompt":
            return None  # já avisamos quando a resposta terminou
        modelo = AVISOS.get(tipo_aviso)
        texto = modelo.format(p=projeto) if modelo else f"{projeto}: {dados.get('message') or 'precisa de você.'}"
        return {"tipo": "aviso", "texto": texto, **origem}

    if evento in ("Stop", "agent-turn-complete"):
        bruto = dados.get("last_assistant_message") or dados.get("last-assistant-message") or ""
        caminho = dados.get("transcript_path")
        for i in range(tentativas):
            if bruto or not caminho:
                break
            bruto = ultima_resposta_do_transcript(caminho)
            if not bruto:
                time.sleep(0.3)  # a conversa pode ainda não ter sido gravada no disco
        resposta = limpar_para_fala(bruto, limite)
        partes = [f"{projeto} terminou.", aviso_de_duracao(resposta, velocidade), resposta]
        texto = " ".join(p for p in partes if p)
        return {"tipo": "fim", "texto": texto, "original": bruto.strip(), **origem}

    return None


# --------------------------------------------------------------------------- Codex e Antigravity

PASTA_CODEX = os.path.join(os.path.expanduser("~"), ".codex")
PASTA_ANTIGRAVITY = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity")


def _consultar(banco: str, sql: str, *valores) -> dict:
    """Uma linha de um banco dos outros programas, só para leitura. Vazio se não der."""
    try:
        con = sqlite3.connect(f"file:{banco}?mode=ro", uri=True, timeout=1)
        try:
            con.row_factory = sqlite3.Row
            linha = con.execute(sql, valores).fetchone()
            return dict(linha) if linha else {}
        finally:
            con.close()
    except sqlite3.Error:
        return {}


def _fim(app: str, projeto: str, conversa: str, sessao: str, turno: str, bruto: str, velocidade: float) -> dict:
    resposta = limpar_para_fala(bruto)
    partes = [frase_de_fim(app, projeto), aviso_de_duracao(resposta, velocidade), resposta]
    return {"tipo": "fim", "app": app, "projeto": projeto, "conversa": conversa or "", "sessao": sessao,
            "turno": turno, "marca": marca_de(resposta), "texto": " ".join(p for p in partes if p),
            "original": bruto.strip()}


def marca_de(resposta: str) -> str:
    """Começo da resposta, só letras e números: reconhece a mesma resposta vinda por dois caminhos."""
    return re.sub(r"[\W_]+", "", resposta.lower())[:60] or resposta.strip()[:60]  # só um emoji também é resposta


def mensagem_do_codex(dados: dict, velocidade: float = 1.0) -> dict | None:
    """Gancho Stop do Codex. As conversas internas dele (subagentes, revisão) não são avisadas."""
    if dados.get("hook_event_name") != "Stop" or not dados.get("session_id"):
        return None
    sessao = dados["session_id"]
    t = _consultar(os.path.join(PASTA_CODEX, "state_5.sqlite"), "select * from threads where id = ?", sessao)
    if t.get("thread_source") in ("subagent", "guardian_review"):
        return None
    bruto = dados.get("last_assistant_message") or ""
    return _fim("codex", nome_do_projeto(dados.get("cwd")), t.get("name") or "", sessao,
                dados.get("turn_id") or "", bruto, velocidade)


def fim_do_codex_pelo_titulo(titulo: str, corpo: str, velocidade: float = 1.0) -> dict:
    """A notificação do Codex traz o nome da conversa e a resposta; o número da conversa vem do banco dele."""
    t = _consultar(os.path.join(PASTA_CODEX, "state_5.sqlite"),
                   "select * from threads where ? <> '' and (name = ? or title = ?) and archived = 0 "
                   "order by updated_at desc limit 1", titulo, titulo, titulo)
    return _fim("codex", nome_do_projeto(t.get("cwd")), titulo, t.get("id") or "", "", corpo, velocidade)


def fim_do_antigravity_pelo_titulo(titulo: str, velocidade: float = 1.0) -> dict | None:
    """A notificação do Antigravity só traz o nome da conversa; a resposta está no arquivo da conversa."""
    try:
        con = sqlite3.connect(f"file:{os.path.join(PASTA_ANTIGRAVITY, 'conversation_summaries.db')}?mode=ro", uri=True, timeout=1)
        try:
            ids = [r[0] for r in con.execute("select conversation_id from conversation_summaries where title = ?", (titulo,))]
        finally:
            con.close()
    except sqlite3.Error:
        return None
    achados = []
    for id_ in ids:
        if re.fullmatch(r"[0-9a-fA-F-]{8,64}", str(id_)):
            arq = os.path.join(PASTA_ANTIGRAVITY, "brain", id_, ".system_generated", "logs", "transcript.jsonl")
            if os.path.exists(arq):
                achados.append((os.path.getmtime(arq), id_, arq))
    if not achados:
        return None
    _, id_, arq = max(achados)  # nomes repetidos: a que acabou de mudar
    return _fim("antigravity", "", titulo, id_, "", _resposta_do_antigravity(arq), velocidade)


def _resposta_do_antigravity(caminho: str) -> str:
    """O último texto do agente que não chama ferramentas (o arquivo completo não corta respostas longas)."""
    completo = os.path.join(os.path.dirname(caminho or ""), "transcript_full.jsonl")
    try:
        with open(completo if os.path.exists(completo) else caminho, encoding="utf-8", errors="replace") as f:
            linhas = f.readlines()
    except (OSError, TypeError):
        return ""
    for linha in reversed(linhas):
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if d.get("type") == "USER_INPUT":
            return ""
        if d.get("type") == "PLANNER_RESPONSE" and d.get("content") and not d.get("tool_calls"):
            return str(d["content"])
    return ""


def mensagem_do_antigravity(dados: dict, velocidade: float = 1.0) -> dict | None:
    """Gancho Stop do Antigravity. Ignora pausas no meio do trabalho, cancelamentos e subagentes."""
    if dados.get("hookEventName") not in (None, "Stop") or not dados.get("conversationId"):
        return None
    id_, raiz = dados["conversationId"], dados.get("rootConversationId")
    if dados.get("fullyIdle") is False or dados.get("terminationReason") == "USER_CANCELED" or (raiz and raiz != id_):
        return None
    c = _consultar(os.path.join(PASTA_ANTIGRAVITY, "conversation_summaries.db"),
                   "select title, nesting_depth from conversation_summaries where conversation_id = ?", id_)
    if c.get("nesting_depth"):
        return None
    pastas = dados.get("workspacePaths") or []
    projeto = nome_do_projeto(pastas[0] if pastas else None)
    bruto = dados.get("finalModelOutput") or _resposta_do_antigravity(dados.get("transcriptPath"))
    if not bruto and dados.get("terminationReason") == "ERROR":
        bruto = "Parou por causa de um erro."
    turno = dados.get("executionNum")
    return _fim("antigravity", projeto, c.get("title") or "", id_, "" if turno is None else str(turno), str(bruto), velocidade)

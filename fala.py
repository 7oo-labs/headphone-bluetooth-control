"""Porta de entrada da leitura em voz alta: qualquer programa manda uma mensagem ou um comando por aqui.

- Quem quer falar chama falar({...}). A mensagem vira um arquivo em .fala/ e o painel (balao.py) é
  aberto em segundo plano, se ainda não estiver rodando (só existe um por vez). É ele quem mostra e fala.
- Comandos (pausar, encerrar, repetir...) também são arquivos pequenos, lidos na ordem pelo painel.
- Sinal: "verde" (lê ao chegar), "amarelo" (mostra e espera o play) ou "vermelho" (guarda sem mostrar).

Este arquivo não toca som nem desenha nada: por isso pode ser usado pelos ganchos sem atrasar os agentes.
"""
from __future__ import annotations

import ctypes
import glob
import json
import os
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
PASTA = os.environ.get("HBC_PASTA") or os.path.join(AQUI, ".fala")  # HBC_PASTA: usado só nos testes
MUTEX = "Local\\HeadphoneBluetoothControl.Narrador" + (".teste" if os.environ.get("HBC_PASTA") else "")

SINAIS = ("verde", "amarelo", "vermelho")
NOMES_SINAIS = {"verde": "Falar", "amarelo": "Esperar", "vermelho": "Silenciar"}
CONFIG_PADRAO = {
    "voz": "windows:Maria",
    "voz_outros": "windows:Maria",   # Codex e Antigravity: sem internet até a pessoa escolher outra ("igual" = a mesma)
    "voz_avisos": "windows:Maria",   # avisos de outros programas: só vozes que não usam a internet
    "velocidade": 1.0,
    "sinal": "verde",
    "conteudo": "completa",          # "completa" (lê a resposta) ou "curta" (só avisa que terminou)
    "esperar_microfone": True,       # microfone em uso: mostra e espera o play
    "esperar_som": True,             # outro programa tocando som: idem
    "ler_sem_fone": True,
    "programas": {},                 # quais programas entram na lista: {"codex": True, "Chrome|web.whatsapp.com": True}
    "sequencia": True,               # no verde, ao terminar uma mensagem começa a próxima que espera
    # tempos (-1 = nunca / só quando a pessoa pedir)
    "limpar_ouvidas_seg": 5,         # tira do painel depois de ouvida (0 = na hora)
    "limpar_paradas_min": -1,        # tira do painel a que parou no meio
    "esperar_horas": 24,             # quanto tempo uma mensagem não ouvida espera no painel
    "historico_dias": 7,             # quanto tempo a tela Mensagens guarda (0 = não guarda)
    "historico_avisos": False,       # guardar também os avisos de outros programas (podem ser particulares)
    "encolher_seg": 12,              # sem ninguém mexer, o painel encolhe
    "sumir_seg": 6,                  # sem nada esperando, o painel some
    "pausa_entre_seg": 0,            # silêncio entre uma mensagem e a próxima
    "fim_som_seg": 4,                # silêncio até considerar que o outro som acabou
    "fim_microfone_seg": 1,
    "duracao_longa_seg": 60,         # avisa "Resposta longa" a partir daqui
    # aparência
    "aparencia": "completa",         # "completa", "reduzida", "basica" ou "texto"
    "tema": "escuro",                # "escuro", "claro" ou "contraste"
    "destaque": "amarelo",
    "tamanho": 1.0,                  # tamanho das letras do painel
    "linhas": 4,                     # quantas mensagens aparecem antes de a lista rolar
    # janela com o texto da resposta
    "texto_onde": "janela",          # "janela" (a do app) ou "editor"
    "texto_letra": 14,
    "texto_topo": True,
    "texto_acompanhar": True,        # destaca o trecho que está sendo lido
    "editor": "",                    # programa para abrir o texto (vazio = Bloco de Notas)
    "balao_lugar": "direita-baixo",  # ou direita-cima, esquerda-baixo, esquerda-cima, livre (arrastado)
    "balao_xy": None,
    "prazo_conversa": 5,
    "ao_fechar": "perguntar",
}

_k32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None


def _arq(nome: str) -> str:
    return os.path.join(PASTA, nome)


# --------------------------------------------------------------------------- arquivos sem susto
# No Windows, trocar ou apagar um arquivo que alguém está lendo falha por um instante: por isso as tentativas.

def _insistir(acao, tentativas: int = 25, espera: float = 0.02):
    for i in range(tentativas):
        try:
            return acao()
        except FileNotFoundError:
            raise
        except OSError:
            if i == tentativas - 1:
                raise
            time.sleep(espera)


def gravar_json(caminho: str, dados) -> None:
    """Grava inteiro ou não grava: quem lê nunca vê um arquivo pela metade."""
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    tmp = f"{caminho}.{os.getpid()}-{time.time_ns()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    try:
        _insistir(lambda: os.replace(tmp, caminho))
    except OSError:
        os.remove(tmp)
        raise


def ler_json(caminho: str):
    """O conteúdo, ou None se não existe ou não é válido."""
    try:
        def ler():
            with open(caminho, encoding="utf-8") as f:
                return json.load(f)
        return _insistir(ler)
    except (OSError, ValueError):
        return None


def apagar(caminho: str) -> bool:
    try:
        _insistir(lambda: os.remove(caminho))
        return True
    except OSError:
        return False


# --------------------------------------------------------------------------- configurações

def config() -> dict:
    salvo = ler_json(_arq("config.json")) or {}
    if "sinal" not in salvo:  # versões antigas guardavam o modo num arquivo separado
        try:
            with open(_arq("modo.txt"), encoding="utf-8") as f:
                antigo = f.read().strip().lower()
        except OSError:
            antigo = ""
        if antigo == "desligada":
            salvo["sinal"] = "vermelho"
        elif antigo == "curta":
            salvo["conteudo"] = "curta"
    antes = salvo.pop("limpar_ouvidas_min", None)   # era em minutos; os 5 de fábrica demoravam demais para a linha sumir
    if isinstance(antes, int) and antes != 5:
        salvo.setdefault("limpar_ouvidas_seg", antes * 60 if antes > 0 else antes)
    return {**CONFIG_PADRAO, **salvo}


def salvar_config(**mudancas) -> dict:
    c = {**config(), **mudancas}
    gravar_json(_arq("config.json"), c)
    return c


def programa_ligado(chave: str) -> bool:
    """As IAs já vêm ligadas; os outros programas só entram se a pessoa ligar."""
    p = config()["programas"]
    return bool(p.get(chave, chave in ("claude", "codex", "antigravity"))) if isinstance(p, dict) else False


def ligar_programa(chave: str, ligado: bool) -> None:
    p = config()["programas"]
    salvar_config(programas={**(p if isinstance(p, dict) else {}), chave: bool(ligado)})


def sinal() -> str:
    s = config()["sinal"]
    return s if s in SINAIS else "verde"


def definir_sinal(s: str) -> None:
    if s not in SINAIS:
        raise ValueError(f"sinal desconhecido: {s}")
    salvar_config(sinal=s)
    if balao_aberto():
        comando("sinal")  # o painel relê e se ajusta na hora


def proximo_sinal() -> str:
    novo = SINAIS[(SINAIS.index(sinal()) + 1) % len(SINAIS)]
    definir_sinal(novo)
    return novo


def ajustar_velocidade(passo: float) -> float:
    import vozes
    v = round(min(vozes.VELOCIDADE_MAX, max(vozes.VELOCIDADE_MIN, config()["velocidade"] + passo)), 2)
    salvar_config(velocidade=v)
    return v


def proxima_voz() -> str:
    import vozes
    ids = [vid for vid, _, _ in vozes.CATALOGO]
    atual = config()["voz"]
    nova = ids[(ids.index(atual) + 1) % len(ids)] if atual in ids else ids[0]
    salvar_config(voz=nova)
    return nova


# --------------------------------------------------------------------------- o painel está aberto?

def _mutex_existe(nome: str) -> bool:
    if _k32 is None:
        return False
    _k32.OpenMutexW.restype = ctypes.c_void_p
    h = _k32.OpenMutexW(0x00100000, False, nome)  # SYNCHRONIZE
    if h:
        _k32.CloseHandle(ctypes.c_void_p(h))
    return bool(h)


def app_aberto() -> bool:
    return _mutex_existe("Local\\HeadphoneBluetoothControl.App")


def balao_aberto() -> bool:
    return _mutex_existe(MUTEX)


def abrir_balao() -> None:
    if balao_aberto():
        return
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pyw if os.path.exists(pyw) else sys.executable
    flags = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    for extra in (0x01000000, 0):    # tenta sair do "job" do processo pai (CREATE_BREAKAWAY_FROM_JOB)
        try:
            subprocess.Popen([exe, os.path.join(AQUI, "balao.py")], cwd=AQUI, creationflags=flags | extra,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True)
            return
        except OSError:
            continue


# --------------------------------------------------------------------------- mandar mensagens e comandos

def _novo_arquivo(prefixo: str, dados: dict) -> str:
    caminho = _arq(f"{prefixo}-{time.time_ns():020d}-{os.getpid()}.json")
    gravar_json(caminho, dados)
    return caminho


def arquivos(prefixo: str) -> list[str]:
    return sorted(glob.glob(_arq(f"{prefixo}-*.json")))


def falar(msg: dict) -> bool:
    """msg = {"tipo": "fim"|"aviso", "texto", "app", "projeto", "conversa", "sessao"...}.

    Toda mensagem vai para a lista; quem decide se fala na hora é o painel, pelo sinal.
    Devolve True se o sinal é verde (a resposta deve ser lida ao chegar)."""
    if not (msg.get("texto") or "").strip():
        return False
    s = sinal()
    _novo_arquivo("fila", {"criado": time.time(), "app": "claude", **msg})
    abrir_balao()
    return s == "verde"


def anunciar(texto: str) -> None:
    """Fala um aviso curto do próprio app, em qualquer sinal e sem entrar na lista (a pessoa pediu algo agora)."""
    _novo_arquivo("fila", {"tipo": "info", "texto": texto, "criado": time.time()})
    abrir_balao()


def comando(nome: str, **dados) -> None:
    _novo_arquivo("cmd", {"cmd": nome, "criado": time.time(), **dados})


def chegaram() -> list[str]:
    """Mensagens e comandos ainda não lidos, na ordem em que foram mandados."""
    try:
        nomes = [n for n in os.listdir(PASTA) if n.endswith(".json") and n.startswith(("fila-", "cmd-"))]
    except OSError:
        return []
    return [_arq(n) for n in sorted(nomes, key=lambda n: n.split("-", 1)[1])]


def abrir_tela(qual: str, **dados) -> None:
    """Abre uma janela do app: "mensagens", "texto" ou "configuracoes". Quem desenha é o balao.py."""
    if os.name == "nt":
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # deixa a janela de lá vir para a frente
    comando("tela", qual=qual, **dados)
    abrir_balao()


def _estado() -> dict:
    """O que o painel publicou por último; vazio se ele não está aberto."""
    return (ler_json(_arq("estado.json")) or {}) if balao_aberto() else {}


def esta_falando() -> bool:
    """Está lendo, pausado no meio de uma leitura ou prestes a começar?"""
    e = _estado()
    if e.get("lendo"):
        return True
    # acabou de chegar e o painel ainda não pegou: com o sinal verde, a leitura já vai começar
    return bool(arquivos("fila")) and e.get("sinal", sinal()) == "verde"


def esperando() -> int:
    """Quantas mensagens ainda não foram ouvidas."""
    return int(_estado().get("esperando", 0))


def pausar_ou_continuar() -> bool:
    """Play durante a leitura: pausa; de novo, continua de onde parou. Devolve True se vai ficar pausado."""
    e = _estado()
    vai_pausar = not e.get("pausado")
    comando("pausar" if vai_pausar else "continuar", id=e.get("lendo"))
    return vai_pausar


def parar() -> None:
    """Encerra a leitura atual. As outras mensagens continuam na lista, esperando o play."""
    if balao_aberto():
        comando("encerrar")


def sinal_agora() -> str:
    """O sinal que está valendo: com o microfone em uso, por exemplo, o verde vira amarelo sozinho."""
    return _estado().get("sinal") or sinal()


def play_e_para_ouvir() -> bool:
    """Com o sinal amarelo escolhido pela pessoa, o play do fone lê a próxima mensagem que espera."""
    return sinal() == "amarelo" and esperando() > 0


def outro_som_tocando() -> bool:
    return bool(_estado().get("som"))


def lendo_resposta() -> bool:
    """Está lendo uma resposta de verdade (e não um aviso curto do próprio app)?"""
    e = _estado()
    return bool(e.get("lendo")) and e.get("tipo") != "info"


def lendo_aviso() -> bool:
    """Está lendo um aviso do próprio app, como o texto para conferir?"""
    e = _estado()
    return bool(e.get("lendo")) and e.get("tipo") == "info"


def calar_aviso() -> None:
    """Cala só o aviso do próprio app ("Para conferir: ..."), sem mexer nas respostas que esperam."""
    if balao_aberto():
        comando("calar_aviso")


def ouvir_proxima() -> bool:
    """Lê a mensagem mais antiga que ainda não foi ouvida."""
    if not esperando():
        return False
    comando("ouvir")
    return True


def repetir() -> bool:
    """Lê de novo a última resposta (não os avisos do próprio app)."""
    if not balao_aberto() and ler_json(_arq("ultima.json")) is None:
        return False
    comando("repetir")
    abrir_balao()
    return True


def mostrar_balao() -> None:
    comando("mostrar")
    abrir_balao()


# --------------------------------------------------------------------------- ditado e conversa de destino

def marcar_ditado(ligado: bool) -> None:
    """Enquanto a pessoa dita por este app, nenhuma resposta começa a falar por cima."""
    if ligado:
        gravar_json(_arq("ditando.json"), {"pid": os.getpid(), "quando": time.time()})
    else:
        apagar(_arq("ditando.json"))


def ditando() -> bool:
    d = ler_json(_arq("ditando.json"))
    # se o app fechou no meio, o marcador que sobrou não vale (nem um muito antigo)
    return bool(d) and app_aberto() and time.time() - d["quando"] < 1800


def apagar_textos() -> None:
    """As cópias que "Abrir no editor" cria."""
    pasta = _arq("texto")
    for nome in os.listdir(pasta) if os.path.isdir(pasta) else []:
        if nome.endswith(".txt"):
            apagar(os.path.join(pasta, nome))


def guardar_conversa(msg: dict) -> None:
    """Lembra qual conversa do Claude foi OUVIDA por último, para o "apertar para falar" responder nela."""
    if msg.get("conversa") and msg.get("app", "claude") == "claude":
        try:
            gravar_json(_arq("conversa.json"), {"conversa": msg["conversa"], "projeto": msg.get("projeto"),
                                                "quando": time.time()})
        except OSError:
            pass


def ultima_conversa(ate_minutos: float | None = None) -> str | None:
    """Título da última conversa ouvida, se foi há pouco tempo (prazo nas configurações; 0 = nunca)."""
    if ate_minutos is None:
        ate_minutos = float(config()["prazo_conversa"])
    d = ler_json(_arq("conversa.json"))
    if ate_minutos <= 0 or not d or time.time() - d.get("quando", 0) > ate_minutos * 60:
        return None
    return d.get("conversa")


def esquecer_conversa() -> None:
    apagar(_arq("conversa.json"))

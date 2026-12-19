"""Narrador: lê em voz alta, no fone, as mensagens que chegam numa fila de arquivos.

- Quem quer falar chama falar({...}). A mensagem vira um arquivo em .fala/ e o narrador é
  aberto em segundo plano, se ainda não estiver rodando (só existe um por vez).
- O narrador fala uma mensagem de cada vez, na ordem, e fecha sozinho quando a fila esvazia.
- parar() interrompe a fala e descarta a fila; repetir() lê de novo a última mensagem.
- Modo (arquivo .fala/modo.txt): "completa" (lê a resposta), "curta" (só avisa) ou "desligada".

Rodar `python fala.py` executa o narrador.
"""
from __future__ import annotations

import ctypes
import glob
import json
import os
import subprocess
import sys
import threading
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
PASTA = os.path.join(AQUI, ".fala")
ARQ_PARAR = os.path.join(PASTA, "parar")
ARQ_ULTIMA = os.path.join(PASTA, "ultima.json")
ARQ_MODO = os.path.join(PASTA, "modo.txt")
ARQ_CONVERSA = os.path.join(PASTA, "conversa.json")
ARQ_FALANDO = os.path.join(PASTA, "falando")  # existe só enquanto a voz está de fato falando
ARQ_CONFIG = os.path.join(PASTA, "config.json")
MUTEX = "Local\\HeadphoneBluetoothControl.Narrador"
MODOS = ("completa", "curta", "desligada")
CONFIG_PADRAO = {"voz": "windows:Maria", "velocidade": 1.0, "ler_sem_fone": True, "ao_fechar": "perguntar"}

_k32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None


# --------------------------------------------------------------------------- voz e velocidade

def config() -> dict:
    try:
        with open(ARQ_CONFIG, encoding="utf-8") as f:
            return {**CONFIG_PADRAO, **json.load(f)}
    except (OSError, ValueError):
        return dict(CONFIG_PADRAO)


def salvar_config(**mudancas) -> dict:
    c = {**config(), **mudancas}
    os.makedirs(PASTA, exist_ok=True)
    with open(ARQ_CONFIG, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=2)
    return c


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


# --------------------------------------------------------------------------- uso pelos outros programas

def modo() -> str:
    try:
        with open(ARQ_MODO, encoding="utf-8") as f:
            m = f.read().strip().lower()
        return m if m in MODOS else "completa"
    except OSError:
        return "completa"


def definir_modo(m: str) -> None:
    if m not in MODOS:
        raise ValueError(f"modo desconhecido: {m}")
    os.makedirs(PASTA, exist_ok=True)
    with open(ARQ_MODO, "w", encoding="utf-8") as f:
        f.write(m)


def leitura_ligada() -> bool:
    return modo() != "desligada"


def alternar_leitura() -> bool:
    """Liga/desliga a leitura das respostas (ex.: ao usar o modo de voz ao vivo do Claude). Devolve o novo estado."""
    if leitura_ligada():
        salvar_config(modo_antes_de_pausar=modo())
        definir_modo("desligada")
        parar()
        return False
    definir_modo(config().get("modo_antes_de_pausar") or "completa")
    return True


def esta_falando() -> bool:
    """Está lendo algo agora? (o narrador fica aberto uns 2 s depois de terminar; isso não conta)."""
    return os.path.exists(ARQ_FALANDO) and _narrador_aberto()


def _narrador_aberto() -> bool:
    if _k32 is None:
        return False
    _k32.OpenMutexW.restype = ctypes.c_void_p
    h = _k32.OpenMutexW(0x00100000, False, MUTEX)  # SYNCHRONIZE
    if h:
        _k32.CloseHandle(ctypes.c_void_p(h))
        return True
    return False


def _fila() -> list[str]:
    return sorted(glob.glob(os.path.join(PASTA, "fila-*.json")))


def _limpar_fila() -> None:
    for p in _fila():
        try:
            os.remove(p)
        except OSError:
            pass


def enfileirar(msg: dict) -> None:
    os.makedirs(PASTA, exist_ok=True)
    nome = os.path.join(PASTA, f"fila-{time.time_ns():020d}-{os.getpid()}.json")
    with open(nome + ".tmp", "w", encoding="utf-8") as f:
        json.dump(msg, f, ensure_ascii=False)
    os.replace(nome + ".tmp", nome)


def iniciar_narrador() -> None:
    if _narrador_aberto():
        return
    if os.path.exists(ARQ_PARAR):
        os.remove(ARQ_PARAR)  # pedido de parar antigo, de quando nada estava falando
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pyw if os.path.exists(pyw) else sys.executable
    flags = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    for extra in (0x01000000, 0):    # tenta sair do "job" do processo pai (CREATE_BREAKAWAY_FROM_JOB)
        try:
            subprocess.Popen([exe, os.path.abspath(__file__)], cwd=AQUI, creationflags=flags | extra,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True)
            return
        except OSError:
            continue


def falar(msg: dict) -> bool:
    """msg = {"tipo": "fim"|"aviso"|..., "texto": "..."}. Respeita o modo. Devolve True se vai falar."""
    m = modo()
    if m == "desligada":
        return False
    if not config().get("ler_sem_fone", True):
        try:
            from win_input import fone_conectado
            if not fone_conectado():
                return False
        except Exception:  # noqa: BLE001
            pass
    if m == "curta" and msg.get("tipo") == "fim" and msg.get("projeto"):
        msg = dict(msg, texto=f"{msg['projeto']} terminou.")
    if msg.get("conversa"):
        _guardar_conversa(msg)
    enfileirar(msg)
    iniciar_narrador()
    return True


def _guardar_conversa(msg: dict) -> None:
    """Lembra de qual conversa veio o último aviso, para o "apertar para falar" responder nela."""
    try:
        os.makedirs(PASTA, exist_ok=True)
        with open(ARQ_CONVERSA, "w", encoding="utf-8") as f:
            json.dump({"conversa": msg["conversa"], "projeto": msg.get("projeto"), "quando": time.time()},
                      f, ensure_ascii=False)
    except OSError:
        pass


def ultima_conversa(ate_minutos: float | None = None) -> str | None:
    """Título da conversa que avisou por último, se foi há pouco tempo (prazo nas configurações; 0 = nunca)."""
    if ate_minutos is None:
        ate_minutos = float(config().get("prazo_conversa", 5))
    if ate_minutos <= 0:
        return None
    try:
        with open(ARQ_CONVERSA, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if time.time() - d.get("quando", 0) > ate_minutos * 60:
        return None
    return d.get("conversa")


def esquecer_conversa() -> None:
    try:
        os.remove(ARQ_CONVERSA)
    except OSError:
        pass


def anunciar(texto: str) -> None:
    """Fala um aviso curto do próprio app, sem sinal sonoro, mesmo com a leitura desligada."""
    enfileirar({"tipo": "info", "texto": texto})
    iniciar_narrador()


ARQ_PAUSA = os.path.join(PASTA, "pausa")


def _pausado() -> bool:
    return os.path.exists(ARQ_PAUSA)


def pausar_ou_continuar() -> bool:
    """Play durante a leitura: pausa; de novo, continua de onde parou. Devolve True se ficou pausado."""
    if _pausado():
        _tirar_pausa()
        return False
    os.makedirs(PASTA, exist_ok=True)
    open(ARQ_PAUSA, "w").close()
    return True


def _tirar_pausa() -> None:
    try:
        os.remove(ARQ_PAUSA)
    except OSError:
        pass


def parar() -> None:
    _tirar_pausa()
    _limpar_fila()
    if _narrador_aberto():
        os.makedirs(PASTA, exist_ok=True)
        open(ARQ_PARAR, "w").close()


def repetir() -> bool:
    try:
        with open(ARQ_ULTIMA, encoding="utf-8") as f:
            msg = json.load(f)
    except (OSError, ValueError):
        return False
    enfileirar(msg)
    iniciar_narrador()
    return True


# --------------------------------------------------------------------------- o narrador

def _pediu_parar() -> bool:
    try:
        quando = os.stat(ARQ_PARAR).st_mtime_ns
        os.remove(ARQ_PARAR)
    except OSError:
        return False
    # descarta só o que já estava na fila; um aviso pedido logo depois de "parar" continua
    for p in _fila():
        try:
            if int(os.path.basename(p).split("-")[1]) <= quando:
                os.remove(p)
        except (OSError, ValueError, IndexError):
            pass
    return True


class _Vozes:
    """Guarda a voz escolhida; se a escolha muda no meio do caminho, troca na próxima mensagem."""

    def __init__(self) -> None:
        self._chave, self._voz, self._reserva = None, None, None

    def reserva(self):
        if self._reserva is None:
            import vozes
            self._reserva = vozes.criar("windows:Maria", config()["velocidade"])
        return self._reserva

    def atual(self):
        import vozes
        c = config()
        chave = (c["voz"], c["velocidade"])
        if chave != self._chave:
            self._chave, self._voz = chave, vozes.criar(c["voz"], c["velocidade"], PASTA)
        return self._voz

    def falar(self, texto: str) -> None:
        try:
            self.atual().falar(texto, _pediu_parar, _pausado)
        except Exception:  # noqa: BLE001 — sem internet, voz não instalada...: usa a voz do Windows
            self._chave = None
            if not _pediu_parar():
                self.reserva().falar(texto, _pediu_parar, _pausado)


def _limpar_audios() -> None:
    for p in glob.glob(os.path.join(PASTA, "voz-*.mp3")):
        try:
            os.remove(p)
        except OSError:
            pass


def _atender_fila(voz: _Vozes) -> None:
    import sons
    ocioso_desde = time.monotonic()
    while time.monotonic() - ocioso_desde < 2.0:
        if _pediu_parar():
            continue
        itens = _fila()
        if not itens:
            time.sleep(0.15)
            continue
        try:
            with open(itens[0], encoding="utf-8") as f:
                msg = json.load(f)
        except (OSError, ValueError):
            msg = None
        try:
            os.remove(itens[0])
        except OSError:
            pass
        if not msg or not msg.get("texto"):
            continue
        with open(ARQ_ULTIMA, "w", encoding="utf-8") as f:
            json.dump(msg, f, ensure_ascii=False)
        if msg.get("tipo") in sons.NOTAS:
            # o sinal toca ao mesmo tempo em que a voz já começa a preparar o 1º trecho
            threading.Thread(target=sons.tocar, args=(msg["tipo"],), daemon=True).start()
        if not _pediu_parar():
            _tirar_pausa()  # uma pausa esquecida de antes não segura a resposta nova
            open(ARQ_FALANDO, "w").close()
            try:
                voz.falar(msg["texto"])
            finally:
                try:
                    os.remove(ARQ_FALANDO)
                except OSError:
                    pass
        ocioso_desde = time.monotonic()


def main() -> int:
    os.makedirs(PASTA, exist_ok=True)
    sp = None
    _limpar_audios()
    while True:
        _k32.CreateMutexW.restype = ctypes.c_void_p
        h = _k32.CreateMutexW(None, True, MUTEX)
        if not h or ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS: já tem narrador
            if h:
                _k32.CloseHandle(ctypes.c_void_p(h))
            return 0
        try:
            sp = sp or _Vozes()
            _atender_fila(sp)
            _limpar_audios()
        finally:
            _k32.ReleaseMutex(ctypes.c_void_p(h))
            _k32.CloseHandle(ctypes.c_void_p(h))
        if not _fila():  # chegou algo enquanto fechava? então continua
            return 0


if __name__ == "__main__":
    sys.exit(main())

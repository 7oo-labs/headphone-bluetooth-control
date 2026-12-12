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
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
PASTA = os.path.join(AQUI, ".fala")
ARQ_PARAR = os.path.join(PASTA, "parar")
ARQ_ULTIMA = os.path.join(PASTA, "ultima.json")
ARQ_MODO = os.path.join(PASTA, "modo.txt")
MUTEX = "Local\\HeadphoneBluetoothControl.Narrador"
VELOCIDADE = 1          # -10 (devagar) .. 10 (rápido)
MODOS = ("completa", "curta", "desligada")

_k32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None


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


def esta_falando() -> bool:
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
    if esta_falando():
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
    if m == "curta" and msg.get("tipo") == "fim" and msg.get("projeto"):
        msg = dict(msg, texto=f"{msg['projeto']} terminou.")
    enfileirar(msg)
    iniciar_narrador()
    return True


def parar() -> None:
    _limpar_fila()
    if esta_falando():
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

def _voz():
    import comtypes.client
    sp = comtypes.client.CreateObject("SAPI.SpVoice")
    for v in sp.GetVoices():
        desc = v.GetDescription()
        if "Brazil" in desc or "Brasil" in desc or "Portug" in desc:
            sp.Voice = v
            break
    sp.Rate = VELOCIDADE
    return sp


def _pediu_parar() -> bool:
    if os.path.exists(ARQ_PARAR):
        try:
            os.remove(ARQ_PARAR)
        except OSError:
            pass
        _limpar_fila()
        return True
    return False


def _falar_interrompivel(sp, texto: str) -> None:
    sp.Speak(texto, 1)  # assíncrono
    while not sp.WaitUntilDone(100):
        if _pediu_parar():
            sp.Speak("", 3)  # assíncrono + descarta o que estava falando
            return


def _atender_fila(sp) -> None:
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
        sons.tocar(msg.get("tipo", "fim"))
        if not _pediu_parar():
            _falar_interrompivel(sp, msg["texto"])
        ocioso_desde = time.monotonic()


def main() -> int:
    os.makedirs(PASTA, exist_ok=True)
    sp = None
    while True:
        _k32.CreateMutexW.restype = ctypes.c_void_p
        h = _k32.CreateMutexW(None, True, MUTEX)
        if not h or ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS: já tem narrador
            if h:
                _k32.CloseHandle(ctypes.c_void_p(h))
            return 0
        try:
            sp = sp or _voz()
            _atender_fila(sp)
        finally:
            _k32.ReleaseMutex(ctypes.c_void_p(h))
            _k32.CloseHandle(ctypes.c_void_p(h))
        if not _fila():  # chegou algo enquanto fechava? então continua
            return 0


if __name__ == "__main__":
    sys.exit(main())

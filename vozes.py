"""Vozes do narrador. Cada voz sabe falar um texto e parar no meio quando pedirem.

windows:...  vozes do próprio Windows (SAPI). Sem internet, mais robóticas.
edge:...     vozes neurais da Microsoft (as do "Ler em voz alta" do Edge). Bem mais naturais,
             mas precisam de internet: o texto é enviado ao serviço da Microsoft para virar áudio.
"""
from __future__ import annotations

import asyncio
import ctypes
import math
import os
import queue
import re
import threading
import time
from typing import Callable

# (id, nome falado, descrição curta)
CATALOGO = [
    ("windows:Maria", "Maria", "voz do Windows, funciona sem internet"),
    ("edge:pt-BR-FranciscaNeural", "Francisca", "voz natural, feminina"),
    ("edge:pt-BR-ThalitaMultilingualNeural", "Thalita", "voz natural, feminina, também lê bem palavras em inglês"),
    ("edge:pt-BR-AntonioNeural", "Antônio", "voz natural, masculina"),
    ("edge:en-US-AndrewMultilingualNeural", "Andrew", "voz natural, masculina, multilíngue"),
    ("edge:en-US-AvaMultilingualNeural", "Ava", "voz natural, feminina, multilíngue"),
]
VELOCIDADE_MIN, VELOCIDADE_MAX = 0.7, 2.0

Parar = Callable[[], bool]


def nome_da_voz(voz_id: str) -> str:
    for vid, nome, _ in CATALOGO:
        if vid == voz_id:
            return nome
    return voz_id.split(":", 1)[-1]


def dividir(texto: str, primeiro: int = 180, resto: int = 450) -> list[str]:
    """Divide em pedaços por frase: o primeiro é curto para a fala começar logo."""
    frases = re.split(r"(?<=[.!?;:])\s+", texto.strip())
    pedacos, atual = [], ""
    for f in frases:
        limite = primeiro if not pedacos else resto
        if atual and len(atual) + 1 + len(f) > limite:
            pedacos.append(atual)
            atual = f
        else:
            atual = f"{atual} {f}".strip()
    if atual:
        pedacos.append(atual)
    return pedacos


class VozWindows:
    def __init__(self, nome: str = "Maria", velocidade: float = 1.0) -> None:
        import comtypes.client
        self.sp = comtypes.client.CreateObject("SAPI.SpVoice")
        for v in self.sp.GetVoices():
            if nome.lower() in v.GetDescription().lower():
                self.sp.Voice = v
                break
        # SAPI: +10 ≈ 3x mais rápido, -10 ≈ 3x mais devagar
        self.sp.Rate = max(-10, min(10, round(10 * math.log(velocidade) / math.log(3))))

    def falar(self, texto: str, parar: Parar) -> None:
        self.sp.Speak(texto, 1)  # assíncrono
        while not self.sp.WaitUntilDone(100):
            if parar():
                self.sp.Speak("", 3)  # descarta o resto
                return


class VozEdge:
    def __init__(self, nome: str, velocidade: float = 1.0, pasta: str = ".") -> None:
        import edge_tts  # noqa: F401 — falha cedo se não estiver instalado
        self.nome = nome
        self.taxa = f"{round((velocidade - 1) * 100):+d}%"
        self.pasta = pasta
        self._mci = ctypes.windll.winmm.mciSendStringW

    def _gerar(self, texto: str, arquivo: str) -> None:
        import edge_tts
        asyncio.run(edge_tts.Communicate(texto, self.nome, rate=self.taxa).save(arquivo))

    def _tocar(self, arquivo: str, alias: str, parar: Parar) -> bool:
        buf = ctypes.create_unicode_buffer(64)
        if self._mci(f'open "{arquivo}" type mpegvideo alias {alias}', None, 0, None) != 0:
            raise OSError("não consegui abrir o áudio")
        try:
            self._mci(f"play {alias}", None, 0, None)
            while True:
                time.sleep(0.08)
                if parar():
                    self._mci(f"stop {alias}", None, 0, None)
                    return False
                self._mci(f"status {alias} mode", buf, 64, None)
                if buf.value != "playing":
                    return True
        finally:
            self._mci(f"close {alias}", None, 0, None)

    def falar(self, texto: str, parar: Parar) -> None:
        """Gera o próximo pedaço enquanto o atual toca, para não haver pausas longas."""
        os.makedirs(self.pasta, exist_ok=True)
        pedacos = dividir(texto)
        prontos: queue.Queue = queue.Queue(maxsize=2)
        cancelado = threading.Event()

        def produtor() -> None:
            for i, p in enumerate(pedacos):
                if cancelado.is_set():
                    break
                arq = os.path.join(self.pasta, f"voz-{os.getpid()}-{i}.mp3")
                try:
                    self._gerar(p, arq)
                    prontos.put((arq, None))
                except Exception as ex:  # noqa: BLE001
                    prontos.put((None, ex))
                    return
            prontos.put((None, None))

        threading.Thread(target=produtor, daemon=True).start()
        i = 0
        try:
            while True:
                arq, erro = prontos.get(timeout=30)
                if erro:
                    raise erro
                if arq is None:
                    return
                try:
                    if not self._tocar(arq, f"hbc{os.getpid()}x{i}", parar):
                        return
                finally:
                    try:
                        os.remove(arq)
                    except OSError:
                        pass
                i += 1
        finally:
            cancelado.set()


def criar(voz_id: str, velocidade: float = 1.0, pasta: str = "."):
    tipo, _, nome = voz_id.partition(":")
    velocidade = max(VELOCIDADE_MIN, min(VELOCIDADE_MAX, velocidade))
    if tipo == "edge":
        return VozEdge(nome, velocidade, pasta)
    return VozWindows(nome or "Maria", velocidade)

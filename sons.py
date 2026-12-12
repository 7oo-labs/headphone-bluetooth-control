"""Sinais sonoros curtos e baixinhos, gerados na hora (sem arquivos de áudio).

fim     -> duas notas subindo  (uma resposta terminou)
aviso   -> duas notas descendo (o agente precisa de você)
ouvindo -> uma nota curta      (o ditado ligou: pode falar)
enviado -> duas notas subindo, agudas (mensagem enviada)
revisar -> duas notas descendo, graves (parou sem enviar, para você conferir)
trocou  -> três notas rápidas (abriu a conversa que acabou de avisar, antes de ligar o ditado)
"""
from __future__ import annotations

import io
import math
import struct
import wave

TAXA = 22050
VOLUME = 0.16  # 0..1 — baixo de propósito

NOTAS = {
    "fim": [(659.3, 0.14), (987.8, 0.22)],
    "aviso": [(880.0, 0.14), (659.3, 0.14), (659.3, 0.22)],
    "ouvindo": [(783.99, 0.12)],
    "enviado": [(783.99, 0.10), (1046.5, 0.16)],
    "revisar": [(659.3, 0.12), (523.25, 0.20)],
    "trocou": [(587.33, 0.07), (587.33, 0.07), (880.0, 0.12)],
}


def gerar_wav(nome: str) -> bytes:
    amostras = []
    for freq, dur in NOTAS.get(nome, NOTAS["fim"]):
        n = int(TAXA * dur)
        ataque = int(TAXA * 0.008)
        for i in range(n):
            env = min(1.0, i / ataque) * math.exp(-4.0 * i / n)  # entra macio e some devagar
            som = math.sin(2 * math.pi * freq * i / TAXA) + 0.25 * math.sin(4 * math.pi * freq * i / TAXA)
            amostras.append(int(32767 * VOLUME * env * som / 1.25))
        amostras.extend([0] * int(TAXA * 0.03))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes(struct.pack(f"<{len(amostras)}h", *amostras))
    return buf.getvalue()


def tocar(nome: str) -> None:
    """Toca e espera terminar. Fora do Windows, não faz nada."""
    try:
        import winsound
    except ImportError:
        return
    winsound.PlaySound(gerar_wav(nome), winsound.SND_MEMORY)

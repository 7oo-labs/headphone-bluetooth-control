"""Ouça as vozes e escolha a sua.

  python amostras_de_voz.py                 toca uma amostra de cada voz, numeradas
  python amostras_de_voz.py velocidade      toca a voz escolhida em 3 velocidades
  python amostras_de_voz.py escolher 2      passa a usar a voz número 2
  python amostras_de_voz.py escolher 2 1.2  voz 2, 20% mais rápida
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fala  # noqa: E402
import vozes  # noqa: E402

EXEMPLO = ("headphone bluetooth control terminou. Os testes passaram e as mudanças foram enviadas ao GitHub. "
           "Próximo passo: apertar para falar.")


def _nunca() -> bool:
    return False


def tocar_todas() -> None:
    v = fala.config()["velocidade"]
    for i, (vid, nome, desc) in enumerate(vozes.CATALOGO, 1):
        print(f"{i}. {nome} — {desc}", flush=True)
        try:
            vozes.criar(vid, v, fala.PASTA).falar(f"Opção {i}. Eu sou {nome}. {EXEMPLO}", _nunca)
        except Exception as ex:  # noqa: BLE001
            print(f"   (não consegui tocar: {ex})")


def tocar_velocidades() -> None:
    vid = fala.config()["voz"]
    for v in (1.0, 1.2, 1.4):
        print(f"{vozes.nome_da_voz(vid)} a {round(v * 100)}%", flush=True)
        vozes.criar(vid, v, fala.PASTA).falar(f"Velocidade {round(v * 100)} por cento. {EXEMPLO}", _nunca)


def escolher(numero: int, velocidade: float | None) -> None:
    vid = vozes.CATALOGO[numero - 1][0]
    mudancas = {"voz": vid}
    if velocidade:
        mudancas["velocidade"] = velocidade
    c = fala.salvar_config(**mudancas)
    print(f"Escolhida: {vozes.nome_da_voz(vid)}, velocidade {c['velocidade']}")
    vozes.criar(c["voz"], c["velocidade"], fala.PASTA).falar("Pronto. A partir de agora, sou eu que leio as respostas.", _nunca)


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        tocar_todas()
    elif a[0] == "velocidade":
        tocar_velocidades()
    elif a[0] == "escolher" and len(a) >= 2:
        escolher(int(a[1]), float(a[2]) if len(a) > 2 else None)
    else:
        print(__doc__)

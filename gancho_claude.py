"""Gancho do Claude Code (eventos Stop e Notification) — e também do 'notify' do Codex.

O Claude Code manda um JSON pela entrada padrão; o Codex manda o JSON como último argumento.
O script só monta a frase, põe na fila do narrador (fala.py) e sai na hora: nunca atrasa o agente.

Configuração em %USERPROFILE%\\.claude\\settings.json (veja o README).
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fala  # noqa: E402
from respostas import mensagem_do_gancho  # noqa: E402

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "gancho.log")


def registrar(linha: str) -> None:
    """Diagnóstico mínimo: quais campos chegaram (sem guardar o texto da resposta)."""
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        if os.path.exists(LOG) and os.path.getsize(LOG) > 200_000:
            os.replace(LOG, LOG + ".antigo")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {linha}\n")
    except OSError:
        pass


def main() -> int:
    try:
        if len(sys.argv) > 1 and sys.argv[-1].lstrip().startswith("{"):
            bruto = sys.argv[-1]
        else:
            bruto = sys.stdin.buffer.read().decode("utf-8-sig", "replace")
        dados = json.loads(bruto or "{}")
        msg = mensagem_do_gancho(dados, velocidade=fala.config()["velocidade"])
        evento = dados.get("hook_event_name") or dados.get("type")
        info = f"{evento} {dados.get('notification_type') or ''} campos={sorted(dados)}"
        if msg is None:
            registrar(info + " -> nada a falar")
        else:
            vai = fala.falar(msg)
            registrar(info + f" -> {len(msg['texto'])} letras, modo={fala.modo()}, {'na fila' if vai else 'silêncio'}")
    except Exception:  # noqa: BLE001 — um gancho nunca pode atrapalhar o agente
        registrar("ERRO " + traceback.format_exc().replace("\n", " | "))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Gancho dos agentes: Claude Code (Stop e Notification), Codex e Antigravity (Stop).

  gancho_claude.py                      Claude Code
  gancho_claude.py --app codex          Codex
  gancho_claude.py --app antigravity    Antigravity

O agente manda um JSON pela entrada padrão. O script só monta a frase, põe na fila do painel (fala.py)
e sai na hora: nunca atrasa o agente. A configuração de cada um está no README.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fala  # noqa: E402
import respostas  # noqa: E402
from respostas import mensagem_do_antigravity, mensagem_do_codex, mensagem_do_gancho  # noqa: E402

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


LEITORES = {"claude": mensagem_do_gancho, "codex": mensagem_do_codex, "antigravity": mensagem_do_antigravity}
RESPOSTAS = {"codex": "{}", "antigravity": '{"decision": "stop"}'}  # o que cada agente espera ler de volta


def main() -> int:
    app = sys.argv[sys.argv.index("--app") + 1] if "--app" in sys.argv[:-1] else "claude"
    try:
        if len(sys.argv) > 1 and sys.argv[-1].lstrip().startswith("{"):
            bruto = sys.argv[-1]
        else:
            bruto = sys.stdin.buffer.read().decode("utf-8-sig", "replace")
        dados = json.loads(bruto or "{}")
        cfg = fala.config()
        respostas.configurar(cfg)
        msg = LEITORES[app](dados, velocidade=cfg["velocidade"])
        evento = dados.get("hook_event_name") or dados.get("hookEventName") or dados.get("type")
        info = f"{app} {evento} {dados.get('notification_type') or ''} campos={sorted(dados)}"
        if not fala.programa_ligado(app):
            registrar(info + " -> desligado nas Configurações")
        elif msg is None:
            registrar(info + " -> nada a falar")
        else:
            vai = fala.falar(msg)
            registrar(info + f" -> {len(msg['texto'])} letras, sinal={fala.sinal()}, {'fala ao chegar' if vai else 'espera na lista'}")
    except Exception:  # noqa: BLE001 — um gancho nunca pode atrapalhar o agente
        registrar("ERRO " + traceback.format_exc().replace("\n", " | "))
    if app in RESPOSTAS:
        print(RESPOSTAS[app])
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Serviço de escuta dos botões: roda num processo separado, sem interface.

Por quê: com o laço do Tkinter no mesmo processo, o Windows deixa de chamar o gancho de teclado de baixo nível
(testado: 0 de 4 teclas com Tkinter, 4 de 4 sem ele). Isolado aqui, o gancho fica rápido e confiável, e no futuro
este mesmo serviço roda em segundo plano mesmo com a janela fechada.

Protocolo (uma linha JSON por mensagem, só ASCII):
  serviço -> app (stdout): eventos InputEvent
  app -> serviço (stdin):  {"capture_media": bool, "capture_volume": bool}
Quando o app fecha (stdin termina), o serviço encerra sozinho.
"""
from __future__ import annotations

import dataclasses
import json
import queue
import subprocess
import sys
import threading
from pathlib import Path

from win_input import DeviceInfo, InputEvent, WinInput


def to_json(ev: InputEvent) -> str:
    d = dataclasses.asdict(ev)
    d["reports"] = [r.hex() for r in ev.reports]
    return json.dumps(d)


def from_json(line: str) -> InputEvent:
    d = json.loads(line)
    dev = d.pop("device")
    reports = [bytes.fromhex(h) for h in d.pop("reports")]
    return InputEvent(**d, device=DeviceInfo(**dev) if dev else None, reports=reports)


def serve() -> None:
    q: queue.Queue[InputEvent] = queue.Queue()
    listener = WinInput(q)
    listener.start()

    def writer() -> None:
        while True:
            line = to_json(q.get())
            try:
                sys.stdout.write(line + "\n")
                sys.stdout.flush()
            except (OSError, ValueError):
                return  # o app fechou

    threading.Thread(target=writer, name="writer", daemon=True).start()
    for line in sys.stdin:  # comandos do app
        try:
            cmd = json.loads(line)
            listener.capture_media = bool(cmd.get("capture_media", listener.capture_media))
            listener.capture_volume = bool(cmd.get("capture_volume", listener.capture_volume))
        except ValueError:
            pass
    listener.stop()


class InputServiceClient:
    """Lado do app: inicia o serviço e entrega os eventos numa queue.Queue, igual ao WinInput."""

    def __init__(self, events: "queue.Queue[InputEvent]"):
        self.q = events
        self._capture = {"capture_media": False, "capture_volume": False}
        self.proc: subprocess.Popen | None = None

    def start(self) -> None:
        exe = Path(sys.executable)
        console = exe.with_name("python.exe")  # pythonw não tem stdout confiável; CREATE_NO_WINDOW esconde o console
        self.proc = subprocess.Popen(
            [str(console if console.exists() else exe), str(Path(__file__).resolve())],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="ascii", bufsize=1, creationflags=subprocess.CREATE_NO_WINDOW)
        proc = self.proc
        threading.Thread(target=self._reader, args=(proc,), name="service-reader", daemon=True).start()
        self._send()

    def _reader(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:
            try:
                self.q.put(from_json(line))
            except (ValueError, TypeError) as ex:
                self.q.put(InputEvent("status", key="serviço", detail=f"mensagem inválida: {ex}"))

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _send(self) -> None:
        if self.alive():
            try:
                self.proc.stdin.write(json.dumps(self._capture) + "\n")
                self.proc.stdin.flush()
            except OSError:
                pass

    @property
    def capture_media(self) -> bool:
        return self._capture["capture_media"]

    @capture_media.setter
    def capture_media(self, value: bool) -> None:
        self._capture["capture_media"] = bool(value)
        self._send()

    @property
    def capture_volume(self) -> bool:
        return self._capture["capture_volume"]

    @capture_volume.setter
    def capture_volume(self, value: bool) -> None:
        self._capture["capture_volume"] = bool(value)
        self._send()

    def stop(self) -> None:
        if self.proc:
            try:
                self.proc.stdin.close()  # o serviço encerra ao ver o fim da entrada
                self.proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()


if __name__ == "__main__":
    serve()

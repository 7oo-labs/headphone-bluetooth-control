"""Núcleo portável do Headphone Bluetooth Control: motor de gestos + regras de mapeamento.

Não depende de sistema operacional. O adaptador de cada SO (Windows hoje; Linux/Android depois) só precisa
chamar GestureEngine.feed(tecla, down, t_ms) e GestureEngine.tick(agora_ms).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterable, Optional


def now_ms() -> int:
    return time.monotonic_ns() // 1_000_000


@dataclass
class Gesture:
    key: str          # PLAY_PAUSE, NEXT, VOLABS_UP, HID_PLAY ...
    kind: str         # x1, x2, x3..., hold, x1+hold ...
    taps: int         # acionamentos no total (segurar conta 1)
    start: int
    end: int
    vol_delta: float = 0.0

    @property
    def name(self) -> str:
        return f"{self.key}.{self.kind}"


class _State:
    __slots__ = ("down", "hold_fired", "down_at", "first_at", "last_up_at", "taps", "vol_delta")

    def __init__(self) -> None:
        self.down = self.hold_fired = False
        self.down_at = self.first_at = self.last_up_at = 0
        self.taps = 0
        self.vol_delta = 0.0

    def reset(self) -> None:
        self.taps = 0
        self.vol_delta = 0.0


class GestureEngine:
    """Transforma eventos down/up com horário em gestos (x1, x2, x3, hold, x1+hold...)."""

    def __init__(self, on_gesture: Callable[[Gesture], None], tap_window_ms: int = 400, hold_ms: int = 700):
        self.on_gesture = on_gesture
        self.tap_window_ms = tap_window_ms
        self.hold_ms = hold_ms
        self._states: dict[str, _State] = {}

    def _get(self, key: str) -> _State:
        s = self._states.get(key)
        if s is None:
            s = self._states[key] = _State()
        return s

    def feed(self, key: str, down: bool, t: int) -> None:
        s = self._get(key)
        if down:
            if s.down:
                return  # auto-repeat enquanto segura
            s.down = True
            s.down_at = t
            if s.taps == 0:
                s.first_at = t
        else:
            if not s.down and s.taps == 0:
                s.first_at = t  # "up" sem "down" visto: conta como toque
            s.down = False
            if s.hold_fired:
                s.hold_fired = False
                s.reset()
                return
            s.taps += 1
            s.last_up_at = t

    def tap(self, key: str, t: int, vol_delta: float = 0.0) -> None:
        self.feed(key, True, t)
        self._get(key).vol_delta += vol_delta
        self.feed(key, False, t)

    def extend(self, key: str, t: int, vol_delta: float = 0.0) -> None:
        """Junta um eco (ex.: a 2ª notificação de volume do mesmo toque) ao toque anterior, sem contar outro toque."""
        s = self._get(key)
        if s.taps == 0 or s.down:
            self.tap(key, t, vol_delta)  # o gesto anterior já foi emitido: vira um toque novo
            return
        s.vol_delta += vol_delta
        s.last_up_at = t

    def tick(self, now: int) -> None:
        for key, s in list(self._states.items()):
            if s.down and not s.hold_fired and now - s.down_at >= self.hold_ms:
                s.hold_fired = True
                kind = "hold" if s.taps == 0 else f"x{s.taps}+hold"
                self._emit(Gesture(key, kind, s.taps + 1, s.first_at, now, s.vol_delta))
                s.reset()
            elif s.down and now - s.down_at > 8000:
                s.down = s.hold_fired = False  # "up" perdido
                s.reset()
            elif not s.down and s.taps > 0 and now - s.last_up_at >= self.tap_window_ms:
                self._emit(Gesture(key, f"x{s.taps}", s.taps, s.first_at, s.last_up_at, s.vol_delta))
                s.reset()

    def _emit(self, g: Gesture) -> None:
        self.on_gesture(g)


# --------------------------------------------------------------------------- regras

@dataclass
class Rule:
    device: Optional[str]
    gesture: str
    action: str
    line: int
    app: Optional[str] = None  # {programa} em foco, ex.: {claude}


class RuleSet:
    def __init__(self) -> None:
        self.rules: list[Rule] = []
        self.errors: list[str] = []

    @classmethod
    def parse(cls, lines: Iterable[str]) -> "RuleSet":
        rs = cls()
        for n, raw in enumerate(lines, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            device = app = None
            erro = None
            while line[:1] in ("[", "{"):
                fecha = "]" if line[0] == "[" else "}"
                end = line.find(fecha)
                if end < 0:
                    erro = f"linha {n}: falta {fecha}"
                    break
                if fecha == "]":
                    device = line[1:end].strip()
                else:
                    app = line[1:end].strip()
                line = line[end + 1:].strip()
            if erro:
                rs.errors.append(erro)
                continue
            if "=" not in line or line.index("=") == 0:
                rs.errors.append(f"linha {n}: falta =")
                continue
            gesture, action = line.split("=", 1)
            rs.rules.append(Rule(device, gesture.strip(), action.strip(), n, app))
        return rs

    def find(self, gesture: str, device: Optional[str], app: Optional[str] = None) -> Optional[Rule]:
        """A regra mais específica vence: programa em foco vale mais que fone, que vale mais que a genérica."""
        best, best_score = None, -1
        for r in self.rules:
            if r.gesture.lower() != gesture.lower():
                continue
            if r.app and not (app and r.app.lower() in app.lower()):
                continue
            if r.device and not (device and r.device.lower() in device.lower()):
                continue
            score = (2 if r.app else 0) + (1 if r.device else 0)
            if score > best_score:
                best, best_score = r, score
        return best


def parse_actions(text: str) -> list[tuple[str, str]]:
    """'pass && say: oi' -> [('pass',''), ('say','oi')]"""
    out = []
    for part in text.split("&&"):
        a = part.strip()
        if not a:
            continue
        head, sep, tail = a.partition(":")
        if sep and head.strip().isalpha():
            out.append((head.strip().lower(), tail.strip()))
        else:
            out.append((a.lower(), ""))
    return out


def fill(template: str, g: Gesture, device: str, as_json: bool = False) -> str:
    esc = (lambda v: json.dumps(v)[1:-1]) if as_json else (lambda v: v)
    return (template.replace("{gesture}", esc(g.name)).replace("{key}", esc(g.key))
            .replace("{taps}", str(g.taps)).replace("{device}", esc(device))
            .replace("{time}", esc(datetime.now().isoformat(timespec="milliseconds"))))


DEFAULT_BODY = '{"gesture":"{gesture}","key":"{key}","taps":{taps},"device":"{device}","time":"{time}"}'

DEFAULT_MAPPING = """\
# ============================================================================
#  Mapeamento de gestos do fone  ->  ações
#  Salve o arquivo: o app recarrega sozinho.
# ============================================================================
#
#  Formato:   [Fone opcional] TECLA.GESTO = ação && outra ação
#
#  TECLA (veja o nome na coluna 'Gesto' do app):
#     PLAY_PAUSE, NEXT, PREV, STOP, PLAY, VOL_UP, VOL_DOWN, MUTE
#     VOLABS_UP / VOLABS_DOWN / VOLABS_MUTE  -> volume mudou sem tecla (fone com 'volume absoluto')
#     HID_PLAY, HID_PAUSE, HID_FAST_FORWARD, HID_VOICE_COMMAND ... -> comandos HID sem tecla equivalente
#
#  GESTO:  x1, x2, x3 (qualquer número), hold (segurar), x1+hold (toca e segura)
#
#  [Fone] filtra por parte do nome do dispositivo, ex.:  [A9 Pro] PLAY_PAUSE.x2 = ...
#  {programa} vale só quando esse programa está em primeiro plano, ex.:  {claude} PLAY_PAUSE.x1 = ditado
#  (dá para juntar os dois: [M10] {claude} ...). A regra mais específica vence.
#
#  AÇÕES:
#     pass                 deixa o comando seguir para o player (só faz diferença no modo captura)
#     block                engole o comando
#     beep                 bip do Windows
#     say: texto           fala em voz alta (confirma que o gesto foi lido)
#     run: comando         executa um comando, ex.: run: start https://claude.ai
#     hotkey: win+h        envia um atalho (ctrl, shift, alt, win, a-z, 0-9, f1-f24, space, enter...)
#     post: URL | {json}   HTTP POST (webhook p/ agente de IA). Variáveis: {gesture} {key} {taps} {device} {time}
#                          sem json, envia {"gesture":...,"device":...} automaticamente
#     fala: parar          cala a leitura de uma resposta da IA (um toque no play pausa)
#     fala: repetir        lê de novo a última resposta
#     fala: ouvir          lê a próxima resposta que está esperando
#     fala: ligar | esperar | desligar   sinal verde (fala) / amarelo (espera o play) / vermelho (não fala)
#     fala: curta | completa   só avisa que terminou / lê a resposta inteira
#     fala: trocar voz     passa para a próxima voz da lista (anuncia o nome)
#     fala: mais rápido | mais devagar  muda a velocidade da leitura em 10%
#     ditado               apertar para falar: 1º toque liga o ditado do programa em foco, 2º toque envia
#     ditado: sem enviar   igual, mas deixa o texto no campo para você revisar
#     ditado: cancelar     desliga o ditado sem enviar
#
#  Sem regra para o gesto: no modo captura o comando é repassado ao player (igual a 'pass').
# ----------------------------------------------------------------------------

PLAY_PAUSE.x1   = pass
PLAY_PAUSE.x2   = say: toque duplo
PLAY_PAUSE.x3   = say: toque triplo
PLAY_PAUSE.hold = say: segurou
NEXT.x1         = pass && say: próxima
PREV.x1         = pass && say: anterior

# Com o Claude na frente, o play vira "apertar para falar" (nos outros programas continua play/pausa)
{claude} PLAY_PAUSE.x1 = ditado

# Exemplos (tire o # para ativar):
# PLAY_PAUSE.hold = hotkey: win+h                         # abre o ditado por voz do Windows
# PLAY_PAUSE.x3   = run: start https://claude.ai
# PLAY_PAUSE.x2   = post: http://localhost:8787/gesto      # avisa um agente local
# [A9 Pro] NEXT.x1 = say: A9 pediu a próxima
# VOLABS_UP.x2    = say: volume duas vezes
# NEXT.hold       = fala: repetir                         # ouve de novo a última resposta da IA
"""

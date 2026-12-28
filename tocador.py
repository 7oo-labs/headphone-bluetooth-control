"""Tocador: junta os pedacinhos de voz de uma mensagem numa linha do tempo só.

A voz é gerada em pedaços (assim a fala começa logo) e cada pedaço vira um arquivo de áudio. O tocador sabe a
duração de cada um — a dos que ainda não ficaram prontos é estimada pelo tamanho do texto — e por isso pode
mostrar "0:12 de 1:40" e pular para qualquer ponto. Os áudios ficam guardados até a mensagem sair da lista.
"""
from __future__ import annotations

import ctypes
import os
import queue
import threading
import time
import wave

import vozes



def estimar(texto: str, voz: str, velocidade: float) -> float:
    """Duração provável, antes de o áudio existir (medido: as vozes do Windows falam mais devagar)."""
    letras = 15.5 if voz.startswith("edge:") else 10.0
    return max(len(texto), 4) / (letras * max(velocidade, 0.1))


def duracao(arquivo: str) -> float:
    """Segundos de áudio, sem abrir o tocador do Windows (o MP3 da voz online tem 48 mil bits por segundo)."""
    if arquivo.endswith(".wav"):
        with wave.open(arquivo, "rb") as w:
            return w.getnframes() / w.getframerate()
    return os.path.getsize(arquivo) * 8 / 48000


class Audio:
    """Os pedaços de uma mensagem. Prepara primeiro os que a pessoa vai ouvir a seguir."""

    def __init__(self, id_: str, texto: str, voz: str, velocidade: float, pasta: str, trabalhadores: int = 3,
                 vez: int = 0) -> None:
        self.chave = (texto, voz, velocidade)
        self.voz, self.velocidade = voz, velocidade
        self.pedacos = vozes.dividir_rapido(texto) or [" "]
        self.base = os.path.join(pasta, f"voz-{id_}-{time.time_ns()}")
        self.arquivos: list[str | None] = [None] * len(self.pedacos)
        self.duracoes = [estimar(p, voz, velocidade) for p in self.pedacos]
        self.erros: dict[int, str] = {}
        self.vez = vez            # pedaço que está tocando (os geradores seguem a partir daqui)
        self._fazendo: set[int] = set()
        self._cancelado = False
        self._falhas_online = 0
        self._cond = threading.Condition()
        for _ in range(min(trabalhadores, len(self.pedacos))):
            threading.Thread(target=self._gerar, daemon=True, name="gerador").start()

    # ------------------------------------------------------------------ linha do tempo
    @property
    def total(self) -> float:
        return sum(self.duracoes)

    def inicio(self, i: int) -> float:
        return sum(self.duracoes[:i])

    def onde(self, segundos: float) -> tuple[int, float]:
        """(pedaço, segundos dentro dele)"""
        resto = max(0.0, segundos)
        for i, d in enumerate(self.duracoes):
            if resto < d or i == len(self.duracoes) - 1:
                return i, min(resto, max(0.0, d - 0.05))
            resto -= d
        return 0, 0.0

    def onde_fracao(self, f: float) -> tuple[int, float]:
        """O mesmo ponto do texto, seja qual for a voz: conta pelas letras, que não mudam enquanto os áudios ficam prontos."""
        letras = max(0.0, min(1.0, f)) * sum(map(len, self.pedacos))
        for i, p in enumerate(self.pedacos):
            if letras < len(p) or i == len(self.pedacos) - 1:
                d = self.duracoes[i]
                return i, max(0.0, min(d - 0.05, letras / len(p) * d))
            letras -= len(p)
        return 0, 0.0

    def pronto(self, i: int) -> bool:
        return self.arquivos[i] is not None

    def esperar(self, i: int, segundos: float) -> bool:
        with self._cond:
            if not self.pronto(i) and i not in self.erros:
                self._cond.wait(segundos)
            return self.pronto(i)

    # ------------------------------------------------------------------ geração
    def _proximo(self) -> int | None:
        n = len(self.pedacos)
        for i in [*range(self.vez, n), *range(0, self.vez)]:
            if self.arquivos[i] is None and i not in self._fazendo and i not in self.erros:
                return i
        return None

    def _gerar(self) -> None:
        while True:
            with self._cond:
                i = None if self._cancelado else self._proximo()
                if i is None:
                    return
                self._fazendo.add(i)
            arquivo, erro = None, ""
            try:
                arquivo = self._gerar_um(i)
            except Exception as ex:  # noqa: BLE001
                erro = str(ex) or type(ex).__name__
            with self._cond:
                self._fazendo.discard(i)
                if self._cancelado:
                    if arquivo:
                        _apagar(arquivo)
                    return
                if arquivo:
                    self.duracoes[i] = max(duracao(arquivo), 0.05)
                    self.arquivos[i] = arquivo
                else:
                    self.erros[i] = erro
                self._cond.notify_all()

    def _gerar_um(self, i: int) -> str:
        if self.voz.startswith("edge:") and self._falhas_online < 2:
            arquivo = f"{self.base}-{i}.mp3"
            try:
                vozes.gerar_arquivo(self.voz, self.velocidade, self.pedacos[i], arquivo)
                return arquivo
            except Exception:  # noqa: BLE001 — sem internet ou serviço lento: este pedaço vai na voz do Windows
                self._falhas_online += 1
                _apagar(arquivo)
        voz = vozes.VOZ_RESERVA if self.voz.startswith("edge:") else self.voz
        arquivo = f"{self.base}-{i}.wav"
        vozes.gerar_arquivo(voz, self.velocidade, self.pedacos[i], arquivo)
        return arquivo

    def apagar(self) -> None:
        with self._cond:
            self._cancelado = True
            self._cond.notify_all()
            for a in self.arquivos:
                if a:
                    _apagar(a)


def _apagar(arquivo: str) -> None:
    try:
        os.remove(arquivo)
    except OSError:
        pass


class _Mci:
    """O tocador de áudio que já vem no Windows. Cada áudio aberto só pode ser usado pela thread que o abriu."""

    def __init__(self) -> None:
        self._enviar = ctypes.windll.winmm.mciSendStringW
        self._buf = ctypes.create_unicode_buffer(128)
        self._n = 0

    def _cmd(self, texto: str) -> str:
        r = self._enviar(texto, self._buf, 128, None)
        if r:
            raise OSError(f"o Windows não conseguiu tocar o som (código {r})")
        return self._buf.value

    def abrir(self, arquivo: str) -> str:
        self._n += 1
        alias = f"hbc{os.getpid()}x{self._n}"
        tipo = "waveaudio" if arquivo.endswith(".wav") else "mpegvideo"
        self._cmd(f'open "{arquivo}" type {tipo} alias {alias}')
        self._cmd(f"set {alias} time format milliseconds")
        return alias

    def tocar(self, alias: str, desde: float) -> None:
        self._cmd(f"play {alias} from {max(0, int(desde * 1000))}")

    def posicao(self, alias: str) -> float:
        return int(self._cmd(f"status {alias} position") or 0) / 1000

    def tocando(self, alias: str) -> bool:
        return self._cmd(f"status {alias} mode") == "playing"

    def fechar(self, alias: str) -> None:
        self._enviar(f"close {alias}", None, 0, None)


class Tocador:
    """Toca uma mensagem por vez, numa thread própria. Cada leitura tem uma ficha: aviso de leitura velha não confunde."""

    ESPERA_MAXIMA = 40.0  # segundos esperando um pedaço ficar pronto

    def __init__(self, pasta: str, voz_de, mci=None, sinal=None) -> None:
        """voz_de(msg) -> (voz, velocidade)"""
        self.pasta, self.voz_de = pasta, voz_de
        self._sinal = sinal                       # toca o som curtinho de "chegou"
        self._mci_de_fora = mci
        self._cmds: queue.Queue = queue.Queue()
        self._eventos: queue.Queue = queue.Queue()
        self._audios: dict[str, Audio] = {}
        self._trava = threading.Lock()
        self.pos = self.total = 0.0
        self.pausado = False
        self.preparando = False
        os.makedirs(pasta, exist_ok=True)
        threading.Thread(target=self._rodar, daemon=True, name="tocador").start()

    # ------------------------------------------------------------------ chamado pela caixa de mensagens
    def tocar(self, ficha: int, msg, pos: float) -> None:
        antes = self._audios.get(msg.id)
        audio = self.preparar(msg)
        guardado, fracao = getattr(msg, "total", 0.0), None
        if audio is not antes and guardado:   # outra voz ou velocidade: o mesmo ponto da mensagem, não o mesmo segundo
            fracao = min(1.0, pos / guardado)
            pos = fracao * audio.total
        self.pos, self.total, self.pausado, self.preparando = pos, audio.total, False, True
        if pos <= 0 and self._sinal and msg.tipo in ("fim", "aviso"):
            threading.Thread(target=self._sinal, args=(msg.tipo,), daemon=True).start()
        self._cmds.put(("tocar", ficha, (audio, pos, fracao)))

    def pausar(self) -> None:
        self.pausado = True
        self._cmds.put(("pausar", 0, None))

    def continuar(self) -> None:
        self.pausado = False
        self._cmds.put(("continuar", 0, None))

    def parar(self) -> None:
        self.pausado = self.preparando = False
        self._cmds.put(("parar", 0, None))

    def ir_para(self, segundos: float) -> None:
        self.pos = max(0.0, min(segundos, self.total))
        self._cmds.put(("ir", 0, segundos))

    def eventos(self) -> list:
        saida = []
        while True:
            try:
                saida.append(self._eventos.get_nowait())
            except queue.Empty:
                return saida

    def estimar(self, msg) -> float:
        return estimar(msg.texto, *self.voz_de(msg))

    def preparar(self, msg) -> Audio:
        voz, velocidade = self.voz_de(msg)
        with self._trava:
            a = self._audios.get(msg.id)
            if a is None or a.chave != (msg.texto, voz, velocidade) or a.erros:
                if a:
                    self._cmds.put(("apagar", 0, a))
                a = self._audios[msg.id] = Audio(msg.id, msg.texto, voz, velocidade, self.pasta)
            return a

    def mudar_voz(self, msg) -> None:
        """No meio da leitura: prepara a nova voz enquanto a atual segue, e troca quando ela estiver pronta."""
        voz, velocidade = self.voz_de(msg)
        with self._trava:
            velho = self._audios.get(msg.id)
            if velho is None or velho.chave == (msg.texto, voz, velocidade):
                return
            novo = self._audios[msg.id] = Audio(msg.id, msg.texto, voz, velocidade, self.pasta, vez=velho.vez)
        self._cmds.put(("trocar", 0, (velho, novo)))

    def pedaco_atual(self, id_: str) -> tuple[list[str], int]:
        """(todos os pedaços do texto, qual está sendo lido), para destacar na janela de texto."""
        a = self._audios.get(id_)
        return (a.pedacos, a.vez) if a else ([], 0)

    def esquecer(self, id_: str) -> None:
        with self._trava:
            a = self._audios.pop(id_, None)
        if a:
            self._cmds.put(("apagar", 0, a))  # a thread do tocador fecha antes de apagar

    # ------------------------------------------------------------------ thread do tocador
    def _rodar(self) -> None:
        self._mci = self._mci_de_fora or _Mci()
        self._aberto: dict[int, str] = {}   # pedaço -> alias
        self._audio: Audio | None = None
        self._novo: Audio | None = None     # a mesma mensagem com outra voz, ainda ficando pronta
        self._f, self._i, self._desde, self._rodando, self._em_pausa = 0, 0, 0.0, False, False
        self._limite = 0.0
        while True:
            try:
                cmd = self._cmds.get(timeout=0.04 if self._audio else None)
                self._comando(*cmd)
            except queue.Empty:
                pass
            except Exception as ex:  # noqa: BLE001
                self._falhou(ex)
            if self._audio:
                try:
                    self._andar()
                except Exception as ex:  # noqa: BLE001 — ex.: o fone desconectou e o som não abre
                    self._falhou(ex)

    def _falhou(self, ex: Exception) -> None:
        if self._audio:
            self._eventos.put(("erro", self._f, str(ex) or type(ex).__name__))
        self._fechar_tudo()

    def _fechar_tudo(self) -> None:
        for alias in self._aberto.values():
            self._mci.fechar(alias)
        self._aberto.clear()
        if self._novo:
            self._audio.apagar()   # a que fica guardada para a próxima vez é a nova
        self._audio, self._novo, self._rodando = None, None, False
        self.preparando = False

    def _comando(self, cmd: str, ficha: int, valor) -> None:
        if cmd == "tocar":
            self._fechar_tudo()
            self._audio, pos, fracao = valor
            self._f, self._em_pausa = ficha, False
            self._posicionar(pos, fracao)
        elif cmd == "apagar":
            if valor in (self._audio, self._novo):
                self._fechar_tudo()
            valor.apagar()
        elif cmd == "trocar":
            velho, novo = valor
            if self._audio is velho:
                self._novo = novo
            else:
                if self._novo is velho:
                    self._novo = novo   # mudou de novo antes de a anterior ficar pronta
                velho.apagar()
        elif cmd == "parar":
            self._fechar_tudo()
        elif not self._audio:
            return
        elif cmd == "pausar" and not self._em_pausa:
            self._em_pausa = True
            if self._rodando:
                alias = self._aberto[self._i]
                self._desde = self._mci.posicao(alias)
                self._mci._cmd(f"stop {alias}")
                self._rodando = False
        elif cmd == "continuar" and self._em_pausa:
            self._em_pausa = False
            self._limite = time.monotonic() + self.ESPERA_MAXIMA
        elif cmd == "ir":
            self._posicionar(valor)

    def _posicionar(self, segundos: float, fracao: float | None = None) -> None:
        if self._rodando:
            self._mci._cmd(f"stop {self._aberto[self._i]}")
        self._rodando = False
        self._i, self._desde = self._audio.onde(segundos) if fracao is None else self._audio.onde_fracao(fracao)
        self._audio.vez = self._i
        self._limite = time.monotonic() + self.ESPERA_MAXIMA
        self._soltar(menos=(self._i,))
        self.pos = self._audio.inicio(self._i) + self._desde

    def _soltar(self, menos: tuple) -> None:
        for i in [k for k in self._aberto if k not in menos]:
            self._mci.fechar(self._aberto.pop(i))

    def _abrir(self, i: int) -> str:
        if i not in self._aberto:
            self._aberto[i] = self._mci.abrir(self._audio.arquivos[i])
        return self._aberto[i]

    def _trocar_se_pronto(self) -> None:
        n, i = self._novo, self._i
        n.vez = i
        a = self._audio
        if i in n.erros:   # a nova voz falhou: segue com a que já estava falando
            with self._trava:
                for id_, x in self._audios.items():
                    if x is n:
                        self._audios[id_] = a
            self._novo = None
            n.apagar()
            return
        if not n.pronto(i):
            return
        dentro = self._mci.posicao(self._aberto[i]) if self._rodando else self._desde
        self._soltar(menos=())
        a.apagar()
        self._audio, self._novo, self._rodando = n, None, False
        self._desde = min(1.0, dentro / a.duracoes[i]) * n.duracoes[i]
        self._limite = time.monotonic() + self.ESPERA_MAXIMA

    def _andar(self) -> None:
        if self._novo:
            self._trocar_se_pronto()
        a = self._audio
        self.total = a.total
        if self._em_pausa:
            self.pos = a.inicio(self._i) + self._desde
            return
        if not self._rodando:
            if not a.pronto(self._i):
                self.preparando = True
                if self._i in a.erros:
                    raise OSError(a.erros[self._i])
                if time.monotonic() > self._limite:
                    raise OSError("a voz demorou demais para ficar pronta")
                return
            self.preparando = False
            self._mci.tocar(self._abrir(self._i), min(self._desde, max(0.0, a.duracoes[self._i] - 0.05)))
            self._rodando = True
            return
        alias = self._aberto[self._i]
        if self._mci.tocando(alias):
            self.pos = a.inicio(self._i) + min(self._mci.posicao(alias), a.duracoes[self._i])
            j = self._i + 1
            if j < len(a.pedacos) and j not in self._aberto and a.pronto(j):
                self._abrir(j)  # deixa o próximo aberto: assim quase não há pausa entre os pedaços
            return
        # acabou este pedaço
        self._rodando, self._desde = False, 0.0
        if self._i + 1 >= len(a.pedacos):
            self.pos = a.total
            ficha = self._f
            self._fechar_tudo()
            self._eventos.put(("fim", ficha, None))
            return
        self._i += 1
        a.vez = self._i
        self._limite = time.monotonic() + self.ESPERA_MAXIMA
        self._soltar(menos=(self._i,))

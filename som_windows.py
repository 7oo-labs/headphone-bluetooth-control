"""O som de verdade: abre um arquivo de áudio, toca de qualquer ponto e muda a velocidade na hora, sem afinar a voz.

Usa o tocador de mídia do próprio Windows (Windows.Media.Playback.MediaPlayer, do Windows 10 em diante), chamado
direto pelo ctypes: nada para instalar. Se ele não existir (edições "N" do Windows), entra o tocador antigo (MCI),
que também muda a velocidade, mas aí a voz fica mais fina ou mais grossa.

Os dois têm os mesmos comandos: abrir, tocar, parar, posicao, tocando, velocidade e fechar. O tempo é sempre em
segundos do arquivo, seja qual for a velocidade. Tudo deve ser chamado pela mesma thread.
"""
from __future__ import annotations

import ctypes
import os
import time
import uuid
from ctypes import POINTER, byref, c_double, c_int, c_int64, c_ubyte, c_void_p

ESPERA_ABRIR = 4.0          # segundos
FECHADO, ABRINDO, CARREGANDO, TOCANDO, PAUSADO = range(5)


def criar():
    try:
        return SomWindows()
    except (OSError, AttributeError):
        return SomAntigo()


# --------------------------------------------------------------------------- chamar o Windows Runtime sem biblioteca

class _Guid(ctypes.Structure):
    _fields_ = [("b", c_ubyte * 16)]


def _guid(texto: str) -> _Guid:
    return _Guid((c_ubyte * 16)(*uuid.UUID(texto).bytes_le))


IID_PLAYER = _guid("381a83cb-6fff-499b-8d64-2885dfc1249e")     # IMediaPlayer
IID_PLAYER3 = _guid("ee0660da-031b-4feb-bd9b-92e0a0a8d299")    # IMediaPlayer3
IID_URI = _guid("44a9796f-723e-4fdf-a218-033e75b0c084")        # IUriRuntimeClassFactory
IID_FECHAR = _guid("30d5a829-7fa4-4026-83bb-d75bae4ea99e")     # IClosable


def _chamar(objeto: c_void_p, numero: int, *valores, tipos: tuple = ()) -> None:
    """Chama a função `numero` da interface. Os números seguem a ordem publicada pelo Windows (Windows.Media.winmd)."""
    tabela = ctypes.cast(objeto, POINTER(c_void_p))[0]
    funcao = ctypes.cast(tabela, POINTER(c_void_p))[numero]
    ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *tipos)(funcao)(objeto, *valores)


def _ler(objeto: c_void_p, numero: int, tipo):
    valor = tipo()
    _chamar(objeto, numero, byref(valor), tipos=(POINTER(tipo),))
    return valor if tipo is c_void_p else valor.value


def _soltar(objeto: c_void_p) -> None:
    tabela = ctypes.cast(objeto, POINTER(c_void_p))[0]
    ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(ctypes.cast(tabela, POINTER(c_void_p))[2])(objeto)


def _como(objeto: c_void_p, iid: _Guid) -> c_void_p:
    outro = c_void_p()
    _chamar(objeto, 0, byref(iid), byref(outro), tipos=(POINTER(_Guid), POINTER(c_void_p)))
    return outro


class _Texto:
    """Um texto no formato do Windows Runtime, solto ao sair do `with`."""

    def __init__(self, cb, texto: str) -> None:
        self.cb, self.h = cb, c_void_p()
        cb.WindowsCreateString(texto, len(texto.encode("utf-16-le")) // 2, byref(self.h))

    def __enter__(self) -> c_void_p:
        return self.h

    def __exit__(self, *_a) -> None:
        self.cb.WindowsDeleteString(self.h)


def _combase():
    cb = ctypes.WinDLL("combase")
    for nome, tipos in (("RoInitialize", [c_int]), ("WindowsCreateString", [ctypes.c_wchar_p, ctypes.c_uint32, POINTER(c_void_p)]),
                        ("RoActivateInstance", [c_void_p, POINTER(c_void_p)]),
                        ("RoGetActivationFactory", [c_void_p, POINTER(_Guid), POINTER(c_void_p)])):
        f = getattr(cb, nome)
        f.argtypes, f.restype = tipos, ctypes.HRESULT
    cb.WindowsDeleteString.argtypes = [c_void_p]
    return cb


class _Player:
    def __init__(self, cb) -> None:
        self.cb = cb
        base = c_void_p()
        with _Texto(cb, "Windows.Media.Playback.MediaPlayer") as nome:
            cb.RoActivateInstance(nome, byref(base))
        self.base, self.p, self.p3 = base, _como(base, IID_PLAYER), _como(base, IID_PLAYER3)
        # sem isto o Windows mostraria a leitura como "mídia tocando" e ela disputaria o botão play do fone
        comandos = _ler(self.p3, 17, c_void_p)
        _chamar(comandos, 7, 0, tipos=(c_ubyte,))
        _soltar(comandos)
        _chamar(self.p, 7, 0, tipos=(c_ubyte,))          # não começa sozinho ao abrir
        self.sessao = _ler(self.p3, 24, c_void_p)
        self.dura, self.mandou, self.insistiu = 0.0, 0.0, False
        self.ultima = -1.0             # último ponto em que o som andou
        self.quero = self.posta = 1.0  # a velocidade pedida e a que o Windows já recebeu

    def abrir(self, arquivo: str) -> None:
        with _Texto(self.cb, "Windows.Foundation.Uri") as nome:
            fabrica = c_void_p()
            self.cb.RoGetActivationFactory(nome, byref(IID_URI), byref(fabrica))
        endereco = c_void_p()
        # os acentos vão como estão: trocados por códigos (%C3%A9), o Windows não acha o arquivo. Só o % precisa de código
        with _Texto(self.cb, "file:///" + os.path.abspath(arquivo).replace("%", "%25").replace("\\", "/")) as texto:
            _chamar(fabrica, 6, texto, byref(endereco), tipos=(c_void_p, POINTER(c_void_p)))
        _soltar(fabrica)
        _chamar(self.p, 47, endereco, tipos=(c_void_p,))
        _soltar(endereco)
        limite = time.monotonic() + ESPERA_ABRIR
        while self.estado() != PAUSADO or not (dura := _ler(self.sessao, 27, c_int64)):
            if time.monotonic() > limite:
                raise OSError("o Windows não conseguiu abrir o som")
            time.sleep(0.005)
        self.dura, self.quero = dura / 1e7, 1.0

    def largar_arquivo(self) -> None:
        _chamar(self.p, 47, None, tipos=(c_void_p,))

    def estado(self) -> int:
        return _ler(self.sessao, 30, c_int)

    def posicao(self) -> float:
        return _ler(self.sessao, 28, c_int64) / 1e7

    def tocar(self, desde: float | None = None) -> None:
        if desde is not None:
            _chamar(self.sessao, 29, int(max(0.0, desde) * 1e7), tipos=(c_int64,))
        _chamar(self.p, 45)
        self.mandou = time.monotonic()

    def parar(self) -> None:
        _chamar(self.p, 46)

    def velocidade(self) -> None:
        """Só com o som tocando: mudada em pausa, às vezes o Windows volta dizendo que toca, mas parado no mesmo ponto."""
        _chamar(self.sessao, 35, self.quero, tipos=(c_double,))
        self.posta = self.quero

    def fechar(self) -> None:
        fim = _como(self.base, IID_FECHAR)
        _chamar(fim, 6)
        for o in (fim, self.sessao, self.p3, self.p, self.base):
            _soltar(o)


class SomWindows:
    GUARDAR = 2   # um toca e o outro já deixa o próximo pedaço aberto; reaproveitar é bem mais rápido que criar

    def __init__(self) -> None:
        self._cb = _combase()
        preparei = True
        try:
            self._cb.RoInitialize(1)
        except OSError:
            preparei = False   # a thread já foi preparada de outro jeito: também serve
        self._abertos: dict[int, _Player] = {}
        try:
            self._livres: list[_Player] = [_Player(self._cb)]
        except (OSError, AttributeError):
            if preparei:
                self._cb.RoUninitialize()   # criar() vai usar o tocador antigo, que não funciona numa thread preparada assim
            raise
        self._n = 0

    def abrir(self, arquivo: str) -> int:
        p = self._livres.pop() if self._livres else _Player(self._cb)
        try:
            p.abrir(arquivo)
        except OSError:
            self._encerrar(p)
            raise
        self._n += 1
        self._abertos[self._n] = p
        return self._n

    def tocar(self, som: int, desde: float) -> None:
        p = self._abertos[som]
        p.insistiu, p.ultima = False, -1.0
        p.tocar(desde)
        p.velocidade()

    def parar(self, som: int) -> None:
        self._abertos[som].parar()

    def posicao(self, som: int) -> float:
        return self._abertos[som].posicao()

    def tocando(self, som: int) -> bool:
        p, agora = self._abertos[som], time.monotonic()
        estado, ponto = p.estado(), p.posicao()
        if estado == TOCANDO:
            if p.posta != p.quero:
                p.velocidade()   # pedida no instante em que o som estava começando
            if abs(ponto - p.ultima) > 0.05:   # dizer que toca não basta: tem de andar
                p.mandou, p.insistiu, p.ultima = agora, False, ponto
                return True
        if estado == PAUSADO and ponto >= p.dura - 0.03:
            return False   # chegou ao fim
        # acabou de receber o "toque" (leva uns 50 ms) ou o Windows segurou o som: insiste uma vez, depois avisa
        if agora - p.mandou > 5 or estado == FECHADO:
            raise OSError("o som parou no meio")
        if agora - p.mandou > 1 and not p.insistiu:
            p.insistiu, quando = True, p.mandou
            p.parar()
            p.tocar(ponto)
            p.velocidade()
            p.mandou = quando
        return True

    def velocidade(self, som: int, v: float) -> None:
        p = self._abertos[som]
        p.quero = v
        if p.estado() == TOCANDO:
            p.velocidade()   # parado, fica para quando tocar

    def fechar(self, som: int) -> None:
        p = self._abertos.pop(som, None)
        if p is None:
            return
        try:
            p.parar()
            p.largar_arquivo()   # senão o arquivo ficaria preso e não daria para apagar
        except OSError:
            self._encerrar(p)
            return
        if len(self._livres) < self.GUARDAR:
            self._livres.append(p)
        else:
            self._encerrar(p)

    @staticmethod
    def _encerrar(p: _Player) -> None:
        try:
            p.fechar()
        except OSError:
            pass


class SomAntigo:
    """O tocador que existe em qualquer Windows (MCI)."""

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
        som = f"hbc{os.getpid()}x{self._n}"
        self._cmd(f'open "{arquivo}" type mpegvideo alias {som}')
        self._cmd(f"set {som} time format milliseconds")
        return som

    def tocar(self, som: str, desde: float) -> None:
        self._cmd(f"play {som} from {max(0, int(desde * 1000))}")

    def parar(self, som: str) -> None:
        self._cmd(f"stop {som}")

    def posicao(self, som: str) -> float:
        return int(self._cmd(f"status {som} position") or 0) / 1000

    def tocando(self, som: str) -> bool:
        return self._cmd(f"status {som} mode") == "playing"

    def velocidade(self, som: str, v: float) -> None:
        self._cmd(f"set {som} speed {round(v * 1000)}")

    def fechar(self, som: str) -> None:
        self._enviar(f"close {som}", None, 0, None)

"""Vigia: a pessoa está usando o microfone (chamada, ditado, modo de voz)? Outro programa está tocando som?

Só pergunta ao Windows quais programas estão com o microfone ou o som abertos, e o quanto o som está alto.
Não grava, não escuta e não guarda nada. Roda numa thread própria do painel, e só enquanto ele está aberto.

Rodar `python som_em_uso.py` mostra, por 20 segundos, o que ele percebe.
"""
from __future__ import annotations

import ctypes
import os
import threading
import time
from ctypes import wintypes as wt

INTERVALO = 0.25
VOLUME_MINIMO = 0.002     # abaixo disso é silêncio (muito programa deixa o som aberto sem tocar nada)
FIM_DO_SOM = 4.0          # segundos de silêncio até considerar que o outro som acabou (pausas entre falas)
FIM_DO_MICROFONE = 1.0
REFAZER = 5.0             # de quanto em quanto tempo procura aparelhos novos (fone que conectou)
REFAZER_SOSSEGO = 10.0    # o mesmo, quando não há nada na lista
IGNORAR_SOM = {"python.exe", "pythonw.exe"}   # os sinais sonoros deste próprio app
IGNORAR_MICROFONE = {"voiceaccess.exe"}   # Acesso por voz do Windows: escuta o tempo todo

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenProcess.restype = wt.HANDLE
_k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_k32.CloseHandle.argtypes = [wt.HANDLE]
_k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]


def _nome_do_programa(pid: int) -> str:
    h = _k32.OpenProcess(0x1000, False, pid)
    if not h:
        return "?"
    try:
        buf, n = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
        return os.path.basename(buf.value).lower() if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else "?"
    finally:
        _k32.CloseHandle(h)


def _interfaces():
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
    P, vp = ctypes.POINTER, ctypes.c_void_p

    class Controle(IUnknown):
        _iid_ = GUID("{bfb7ff88-7239-4fc9-8fa2-07c950be9c6d}")  # IAudioSessionControl2
        _methods_ = [
            COMMETHOD([], HRESULT, "GetState", (["out"], P(ctypes.c_int), "s")),
            COMMETHOD([], HRESULT, "GetDisplayName", (["out"], P(vp), "s")),
            COMMETHOD([], HRESULT, "SetDisplayName", (["in"], wt.LPCWSTR, "s"), (["in"], vp, "g")),
            COMMETHOD([], HRESULT, "GetIconPath", (["out"], P(vp), "s")),
            COMMETHOD([], HRESULT, "SetIconPath", (["in"], wt.LPCWSTR, "s"), (["in"], vp, "g")),
            COMMETHOD([], HRESULT, "GetGroupingParam", (["out"], P(GUID), "s")),
            COMMETHOD([], HRESULT, "SetGroupingParam", (["in"], vp, "s"), (["in"], vp, "g")),
            COMMETHOD([], HRESULT, "RegisterAudioSessionNotification", (["in"], vp, "s")),
            COMMETHOD([], HRESULT, "UnregisterAudioSessionNotification", (["in"], vp, "s")),
            COMMETHOD([], HRESULT, "GetSessionIdentifier", (["out"], P(vp), "s")),
            COMMETHOD([], HRESULT, "GetSessionInstanceIdentifier", (["out"], P(vp), "s")),
            COMMETHOD([], HRESULT, "GetProcessId", (["out"], P(wt.DWORD), "s")),
        ]

    class Medidor(IUnknown):
        _iid_ = GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")  # IAudioMeterInformation
        _methods_ = [COMMETHOD([], HRESULT, "GetPeakValue", (["out"], P(ctypes.c_float), "p"))]

    class Sessoes(IUnknown):
        _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")  # IAudioSessionEnumerator
        _methods_ = [COMMETHOD([], HRESULT, "GetCount", (["out"], P(ctypes.c_int), "n")),
                     COMMETHOD([], HRESULT, "GetSession", (["in"], ctypes.c_int, "i"), (["out"], P(P(IUnknown)), "s"))]

    class Gerente(IUnknown):
        _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")  # IAudioSessionManager2
        _methods_ = [
            COMMETHOD([], HRESULT, "GetAudioSessionControl", (["in"], vp, "a"), (["in"], wt.DWORD, "b"), (["out"], P(vp), "c")),
            COMMETHOD([], HRESULT, "GetSimpleAudioVolume", (["in"], vp, "a"), (["in"], wt.DWORD, "b"), (["out"], P(vp), "c")),
            COMMETHOD([], HRESULT, "GetSessionEnumerator", (["out"], P(P(Sessoes)), "c"))]

    class Aparelho(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")  # IMMDevice
        _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], P(GUID), "iid"), (["in"], wt.DWORD, "ctx"),
                               (["in"], vp, "p"), (["out"], P(P(IUnknown)), "obj"))]

    class Aparelhos(IUnknown):
        _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")  # IMMDeviceCollection
        _methods_ = [COMMETHOD([], HRESULT, "GetCount", (["out"], P(wt.UINT), "n")),
                     COMMETHOD([], HRESULT, "Item", (["in"], wt.UINT, "i"), (["out"], P(P(Aparelho)), "d"))]

    class Lista(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")  # IMMDeviceEnumerator
        _methods_ = [COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], wt.DWORD, "f"), (["in"], wt.DWORD, "m"),
                               (["out"], P(P(Aparelhos)), "d"))]

    return Controle, Medidor, Gerente, Lista


class Vigia:
    def __init__(self, ignorar_pids: set[int] | None = None) -> None:
        self.pronto = False       # já olhou o bastante para responder?
        self.microfone = False
        self.som = False
        self.fone = True
        self.quem_microfone = ""
        self.quem_som = ""
        self.erro = ""
        self.sossego = False      # nada na lista: olha com menos frequência
        self.fim_som, self.fim_microfone = FIM_DO_SOM, FIM_DO_MICROFONE   # a pessoa pode mudar nas configurações
        self._volume = None
        self._ignorar = {0, os.getpid()} | (ignorar_pids or set())   # 0 = sons do próprio Windows
        self._nomes: dict[int, str] = {}
        self._fim = threading.Event()
        threading.Thread(target=self._rodar, daemon=True, name="vigia").start()

    def parar(self) -> None:
        self._fim.set()

    # ------------------------------------------------------------------
    def _rodar(self) -> None:
        try:
            import comtypes
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            from comtypes import GUID
            self._I = _interfaces()
            lista = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), self._I[3],
                                              comtypes.CLSCTX_INPROC_SERVER)
        except Exception as ex:  # noqa: BLE001 — sem vigia o app continua, só não espera sozinho
            self.erro, self.pronto = str(ex), True
            return
        gerentes, refeito, seguidas = [], -1e9, 0
        mic_ate = som_ate = -1e9
        voltas = 0
        while not self._fim.is_set():
            agora = time.monotonic()
            try:
                if agora - refeito > (REFAZER_SOSSEGO if self.sossego else REFAZER) or not gerentes:
                    gerentes, refeito = self._gerentes(lista), agora
                    self._ver_fone()
                mic, som = self._olhar(gerentes)
                self.erro = ""
            except Exception as ex:  # noqa: BLE001 — aparelho sumiu no meio (fone desconectou): refaz a lista
                self.erro, gerentes, mic, som = str(ex), [], "", ""
            if mic:
                mic_ate, self.quem_microfone = agora + self.fim_microfone, mic
            seguidas = seguidas + 1 if som else 0
            if seguidas >= 2:  # um bipe curto não conta
                som_ate, self.quem_som = agora + self.fim_som, som
            self.microfone, self.som = agora < mic_ate, agora < som_ate
            voltas += 1
            self.pronto = voltas >= 3
            self._fim.wait(1.0 if self.sossego and self.pronto else INTERVALO)

    def _gerentes(self, lista) -> list:
        saida = []
        for fluxo in (0, 1):  # 0 = saídas, 1 = microfones
            aparelhos = lista.EnumAudioEndpoints(fluxo, 1)
            for i in range(aparelhos.GetCount()):
                G = self._I[2]
                g = aparelhos.Item(i).Activate(ctypes.byref(G._iid_), 23, None).QueryInterface(G)
                saida.append((fluxo, g))
        return saida

    def _ver_fone(self) -> None:
        from win_input import VolumeMonitor
        v = self._volume = self._volume or VolumeMonitor()
        if v.device_id is None or v.default_id() != v.device_id:
            v.bind()
        self.fone = v.is_headphone

    def _olhar(self, gerentes) -> tuple[str, str]:
        mic = som = ""
        C, M = self._I[0], self._I[1]
        for fluxo, g in gerentes:
            sessoes = g.GetSessionEnumerator()
            for i in range(sessoes.GetCount()):
                s = sessoes.GetSession(i)
                c = s.QueryInterface(C)
                if c.GetState() != 1:  # 1 = em uso agora
                    continue
                pid = c.GetProcessId()
                if pid in self._ignorar:
                    continue
                nome = self._nomes.get(pid)
                if nome is None:
                    nome = self._nomes[pid] = _nome_do_programa(pid)
                if fluxo == 1:
                    if nome not in IGNORAR_MICROFONE:
                        mic = mic or nome
                elif nome not in IGNORAR_SOM and s.QueryInterface(M).GetPeakValue() > VOLUME_MINIMO:
                    som = som or nome
        return mic, som


if __name__ == "__main__":
    import comtypes  # noqa: F401
    v, antes = Vigia(), None
    for _ in range(80):
        agora = (v.microfone and v.quem_microfone, v.som and v.quem_som, v.fone, v.erro)
        if v.pronto and agora != antes:
            print(f"microfone: {agora[0] or 'livre'}   outro som: {agora[1] or 'nenhum'}   fone: {agora[2]}   {agora[3]}", flush=True)
            antes = agora
        time.sleep(0.25)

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
import wave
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
VELOCIDADE_MIN, VELOCIDADE_MAX = 0.7, 3.0
VELOCIDADE_MAX_ONLINE = 2.0   # acima disto a voz online devolve o mesmo áudio (medido); o tocador acelera o resto

Parar = Callable[[], bool]


def nome_da_voz(voz_id: str) -> str:
    for vid, nome, _ in CATALOGO:
        if vid == voz_id:
            return nome
    nome = voz_id.split(":", 1)[-1]
    return nome.replace("Microsoft ", "").split(" - ")[0].replace(" Desktop", "").strip()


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


IDIOMAS = {"Portuguese": "português", "English": "inglês", "Spanish": "espanhol", "French": "francês",
           "Italian": "italiano", "German": "alemão"}
ONECORE = r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices"


def _tokens(onecore: bool) -> list:
    """Vozes instaladas no Windows. As "OneCore" (as do Narrador, ex.: Daniel) ficam num lugar separado."""
    import comtypes.client
    if not onecore:
        sp = comtypes.client.CreateObject("SAPI.SpVoice")
        return list(sp.GetVoices())
    cat = comtypes.client.CreateObject("SAPI.SpObjectTokenCategory")
    cat.SetId(ONECORE, False)
    t = cat.EnumerateTokens()
    return [t.Item(i) for i in range(t.Count)]


def vozes_do_windows() -> list[tuple[str, str, str]]:
    """(id, nome, descrição) de cada voz offline instalada, sem repetir a mesma pessoa."""
    lista, vistos = [], set()
    for onecore in (True, False):
        try:
            tokens = _tokens(onecore)
        except Exception:  # noqa: BLE001
            continue
        for tok in tokens:
            desc = tok.GetDescription()                       # "Microsoft Daniel - Portuguese (Brazil)"
            nome = desc.replace("Microsoft ", "").split(" - ")[0].replace(" Desktop", "").strip()
            idioma = desc.split(" - ", 1)[1] if " - " in desc else ""
            chave = (nome, re.sub(r"\W", "", idioma).lower())
            if chave in vistos:
                continue
            vistos.add(chave)
            lingua = next((v for k, v in IDIOMAS.items() if k in idioma), idioma)
            extra = "" if lingua == "português" else f", em {lingua}"
            lista.append((f"{'onecore' if onecore else 'windows'}:{desc}", nome, f"voz do Windows, sem internet{extra}"))
    return lista


def catalogo() -> list[tuple[str, str, str]]:
    """Vozes do Windows instaladas neste computador + as vozes naturais online."""
    offline = vozes_do_windows() or [CATALOGO[0]]
    return offline + [v for v in CATALOGO if v[0].startswith("edge:")]


def no_catalogo(voz: str, lista: list | None = None) -> str:
    """O id completo de uma voz do Windows guardada só pelo nome ("windows:Maria"), para a tela marcar a certa."""
    lista = catalogo() if lista is None else lista
    if voz.startswith("edge:") or any(v == voz for v, *_ in lista):
        return voz
    return next((v for v, n, _ in lista if not v.startswith("edge:") and n == nome_da_voz(voz)), voz)


def dividir_rapido(texto: str) -> list[str]:
    """Para a voz online: o 1º pedaço é só a 1ª frase (fica pronto em ~1 s), o 2º é curto, depois médios.
    Pedaços pequenos começam a tocar antes; os seguintes são preparados enquanto os primeiros tocam."""
    frases = [f for f in re.split(r"(?<=[.!?;:])\s+", texto.strip()) if f]
    if not frases:
        return []
    primeira = frases.pop(0)
    pedacos = []
    if len(primeira) > 120:  # 1ª frase longa: corta numa vírgula
        corte = primeira.rfind(", ", 0, 120)
        if corte > 20:
            pedacos.append(primeira[: corte + 1])
            primeira = primeira[corte + 2:]
    pedacos.append(primeira)
    atual = ""
    for f in frases:
        limite = 200 if len(pedacos) < 3 else 320
        if atual and len(atual) + 1 + len(f) > limite:
            pedacos.append(atual)
            atual = f
        else:
            atual = f"{atual} {f}".strip()
    if atual:
        pedacos.append(atual)
    return pedacos


class VozWindows:
    def __init__(self, nome: str = "Maria", velocidade: float = 1.0, onecore: bool = False) -> None:
        import comtypes.client
        self.sp = comtypes.client.CreateObject("SAPI.SpVoice")
        for v in _tokens(onecore):
            if nome.lower() in v.GetDescription().lower():
                self.sp.Voice = v
                break
        # SAPI: +10 ≈ 3x mais rápido, -10 ≈ 3x mais devagar
        self.sp.Rate = max(-10, min(10, round(10 * math.log(velocidade) / math.log(3))))
        self.velocidade_real = 3 ** (self.sp.Rate / 10)   # ela só anda em degraus: é esta a que sai

    def falar(self, texto: str, parar: Parar, pausado: Parar = lambda: False) -> None:
        self.sp.Speak(texto, 1)  # assíncrono
        em_pausa = False
        while not self.sp.WaitUntilDone(100):
            if parar():
                if em_pausa:
                    self.sp.Resume()
                self.sp.Speak("", 3)  # descarta o resto
                return
            if pausado() != em_pausa:
                em_pausa = not em_pausa
                self.sp.Pause() if em_pausa else self.sp.Resume()


class VozEdge:
    def __init__(self, nome: str, velocidade: float = 1.0, pasta: str = ".") -> None:
        import edge_tts  # noqa: F401 — falha cedo se não estiver instalado
        self.nome = nome
        self.taxa = f"{round((velocidade - 1) * 100):+d}%"
        self.velocidade = velocidade
        self.pasta = pasta
        self._mci = ctypes.windll.winmm.mciSendStringW

    def _gerar(self, texto: str, arquivo: str) -> None:
        import edge_tts
        asyncio.run(edge_tts.Communicate(texto, self.nome, rate=self.taxa).save(arquivo))

    def _abrir(self, arquivo: str, alias: str) -> None:
        if self._mci(f'open "{arquivo}" type mpegvideo alias {alias}', None, 0, None) != 0:
            raise OSError("não consegui abrir o áudio")

    def _fechar(self, alias: str, arquivo: str) -> None:
        self._mci(f"close {alias}", None, 0, None)
        try:
            os.remove(arquivo)
        except OSError:
            pass

    def falar(self, texto: str, parar: Parar, pausado: Parar = lambda: False) -> None:
        """O serviço de voz às vezes gera mais devagar do que a fala: por isso prepara até 3 pedaços ao
        mesmo tempo, e já abre o próximo áudio enquanto o atual toca (abrir leva ~0,2 s)."""
        from concurrent.futures import ThreadPoolExecutor
        em_pausa = False
        os.makedirs(self.pasta, exist_ok=True)
        pedacos = dividir_rapido(texto)
        arqs = [os.path.join(self.pasta, f"voz-{os.getpid()}-{time.time_ns()}-{i}.mp3") for i in range(len(pedacos))]
        aliases = [f"hbc{os.getpid()}x{i}" for i in range(len(pedacos))]
        abertos: set[int] = set()
        buf = ctypes.create_unicode_buffer(64)
        pool = ThreadPoolExecutor(max_workers=3)
        tarefas = [pool.submit(self._gerar, p, a) for p, a in zip(pedacos, arqs)]
        try:
            for i in range(len(pedacos)):
                # espera o pedaço ficar pronto, sem deixar de ouvir o "parar"
                limite = time.monotonic() + 25
                while not tarefas[i].done():
                    if parar():
                        return
                    if time.monotonic() > limite:
                        break
                    time.sleep(0.05)
                if not tarefas[i].done() or tarefas[i].exception():
                    # serviço lento ou sem internet: só o que falta vai na voz do Windows
                    VozWindows("Maria", self.velocidade).falar(" ".join(pedacos[i:]), parar, pausado)
                    return
                if i not in abertos:
                    self._abrir(arqs[i], aliases[i])
                    abertos.add(i)
                self._mci(f"play {aliases[i]}", None, 0, None)
                while True:
                    time.sleep(0.05)
                    if parar():
                        self._mci(f"stop {aliases[i]}", None, 0, None)
                        return
                    if pausado() != em_pausa:
                        em_pausa = not em_pausa
                        self._mci(f"{'pause' if em_pausa else 'resume'} {aliases[i]}", None, 0, None)
                    if em_pausa:
                        continue
                    j = i + 1
                    if j < len(pedacos) and j not in abertos and tarefas[j].done() and not tarefas[j].exception():
                        self._abrir(arqs[j], aliases[j])
                        abertos.add(j)
                    self._mci(f"status {aliases[i]} mode", buf, 64, None)
                    if buf.value != "playing":
                        break
                self._fechar(aliases[i], arqs[i])
                abertos.discard(i)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
            for i in list(abertos):
                self._fechar(aliases[i], arqs[i])


VOZ_RESERVA = "windows:Maria"
_por_thread = threading.local()  # cada thread precisa da sua própria voz do Windows


def gerar_arquivo(voz_id: str, velocidade: float, texto: str, arquivo: str) -> float:
    """Transforma o texto num arquivo de áudio (.mp3 na voz online, .wav nas do Windows), sem tocar nada.
    Devolve a velocidade que a voz conseguiu usar; o tocador completa a diferença."""
    tipo, _, nome = voz_id.partition(":")
    velocidade = max(VELOCIDADE_MIN, min(VELOCIDADE_MAX, velocidade))
    if tipo == "edge":
        import edge_tts
        velocidade = min(velocidade, VELOCIDADE_MAX_ONLINE)
        fala = edge_tts.Communicate(texto, nome, rate=f"{round((velocidade - 1) * 100):+d}%")

        async def salvar() -> None:
            await asyncio.wait_for(fala.save(arquivo), timeout=25)
        asyncio.run(salvar())
        if os.path.getsize(arquivo) < 200:
            raise OSError("a voz online não devolveu áudio")
        return velocidade
    import comtypes
    import comtypes.client
    if not getattr(_por_thread, "com", False):
        comtypes.CoInitialize()
        _por_thread.com = True
    chave = (voz_id, velocidade)
    if getattr(_por_thread, "chave", None) != chave:
        _por_thread.voz = VozWindows(nome or "Maria", velocidade, onecore=(tipo == "onecore"))
        _por_thread.chave = chave
    sp = _por_thread.voz.sp
    destino = comtypes.client.CreateObject("SAPI.SpFileStream")
    destino.Format.Type = 22  # 22 kHz, 16 bits, mono
    destino.Open(arquivo, 3, False)  # 3 = criar para gravar
    try:
        sp.AudioOutputStream = destino
        sp.Speak(texto, 16)  # 16 = é texto puro, não comandos
    finally:
        destino.Close()
    _garantir_som(arquivo)
    return _por_thread.voz.velocidade_real


def _garantir_som(arquivo: str) -> None:
    """Um pedaço que é só pontuação sai sem áudio nenhum, e o Windows não abre um arquivo vazio: vira um instante de silêncio."""
    with wave.open(arquivo, "rb") as w:
        vazio = w.getnframes() == 0
    if vazio:
        with wave.open(arquivo, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(bytes(2 * 2205))   # 0,1 segundo


def criar(voz_id: str, velocidade: float = 1.0, pasta: str = "."):
    tipo, _, nome = voz_id.partition(":")
    velocidade = max(VELOCIDADE_MIN, min(VELOCIDADE_MAX, velocidade))
    if tipo == "edge":
        return VozEdge(nome, velocidade, pasta)
    return VozWindows(nome or "Maria", velocidade, onecore=(tipo == "onecore"))

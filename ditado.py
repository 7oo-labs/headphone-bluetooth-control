"""Apertar para falar: liga e desliga o ditado do próprio programa em foco, sem mouse.

Usa a API de acessibilidade do Windows (UI Automation): acha o botão de ditado pelo nome e o aciona,
do mesmo jeito que um leitor de tela faria. Nunca clica em coordenadas.

1º toque: liga o ditado do app (sinal "ouvindo").
2º toque: desliga, espera o texto aparecer no campo e envia (sinal "enviado").
"""
from __future__ import annotations

import ctypes
import queue
import threading
import time
from typing import Callable

# Importar aqui, na thread principal: o comtypes inicializa o COM na thread que o importa primeiro.
import comtypes  # noqa: F401
import comtypes.client  # noqa: F401

# Nomes que o botão de ditado pode ter (o Claude muda o nome enquanto grava: "Parar ditado").
NOMES_MICROFONE = ("ditar", "parar ditado", "parar de ditar", "pressione e segure para gravar",
                   "press and hold to record", "stop dictation", "dictate", "ditado", "voice input", "record voice")
# O nome do botão muda com as atualizações do Claude ("Pressione e segure para gravar" virou "Ditar"),
# mas o atalho de teclado dele continua o mesmo: procuramos primeiro por ele.
ATALHOS_MICROFONE = ("shift+f10",)
NOMES_ENVIAR = ("enviar mensagem", "enviar", "send message", "send")
NOMES_CAMPO = ("prompt", "mensagem", "message", "reply")
PAROU_SOZINHO_ATE = 1800.0  # se o ditado parou sozinho, quanto tempo o play ainda envia o texto
CONFERIR_ATE = 180.0  # segundos esperando o "pode enviar"; depois disso o play volta a ser "falar"
SUFIXOS_TITULO = (", renomear sessão", ", rename session")


class ErroDitado(Exception):
    pass


class _UIA:
    def __init__(self) -> None:
        import comtypes
        import comtypes.client
        comtypes.CoInitializeEx(comtypes.COINIT_APARTMENTTHREADED)
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U
        self.U = U
        self.uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)

    def janela_em_foco(self):
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            raise ErroDitado("nenhuma janela em foco")
        return self.uia.ElementFromHandle(hwnd)

    def procurar(self, raiz, tipo, nomes, padrao=None):
        U = self.U
        cond = self.uia.CreatePropertyCondition(U.UIA_ControlTypePropertyId, tipo)
        achados = raiz.FindAll(U.TreeScope_Descendants, cond)
        for i in range(achados.Length):
            e = achados.GetElement(i)
            nome = (e.CurrentName or "").strip().lower()
            if nome in nomes or any(nome.startswith(n) for n in nomes):
                if padrao is None or e.GetCurrentPattern(padrao):
                    return e
        return None

    def microfone(self, janela):
        """Acha o botão de ditado pelo atalho Shift+F10 (o nome muda: "Ditar", "Parar ditado"...).
        Depois de parar, o Claude às vezes deixa o botão num estado sem "liga/desliga" (só clicável)."""
        U = self.U
        for ak in ("Shift+F10", "shift+f10"):
            cond = self.uia.CreatePropertyCondition(U.UIA_AcceleratorKeyPropertyId, ak)
            e = janela.FindFirst(U.TreeScope_Descendants, cond)
            if e is not None and e.CurrentControlType == U.UIA_ButtonControlTypeId:
                return e
        return self.procurar(janela, U.UIA_ButtonControlTypeId, NOMES_MICROFONE)

    def estado(self, botao) -> int:
        """1 = gravando (ou preso em "Parar ditado"), 0 = parado."""
        U = self.U
        p = botao.GetCurrentPattern(U.UIA_TogglePatternId)
        if p:
            return 1 if p.QueryInterface(U.IUIAutomationTogglePattern).CurrentToggleState == 1 else 0
        return 1 if (botao.CurrentName or "").strip().lower().startswith(("parar", "stop")) else 0

    def alternar(self, botao) -> None:
        U = self.U
        p = botao.GetCurrentPattern(U.UIA_TogglePatternId)
        if p:
            p.QueryInterface(U.IUIAutomationTogglePattern).Toggle()
            return
        p = botao.GetCurrentPattern(U.UIA_InvokePatternId)
        if p:
            p.QueryInterface(U.IUIAutomationInvokePattern).Invoke()

    def desligar(self, janela, segundos: float = 6.0) -> None:
        """Para o ditado de vez: insiste até o botão voltar ao normal ("Ditar", desligado)."""
        U = self.U
        fim = time.monotonic() + segundos
        ultimo_clique = 0.0
        while time.monotonic() < fim:
            m = self.microfone(janela)
            if m is None:
                return
            normal = m.GetCurrentPattern(U.UIA_TogglePatternId) and self.estado(m) == 0
            if normal:
                return
            if time.monotonic() - ultimo_clique > 2.5:
                self.alternar(m)
                ultimo_clique = time.monotonic()
            time.sleep(0.15)

    def campo(self, janela):
        U = self.U
        return self.procurar(janela, U.UIA_EditControlTypeId, NOMES_CAMPO)

    def texto(self, campo) -> str:
        U = self.U
        vp = campo.GetCurrentPattern(U.UIA_ValuePatternId) if campo else None
        return vp.QueryInterface(U.IUIAutomationValuePattern).CurrentValue if vp else ""

    def conversa_aberta(self, janela) -> str | None:
        """Título da conversa aberta (o Claude mostra no topo o botão "<título>, renomear sessão")."""
        U = self.U
        cond = self.uia.CreatePropertyCondition(U.UIA_ControlTypePropertyId, U.UIA_ButtonControlTypeId)
        achados = janela.FindAll(U.TreeScope_Descendants, cond)
        for i in range(achados.Length):
            nome = (achados.GetElement(i).CurrentName or "").strip()
            for sufixo in SUFIXOS_TITULO:
                if nome.lower().endswith(sufixo):
                    return nome[: -len(sufixo)].strip()
        return None

    def esta_aberta(self, janela, titulo: str) -> bool:
        """Busca rápida (~35 ms): procura direto pelo nome do botão do título."""
        U = self.U
        for sufixo in SUFIXOS_TITULO:
            cond = self.uia.CreatePropertyCondition(U.UIA_NamePropertyId, titulo + sufixo)
            if janela.FindFirst(U.TreeScope_Descendants, cond) is not None:
                return True
        return False

    def abrir_conversa(self, janela, titulo: str, ao_clicar: Callable[[], None] | None = None) -> bool:
        """Abre a conversa pela lista lateral (os itens têm o título, às vezes seguido do estado)."""
        U = self.U
        cond = self.uia.CreatePropertyCondition(U.UIA_ControlTypePropertyId, U.UIA_HyperlinkControlTypeId)
        achados = janela.FindAll(U.TreeScope_Descendants, cond)
        alvo = None
        for i in range(achados.Length):
            e = achados.GetElement(i)
            nome = (e.CurrentName or "").strip()
            if nome == titulo:
                alvo = e
                break
            if alvo is None and nome.startswith(titulo + " "):
                alvo = e
        if alvo is None:
            return False
        p = alvo.GetCurrentPattern(U.UIA_InvokePatternId)
        if not p:
            return False
        p.QueryInterface(U.IUIAutomationInvokePattern).Invoke()
        if ao_clicar:
            ao_clicar()  # sinal sonoro já, enquanto a conversa carrega
        fim = time.monotonic() + 6.0
        while time.monotonic() < fim:
            if self.esta_aberta(janela, titulo) and self.microfone(janela) is not None:
                return True
            time.sleep(0.1)
        return False

    def enviar(self, janela, campo) -> str:
        U = self.U
        b = self.procurar(janela, U.UIA_ButtonControlTypeId, NOMES_ENVIAR, U.UIA_InvokePatternId)
        if b and b.CurrentIsEnabled:
            b.GetCurrentPattern(U.UIA_InvokePatternId).QueryInterface(U.IUIAutomationInvokePattern).Invoke()
            return "botão enviar"
        if campo is None:
            raise ErroDitado("não achei o campo de mensagem")
        campo.SetFocus()
        from win_input import send_hotkey
        send_hotkey("enter")
        return "Enter"


class Ditado:
    """Roda numa thread própria (UI Automation é lento e não pode travar a tela)."""

    def __init__(self, avisar: Callable[[str], None], sons: bool = True,
                 ler: Callable[[str], None] | None = None,
                 destino: Callable[[], str | None] | None = None,
                 destino_usado: Callable[[], None] | None = None,
                 dizer: Callable[[str], None] | None = None,
                 marcar: Callable[[bool], None] | None = None) -> None:
        self.avisar = avisar
        self.sons = sons
        self.ler = ler            # lê em voz alta o texto que ficou para conferir
        self.destino = destino    # título da conversa que avisou há pouco (ela recebe a resposta)
        self.destino_usado = destino_usado
        self.dizer = dizer        # aviso falado curto ("Enviado para ...")
        self.marcar = marcar      # avisa que há um ditado em curso: nenhuma resposta fala por cima
        self._trocou_para = None  # título, se o app trocou de conversa ao começar este ditado
        self._fila: queue.Queue = queue.Queue()
        self._gravando_em = None  # janela onde o ditado foi ligado
        self._texto_inicial = ""  # o que já estava no campo antes de começar a falar
        self._conferir_ate = 0.0
        self._sozinho = False     # o ditado parou sem o app pedir (silêncio, clique): o play ainda envia
        self._conversa = None     # em qual conversa ele parou
        self.lendo_aviso = None   # diz se o texto para conferir ainda está sendo lido
        self._parado = self._sem_ver = 0   # quantas olhadas seguidas com o ditado desligado / sem achar o botão
        self._conferir = None     # (janela, texto) parado sem enviar, esperando o "pode enviar"
        threading.Thread(target=self._trabalhar, daemon=True, name="ditado").start()

    @property
    def gravando(self) -> bool:
        return self._gravando_em is not None

    @property
    def conferindo(self) -> bool:
        return self._conferir is not None

    @property
    def parou_sozinho(self) -> bool:
        return self.conferindo and self._sozinho

    def alternar(self, enviar: bool = True) -> None:
        """Play: liga o ditado; se já está gravando, para e envia; se está conferindo, envia."""
        self._fila.put(("alternar", enviar))

    def parar_para_conferir(self) -> None:
        """Outro botão durante o ditado: para, NÃO envia e lê o texto para você conferir."""
        self._fila.put(("conferir", False))

    def cancelar(self) -> None:
        self._fila.put(("cancelar", False))

    # ------------------------------------------------------------------
    def _som(self, nome: str) -> None:
        if self.sons:
            import sons
            sons.tocar(nome)

    def _marcar(self, ligado: bool) -> None:
        if self.marcar:
            try:
                self.marcar(ligado)
            except OSError:
                pass

    def _trabalhar(self) -> None:
        uia = _UIA()
        while True:
            try:
                espera = 1.0 if self.gravando or self.conferindo else None
                cmd, enviar = self._fila.get(timeout=3.0 if self.parou_sozinho else espera)
            except queue.Empty:
                self._acompanhar(uia)
                continue
            self._parado = self._sem_ver = 0
            try:
                self.avisar(self._executar(uia, cmd, enviar))
            except ErroDitado as ex:
                self._gravando_em = None
                self._som("aviso")
                self.avisar(f"ditado: {ex}")
            except Exception as ex:  # noqa: BLE001
                self._gravando_em = None
                self.avisar(f"ditado ERRO: {ex}")
            self._marcar(self.gravando or (self.conferindo and not self._sozinho))

    def _acompanhar(self, uia: _UIA) -> None:
        """O ditado pode acabar sem passar por nós: a pessoa envia com Enter ou no mouse, ou o Claude para sozinho
        depois de um silêncio. Sem isto, as respostas ficariam esperando um ditado que já terminou."""
        if self.conferindo and not self.gravando:
            if self.lendo_aviso and self.lendo_aviso():  # o prazo só conta depois que a leitura acaba
                self._conferir_ate = max(self._conferir_ate, time.monotonic() + CONFERIR_ATE)
            try:
                campo = uia.campo(self._conferir[0])
                enviado = campo is not None and not uia.texto(campo).strip()
            except Exception:  # noqa: BLE001
                enviado = False
            if enviado or time.monotonic() > self._conferir_ate:
                self._conferir = None
                self._marcar(False)
                self.avisar("conferência encerrada: " + ("enviado à mão" if enviado else "passou o prazo"))
            return
        try:
            mic = uia.microfone(self._gravando_em)
            ligado = None if mic is None else uia.estado(mic) == 1
        except Exception:  # noqa: BLE001
            ligado = None
        self._sem_ver = self._sem_ver + 1 if ligado is None else 0
        self._parado = self._parado + 1 if ligado is False else 0
        if self._parado != 3 and self._sem_ver != 10:
            return
        self._marcar(False)  # as respostas podem voltar a falar
        try:
            texto = uia.texto(uia.campo(self._gravando_em)).strip()
        except Exception:  # noqa: BLE001
            texto = ""
        if not texto or texto == self._texto_inicial:
            self._gravando_em = None
            self.avisar("ditado encerrado fora do app (enviado à mão?)")
        else:  # o texto ainda está lá: o próximo play envia
            try:
                self._conversa = uia.conversa_aberta(self._gravando_em)
            except Exception:  # noqa: BLE001
                self._conversa = None
            self._conferir, self._sozinho = (self._gravando_em, texto), True
            self._conferir_ate = time.monotonic() + PAROU_SOZINHO_ATE
            self._gravando_em = None
            self.avisar("o ditado parou sozinho; o play envia o texto")

    def _executar(self, uia: _UIA, cmd: str, enviar: bool) -> str:
        if cmd == "alternar" and self._conferir and not self._gravando_em:
            janela, conferido = self._conferir
            sozinho, self._conferir, self._sozinho = self._sozinho, None, False
            mic = uia.microfone(janela) if sozinho else None
            if mic is not None and uia.estado(mic) == 1:
                self._gravando_em = janela  # a pessoa voltou a ditar: segue como um ditado em curso
            else:
                campo = uia.campo(janela)
                texto = uia.texto(campo).strip() if campo is not None else ""
                # parou sozinho: vale o texto como está, se ainda for a mesma conversa
                if texto and (texto == conferido or (sozinho and uia.conversa_aberta(janela) == self._conversa)):
                    if sozinho and not enviar:
                        return "texto no campo, sem enviar"
                    como = uia.enviar(janela, campo)
                    self._som("enviado")
                    if sozinho and self._trocou_para and self.dizer:
                        self.dizer(f"Enviado para {self._trocou_para}.")
                    return f"enviado depois de conferir ({como}): {len(texto)} letras"
            # o texto mudou (você editou ou enviou à mão): segue como um toque normal

        if cmd == "conferir" and self.parou_sozinho:
            self._gravando_em, self._conferir, self._sozinho = self._conferir[0], None, False  # lê para conferir
        janela = self._gravando_em or uia.janela_em_foco()
        mic = uia.microfone(janela)
        if mic is None and self._gravando_em:
            janela = uia.janela_em_foco()  # a janela guardada sumiu ou mudou: usa a da frente
            mic = uia.microfone(janela)
        if mic is None:
            self._gravando_em = None
            raise ErroDitado("não achei o botão de ditado neste programa")
        if not self._gravando_em and not mic.GetCurrentPattern(uia.U.UIA_TogglePatternId):
            uia.desligar(janela)  # botão preso em "Parar ditado" de antes: destrava
            mic = uia.microfone(janela) or mic
        gravando = uia.estado(mic) == 1
        if not gravando and self._gravando_em and cmd != "cancelar":
            # nós ligamos, mas o Claude parou sozinho (silêncio longo): o texto já está no campo
            gravando = True
        if gravando and not self._gravando_em:
            self._texto_inicial = ""  # ditado ligado por clique na tela: não sabemos o que havia antes

        if cmd == "conferir" and not gravando:
            return "nada sendo ditado"
        if cmd == "cancelar" or not gravando:
            if cmd == "cancelar":
                if gravando:
                    uia.desligar(janela)
                self._gravando_em = None
                self._conferir, self._sozinho = None, False
                return "ditado cancelado"
            self._trocou_para = None
            self._marcar(True)  # já: achar a conversa demora, e uma resposta poderia começar a falar no meio
            alvo = self.destino() if self.destino else None
            if alvo:
                if self.destino_usado:
                    self.destino_usado()
                if not uia.esta_aberta(janela, alvo) and uia.conversa_aberta(janela):
                    t0 = time.monotonic()
                    if uia.abrir_conversa(janela, alvo, ao_clicar=lambda: self._som("trocou")):
                        self._trocou_para = alvo
                        mic = uia.microfone(janela)
                        self.avisar(f"ditado: abriu '{alvo}' em {time.monotonic() - t0:.1f} s")
                    else:
                        self.avisar(f"ditado: não achei a conversa '{alvo}' na lista; segue na aberta")
            self._texto_inicial = uia.texto(uia.campo(janela)).strip()
            uia.alternar(mic)
            self._esperar(lambda: uia.estado(mic) == 1, 3.0, "o ditado não ligou")
            self._gravando_em = janela
            self._som("ouvindo")
            if self._trocou_para:
                return f"ditado ligado na conversa '{self._trocou_para}' (trocou): pode falar"
            return "ditado ligado: pode falar"

        # estava gravando: desliga, espera o texto parar de mudar e envia.
        # O Claude escreve enquanto você fala, então compara com o campo de ANTES de começar.
        campo = uia.campo(janela)
        if campo is None:
            raise ErroDitado("não achei o campo de mensagem")
        uia.desligar(janela)
        self._gravando_em = None
        texto = self._esperar_texto(uia, campo)
        if not texto or texto == self._texto_inicial:
            self._som("aviso")
            return f"ditado desligado: nenhum texto novo (campo com {len(texto)} letras)"
        if cmd == "conferir":
            self._conferir, self._sozinho = (janela, texto), False
            self._conferir_ate = time.monotonic() + CONFERIR_ATE
            self._som("revisar")
            if self.ler:
                self.ler(texto)
            return f"parado para conferir: {len(texto)} letras (play envia)"
        if not enviar:
            return "ditado desligado: texto no campo, sem enviar"
        como = uia.enviar(janela, campo)
        self._som("enviado")
        if self._trocou_para and self.dizer:
            self.dizer(f"Enviado para {self._trocou_para}.")
        return f"enviado ({como}): {len(texto)} letras"

    @staticmethod
    def _esperar(cond: Callable[[], bool], segundos: float, erro: str) -> None:
        fim = time.monotonic() + segundos
        while time.monotonic() < fim:
            if cond():
                return
            time.sleep(0.1)
        raise ErroDitado(erro)

    @staticmethod
    def _esperar_texto(uia: _UIA, campo, parado: float = 1.0, limite: float = 10.0) -> str:
        """Depois de parar, o fim da frase ainda pode chegar: espera o texto ficar 1 s sem mudar."""
        fim = time.monotonic() + limite
        ultimo, parado_desde = uia.texto(campo).strip(), time.monotonic()
        while time.monotonic() < fim:
            time.sleep(0.15)
            atual = uia.texto(campo).strip()
            if atual != ultimo:
                ultimo, parado_desde = atual, time.monotonic()
            elif time.monotonic() - parado_desde >= parado:
                break
        return ultimo

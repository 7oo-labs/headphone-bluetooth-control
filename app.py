"""Headphone Bluetooth Control: captura e mapeamento dos botões do fone (Windows).

Rodar:  pythonw app.py      (ou dois cliques em iniciar.cmd)
"""
from __future__ import annotations

import ctypes
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
import winsound
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import ttk

from core import DEFAULT_BODY, DEFAULT_MAPPING, Gesture, GestureEngine, RuleSet, fill, now_ms, parse_actions
from win_input import (MEDIA_KEYS, NAME_TO_VK, USAGES_WITH_VK, VOLUME_KEYS, InputEvent, Voice, VolumeMonitor,
                       foreground_app, send_hotkey, tap_key, usage_to_key)
from input_service import InputServiceClient
from ditado import Ditado
from bandeja import MOD_ALT, MOD_CONTROL, Bandeja, arquivo_do_icone
import fala
import visual
from visual import Botao

ECHO_MS = 150        # notificações repetidas do mesmo comando chegam dentro desse intervalo
HOOK_MISS_MS = 150   # se o Raw Input viu a tecla e o gancho não, nesse intervalo, o gancho foi "pulado"

BASE = Path(__file__).resolve().parent
MAP_PATH = BASE / "mapeamento.txt"
LOG_DIR = BASE / "logs"


@dataclass
class RawRef:
    t: int
    device: str
    key: str
    is_hid: bool


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(TITULO_JANELA)
        self.events: queue.Queue[InputEvent] = queue.Queue()
        self.engine = GestureEngine(self.on_gesture)
        self.rules = RuleSet()
        self.rules_mtime = 0.0
        self.recent: list[RawRef] = []
        self.last_usage: dict[int, int] = {}
        self.profile: dict[str, str] = {}      # chave -> item da Treeview
        self.profile_count: dict[str, int] = {}
        self.status = {"hook": "?", "raw_input": "?", "volume": "?"}
        self.last_vol_key_at = -100000
        self.last_hook_down: dict[str, int] = {}   # tecla -> última vez que o gancho viu o "apertou"
        self.raw_driven: set[str] = set()          # teclas cujo "apertou" veio só pelo Raw Input
        self.last_volabs = ("", -100000)           # (gesto de volume, horário) para filtrar o eco
        self.last_slow = 0
        self.mexeu_em = 0                          # último evento: logo depois dele o laço fica mais rápido
        self.voice = Voice()
        self.comandos: queue.Queue = queue.Queue()   # chamadas vindas do ícone e dos atalhos (outra thread)
        self.pausado = False
        self.ditado = Ditado(lambda s: self.events.put(InputEvent("status", key="ditado", detail=s)),
                             ler=lambda t: fala.anunciar("Para conferir: " + t),
                             destino=fala.ultima_conversa, destino_usado=fala.esquecer_conversa,
                             dizer=fala.anunciar, marcar=fala.marcar_ditado)
        self.ditado.lendo_aviso = fala.lendo_aviso
        fala.marcar_ditado(False)

        LOG_DIR.mkdir(exist_ok=True)
        self.log_path = LOG_DIR / f"eventos_{datetime.now():%Y%m%d_%H%M%S}.csv"
        self.log = open(self.log_path, "w", encoding="utf-8-sig", buffering=1)
        self.log.write("data_hora;tipo;origem;tecla_gesto;estado;dispositivo;detalhes\n")

        self._build_ui()
        self.add_raw("SISTEMA", "início", "", "", f"log: {self.log_path}")

        # A escuta dos botões roda num processo separado: com o Tkinter no mesmo processo o gancho não é chamado.
        self.input = InputServiceClient(self.events)
        self.input.start()

        self.volume: VolumeMonitor | None = None
        try:
            self.volume = VolumeMonitor()
            self._bind_volume()
        except Exception as ex:  # noqa: BLE001
            self.status["volume"] = f"FALHOU ({ex})"
            self.add_raw("SISTEMA", "volume", "", "", self.status["volume"])

        self.load_mapping(first=True)
        self._iniciar_bandeja()
        fala.abrir_balao()  # deixa o painel de mensagens pronto, escondido
        self.atualizar_painel()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(15, self.pump)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        scale = self.winfo_fpixels("1i") / 96
        self._scale = scale
        self._build_painel()
        self.tec = tk.Frame(self)  # detalhes técnicos: escondidos até pedir
        self._geometria_simples()
        style = ttk.Style(self)
        style.configure("Treeview", rowheight=int(20 * scale))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

        top = ttk.Frame(self.tec, padding=6)
        top.pack(side="top", fill="x")
        row1 = ttk.Frame(top)
        row1.pack(fill="x")
        row2 = ttk.Frame(top)
        row2.pack(fill="x", pady=(4, 0))

        self.var_media = tk.BooleanVar(value=False)
        self.var_vol = tk.BooleanVar(value=False)
        self.var_voltrig = tk.BooleanVar(value=False)
        self.var_beep = tk.BooleanVar(value=False)
        ttk.Checkbutton(row1, text="Capturar mídia (play/pause, próxima, anterior): app tem prioridade",
                        variable=self.var_media, command=self._sync_capture).pack(side="left", padx=4)
        ttk.Checkbutton(row1, text="Capturar teclas de volume", variable=self.var_vol,
                        command=self._sync_capture).pack(side="left", padx=4)
        ttk.Checkbutton(row1, text="Volume absoluto do fone vira gatilho (reverte o volume)",
                        variable=self.var_voltrig, command=self._sync_voltrig).pack(side="left", padx=4)
        ttk.Checkbutton(row1, text="Bip a cada gesto", variable=self.var_beep).pack(side="left", padx=4)

        ttk.Label(row2, text="Janela multi-toque (ms):").pack(side="left", padx=(4, 2))
        self.var_tap = tk.IntVar(value=400)
        ttk.Spinbox(row2, from_=150, to=1500, increment=50, width=6, textvariable=self.var_tap,
                    command=self._sync_timing).pack(side="left")
        ttk.Label(row2, text="Segurar a partir de (ms):").pack(side="left", padx=(12, 2))
        self.var_hold = tk.IntVar(value=700)
        ttk.Spinbox(row2, from_=300, to=3000, increment=50, width=6, textvariable=self.var_hold,
                    command=self._sync_timing).pack(side="left")
        for text, cmd in (("Editar mapeamento", self.edit_mapping), ("Recarregar", lambda: self.load_mapping(True)),
                          ("Exportar perfil", self.export_profile), ("Abrir pasta de logs", lambda: os.startfile(LOG_DIR)),
                          ("Limpar", self.clear)):
            ttk.Button(row2, text=text, command=cmd).pack(side="left", padx=(8, 0))

        help_text = ("Como descobrir o seu fone: deixe sem captura e aperte cada botão 1x, 2x, 3x e segurando, um gesto por vez, "
                     "com uma pausa entre eles. 'Eventos brutos' mostra o que chegou ao Windows e de qual dispositivo; "
                     "'Gestos' mostra o que o app entendeu e a ação executada. Depois use 'Exportar perfil' e 'Editar mapeamento'.")
        tk.Label(self.tec, text=help_text, bg="#f5f5f0", fg="#464646", justify="left", anchor="w",
                 wraplength=int(1250 * scale), padx=8, pady=4).pack(side="top", fill="x")

        self.status_var = tk.StringVar()
        ttk.Label(self.tec, textvariable=self.status_var, relief="sunken", anchor="w", padding=(6, 2)).pack(side="bottom", fill="x")

        main = ttk.PanedWindow(self.tec, orient="vertical")
        main.pack(fill="both", expand=True, padx=4, pady=4)
        self.tv_raw = self._table(main, "Eventos brutos (o que o Windows recebeu)",
                                  [("Hora", 95), ("Origem", 75), ("Tecla / evento", 160), ("Estado", 65),
                                   ("Dispositivo", 250), ("Detalhes", 600)], weight=3)
        bottom = ttk.PanedWindow(main, orient="horizontal")
        main.add(bottom, weight=2)
        self.tv_gest = self._table(bottom, "Gestos reconhecidos",
                                   [("Hora", 95), ("Gesto", 160), ("Dispositivo", 210), ("Ação", 330)], weight=3)
        self.tv_prof = self._table(bottom, "Perfil do fone (o que cada fone sabe fazer)",
                                   [("Dispositivo", 200), ("Gesto", 150), ("Vezes", 50), ("Último", 80), ("Mapeado para", 200)], weight=2)

        colors = {"HOOK": "#1f4fd1", "RAW-HID": "#7a1fa2", "RAW-KBD": "#5a4fcf", "VOLUME": "#1e8a50",
                  "APPCMD": "#d2691e", "REPLAY": "#888888", "POST": "#00796b", "AVISO": "#b00020"}
        for tag, fg in colors.items():
            self.tv_raw.tag_configure(tag, foreground=fg)
        self.tv_raw.tag_configure("SISTEMA", background="#faf8e6")
        self.tv_gest.tag_configure("mapped", foreground="#106b10")
        self.tv_gest.tag_configure("unmapped", foreground="#666666")

    def _table(self, parent: ttk.PanedWindow, title: str, cols: list[tuple[str, int]], weight: int) -> ttk.Treeview:
        frame = ttk.Frame(parent)
        parent.add(frame, weight=weight)
        ttk.Label(frame, text=title, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 2))
        inner = ttk.Frame(frame)
        inner.pack(fill="both", expand=True)
        tv = ttk.Treeview(inner, columns=[c for c, _ in cols], show="headings")
        for c, w in cols:
            tv.heading(c, text=c, anchor="w")
            tv.column(c, width=w, anchor="w", stretch=(c == cols[-1][0]))
        sb = ttk.Scrollbar(inner, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tv.pack(side="left", fill="both", expand=True)
        return tv

    # ------------------------------------------------------------------ janela principal
    FRASES_SINAL = {"verde": "Cada resposta é lida assim que chega.",
                    "amarelo": "A resposta aparece no painel e espera o seu play.",
                    "vermelho": "As respostas só ficam guardadas em Mensagens."}

    def _build_painel(self) -> None:
        cfg = fala.config()
        self._tema = (cfg["tema"], cfg["destaque"])
        c = self.c = visual.cores(cfg)
        F, C = c["fundo"], c["cartao"]
        self.configure(bg=F)
        p = self._painel = tk.Frame(self, bg=F, padx=22, pady=18)
        p.pack(side="top", fill="x")
        cab = tk.Frame(p, bg=F)
        cab.pack(fill="x")
        tk.Label(cab, text="Botões do fone", font=(visual.FORTE, 20), fg=c["texto"], bg=F).pack(side="left")
        Botao(cab, "Configurações", lambda: fala.abrir_tela("configuracoes"), "configuracoes", c=c).pack(side="right")
        Botao(cab, "Mensagens", lambda: fala.abrir_tela("mensagens"), "mensagens", c=c).pack(side="right", padx=8)

        cart = tk.Frame(p, bg=C, padx=18, pady=14, highlightthickness=1, highlightbackground=c["linha"])
        cart.pack(fill="x", pady=(14, 10))
        self.bt_pausa = Botao(cart, "", self.alternar_pausa, "pausa", "principal", c=c)
        self.bt_pausa.pack(side="right", anchor="center")
        self.lbl_estado = tk.Label(cart, font=(visual.FORTE, 15), bg=C, anchor="w")
        self.lbl_estado.pack(fill="x")
        self.lbl_saida = tk.Label(cart, font=(visual.FAMILIA, 12), fg=c["dica"], bg=C, anchor="w")
        self.lbl_saida.pack(fill="x", pady=(2, 0))

        cart = tk.Frame(p, bg=C, padx=18, pady=14, highlightthickness=1, highlightbackground=c["linha"])
        cart.pack(fill="x")
        tk.Label(cart, text="Quando chega uma resposta", font=(visual.FORTE, 14), fg=c["texto"], bg=C, anchor="w").pack(fill="x")
        linha = tk.Frame(cart, bg=C)
        linha.pack(fill="x", pady=(8, 6))
        self.bts_sinal = {}
        for s, icone in (("verde", "voz"), ("amarelo", "pausa"), ("vermelho", "mudo")):
            b = self.bts_sinal[s] = Botao(linha, fala.NOMES_SINAIS[s], lambda s=s: self.definir_sinal(s), icone, c=c)
            b.pack(side="left", padx=(0, 8))
        Botao(linha, "Ver o painel", fala.mostrar_balao, "olho", c=c).pack(side="right")
        self.lbl_leitura = tk.Label(cart, font=(visual.FAMILIA, 13), bg=C, anchor="w")
        self.lbl_leitura.pack(fill="x")

        rod = tk.Frame(p, bg=F)
        rod.pack(fill="x", pady=(10, 0))
        self.bt_detalhes = Botao(rod, "Detalhes técnicos", self.alternar_detalhes, "baixo", "plano", c=c, tamanho=12)
        self.bt_detalhes.pack(side="left")
        Botao(rod, "Atalhos do teclado", lambda: fala.abrir_tela("configuracoes", pagina="fone"), "teclado", "plano", c=c,
              tamanho=12).pack(side="left", padx=8)
        Botao(rod, "Esconder perto do relógio", self.esconder, "fechar", "plano", c=c, tamanho=12).pack(side="right")
        visual.barra_de_titulo(self, c["escuro"])

    def _geometria_simples(self) -> None:
        self.update_idletasks()
        self.geometry(f"{int(760 * self._scale)}x{self._painel.winfo_reqheight()}")

    def alternar_detalhes(self) -> None:
        if self.tec.winfo_manager():
            self.tec.pack_forget()
            self.bt_detalhes.mudar(texto="Detalhes técnicos", icone="baixo", ligado=False)
            self._geometria_simples()
        else:
            self.tec.pack(side="top", fill="both", expand=True)
            self.bt_detalhes.mudar(texto="Esconder detalhes técnicos", icone="baixo", ligado=True)
            s = self._scale
            self.geometry(f"{int(1280 * s)}x{min(int(980 * s), self.winfo_screenheight() - 90)}")

    def atualizar_painel(self) -> None:
        try:
            self.bandeja.atualizar()
        except AttributeError:
            pass
        if not self.winfo_viewable():
            return  # escondida: só o ícone importa
        cfg = fala.config()
        if (cfg["tema"], cfg["destaque"]) != self._tema:
            self._painel.destroy()
            self._build_painel()
            if self.tec.winfo_manager():
                self.tec.pack_forget()
                self.alternar_detalhes()
        c = self.c
        self.lbl_estado.config(text="Pausado: o fone volta a ser só play e pausa" if self.pausado else "Ativo: o fone controla o Claude",
                               fg=c["amarelo"] if self.pausado else c["verde"])
        self.bt_pausa.mudar(texto="Ativar" if self.pausado else "Pausar", icone="play" if self.pausado else "pausa")
        s = fala.sinal()
        for k, b in self.bts_sinal.items():
            b.mudar(ligado=k == s)
        self.lbl_leitura.config(text=self.FRASES_SINAL[s], fg=c[s])
        nome = self.volume.device_name if self.volume else "?"
        fone = self.volume is not None and self.volume.is_headphone
        self.lbl_saida.config(text=f"Som saindo em: {nome}" + ("" if fone else "  (não é fone)"))

    def dica_bandeja(self) -> str:
        estado = "pausado" if self.pausado else "ativo"
        n = fala.esperando()
        return f"Botões do fone: {estado}. Sinal: {fala.NOMES_SINAIS[fala.sinal_agora()]}" + (f". {n} esperando" if n else "")

    def cor_bandeja(self) -> str:
        return "pausado" if self.pausado else fala.sinal_agora()

    def alternar_pausa(self) -> None:
        self.pausado = not self.pausado
        if self.pausado:
            self._captura_antes = self.var_media.get()
            self.var_media.set(False)
            if self.ditado.gravando:
                self.ditado.cancelar()
            fala.parar()
        else:
            self.var_media.set(getattr(self, "_captura_antes", True))
        self._sync_capture()
        self.add_raw("SISTEMA", "pausa", "", "", "app pausado" if self.pausado else "app retomado")
        self.atualizar_painel()

    def definir_sinal(self, novo: str) -> None:
        fala.definir_sinal(novo)
        self.add_raw("SISTEMA", "sinal", "", "", novo)
        self.atualizar_painel()
        fala.mostrar_balao()

    def trocar_sinal(self) -> None:
        self.definir_sinal(fala.SINAIS[(fala.SINAIS.index(fala.sinal()) + 1) % len(fala.SINAIS)])

    def _play_dita(self, device: str, programa: str) -> bool:
        r = self.rules.find("PLAY_PAUSE.x1", device, programa)
        acoes = parse_actions(r.action) if r else []
        return bool(acoes) and acoes[0][0] == "ditado"

    def atalho_falar(self) -> None:
        if self.pausado:
            return
        if self.ditado.gravando:
            self.ditado.alternar()
        elif self.ditado.conferindo and not fala.lendo_resposta():
            fala.calar_aviso()
            self.ditado.alternar()
        elif fala.esta_falando():
            fala.parar()
        else:
            self.ditado.alternar()

    def esconder(self) -> None:
        self.withdraw()

    def mostrar(self) -> None:
        self.deiconify()
        self.state("normal")
        self.lift()
        self.focus_force()
        self.after(30, self.atualizar_painel)

    def _iniciar_bandeja(self) -> None:
        def no_app(f):
            self.comandos.put(f)
        menu = [
            ("Mensagens", lambda: fala.abrir_tela("mensagens"), None),
            ("Mostrar o painel", fala.mostrar_balao, None),
            ("Configurações", lambda: fala.abrir_tela("configuracoes"), None),
            None,
            ("Falar: ler assim que chega", lambda: self.definir_sinal("verde"), lambda: fala.sinal() == "verde"),
            ("Esperar: aguardar o meu play", lambda: self.definir_sinal("amarelo"), lambda: fala.sinal() == "amarelo"),
            ("Silenciar: só guardar", lambda: self.definir_sinal("vermelho"), lambda: fala.sinal() == "vermelho"),
            None,
            ("Parar a leitura", fala.parar, None),
            ("Botões do fone ativos", self.alternar_pausa, lambda: not self.pausado),
            None,
            ("Abrir a janela principal", self.mostrar, None),
            ("Encerrar o app", self.encerrar, None),
        ]
        atalhos = [
            (MOD_CONTROL | MOD_ALT, ord("F"), self.atalho_falar),        # Ctrl+Alt+F: falar ou enviar
            (MOD_CONTROL | MOD_ALT, ord("S"), fala.parar),
            (MOD_CONTROL | MOD_ALT, ord("L"), self.trocar_sinal),
            (MOD_CONTROL | MOD_ALT, ord("R"), fala.repetir),
            (MOD_CONTROL | MOD_ALT, ord("A"), self.alternar_pausa),       # Ctrl+Alt+A: ativar ou pausar
        ]
        self.bandeja = Bandeja(self.dica_bandeja, self.cor_bandeja, self.mostrar, menu, atalhos, no_app)
        if self.bandeja.atalhos_falharam:
            self.add_raw("AVISO", "atalhos", "", "", f"atalhos já usados por outro programa: {self.bandeja.atalhos_falharam}")
        try:
            self.iconbitmap(arquivo_do_icone())
        except Exception:  # noqa: BLE001
            pass

    def _perguntar_ao_fechar(self) -> None:
        c = self.c
        F = c["fundo"]
        d = tk.Toplevel(self, bg=F, padx=24, pady=20)
        d.withdraw()
        d.title("Fechar")
        d.transient(self)
        d.resizable(False, False)
        tk.Label(d, text="O que você quer fazer?", font=(visual.FORTE, 16), fg=c["texto"], bg=F).pack(anchor="w")
        tk.Label(d, text="Escondido, o app continua funcionando, com um ícone perto do relógio.\n"
                         "Encerrado, ele para de ouvir os botões do fone e o teclado. As respostas ainda chegam no painel; "
                         "para não ouvir nada, escolha Silenciar.", font=(visual.FAMILIA, 12), fg=c["dica"], bg=F, justify="left",
                 wraplength=int(560 * self._scale)).pack(anchor="w", pady=(6, 0))
        lembrar = tk.BooleanVar(d, value=False)
        visual.Opcao(d, lembrar, "Lembrar a minha escolha", lambda: None, c=c).pack(fill="x", pady=(8, 0))

        def escolher(qual: str) -> None:
            if lembrar.get():
                fala.salvar_config(ao_fechar=qual)
            d.destroy()
            self.esconder() if qual == "bandeja" else self.encerrar()

        linha = tk.Frame(d, bg=F)
        linha.pack(fill="x", pady=(16, 0))
        primeiro = Botao(linha, "Esconder perto do relógio", lambda: escolher("bandeja"), "baixo", "principal", c=c)
        primeiro.pack(side="left")
        Botao(linha, "Encerrar o app", lambda: escolher("encerrar"), "ligar", c=c).pack(side="left", padx=8)
        Botao(linha, "Cancelar", d.destroy, c=c).pack(side="left")
        d.bind("<Escape>", lambda e: d.destroy())
        d.geometry(f"+{self.winfo_rootx() + 60}+{self.winfo_rooty() + 40}")
        d.deiconify()
        visual.barra_de_titulo(d, c["escuro"])
        d.grab_set()
        primeiro.focus_set()

    def _sync_capture(self) -> None:
        self.input.capture_media = self.var_media.get()
        self.input.capture_volume = self.var_vol.get()
        self.update_status()

    def _sync_voltrig(self) -> None:
        if self.volume:
            self.vol_baseline = self.volume.level
        self.update_status()

    def _sync_timing(self) -> None:
        try:
            self.engine.tap_window_ms = int(self.var_tap.get())
            self.engine.hold_ms = int(self.var_hold.get())
        except (tk.TclError, ValueError):
            pass

    def clear(self) -> None:
        for tv in (self.tv_raw, self.tv_gest, self.tv_prof):
            tv.delete(*tv.get_children())
        self.profile.clear()
        self.profile_count.clear()

    # ------------------------------------------------------------------ laço principal
    def pump(self) -> None:
        try:
            self._sync_timing()
            for _ in range(500):
                try:
                    ev = self.events.get_nowait()
                except queue.Empty:
                    break
                self.handle_event(ev)
                self.mexeu_em = now_ms()
            while True:
                try:
                    self.comandos.get_nowait()()
                except queue.Empty:
                    break
            now = now_ms()
            self.poll_volume(now)
            self.engine.tick(now)
            if now - self.last_slow >= 2000:
                self.last_slow = now
                self.slow_tasks()
        except Exception as ex:  # noqa: BLE001
            self.add_raw("SISTEMA", "erro", "", "", f"{type(ex).__name__}: {ex}")
        # parado, olha 20 vezes por segundo; logo depois de um toque ou de uma mudança de volume, bem mais
        self.after(15 if now_ms() - self.mexeu_em < 3000 else 50, self.pump)

    def slow_tasks(self) -> None:
        self.atualizar_painel()
        if not self.input.alive():
            self.add_raw("AVISO", "serviço de escuta", "", "", "o serviço parou; reiniciando")
            self.input.start()
        if self.volume and self.volume.default_id() != self.volume.device_id:
            self._bind_volume()  # trocou a saída de áudio (ex.: conectou outro fone)
        try:
            if MAP_PATH.exists() and MAP_PATH.stat().st_mtime != self.rules_mtime:
                self.load_mapping(first=False)
        except OSError:
            pass
        del self.recent[:-300]

    # ------------------------------------------------------------------ eventos de entrada
    def handle_event(self, ev: InputEvent) -> None:
        if ev.kind == "status":
            self.status[ev.key] = ev.detail
            self.add_raw("SISTEMA", ev.key, "", "", ev.detail)
            self.update_status()
        elif ev.kind == "hook":
            state = "down" if ev.down else "up"
            if ev.ours:
                self.add_raw("REPLAY", ev.key, state, "(gerado pelo app)", "repassado ao player/sistema")
                if ev.key in VOLUME_KEYS:
                    self.last_vol_key_at = ev.t  # a mudança de volume que vem a seguir é nossa, não um gesto
                return
            detail = ev.detail + ("  BLOQUEADO (captura)" if ev.suppressed else "  seguiu para o player")
            self.add_raw("HOOK", ev.key, state, "", detail)
            if ev.down:
                self.last_hook_down[ev.key] = ev.t
            if ev.key in VOLUME_KEYS:
                self.last_vol_key_at = ev.t
            self.feed_key(ev.key, ev.down, ev.t, synthetic=ev.injected and ev.scan == 0)
        elif ev.kind == "raw_kbd":
            if ev.ours:
                return  # nossa própria repetição para o player: já aparece como REPLAY
            d = ev.device
            self.recent.append(RawRef(ev.t, d.name, ev.key, False))
            self.add_raw("RAW-KBD", ev.key, "down" if ev.down else "up", d.name, f"{ev.detail} | {d.chain}")
            self.raw_fallback(ev)
        elif ev.kind == "raw_hid":
            self.handle_hid(ev)
        elif ev.kind == "appcmd":
            self.add_raw("APPCMD", ev.key, "", "", "comando de app que nenhum programa tratou")

    def feed_key(self, key: str, down: bool, t: int, synthetic: bool) -> None:
        """Teclas sintetizadas pelo Windows a partir do Bluetooth (sem scan code) muitas vezes vêm só com o
        'apertou', sem o 'soltou'. Para elas, cada 'apertou' é um toque; o fone já interpretou o 'segurar'."""
        if synthetic:
            if down:
                self.engine.tap(key, t)
            return
        self.engine.feed(key, down, t)

    def raw_fallback(self, ev: InputEvent) -> None:
        """Se o gancho de teclado não viu a tecla (outro programa pegou antes, janela de administrador em foco...),
        o Raw Input ainda vê: usa ele para não perder o gesto e mostra quem estava em primeiro plano."""
        if ev.down:
            if ev.t - self.last_hook_down.get(ev.key, -100000) <= HOOK_MISS_MS:
                return  # o gancho viu: tudo certo
            self.raw_driven.add(ev.key)
            fg = foreground_app()
            self.add_raw("AVISO", ev.key, "", "", f"o gancho de teclado não recebeu esta tecla (gesto lido pelo Raw "
                                                  f"Input, sem poder bloquear o player). Em primeiro plano: {fg}")
            self.feed_key(ev.key, True, ev.t, synthetic=ev.injected)
        elif ev.key in self.raw_driven:
            self.raw_driven.discard(ev.key)
            self.feed_key(ev.key, False, ev.t, synthetic=ev.injected)

    def output_short_name(self) -> str:
        """'Fones de ouvido (M10)' -> 'M10'."""
        name = self.volume.device_name if self.volume else ""
        m = re.search(r"\(([^()]+)\)\s*$", name)
        return m.group(1).strip() if m else name

    def handle_hid(self, ev: InputEvent) -> None:
        d = ev.device
        consumer = d.usage_page == 0x0C
        for r in ev.reports:
            hexs = r.hex("-").upper()
            if not consumer:
                self.recent.append(RawRef(ev.t, d.name, "", True))
                self.add_raw("RAW-HID", "relatório", "", d.name, f"{hexs} | {d.hid} | {d.chain}")
                continue
            usage = (r[1] | (r[2] << 8)) if len(r) >= 3 else (r[1] if len(r) == 2 else -1)
            key = usage_to_key(usage) if usage > 0 else "(soltou)"
            self.recent.append(RawRef(ev.t, d.name, key if usage > 0 else "", True))
            extra = f"  usage 0x{usage:03X}" if usage >= 0 else ""
            self.add_raw("RAW-HID", key, "down" if usage > 0 else "up", d.name, f"bytes {hexs}{extra} | {d.hid} | {d.chain}")
            # usages sem tecla virtual (Play, Pause, FF, Voice Command...) não chegam ao gancho: alimenta o motor aqui
            if usage < 0:
                continue
            last = self.last_usage.get(ev.handle, 0)
            if usage == last:
                continue
            if last > 0 and last not in USAGES_WITH_VK:
                self.engine.feed(usage_to_key(last), False, ev.t)
            if usage > 0 and usage not in USAGES_WITH_VK:
                self.engine.feed(usage_to_key(usage), True, ev.t)
            self.last_usage[ev.handle] = usage

    # ------------------------------------------------------------------ volume absoluto (AVRCP)
    def _bind_volume(self) -> None:
        ok = self.volume.bind()
        self.vol_last = self.volume.level
        self.vol_muted = self.volume.muted
        self.vol_baseline = self.vol_last
        self.status["volume"] = f"{self.volume.device_name} {round(self.vol_last * 100)}%" if ok else "sem saída"
        self.add_raw("SISTEMA", "saída de áudio", "", self.volume.device_name,
                     "monitorando volume" if ok else "não foi possível monitorar")
        self.update_status()

    def poll_volume(self, now: int) -> None:
        if not self.volume:
            return
        try:
            v, muted = self.volume.level, self.volume.muted
        except Exception:  # noqa: BLE001
            return
        delta = v - self.vol_last
        mute_changed = muted != self.vol_muted
        if abs(delta) < 0.001 and not mute_changed:
            return
        self.vol_last, self.vol_muted = v, muted
        self.mexeu_em = now
        via_key = now - self.last_vol_key_at < 500
        self.status["volume"] = f"{self.volume.device_name} {round(v * 100)}%"
        self.update_status()
        what = ("mudo ligado" if muted else "mudo desligado") if mute_changed else ("subiu" if delta > 0 else "desceu")
        self.add_raw("VOLUME", what, f"{round(v * 100)}%", self.volume.device_name,
                     "causado por tecla de volume" if via_key else "sem tecla: fone (AVRCP volume absoluto) ou slider do Windows")
        if via_key:
            self.vol_baseline = v
            return
        key = None
        if abs(delta) >= 0.001:
            key = "VOLABS_UP" if delta > 0 else "VOLABS_DOWN"
            last_key, last_t = self.last_volabs
            if now - last_t < ECHO_MS and key != last_key:
                # ida e volta em menos de 150 ms não é gesto humano: é eco do fone sincronizando o volume
                self.add_raw("VOLUME", "eco ignorado", "", self.volume.device_name, "mudança de volta logo após a anterior")
                if not self.var_voltrig.get():
                    self.vol_baseline = v
                return
            if now - last_t < ECHO_MS:
                self.engine.extend(key, now, delta)  # 2ª notificação do mesmo toque
            else:
                self.engine.tap(key, now, delta)
            self.last_volabs = (key, now)
        elif mute_changed:
            key = "VOLABS_MUTE"
            self.engine.tap(key, now)
        if key:
            self.recent.append(RawRef(now, self.output_short_name(), key, True))
        if self.var_voltrig.get():
            self.volume.set_level(self.vol_baseline)
            if mute_changed:
                self.volume.set_mute(not muted)
            self.vol_last, self.vol_muted = self.vol_baseline, (not muted if mute_changed else muted)
        else:
            self.vol_baseline = v

    # ------------------------------------------------------------------ gestos -> ações
    def is_captured(self, key: str) -> bool:
        if key in MEDIA_KEYS:
            return self.var_media.get()
        if key in VOLUME_KEYS:
            return self.var_vol.get()
        if key.startswith("VOLABS"):
            return self.var_voltrig.get()
        return False

    def gesture_device(self, g: Gesture) -> str:
        best, best_score = None, -1
        for r in self.recent:
            if g.start - 300 <= r.t <= g.end + 300:
                score = (2 if r.key == g.key else 0) + (1 if r.is_hid else 0)
                if score >= best_score:
                    best, best_score = r, score
        if (best is None or best.device.startswith("(")) and self.volume and self.volume.is_headphone:
            # Teclas convertidas pelo Windows a partir do Bluetooth não dizem a origem:
            # atribui ao fone que está tocando o áudio agora.
            return self.output_short_name()
        return best.device if best else "(não identificado)"

    def on_gesture(self, g: Gesture) -> None:
        device = self.gesture_device(g)
        if self.pausado:
            self.write_log("GESTO", "", g.name, f"{g.taps} toque(s)", device, "app pausado: ignorado")
            return
        try:
            programa = foreground_app().exe
        except Exception:  # noqa: BLE001
            programa = ""
        rule = self.rules.find(g.name, device, programa)
        acoes = parse_actions(rule.action) if rule else []
        eh_ditado = bool(acoes) and acoes[0][0] == "ditado"
        if self.ditado.gravando and not eh_ditado:
            # Qualquer outro botão durante o ditado: para, não envia e lê o texto para conferir.
            self.ditado.parar_para_conferir()
            rule, done, pass_through = None, "ditado parado para conferir (não enviou)", False
        elif self.ditado.conferindo and not self.ditado.gravando and eh_ditado and not fala.lendo_resposta():
            fala.calar_aviso()  # se estiver lendo o texto para conferir, cala e envia
            done, pass_through = self.run_actions(rule, g, device)
        elif g.name == "PLAY_PAUSE.x1" and fala.esta_falando() and not (self.ditado.gravando and eh_ditado):
            # Enquanto o app lê: play pausa; play de novo continua de onde parou.
            pausou = fala.pausar_ou_continuar()
            rule, done, pass_through = None, "pausou a leitura" if pausou else "continuou a leitura", False
        elif (g.name in ("NEXT.x1", "PREV.x1") and self.ditado.parou_sozinho and not fala.esta_falando()
              and self._play_dita(device, programa)):
            # O Claude parou de ouvir sozinho e o texto ficou lá: lê para conferir (o play envia).
            self.ditado.parar_para_conferir()
            rule, done, pass_through = None, "lendo o texto para conferir (não enviou)", False
        elif g.name in ("NEXT.x1", "PREV.x1") and fala.esta_falando():
            # Próxima ou anterior encerram a leitura (aí o play já pode começar um comando novo).
            fala.parar()
            rule, done, pass_through = None, "encerrou a leitura da resposta", False
        elif (g.name == "PLAY_PAUSE.x1" and not self.ditado.gravando and fala.play_e_para_ouvir()
              and (eh_ditado or not fala.outro_som_tocando()) and fala.ouvir_proxima()):
            # Sinal amarelo com algo esperando: o play lê a próxima (para ditar, Ctrl+Alt+F).
            # Se há música ou vídeo em outro programa, o play continua sendo do player.
            rule, done, pass_through = None, "leu a resposta que esperava", False
        else:
            done, pass_through = self.run_actions(rule, g, device)
        captured = self.is_captured(g.key)
        if captured and pass_through:
            self.replay(g)
            done += "  → repassado ao player"
        elif not captured and not g.key.startswith(("VOLABS", "HID_")):
            done += "  (player também recebeu: sem captura)"
        if self.var_beep.get():
            winsound.MessageBeep(winsound.MB_ICONASTERISK)

        self.tv_gest.insert("", 0, values=(self.stamp(), g.name, device, done), tags=("mapped" if rule else "unmapped",))
        self._trim(self.tv_gest, 1000)
        self.write_log("GESTO", "", g.name, f"{g.taps} toque(s)", device, done)

        pkey = f"{device}|{g.name}"
        self.profile_count[pkey] = self.profile_count.get(pkey, 0) + 1
        values = (device, g.name, self.profile_count[pkey], datetime.now().strftime("%H:%M:%S"), rule.action if rule else "—")
        if pkey in self.profile:
            self.tv_prof.item(self.profile[pkey], values=values)
        else:
            self.profile[pkey] = self.tv_prof.insert("", "end", values=values)

    def run_actions(self, rule, g: Gesture, device: str) -> tuple[str, bool]:
        if rule is None:
            return "(sem mapeamento)", True
        done, pass_through = [], False
        for kind, arg in parse_actions(rule.action):
            try:
                if kind == "pass":
                    pass_through = True
                    done.append("pass")
                elif kind == "block":
                    done.append("block")
                elif kind == "beep":
                    winsound.MessageBeep(winsound.MB_OK)
                    done.append("beep")
                elif kind == "say":
                    self.voice.say(fill(arg, g, device))
                    done.append(f'say "{arg}"')
                elif kind == "run":
                    subprocess.Popen(fill(arg, g, device), shell=True, creationflags=subprocess.CREATE_NO_WINDOW)
                    done.append(f"run {arg}")
                elif kind == "hotkey":
                    send_hotkey(arg)
                    done.append(f"hotkey {arg}")
                elif kind == "post":
                    self.post(arg, g, device)
                    done.append("post " + arg.split("|")[0].strip())
                elif kind == "fala":
                    done.append(self.comando_fala(arg.strip().lower()))
                elif kind == "ditado":
                    opcao = arg.strip().lower()
                    if opcao == "cancelar":
                        self.ditado.cancelar()
                    else:
                        self.ditado.alternar(enviar=opcao != "sem enviar")
                    done.append(f"ditado {opcao or 'alternar'}")
                else:
                    done.append(f"ação desconhecida: {kind}")
            except Exception as ex:  # noqa: BLE001
                done.append(f"{kind} ERRO: {ex}")
        return ", ".join(done), pass_through

    def comando_fala(self, arg: str) -> str:
        """Ações 'fala: parar | repetir | ouvir | ligar | curta | esperar | desligar | mais rápido | mais devagar | trocar voz'."""
        if arg == "parar":
            fala.parar()
            return "parou a leitura"
        if arg == "repetir":
            return "repetindo a última resposta" if fala.repetir() else "nada para repetir"
        if arg in ("mais rápido", "mais rapido", "mais devagar"):
            v = fala.ajustar_velocidade(-0.1 if "devagar" in arg else 0.1)
            fala.parar()
            fala.anunciar(f"Velocidade {round(v * 100)} por cento.")
            return f"velocidade {v}"
        if arg in ("trocar voz", "próxima voz", "proxima voz"):
            import vozes
            nova = fala.proxima_voz()
            fala.parar()
            fala.anunciar(f"Agora quem fala é {vozes.nome_da_voz(nova)}.")
            return f"voz: {nova}"
        if arg == "ouvir":
            return "leu a próxima" if fala.ouvir_proxima() else "nada esperando"
        sinais = {"ligar": "verde", "completa": "verde", "curta": "verde", "esperar": "amarelo", "desligar": "vermelho"}
        if arg in sinais:
            if arg in ("completa", "curta"):
                fala.salvar_config(conteudo=arg)
            self.definir_sinal(sinais[arg])
            self.voice.say({"verde": "Vou só avisar quando terminar." if fala.config()["conteudo"] == "curta" else "Leitura das respostas ligada.",
                            "amarelo": "Vou esperar o seu play.", "vermelho": "Leitura das respostas desligada."}[sinais[arg]])
            return f"sinal: {sinais[arg]}"
        return f"fala: opção desconhecida '{arg}'"

    def replay(self, g: Gesture) -> None:
        vk = NAME_TO_VK.get(g.key)
        if vk:
            tap_key(vk, g.taps)
        elif g.key.startswith("VOLABS") and self.volume and g.vol_delta:
            self.vol_baseline = max(0.0, min(1.0, self.vol_baseline + g.vol_delta))
            self.volume.set_level(self.vol_baseline)
            self.vol_last = self.vol_baseline

    def post(self, arg: str, g: Gesture, device: str) -> None:
        url, _, body = (p.strip() for p in arg.partition("|"))
        data = fill(body or DEFAULT_BODY, g, device, as_json=True).encode("utf-8")

        def work() -> None:
            try:
                req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=10) as resp:
                    res = f"OK {resp.status} " + resp.read(150).decode("utf-8", "replace")
            except Exception as ex:  # noqa: BLE001
                res = f"ERRO {ex}"
            self.events.put(InputEvent("status", key="post", detail=f"{url} → {res}"))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ mapeamento / perfil
    def edit_mapping(self) -> None:
        self.ensure_map()
        subprocess.Popen(["notepad.exe", str(MAP_PATH)])

    def ensure_map(self) -> None:
        if not MAP_PATH.exists():
            MAP_PATH.write_text(DEFAULT_MAPPING, encoding="utf-8")

    def load_mapping(self, first: bool) -> None:
        try:
            self.ensure_map()
            self.rules = RuleSet.parse(MAP_PATH.read_text(encoding="utf-8-sig").splitlines())
            self.rules_mtime = MAP_PATH.stat().st_mtime
            msg = f"{len(self.rules.rules)} regra(s) carregada(s)"
            if self.rules.errors:
                msg += " | ERROS: " + "; ".join(self.rules.errors)
            self.add_raw("SISTEMA", "mapeamento", "", "", msg + ("" if first else " (arquivo alterado)"))
        except Exception as ex:  # noqa: BLE001
            self.add_raw("SISTEMA", "mapeamento", "", "", f"ERRO: {ex}")
        self.update_status()

    def export_profile(self) -> None:
        lines = [f"# Perfil gerado em {datetime.now():%d/%m/%Y %H:%M}",
                 "# Gestos que cada dispositivo produziu. Copie as linhas para o mapeamento.txt e complete a ação.", ""]
        by_dev: dict[str, list[tuple]] = {}
        for iid in self.tv_prof.get_children():
            vals = self.tv_prof.item(iid, "values")
            by_dev.setdefault(vals[0], []).append(vals)
        for dev, rows in by_dev.items():
            filt = dev.replace(" (Bluetooth AVRCP)", "").replace("Saída: ", "")
            lines.append(f"# ---- {dev}")
            for _, gesture, count, _, action in sorted(rows, key=lambda r: r[1]):
                lines.append(f"[{filt}] {gesture} = {'' if action == '—' else action}      # visto {count}x")
            lines.append("")
        path = LOG_DIR / f"perfil_{datetime.now():%Y%m%d_%H%M%S}.txt"
        path.write_text("\n".join(lines), encoding="utf-8-sig")
        subprocess.Popen(["notepad.exe", str(path)])

    # ------------------------------------------------------------------ utilidades
    @staticmethod
    def stamp() -> str:
        return datetime.now().strftime("%H:%M:%S.%f")[:-3]

    @staticmethod
    def _trim(tv: ttk.Treeview, maximum: int) -> None:
        children = tv.get_children()
        if len(children) > maximum:
            tv.delete(*children[maximum:])

    def add_raw(self, origin: str, key: str, state: str, device: str, details: str) -> None:
        self.tv_raw.insert("", 0, values=(self.stamp(), origin, key, state, device, details), tags=(origin,))
        self._trim(self.tv_raw, 2000)
        self.write_log("EVENTO", origin, key, state, device, details)

    def write_log(self, *cols: str) -> None:
        clean = [str(c or "").replace(";", ",").replace("\r", " ").replace("\n", " ") for c in cols]
        self.log.write(f"{datetime.now():%Y-%m-%d %H:%M:%S.%f}"[:-3] + ";" + ";".join(clean) + "\n")

    def update_status(self) -> None:
        capturing = self.var_media.get() or self.var_vol.get() or self.var_voltrig.get()
        mode = "CAPTURA (app tem prioridade)" if capturing else "OBSERVAÇÃO (player também recebe)"
        errs = f" ({len(self.rules.errors)} erro(s))" if self.rules.errors else ""
        self.status_var.set(f"Modo: {mode}   |   Gancho de teclado: {self.status['hook']}   |   Raw Input: "
                            f"{self.status['raw_input']}   |   Saída de áudio: {self.status['volume']}   |   "
                            f"Mapeamento: {len(self.rules.rules)} regra(s){errs}")

    def on_close(self) -> None:
        """O X da janela: esconde perto do relógio ou encerra, como a pessoa escolher."""
        escolha = fala.config().get("ao_fechar", "perguntar")
        if escolha == "bandeja":
            self.esconder()
        elif escolha == "encerrar":
            self.encerrar()
        else:
            self._perguntar_ao_fechar()

    def encerrar(self) -> None:
        """Para a escuta dos botões, o ditado, a leitura em curso e o ícone. O painel de mensagens segue recebendo respostas."""
        try:
            self.withdraw()
            if self.ditado.gravando:
                self.ditado.cancelar()
                fim = time.monotonic() + 2.0  # sem esperar, o microfone do Claude ficaria ligado
                while self.ditado.gravando and time.monotonic() < fim:
                    time.sleep(0.05)
            fala.parar()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.bandeja.remover()
        except Exception:  # noqa: BLE001
            pass
        self.input.stop()
        self.log.close()
        self.destroy()


TITULO_JANELA = "Headphone Bluetooth Control — botões do fone"
MUTEX_APP = "Local\\HeadphoneBluetoothControl.App"


def ja_esta_aberto() -> bool:
    """Uma cópia só: duas cópias fariam cada toque valer duas vezes. Se já há uma, traz a janela dela."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    main._mutex = k32.CreateMutexW(None, False, MUTEX_APP)  # fica aberto enquanto o app roda
    if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
        return False
    u32 = ctypes.windll.user32
    hwnd = u32.FindWindowW(None, TITULO_JANELA)
    if hwnd:
        u32.ShowWindow(hwnd, 5)  # SW_SHOW (pode estar escondida no ícone)
        u32.ShowWindow(hwnd, 9)  # SW_RESTORE
        u32.SetForegroundWindow(hwnd)
    return True


def main() -> int:
    if ja_esta_aberto():
        return 0
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass
    app = App()
    if "--capturar" in sys.argv:
        # Prioridade sobre o player desde o início (necessário para "apertar para falar").
        app.var_media.set(True)
        app.after(500, app._sync_capture)
    if "--minimizado" in sys.argv:
        app.after(800, app.esconder)  # abre com o Windows direto no ícone perto do relógio
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Ícone perto do relógio (bandeja do Windows) e atalhos de teclado globais, só com ctypes.

Roda numa thread própria, com a sua janela invisível e o seu laço de mensagens. Nada aqui mexe no Tkinter:
cada clique vira uma chamada colocada na fila `comandos`, que a janela do app executa.
"""
from __future__ import annotations

import ctypes
import os
import struct
import threading
from ctypes import wintypes as wt
from typing import Callable

PASTA = os.path.dirname(os.path.abspath(__file__))

u32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
WM_APP_ICONE = 0x8000 + 1
WM_HOTKEY, WM_DESTROY, WM_CLOSE, WM_NULL, WM_COMMAND = 0x0312, 0x0002, 0x0010, 0x0000, 0x0111
WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP = 0x0202, 0x0203, 0x0205
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
                ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wt.HICON)]


u32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
u32.DefWindowProcW.restype = LRESULT
u32.CreateWindowExW.restype = wt.HWND
u32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
u32.LoadImageW.restype = wt.HANDLE
u32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
u32.CreatePopupMenu.restype = wt.HMENU
u32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
u32.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.LPVOID]
u32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
u32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
k32.GetModuleHandleW.restype = wt.HMODULE


# --------------------------------------------------------------------------- desenho do ícone
CORES = {"verde": (0x7F, 0xD3, 0x5B), "amarelo": (0x40, 0xC9, 0xFF), "vermelho": (0x70, 0x7A, 0xFF),
         "pausado": (0x9A, 0x9A, 0x9A)}  # azul, verde, vermelho


def _desenhar(cor_de: str, tam: int = 32) -> bytes:
    """Fone de ouvido preto sobre um círculo com a cor do semáforo (cinza: pausado). Devolve um arquivo .ico."""
    fundo = CORES[cor_de]
    px = []
    c = (tam - 1) / 2
    for y in range(tam - 1, -1, -1):          # .ico guarda de baixo para cima
        for x in range(tam):
            dx, dy = x - c, y - c
            d = (dx * dx + dy * dy) ** 0.5
            cor, a = (0, 0, 0), 0
            if d <= c:
                cor, a = fundo, 255
                arco = 6.5 <= ((dx) ** 2 + (y - c - 1) ** 2) ** 0.5 <= 9.0 and y <= c + 1
                concha = (y >= c and y <= c + 8) and (5 <= abs(dx) <= 10)
                if arco or concha:
                    cor = (0x15, 0x16, 0x1A)
            px.append(bytes((*cor, a)))
    xor = b"".join(px)
    andm = b"\x00" * (((tam + 31) // 32) * 4 * tam)
    bih = struct.pack("<IiiHHIIiiII", 40, tam, tam * 2, 1, 32, 0, len(xor) + len(andm), 0, 0, 0, 0)
    img = bih + xor + andm
    return struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", tam, tam, 0, 0, 1, 32, len(img), 22) + img


def arquivo_do_icone(cor: str = "amarelo") -> str:
    os.makedirs(os.path.join(PASTA, ".fala"), exist_ok=True)
    caminho = os.path.join(PASTA, ".fala", f"icone-{cor}.ico")
    dados = _desenhar(cor)
    try:
        with open(caminho, "rb") as f:
            if f.read() == dados:
                return caminho
    except OSError:
        pass
    with open(caminho, "wb") as f:
        f.write(dados)
    return caminho


# --------------------------------------------------------------------------- bandeja
class Bandeja:
    """menu: lista de (texto, chamada, marcado: Callable[[], bool] | None); None = separador.
    atalhos: lista de (modificadores, tecla virtual, chamada)."""

    def __init__(self, dica: Callable[[], str], cor: Callable[[], str], ao_clicar: Callable[[], None],
                 menu: list, atalhos: list, executar: Callable[[Callable[[], None]], None]) -> None:
        self.dica, self.cor, self.ao_clicar = dica, cor, ao_clicar
        self.menu, self.atalhos, self.executar = menu, atalhos, executar
        self.hwnd = None
        self.atalhos_falharam: list[str] = []
        self._icones: dict[str, int] = {}
        self._pronto = threading.Event()
        threading.Thread(target=self._rodar, daemon=True, name="bandeja").start()
        self._pronto.wait(3)

    # chamado de qualquer thread
    def atualizar(self) -> None:
        if self.hwnd:
            u32.PostMessageW(self.hwnd, WM_APP_ICONE, 0, 0x7FFF)

    def remover(self) -> None:
        if self.hwnd:
            u32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    # ------------------------------------------------------------------
    def _nid(self) -> NOTIFYICONDATAW:
        n = NOTIFYICONDATAW()
        n.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        n.hWnd, n.uID = self.hwnd, 1
        n.uFlags = 0x1 | 0x2 | 0x4  # mensagem, ícone, dica
        n.uCallbackMessage = WM_APP_ICONE
        cor = self.cor()
        if cor not in self._icones:
            self._icones[cor] = u32.LoadImageW(None, arquivo_do_icone(cor), 1, 0, 0, 0x10 | 0x40)
        n.hIcon = self._icones[cor]
        n.szTip = self.dica()[:127]
        return n

    def _mostrar_menu(self) -> None:
        h = u32.CreatePopupMenu()
        for i, item in enumerate(self.menu, start=1):
            if item is None:
                u32.AppendMenuW(h, 0x800, 0, None)
                continue
            texto, _, marcado = item
            flags = 0x8 if (marcado and marcado()) else 0
            u32.AppendMenuW(h, flags, i, texto)
        pt = wt.POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        u32.SetForegroundWindow(self.hwnd)
        escolha = u32.TrackPopupMenu(h, 0x100 | 0x2, pt.x, pt.y, 0, self.hwnd, None)
        u32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        u32.DestroyMenu(h)
        if escolha:
            self.executar(self.menu[escolha - 1][1])

    def _proc(self, hwnd, msg, wparam, lparam):
        if msg == WM_APP_ICONE:
            evento = lparam & 0xFFFF
            if lparam == 0x7FFF:
                shell32.Shell_NotifyIconW(1, ctypes.byref(self._nid()))
            elif evento in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                self.executar(self.ao_clicar)
            elif evento == WM_RBUTTONUP:
                self._mostrar_menu()
            return 0
        if msg == WM_HOTKEY:
            if 0 <= wparam < len(self.atalhos):
                self.executar(self.atalhos[wparam][2])
            return 0
        if msg == WM_CLOSE:
            shell32.Shell_NotifyIconW(2, ctypes.byref(self._nid()))
            u32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            u32.PostQuitMessage(0)
            return 0
        return u32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _rodar(self) -> None:
        self._wndproc = WNDPROC(self._proc)  # guardar a referência, senão o Python apaga
        inst = k32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc, wc.hInstance, wc.lpszClassName = self._wndproc, inst, "HBC_Bandeja"
        u32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = u32.CreateWindowExW(0, "HBC_Bandeja", "HBC_Bandeja", 0, 0, 0, 0, 0, None, None, inst, None)
        shell32.Shell_NotifyIconW(0, ctypes.byref(self._nid()))
        for i, (mods, vk, _) in enumerate(self.atalhos):
            if not u32.RegisterHotKey(self.hwnd, i, mods | MOD_NOREPEAT, vk):
                self.atalhos_falharam.append(f"{mods}+{vk}")
        self._pronto.set()
        msg = wt.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))

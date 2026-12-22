"""Janelinha do Tkinter que fica por cima de tudo sem roubar o foco: o ditado e a digitação continuam onde estavam.

O Tk ativa a janela ao criá-la, mesmo com WS_EX_NOACTIVATE. Por isso, durante a criação, um gancho desta própria
thread recusa a ativação; depois, a janela responde ao Windows que cliques nela não devem ativá-la.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt

LR = ctypes.c_ssize_t
u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
shcore = ctypes.WinDLL("shcore")
dwm = ctypes.WinDLL("dwmapi")


def _sig(f, r, *a) -> None:
    f.restype, f.argtypes = r, a


_sig(u32.GetAncestor, wt.HWND, wt.HWND, wt.UINT)
_sig(u32.GetWindowLongPtrW, LR, wt.HWND, ctypes.c_int)
_sig(u32.SetWindowLongPtrW, LR, wt.HWND, ctypes.c_int, LR)
_sig(u32.SetWindowPos, wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT)
_sig(u32.CallWindowProcW, LR, LR, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
_sig(u32.SetWindowsHookExW, wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.HINSTANCE, wt.DWORD)
_sig(u32.CallNextHookEx, LR, wt.HANDLE, ctypes.c_int, wt.WPARAM, wt.LPARAM)
_sig(u32.UnhookWindowsHookEx, wt.BOOL, wt.HANDLE)
_sig(u32.SetProcessDpiAwarenessContext, wt.BOOL, ctypes.c_void_p)
_sig(u32.SetWindowTextW, wt.BOOL, wt.HWND, wt.LPCWSTR)
_sig(u32.MonitorFromPoint, wt.HMONITOR, wt.POINT, wt.DWORD)
_sig(u32.ShowWindow, wt.BOOL, wt.HWND, ctypes.c_int)
_sig(u32.GetForegroundWindow, wt.HWND)
_sig(u32.SetForegroundWindow, wt.BOOL, wt.HWND)
_sig(u32.GetWindowThreadProcessId, wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD))
_sig(u32.GetWindowRect, wt.BOOL, wt.HWND, ctypes.POINTER(wt.RECT))
_sig(u32.GetAsyncKeyState, ctypes.c_short, ctypes.c_int)
_sig(dwm.DwmSetWindowAttribute, ctypes.c_long, wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD)
_sig(shcore.GetDpiForMonitor, ctypes.c_long, wt.HMONITOR, ctypes.c_int, ctypes.POINTER(wt.UINT), ctypes.POINTER(wt.UINT))


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


_sig(u32.GetMonitorInfoW, wt.BOOL, wt.HMONITOR, ctypes.POINTER(_MONITORINFO))


def nitidez_por_monitor() -> None:
    """Chamar antes de criar o Tk."""
    u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))


def area_util(x: int = 0, y: int = 0) -> tuple[int, int, int, int, float]:
    """(esquerda, topo, direita, baixo, escala) do monitor onde está o ponto; (0, 0) é o monitor principal."""
    m = u32.MonitorFromPoint(wt.POINT(int(x), int(y)), 2)
    info = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
    u32.GetMonitorInfoW(m, ctypes.byref(info))
    dx, dy = wt.UINT(96), wt.UINT(96)
    shcore.GetDpiForMonitor(m, 0, ctypes.byref(dx), ctypes.byref(dy))
    r = info.rcWork
    return r.left, r.top, r.right, r.bottom, dx.value / 96


def janela_da_frente() -> int | None:
    return u32.GetForegroundWindow()


def devolver_foco(antes: int | None) -> None:
    """Ao abrir a primeira janela de um programa, o Windows tira o foco de quem estava na frente, mesmo que a
    nova janela o recuse: o teclado ficaria sem dono. Só devolve se ninguém mais assumiu o foco nesse meio tempo."""
    agora = u32.GetForegroundWindow()
    pid = wt.DWORD(0)
    if agora:
        u32.GetWindowThreadProcessId(agora, ctypes.byref(pid))
    if antes and (not agora or pid.value == k32.GetCurrentProcessId()):
        u32.SetForegroundWindow(antes)


def botao_do_mouse_apertado() -> bool:
    return bool((u32.GetAsyncKeyState(1) | u32.GetAsyncKeyState(2)) & 0x8000)


def tela_cheia() -> bool:
    """Jogo em tela cheia ou apresentação: a janelinha sai da frente."""
    q = ctypes.c_int(0)
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(q))
    return q.value in (3, 4)


_HOOKPROC = ctypes.WINFUNCTYPE(LR, ctypes.c_int, wt.WPARAM, wt.LPARAM)
_WNDPROC = ctypes.WINFUNCTYPE(LR, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class _WINDOWPOS(ctypes.Structure):
    _fields_ = [("hwnd", wt.HWND), ("depois", wt.HWND), ("x", ctypes.c_int), ("y", ctypes.c_int),
                ("cx", ctypes.c_int), ("cy", ctypes.c_int), ("flags", wt.UINT)]


class SemFoco:
    """Envolve um Toplevel recém-criado (e já escondido com withdraw)."""

    def __init__(self, criar) -> None:
        """criar() deve devolver o Toplevel, já com withdraw() e overrideredirect(True)."""
        def recusar(codigo, wp, lp):
            if codigo == 5:  # HCBT_ACTIVATE
                return 1
            return u32.CallNextHookEx(None, codigo, wp, lp)
        antes = janela_da_frente()
        proc = _HOOKPROC(recusar)
        gancho = u32.SetWindowsHookExW(5, ctypes.cast(proc, ctypes.c_void_p), None, k32.GetCurrentThreadId())
        try:
            self.janela = criar()
            self.janela.update_idletasks()
            self.hwnd = u32.GetAncestor(self.janela.winfo_id(), 2)
            # por cima de tudo | fora do Alt+Tab | não ativa
            u32.SetWindowLongPtrW(self.hwnd, -20, u32.GetWindowLongPtrW(self.hwnd, -20) | 0x08000088)
            antigo = u32.GetWindowLongPtrW(self.hwnd, -4)

            def tratar(h, msg, wp, lp):
                if msg == 0x0021:      # WM_MOUSEACTIVATE
                    return 3           # MA_NOACTIVATE
                if msg == 0x0046:      # WM_WINDOWPOSCHANGING
                    ctypes.cast(lp, ctypes.POINTER(_WINDOWPOS)).contents.flags |= 0x10  # SWP_NOACTIVATE
                return u32.CallWindowProcW(antigo, h, msg, wp, lp)
            self._proc = _WNDPROC(tratar)  # guardar a referência, senão o Python apaga
            u32.SetWindowLongPtrW(self.hwnd, -4, ctypes.cast(self._proc, ctypes.c_void_p).value)
            cantos = ctypes.c_int(2)  # cantos arredondados do Windows 11
            dwm.DwmSetWindowAttribute(self.hwnd, 33, ctypes.byref(cantos), 4)
            self.janela.deiconify()     # a primeira exibição é a que costuma roubar o foco: fica sob o gancho
            self.janela.update_idletasks()
            u32.ShowWindow(self.hwnd, 0)
        finally:
            u32.UnhookWindowsHookEx(gancho)
            devolver_foco(antes)
        self.visivel = False

    def mostrar(self, x: int, y: int, larg: int, alt: int) -> None:
        # HWND_TOPMOST, SWP_NOACTIVATE | SWP_SHOWWINDOW
        u32.SetWindowPos(self.hwnd, wt.HWND(-1), int(x), int(y), int(larg), int(alt), 0x10 | 0x40)
        self.visivel = True

    def esconder(self) -> None:
        u32.ShowWindow(self.hwnd, 0)
        self.visivel = False

    def nome(self, texto: str) -> None:
        """O que o leitor de tela lê."""
        u32.SetWindowTextW(self.hwnd, texto)

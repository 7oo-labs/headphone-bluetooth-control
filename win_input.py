"""Adaptador Windows do Headphone Bluetooth Control.

- Gancho de teclado de baixo nível (WH_KEYBOARD_LL): vê as teclas de mídia ANTES do player e pode bloqueá-las.
- Raw Input: diz QUAL dispositivo (fone) mandou o comando.
- Shell hook: comandos de app (APPCOMMAND) que nenhum programa tratou.
- Core Audio: volume do endpoint padrão (fones com 'volume absoluto' AVRCP não geram tecla).
- Saída: injeção de teclas/atalhos e voz (SAPI).

Tudo roda numa thread própria com seu laço de mensagens; os eventos vão para uma queue.Queue.
"""
from __future__ import annotations

import ctypes
import functools
import queue
import threading
from ctypes import wintypes as wt
from dataclasses import dataclass, field

from core import now_ms

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
cfgmgr32 = ctypes.WinDLL("cfgmgr32")

LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_INPUT = 0x00FF
WM_QUIT = 0x0012
RID_INPUT = 0x10000003
RIDI_DEVICENAME = 0x20000007
RIDI_DEVICEINFO = 0x2000000B
RIDEV_INPUTSINK = 0x100
MARKER = 0x48505242  # marca os eventos que nós mesmos injetamos ("HPRB")


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wt.USHORT), ("usUsage", wt.USHORT), ("dwFlags", wt.DWORD), ("hwndTarget", wt.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", wt.DWORD), ("dwSize", wt.DWORD), ("hDevice", wt.HANDLE), ("wParam", wt.WPARAM)]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON), ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH),
                ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR)]


def _sig(fn, res, *args):
    fn.restype = res
    fn.argtypes = list(args)
    return fn


_sig(user32.SetWindowsHookExW, wt.HHOOK, ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD)
_sig(user32.UnhookWindowsHookEx, wt.BOOL, wt.HHOOK)
_sig(user32.CallNextHookEx, LRESULT, wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM)
_sig(user32.DefWindowProcW, LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
_sig(user32.RegisterClassW, wt.ATOM, ctypes.POINTER(WNDCLASSW))
_sig(user32.CreateWindowExW, wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)
_sig(user32.DestroyWindow, wt.BOOL, wt.HWND)
_sig(user32.GetMessageW, wt.BOOL, ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT)
_sig(user32.TranslateMessage, wt.BOOL, ctypes.POINTER(wt.MSG))
_sig(user32.DispatchMessageW, LRESULT, ctypes.POINTER(wt.MSG))
_sig(user32.PostThreadMessageW, wt.BOOL, wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)
_sig(user32.RegisterRawInputDevices, wt.BOOL, ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT)
_sig(user32.GetRawInputData, wt.UINT, wt.HANDLE, wt.UINT, wt.LPVOID, ctypes.POINTER(wt.UINT), wt.UINT)
_sig(user32.GetRawInputDeviceInfoW, wt.UINT, wt.HANDLE, wt.UINT, wt.LPVOID, ctypes.POINTER(wt.UINT))
_sig(user32.RegisterShellHookWindow, wt.BOOL, wt.HWND)
_sig(user32.DeregisterShellHookWindow, wt.BOOL, wt.HWND)
_sig(user32.RegisterWindowMessageW, wt.UINT, wt.LPCWSTR)
_sig(user32.keybd_event, None, wt.BYTE, wt.BYTE, wt.DWORD, ULONG_PTR)
_sig(kernel32.GetModuleHandleW, wt.HMODULE, wt.LPCWSTR)
_sig(kernel32.GetCurrentThreadId, wt.DWORD)
_sig(cfgmgr32.CM_Locate_DevNodeW, wt.DWORD, ctypes.POINTER(wt.DWORD), wt.LPCWSTR, wt.ULONG)
_sig(cfgmgr32.CM_Get_Parent, wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD, wt.ULONG)
_sig(cfgmgr32.CM_Get_DevNode_Registry_PropertyW, wt.DWORD, wt.DWORD, wt.ULONG, ctypes.POINTER(wt.ULONG),
     wt.LPVOID, ctypes.POINTER(wt.ULONG), wt.ULONG)

# --------------------------------------------------------------------------- nomes

VK_NAMES = {
    0xA6: "BROWSER_BACK", 0xA7: "BROWSER_FORWARD", 0xA8: "BROWSER_REFRESH", 0xA9: "BROWSER_STOP",
    0xAA: "BROWSER_SEARCH", 0xAB: "BROWSER_FAVORITES", 0xAC: "BROWSER_HOME",
    0xAD: "MUTE", 0xAE: "VOL_DOWN", 0xAF: "VOL_UP",
    0xB0: "NEXT", 0xB1: "PREV", 0xB2: "STOP", 0xB3: "PLAY_PAUSE",
    0xB4: "LAUNCH_MAIL", 0xB5: "LAUNCH_MEDIA", 0xB6: "LAUNCH_APP1", 0xB7: "LAUNCH_APP2", 0xFA: "PLAY",
}
NAME_TO_VK = {v: k for k, v in VK_NAMES.items()}
MEDIA_KEYS = {"PLAY_PAUSE", "NEXT", "PREV", "STOP", "PLAY"}
VOLUME_KEYS = {"VOL_UP", "VOL_DOWN", "MUTE"}

# HID Consumer page (0x0C). As que têm tecla virtual equivalente já são vistas pelo gancho de teclado.
USAGE_TO_KEY = {
    0xCD: "PLAY_PAUSE", 0xB5: "NEXT", 0xB6: "PREV", 0xB7: "STOP", 0xE9: "VOL_UP", 0xEA: "VOL_DOWN", 0xE2: "MUTE",
    0xB0: "HID_PLAY", 0xB1: "HID_PAUSE", 0xB2: "HID_RECORD", 0xB3: "HID_FAST_FORWARD", 0xB4: "HID_REWIND",
    0xB8: "HID_EJECT", 0xCF: "HID_VOICE_COMMAND", 0x221: "HID_AC_SEARCH", 0x223: "HID_AC_HOME",
    0x224: "HID_AC_BACK", 0x30: "HID_POWER", 0x40: "HID_MENU",
}
USAGES_WITH_VK = {0xCD, 0xB5, 0xB6, 0xB7, 0xE9, 0xEA, 0xE2}


def usage_to_key(u: int) -> str:
    return USAGE_TO_KEY.get(u, f"HID_0x{u:03X}")


APPCOMMANDS = {
    8: "VOLUME_MUTE", 9: "VOLUME_DOWN", 10: "VOLUME_UP", 11: "MEDIA_NEXTTRACK", 12: "MEDIA_PREVIOUSTRACK",
    13: "MEDIA_STOP", 14: "MEDIA_PLAY_PAUSE", 24: "MICROPHONE_VOLUME_MUTE", 43: "DICTATE_OR_COMMAND_CONTROL_TOGGLE",
    44: "MIC_ON_OFF_TOGGLE", 46: "MEDIA_PLAY", 47: "MEDIA_PAUSE", 48: "MEDIA_RECORD", 49: "MEDIA_FAST_FORWARD",
    50: "MEDIA_REWIND",
}

# --------------------------------------------------------------------------- dispositivos


@dataclass
class DeviceInfo:
    name: str
    path: str = ""
    chain: str = ""
    hid: str = ""
    usage_page: int = 0


_device_cache: dict[int, DeviceInfo] = {}


def _raw_device_name(h: int) -> str:
    size = wt.UINT(0)
    user32.GetRawInputDeviceInfoW(h, RIDI_DEVICENAME, None, ctypes.byref(size))
    if not size.value:
        return ""
    buf = ctypes.create_unicode_buffer(size.value + 2)
    user32.GetRawInputDeviceInfoW(h, RIDI_DEVICENAME, buf, ctypes.byref(size))
    return buf.value


def _raw_device_hid(h: int) -> tuple[str, int]:
    buf = (ctypes.c_byte * 32)()
    ctypes.c_uint32.from_buffer(buf).value = 32
    size = wt.UINT(32)
    if user32.GetRawInputDeviceInfoW(h, RIDI_DEVICEINFO, buf, ctypes.byref(size)) in (0, 0xFFFFFFFF):
        return "", 0
    raw = bytes(buf)
    if int.from_bytes(raw[4:8], "little") != 2:  # RIM_TYPEHID
        return "", 0
    vid, pid = int.from_bytes(raw[8:12], "little"), int.from_bytes(raw[12:16], "little")
    page, usage = int.from_bytes(raw[20:22], "little"), int.from_bytes(raw[22:24], "little")
    return f"VID {vid:04X} PID {pid:04X} page 0x{page:02X} usage 0x{usage:02X}", page


def _devprop(inst: int, prop: int) -> str | None:
    buf = ctypes.create_unicode_buffer(512)
    ln = wt.ULONG(ctypes.sizeof(buf))
    if cfgmgr32.CM_Get_DevNode_Registry_PropertyW(inst, prop, 0, None, buf, ctypes.byref(ln), 0) == 0:
        return buf.value
    return None


def _devnode_chain(instance_id: str) -> list[str]:
    """Sobe na árvore de dispositivos (HID -> AVRCP -> Bluetooth ...) coletando os nomes."""
    names: list[str] = []
    inst = wt.DWORD()
    if not instance_id or cfgmgr32.CM_Locate_DevNodeW(ctypes.byref(inst), instance_id, 0) != 0:
        return names
    for _ in range(6):
        n = _devprop(inst.value, 0x0D) or _devprop(inst.value, 0x01)  # FRIENDLYNAME / DEVICEDESC
        if n and n not in names:
            names.append(n)
        parent = wt.DWORD()
        if cfgmgr32.CM_Get_Parent(ctypes.byref(parent), inst.value, 0) != 0:
            break
        inst = parent
    return names


def _clean(n: str) -> str:
    for suf in ("Transporte de Avrcp", "AVRCP Transport", "Avrcp Transport"):
        i = n.lower().find(suf.lower())
        if i > 0:
            return n[:i].strip() + " (Bluetooth AVRCP)"
    return n


def _pick_name(chain: list[str], path: str) -> str:
    for n in chain:
        low = n.lower()
        if any(k in low for k in ("avrcp", "hands-free", "headset", "fone")):
            return _clean(n)
    generic = ("hid", "entrada", "input", "consumer", "compat", "teclado", "keyboard", "usb", "enumera", "root", "raiz")
    for n in chain:
        if not any(g in n.lower() for g in generic):
            return _clean(n)
    return chain[0] if chain else path


def device_info(h: int) -> DeviceInfo:
    d = _device_cache.get(h)
    if d:
        return d
    if not h:
        d = DeviceInfo("(sem dispositivo / injetado)")
    else:
        try:
            path = _raw_device_name(h)
            inst = path[4:] if path.startswith("\\\\?\\") else path
            cut = inst.rfind("#{")
            if cut > 0:
                inst = inst[:cut]
            chain = _devnode_chain(inst.replace("#", "\\"))
            hid, page = _raw_device_hid(h)
            d = DeviceInfo(_pick_name(chain, path), path, " < ".join(chain), hid, page)
        except Exception as ex:  # noqa: BLE001
            d = DeviceInfo(f"(erro: {ex})")
    _device_cache[h] = d
    return d


# --------------------------------------------------------------------------- thread de entrada


@dataclass
class InputEvent:
    kind: str                      # hook | raw_kbd | raw_hid | appcmd | status
    t: int = field(default_factory=now_ms)
    key: str = ""
    down: bool = False
    ours: bool = False
    suppressed: bool = False
    injected: bool = False         # tecla gerada por software (ex.: o Windows convertendo o comando Bluetooth)
    scan: int = 0
    detail: str = ""
    device: DeviceInfo | None = None
    handle: int = 0
    reports: list[bytes] = field(default_factory=list)


class WinInput:
    def __init__(self, events: "queue.Queue[InputEvent]"):
        self.q = events
        self.capture_media = False
        self.capture_volume = False
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._ready = threading.Event()
        self._hook_cb = HOOKPROC(self._hook)
        self._wndproc_cb = WNDPROC(self._wndproc)
        self._shell_msg = 0

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="win-input", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def stop(self) -> None:
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)

    def _status(self, key: str, detail: str) -> None:
        self.q.put(InputEvent("status", key=key, detail=detail))

    def _run(self) -> None:
        self._tid = kernel32.GetCurrentThreadId()
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc_cb
        wc.hInstance = hinst
        wc.lpszClassName = "HeadphoneControlInput"
        user32.RegisterClassW(ctypes.byref(wc))
        # janela oculta (não 'message-only', para o shell hook funcionar)
        hwnd = user32.CreateWindowExW(0, "HeadphoneControlInput", "HeadphoneControlInput", 0, 0, 0, 0, 0,
                                      None, None, hinst, None)

        devs = (RAWINPUTDEVICE * 4)(
            RAWINPUTDEVICE(0x0C, 0x01, RIDEV_INPUTSINK, hwnd),  # Consumer Control (mídia)
            RAWINPUTDEVICE(0x01, 0x06, RIDEV_INPUTSINK, hwnd),  # Teclado
            RAWINPUTDEVICE(0x0B, 0x05, RIDEV_INPUTSINK, hwnd),  # Telefonia: headset
            RAWINPUTDEVICE(0x0B, 0x01, RIDEV_INPUTSINK, hwnd),  # Telefonia: telefone
        )
        ok = user32.RegisterRawInputDevices(devs, 4, ctypes.sizeof(RAWINPUTDEVICE))
        self._status("raw_input", "OK" if ok else f"FALHOU ({ctypes.get_last_error()})")

        self._shell_msg = user32.RegisterWindowMessageW("SHELLHOOK")
        user32.RegisterShellHookWindow(hwnd)

        hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_cb, hinst, 0)
        self._status("hook", "OK" if hook else f"FALHOU ({ctypes.get_last_error()})")
        self._ready.set()

        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        if hook:
            user32.UnhookWindowsHookEx(hook)
        user32.DeregisterShellHookWindow(hwnd)
        user32.DestroyWindow(hwnd)

    # Precisa ser rápido: o Windows remove ganchos que demoram.
    def _hook(self, n_code: int, w_param: int, l_param: int) -> int:
        try:
            if n_code >= 0:
                k = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                name = VK_NAMES.get(k.vkCode)
                if name:
                    ours = k.dwExtraInfo == MARKER
                    suppress = not ours and ((name in MEDIA_KEYS and self.capture_media) or
                                             (name in VOLUME_KEYS and self.capture_volume))
                    detail = f"scan=0x{k.scanCode:02X} flags=0x{k.flags:02X}"
                    if k.flags & 0x10 and not ours:
                        detail += " injetado-por-software"
                    self.q.put(InputEvent("hook", key=name, down=w_param in (WM_KEYDOWN, WM_SYSKEYDOWN),
                                          ours=ours, suppressed=suppress, injected=bool(k.flags & 0x10),
                                          scan=k.scanCode, detail=detail))
                    if suppress:
                        return 1
        except Exception:  # noqa: BLE001
            pass
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _wndproc(self, hwnd: int, msg: int, w_param: int, l_param: int) -> int:
        try:
            if msg == WM_INPUT:
                self._raw_input(l_param)
            elif self._shell_msg and msg == self._shell_msg and w_param == 12:  # HSHELL_APPCOMMAND
                cmd = (l_param >> 16) & 0x0FFF
                self.q.put(InputEvent("appcmd", key=APPCOMMANDS.get(cmd, f"APPCOMMAND_{cmd}")))
        except Exception as ex:  # noqa: BLE001
            self._status("erro", f"{type(ex).__name__}: {ex}")
        return user32.DefWindowProcW(hwnd, msg, w_param, l_param)

    def _raw_input(self, h_raw: int) -> None:
        hdr = ctypes.sizeof(RAWINPUTHEADER)
        size = wt.UINT(0)
        user32.GetRawInputData(h_raw, RID_INPUT, None, ctypes.byref(size), hdr)
        if not size.value:
            return
        buf = ctypes.create_string_buffer(size.value)
        if user32.GetRawInputData(h_raw, RID_INPUT, buf, ctypes.byref(size), hdr) != size.value:
            return
        header = RAWINPUTHEADER.from_buffer_copy(buf.raw[:hdr])
        body = buf.raw[hdr:]
        h_dev = header.hDevice or 0
        t = now_ms()
        if header.dwType == 1:  # teclado
            make = int.from_bytes(body[0:2], "little")
            flags = int.from_bytes(body[2:4], "little")
            vk = int.from_bytes(body[6:8], "little")
            extra = int.from_bytes(body[12:16], "little")
            name = VK_NAMES.get(vk)
            if name:
                self.q.put(InputEvent("raw_kbd", t=t, key=name, down=not (flags & 1), device=device_info(h_dev),
                                      handle=h_dev, ours=extra == MARKER, injected=not h_dev, scan=make,
                                      detail=f"make=0x{make:02X}"))
        elif header.dwType == 2:  # HID (consumer control / telefonia)
            sz = int.from_bytes(body[0:4], "little")
            count = int.from_bytes(body[4:8], "little")
            data = body[8:8 + sz * count]
            reports = [data[i * sz:(i + 1) * sz] for i in range(count)]
            self.q.put(InputEvent("raw_hid", t=t, device=device_info(h_dev), handle=h_dev, reports=reports))


# --------------------------------------------------------------------------- programa em primeiro plano

advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
_sig(user32.GetForegroundWindow, wt.HWND)
_sig(user32.GetWindowThreadProcessId, wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD))
_sig(user32.GetWindowTextW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
_sig(kernel32.OpenProcess, wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
_sig(kernel32.QueryFullProcessImageNameW, wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
_sig(kernel32.CloseHandle, wt.BOOL, wt.HANDLE)
_sig(advapi32.OpenProcessToken, wt.BOOL, wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE))
_sig(advapi32.GetTokenInformation, wt.BOOL, wt.HANDLE, ctypes.c_int, wt.LPVOID, wt.DWORD, ctypes.POINTER(wt.DWORD))


@dataclass
class ForegroundApp:
    exe: str            # ex.: chrome.exe  ("?" se o Windows não deixar ler)
    title: str
    elevated: bool      # rodando como administrador: o gancho de teclado não recebe teclas nesse caso

    def __str__(self) -> str:
        admin = " — COMO ADMINISTRADOR" if self.elevated else ""
        return f"{self.exe} «{self.title[:60]}»{admin}"


def foreground_app() -> ForegroundApp:
    hwnd = user32.GetForegroundWindow()
    title = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, title, 256)
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe, elevated = "?", False
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if h:
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wt.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                exe = buf.value.rsplit("\\", 1)[-1]
            tok = wt.HANDLE()
            if advapi32.OpenProcessToken(h, 0x0008, ctypes.byref(tok)):  # TOKEN_QUERY
                val, ret = wt.DWORD(), wt.DWORD()
                if advapi32.GetTokenInformation(tok, 20, ctypes.byref(val), 4, ctypes.byref(ret)):  # TokenElevation
                    elevated = bool(val.value)
                kernel32.CloseHandle(tok)
            elif ctypes.get_last_error() == 5:  # acesso negado ao token: quase sempre é processo elevado
                elevated = True
        finally:
            kernel32.CloseHandle(h)
    return ForegroundApp(exe, title.value, elevated)


# --------------------------------------------------------------------------- saída: teclas e voz

def press_key(vk: int, down: bool) -> None:
    extended = 0xA6 <= vk <= 0xB7 or 0x21 <= vk <= 0x2E or vk in (0x5B, 0x5C)
    user32.keybd_event(vk, 0, (1 if extended else 0) | (0 if down else 2), MARKER)


def tap_key(vk: int, times: int = 1) -> None:
    for _ in range(max(1, times)):
        press_key(vk, True)
        press_key(vk, False)


_KEYS = {
    "ctrl": 0xA2, "control": 0xA2, "shift": 0xA0, "alt": 0xA4, "win": 0x5B, "space": 0x20, "enter": 0x0D,
    "tab": 0x09, "esc": 0x1B, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23,
    "pgup": 0x21, "pgdn": 0x22, "del": 0x2E, "delete": 0x2E, "backspace": 0x08, "printscreen": 0x2C,
    "playpause": 0xB3, "next": 0xB0, "prev": 0xB1, "stop": 0xB2, "volup": 0xAF, "voldown": 0xAE, "mute": 0xAD,
}


def _parse_key(p: str) -> int:
    if p in _KEYS:
        return _KEYS[p]
    if len(p) == 1 and p.isalnum():
        return ord(p.upper())
    if p.startswith("f") and p[1:].isdigit() and 1 <= int(p[1:]) <= 24:
        return 0x70 + int(p[1:]) - 1
    if p.startswith("0x"):
        return int(p, 16)
    raise ValueError(f"tecla desconhecida: {p}")


def send_hotkey(spec: str) -> None:
    vks = [_parse_key(p.strip()) for p in spec.lower().split("+") if p.strip()]
    for vk in vks:
        press_key(vk, True)
    for vk in reversed(vks):
        press_key(vk, False)


class Voice:
    """SAPI (voz do Windows). Deve ser usada na thread da interface (COM STA)."""

    def __init__(self) -> None:
        self._sp = None

    def say(self, text: str) -> None:
        if self._sp is None:
            import comtypes.client
            self._sp = comtypes.client.CreateObject("SAPI.SpVoice")
        self._sp.Speak(text, 3)  # assíncrono + interrompe a fala anterior


# --------------------------------------------------------------------------- Core Audio (volume)

@functools.lru_cache(maxsize=1)  # criar estas classes de novo a cada consulta vazava ~100 KB por vez
def _audio_interfaces():
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", wt.DWORD)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", wt.USHORT), ("r1", wt.USHORT), ("r2", wt.USHORT), ("r3", wt.USHORT),
                    ("p1", ctypes.c_void_p), ("p2", ctypes.c_void_p)]

    class IPropertyStore(IUnknown):
        _iid_ = GUID("{886d8eeb-8cf2-4446-8d02-cdba1dbdcf99}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetCount", (["out"], ctypes.POINTER(wt.DWORD), "c")),
            COMMETHOD([], HRESULT, "GetAt", (["in"], wt.DWORD, "i"), (["out"], ctypes.POINTER(PROPERTYKEY), "k")),
            COMMETHOD([], HRESULT, "GetValue", (["in"], ctypes.POINTER(PROPERTYKEY), "k"),
                      (["out"], ctypes.POINTER(PROPVARIANT), "v")),
        ]

    class IAudioEndpointVolume(IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = [
            COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], ctypes.c_void_p, "p")),
            COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], ctypes.c_void_p, "p")),
            COMMETHOD([], HRESULT, "GetChannelCount", (["out"], ctypes.POINTER(wt.UINT), "n")),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], ctypes.c_float, "db"), (["in"], ctypes.POINTER(GUID), "ctx")),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], ctypes.c_float, "v"), (["in"], ctypes.POINTER(GUID), "ctx")),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], ctypes.POINTER(ctypes.c_float), "db")),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], ctypes.POINTER(ctypes.c_float), "v")),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], wt.UINT, "c"), (["in"], ctypes.c_float, "db"), (["in"], ctypes.POINTER(GUID), "ctx")),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], wt.UINT, "c"), (["in"], ctypes.c_float, "v"), (["in"], ctypes.POINTER(GUID), "ctx")),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], wt.UINT, "c"), (["out"], ctypes.POINTER(ctypes.c_float), "db")),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], wt.UINT, "c"), (["out"], ctypes.POINTER(ctypes.c_float), "v")),
            COMMETHOD([], HRESULT, "SetMute", (["in"], wt.BOOL, "m"), (["in"], ctypes.POINTER(GUID), "ctx")),
            COMMETHOD([], HRESULT, "GetMute", (["out"], ctypes.POINTER(wt.BOOL), "m")),
        ]

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Activate", (["in"], ctypes.POINTER(GUID), "iid"), (["in"], wt.DWORD, "ctx"),
                      (["in"], ctypes.c_void_p, "p"), (["out"], ctypes.POINTER(ctypes.POINTER(IUnknown)), "obj")),
            COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], wt.DWORD, "a"),
                      (["out"], ctypes.POINTER(ctypes.POINTER(IPropertyStore)), "ps")),
            COMMETHOD([], HRESULT, "GetId", (["out"], ctypes.POINTER(wt.LPWSTR), "id")),
            COMMETHOD([], HRESULT, "GetState", (["out"], ctypes.POINTER(wt.DWORD), "s")),
        ]

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [
            COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], wt.DWORD, "f"), (["in"], wt.DWORD, "m"),
                      (["out"], ctypes.POINTER(ctypes.c_void_p), "d")),
            COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], wt.DWORD, "f"), (["in"], wt.DWORD, "r"),
                      (["out"], ctypes.POINTER(ctypes.POINTER(IMMDevice)), "d")),
        ]

    return PROPERTYKEY, IAudioEndpointVolume, IMMDeviceEnumerator


class VolumeMonitor:
    """Lê o volume da saída de áudio padrão (consulta periódica, na thread da interface)."""

    def __init__(self) -> None:
        import comtypes
        from comtypes import GUID
        self._PK, self._IVol, IEnum = _audio_interfaces()
        self._enum = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), IEnum,
                                               comtypes.CLSCTX_INPROC_SERVER)
        self._vol = None
        self.device_id: str | None = None
        self.device_name = "?"
        self.form_factor = -1

    @property
    def is_headphone(self) -> bool:
        return self.form_factor in (3, 5)  # Headphones, Headset

    def default_id(self) -> str | None:
        try:
            return self._enum.GetDefaultAudioEndpoint(0, 1).GetId()
        except Exception:  # noqa: BLE001
            return None

    def bind(self) -> bool:
        from comtypes import GUID
        try:
            dev = self._enum.GetDefaultAudioEndpoint(0, 1)
        except Exception:  # noqa: BLE001
            self._vol, self.device_id, self.device_name = None, None, "(sem saída de áudio)"
            return False
        self.device_id = dev.GetId()
        self.device_name, self.form_factor = "?", -1
        try:
            ps = dev.OpenPropertyStore(0)
            pv = ps.GetValue(ctypes.byref(self._PK(GUID("{a45c254e-df1c-4efd-8020-67d146a850e0}"), 14)))
            self.device_name = ctypes.wstring_at(pv.p1) if pv.vt == 31 and pv.p1 else "?"
            # PKEY_AudioEndpoint_FormFactor: 1 alto-falante, 3 fone de ouvido, 5 headset, 9 TV/monitor...
            pv = ps.GetValue(ctypes.byref(self._PK(GUID("{1da5d803-d492-4edd-8c23-e0c0ffee7f0e}"), 0)))
            if pv.vt == 19:  # VT_UI4
                self.form_factor = (pv.p1 or 0) & 0xFFFFFFFF
        except Exception:  # noqa: BLE001
            pass
        unk = dev.Activate(ctypes.byref(self._IVol._iid_), 23, None)
        self._vol = unk.QueryInterface(self._IVol)
        return True

    @property
    def level(self) -> float:
        return float(self._vol.GetMasterVolumeLevelScalar()) if self._vol else 0.0

    @property
    def muted(self) -> bool:
        return bool(self._vol.GetMute()) if self._vol else False

    def set_level(self, v: float) -> None:
        if self._vol:
            self._vol.SetMasterVolumeLevelScalar(max(0.0, min(1.0, v)), None)

    def set_mute(self, m: bool) -> None:
        if self._vol:
            self._vol.SetMute(int(m), None)


def fone_conectado() -> bool:
    """A saída de áudio padrão é um fone/headset (com fio ou Bluetooth)?"""
    try:
        import comtypes
        comtypes.CoInitialize()
        v = VolumeMonitor()
        v.bind()
        return v.is_headphone
    except Exception:  # noqa: BLE001
        return True  # na dúvida, não cala

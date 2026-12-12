// HeadsetProbe - POC de captura e mapeamento dos botões de fones (Bluetooth / P2) no Windows.
// Compila com o csc do .NET Framework 4.x que já vem no Windows (ver build.ps1). C# 5, sem dependências.
//
// Camadas:
//   1. Entrada (específica do Windows): gancho de teclado de baixo nível (prioridade/bloqueio),
//      Raw Input (identifica QUAL dispositivo mandou), Core Audio (volume absoluto AVRCP), Shell hook (APPCOMMAND).
//   2. GestureEngine (portável): transforma down/up com horário em gestos x1, x2, x3, hold, x1+hold...
//   3. RuleSet (portável): mapeamento.txt -> ações.
//   4. Ações: say, run, hotkey, post (webhook p/ agentes de IA), beep, pass, block.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Media;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace HeadsetProbe
{
    static class Program
    {
        [STAThread]
        static int Main(string[] args)
        {
            if (args.Length > 0 && args[0] == "--selftest") return SelfTest.Run();
            try { Native.SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new MainForm());
            return 0;
        }
        public static string BaseDir { get { return AppDomain.CurrentDomain.BaseDirectory; } }
    }

    static class Clock
    {
        static readonly Stopwatch sw = Stopwatch.StartNew();
        public static long Now { get { return sw.ElapsedMilliseconds; } }
    }

    // ------------------------------------------------------------------ nomes de teclas / usages HID
    static class KeyMap
    {
        static readonly Dictionary<uint, string> names = new Dictionary<uint, string> {
            {0xA6,"BROWSER_BACK"},{0xA7,"BROWSER_FORWARD"},{0xA8,"BROWSER_REFRESH"},{0xA9,"BROWSER_STOP"},
            {0xAA,"BROWSER_SEARCH"},{0xAB,"BROWSER_FAVORITES"},{0xAC,"BROWSER_HOME"},
            {0xAD,"MUTE"},{0xAE,"VOL_DOWN"},{0xAF,"VOL_UP"},
            {0xB0,"NEXT"},{0xB1,"PREV"},{0xB2,"STOP"},{0xB3,"PLAY_PAUSE"},
            {0xB4,"LAUNCH_MAIL"},{0xB5,"LAUNCH_MEDIA"},{0xB6,"LAUNCH_APP1"},{0xB7,"LAUNCH_APP2"},
            {0xFA,"PLAY"},
        };
        public static readonly HashSet<string> Media = new HashSet<string> { "PLAY_PAUSE", "NEXT", "PREV", "STOP", "PLAY" };
        public static readonly HashSet<string> Volume = new HashSet<string> { "VOL_UP", "VOL_DOWN", "MUTE" };

        public static bool TryName(uint vk, out string name) { return names.TryGetValue(vk, out name); }
        public static uint VkOf(string name)
        {
            foreach (var kv in names) if (kv.Value == name) return kv.Key;
            return 0;
        }

        // HID Consumer page (0x0C). As que têm tecla virtual equivalente são tratadas pelo gancho de teclado.
        static readonly Dictionary<int, string> usageToKey = new Dictionary<int, string> {
            {0xCD,"PLAY_PAUSE"},{0xB5,"NEXT"},{0xB6,"PREV"},{0xB7,"STOP"},{0xE9,"VOL_UP"},{0xEA,"VOL_DOWN"},{0xE2,"MUTE"},
            {0xB0,"HID_PLAY"},{0xB1,"HID_PAUSE"},{0xB2,"HID_RECORD"},{0xB3,"HID_FAST_FORWARD"},{0xB4,"HID_REWIND"},
            {0xB8,"HID_EJECT"},{0xCF,"HID_VOICE_COMMAND"},{0x221,"HID_AC_SEARCH"},{0x223,"HID_AC_HOME"},
            {0x224,"HID_AC_BACK"},{0x30,"HID_POWER"},{0x40,"HID_MENU"},
        };
        public static readonly HashSet<int> UsagesWithVk = new HashSet<int> { 0xCD, 0xB5, 0xB6, 0xB7, 0xE9, 0xEA, 0xE2 };
        public static string UsageToKey(int u)
        {
            string n;
            return usageToKey.TryGetValue(u, out n) ? n : ("HID_0x" + u.ToString("X3"));
        }

        static readonly Dictionary<int, string> appCmds = new Dictionary<int, string> {
            {8,"VOLUME_MUTE"},{9,"VOLUME_DOWN"},{10,"VOLUME_UP"},{11,"MEDIA_NEXTTRACK"},{12,"MEDIA_PREVIOUSTRACK"},
            {13,"MEDIA_STOP"},{14,"MEDIA_PLAY_PAUSE"},{24,"MICROPHONE_VOLUME_MUTE"},{43,"DICTATE_OR_COMMAND_CONTROL_TOGGLE"},
            {44,"MIC_ON_OFF_TOGGLE"},{46,"MEDIA_PLAY"},{47,"MEDIA_PAUSE"},{48,"MEDIA_RECORD"},{49,"MEDIA_FAST_FORWARD"},{50,"MEDIA_REWIND"},
        };
        public static string AppCmdName(int c)
        {
            string n;
            return appCmds.TryGetValue(c, out n) ? n : ("APPCOMMAND_" + c);
        }
    }

    // ------------------------------------------------------------------ Win32
    static class Native
    {
        public const int WH_KEYBOARD_LL = 13;
        public const int WM_INPUT = 0x00FF;
        public const uint RID_INPUT = 0x10000003;
        public const uint RIDI_DEVICENAME = 0x20000007;
        public const uint RIDI_DEVICEINFO = 0x2000000b;

        public delegate IntPtr LowLevelKeyboardProc(int nCode, IntPtr wParam, IntPtr lParam);

        [StructLayout(LayoutKind.Sequential)]
        public struct KBDLLHOOKSTRUCT { public uint vkCode, scanCode, flags, time; public UIntPtr dwExtraInfo; }

        [StructLayout(LayoutKind.Sequential)]
        public struct RAWINPUTDEVICE { public ushort usUsagePage, usUsage; public uint dwFlags; public IntPtr hwndTarget; }

        [DllImport("user32.dll", SetLastError = true)] public static extern IntPtr SetWindowsHookEx(int idHook, LowLevelKeyboardProc fn, IntPtr hMod, uint threadId);
        [DllImport("user32.dll")] public static extern bool UnhookWindowsHookEx(IntPtr h);
        [DllImport("user32.dll")] public static extern IntPtr CallNextHookEx(IntPtr h, int n, IntPtr w, IntPtr l);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr GetModuleHandle(string name);
        [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
        [DllImport("user32.dll", SetLastError = true)] public static extern bool RegisterRawInputDevices(RAWINPUTDEVICE[] devs, uint num, uint size);
        [DllImport("user32.dll")] public static extern uint GetRawInputData(IntPtr hRaw, uint cmd, IntPtr data, ref uint size, uint headerSize);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern uint GetRawInputDeviceInfo(IntPtr hDev, uint cmd, StringBuilder data, ref uint size);
        [DllImport("user32.dll", EntryPoint = "GetRawInputDeviceInfoW")] static extern uint GetRawInputDeviceInfoPtr(IntPtr hDev, uint cmd, IntPtr data, ref uint size);
        [DllImport("user32.dll")] public static extern bool RegisterShellHookWindow(IntPtr h);
        [DllImport("user32.dll")] public static extern bool DeregisterShellHookWindow(IntPtr h);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern uint RegisterWindowMessage(string s);
        [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();

        [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)] static extern int CM_Locate_DevNodeW(out uint inst, string id, int flags);
        [DllImport("cfgmgr32.dll")] static extern int CM_Get_Parent(out uint parent, uint inst, int flags);
        [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)] static extern int CM_Get_DevNode_Registry_PropertyW(uint inst, int prop, IntPtr type, StringBuilder buf, ref int len, int flags);

        public static string RawDeviceName(IntPtr h)
        {
            uint size = 0;
            GetRawInputDeviceInfo(h, RIDI_DEVICENAME, null, ref size);
            if (size == 0) return "";
            var sb = new StringBuilder((int)size + 2);
            GetRawInputDeviceInfo(h, RIDI_DEVICENAME, sb, ref size);
            return sb.ToString();
        }

        // Retorna (tipo, vid, pid, usagePage, usage) do dispositivo raw input.
        public static int[] RawDeviceInfo(IntPtr h)
        {
            uint size = 32;
            IntPtr buf = Marshal.AllocHGlobal(32);
            try
            {
                Marshal.WriteInt32(buf, 0, 32);
                if (GetRawInputDeviceInfoPtr(h, RIDI_DEVICEINFO, buf, ref size) == unchecked((uint)-1)) return null;
                int type = Marshal.ReadInt32(buf, 4);
                if (type != 2) return new[] { type, 0, 0, 0, 0 };
                return new[] { type, Marshal.ReadInt32(buf, 8), Marshal.ReadInt32(buf, 12),
                               (ushort)Marshal.ReadInt16(buf, 20), (ushort)Marshal.ReadInt16(buf, 22) };
            }
            finally { Marshal.FreeHGlobal(buf); }
        }

        static string DevProp(uint inst, int prop)
        {
            int len = 1024;
            var sb = new StringBuilder(512);
            return CM_Get_DevNode_Registry_PropertyW(inst, prop, IntPtr.Zero, sb, ref len, 0) == 0 ? sb.ToString() : null;
        }

        // Sobe na árvore de dispositivos (HID -> AVRCP -> Bluetooth ...) coletando os nomes.
        public static List<string> DevNodeChain(string instanceId)
        {
            var list = new List<string>();
            uint inst;
            if (string.IsNullOrEmpty(instanceId) || CM_Locate_DevNodeW(out inst, instanceId, 0) != 0) return list;
            for (int i = 0; i < 6; i++)
            {
                string n = DevProp(inst, 0x0D) ?? DevProp(inst, 0x01); // FRIENDLYNAME ?? DEVICEDESC
                if (!string.IsNullOrEmpty(n) && !list.Contains(n)) list.Add(n);
                uint p;
                if (CM_Get_Parent(out p, inst, 0) != 0) break;
                inst = p;
            }
            return list;
        }
    }

    static class Input
    {
        public const ulong Marker = 0x48505242; // marca eventos gerados por nós ("HPRB")

        public static void Key(uint vk, bool down)
        {
            uint flags = (IsExtended(vk) ? 1u : 0u) | (down ? 0u : 2u);
            Native.keybd_event((byte)vk, 0, flags, new UIntPtr(Marker));
        }

        static bool IsExtended(uint vk)
        {
            return (vk >= 0xA6 && vk <= 0xB7) || (vk >= 0x21 && vk <= 0x2E) || vk == 0x5B || vk == 0x5C;
        }

        public static void Hotkey(string spec)
        {
            var vks = spec.ToLowerInvariant().Split('+').Select(s => s.Trim()).Where(s => s.Length > 0).Select(ParseKey).ToList();
            foreach (var vk in vks) Key(vk, true);
            for (int i = vks.Count - 1; i >= 0; i--) Key(vks[i], false);
        }

        static uint ParseKey(string p)
        {
            switch (p)
            {
                case "ctrl": case "control": return 0xA2;
                case "shift": return 0xA0;
                case "alt": return 0xA4;
                case "win": return 0x5B;
                case "space": return 0x20;
                case "enter": return 0x0D;
                case "tab": return 0x09;
                case "esc": return 0x1B;
                case "up": return 0x26;
                case "down": return 0x28;
                case "left": return 0x25;
                case "right": return 0x27;
                case "home": return 0x24;
                case "end": return 0x23;
                case "pgup": return 0x21;
                case "pgdn": return 0x22;
                case "del": case "delete": return 0x2E;
                case "backspace": return 0x08;
                case "printscreen": return 0x2C;
                case "playpause": return 0xB3;
                case "next": return 0xB0;
                case "prev": return 0xB1;
                case "stop": return 0xB2;
                case "volup": return 0xAF;
                case "voldown": return 0xAE;
                case "mute": return 0xAD;
            }
            if (p.Length == 1 && char.IsLetterOrDigit(p[0])) return (uint)char.ToUpperInvariant(p[0]);
            int fn;
            if (p.StartsWith("f") && int.TryParse(p.Substring(1), out fn) && fn >= 1 && fn <= 24) return (uint)(0x70 + fn - 1);
            if (p.StartsWith("0x")) return Convert.ToUInt32(p.Substring(2), 16);
            throw new ArgumentException("tecla desconhecida: " + p);
        }
    }

    // ------------------------------------------------------------------ motor de gestos (portável)
    class Gesture
    {
        public string Key;
        public string Kind;   // x1, x2, x3..., hold, x1+hold...
        public int Taps;      // quantos acionamentos no total (hold conta 1)
        public long Start, End;
        public float VolDelta;
        public string Name { get { return Key + "." + Kind; } }
    }

    class GestureEngine
    {
        public int TapWindowMs = 400;
        public int HoldMs = 700;
        public event Action<Gesture> GestureDetected;

        class State { public bool Down, HoldFired; public long DownAt, FirstAt, LastUpAt; public int Taps; public float VolDelta; }
        readonly Dictionary<string, State> states = new Dictionary<string, State>();

        State Get(string key)
        {
            State s;
            if (!states.TryGetValue(key, out s)) { s = new State(); states[key] = s; }
            return s;
        }

        public void Feed(string key, bool down, long t)
        {
            var s = Get(key);
            if (down)
            {
                if (s.Down) return; // auto-repeat enquanto segura
                s.Down = true;
                s.DownAt = t;
                if (s.Taps == 0) s.FirstAt = t;
            }
            else
            {
                if (!s.Down && s.Taps == 0) s.FirstAt = t; // "up" sem "down" visto: conta como toque
                s.Down = false;
                if (s.HoldFired) { s.HoldFired = false; s.Taps = 0; s.VolDelta = 0; return; }
                s.Taps++;
                s.LastUpAt = t;
            }
        }

        public void Tap(string key, long t, float volDelta)
        {
            Feed(key, true, t);
            Get(key).VolDelta += volDelta;
            Feed(key, false, t);
        }

        public void Tick(long now)
        {
            foreach (var kv in states.ToList())
            {
                var s = kv.Value;
                if (s.Down && !s.HoldFired && now - s.DownAt >= HoldMs)
                {
                    s.HoldFired = true;
                    Emit(kv.Key, s.Taps == 0 ? "hold" : ("x" + s.Taps + "+hold"), s.Taps + 1, s.FirstAt, now, s.VolDelta);
                    s.Taps = 0; s.VolDelta = 0;
                }
                else if (s.Down && now - s.DownAt > 8000)
                {
                    s.Down = false; s.HoldFired = false; s.Taps = 0; s.VolDelta = 0; // "up" perdido
                }
                else if (!s.Down && s.Taps > 0 && now - s.LastUpAt >= TapWindowMs)
                {
                    Emit(kv.Key, "x" + s.Taps, s.Taps, s.FirstAt, s.LastUpAt, s.VolDelta);
                    s.Taps = 0; s.VolDelta = 0;
                }
            }
        }

        void Emit(string key, string kind, int taps, long start, long end, float vol)
        {
            var h = GestureDetected;
            if (h != null) h(new Gesture { Key = key, Kind = kind, Taps = taps, Start = start, End = end, VolDelta = vol });
        }
    }

    // ------------------------------------------------------------------ mapeamento (portável)
    class Rule { public string Device; public string Gesture; public string Action; public int Line; }

    class RuleSet
    {
        public List<Rule> Rules = new List<Rule>();
        public List<string> Errors = new List<string>();

        public static RuleSet Parse(IEnumerable<string> lines)
        {
            var rs = new RuleSet();
            int n = 0;
            foreach (var raw in lines)
            {
                n++;
                string l = raw.Trim();
                if (l.Length == 0 || l.StartsWith("#")) continue;
                string device = null;
                if (l.StartsWith("["))
                {
                    int e = l.IndexOf(']');
                    if (e < 0) { rs.Errors.Add("linha " + n + ": falta ]"); continue; }
                    device = l.Substring(1, e - 1).Trim();
                    l = l.Substring(e + 1).Trim();
                }
                int eq = l.IndexOf('=');
                if (eq <= 0) { rs.Errors.Add("linha " + n + ": falta ="); continue; }
                rs.Rules.Add(new Rule { Device = device, Gesture = l.Substring(0, eq).Trim(), Action = l.Substring(eq + 1).Trim(), Line = n });
            }
            return rs;
        }

        // Regra específica do fone tem prioridade sobre a genérica.
        public Rule Find(string gesture, string device)
        {
            Rule generic = null;
            foreach (var r in Rules)
            {
                if (!string.Equals(r.Gesture, gesture, StringComparison.OrdinalIgnoreCase)) continue;
                if (r.Device == null) { if (generic == null) generic = r; }
                else if (device != null && device.IndexOf(r.Device, StringComparison.OrdinalIgnoreCase) >= 0) return r;
            }
            return generic;
        }

        public const string DefaultText =
@"# ============================================================================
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
#
#  AÇÕES:
#     pass                 deixa o comando seguir para o player (só faz diferença no modo captura)
#     block                engole o comando
#     beep                 bip do Windows
#     say: texto           fala em voz alta (confirma que o gesto foi lido)
#     run: comando         executa um comando (cmd /c), ex.: run: start https://claude.ai
#     hotkey: win+h        envia um atalho (ctrl, shift, alt, win, a-z, 0-9, f1-f24, space, enter...)
#     post: URL | {json}   HTTP POST (webhook p/ agente de IA). Variáveis: {gesture} {key} {taps} {device} {time}
#                          sem json, envia {""gesture"":...,""device"":...} automaticamente
#
#  Sem regra para o gesto: no modo captura o comando é repassado ao player (igual a 'pass').
# ----------------------------------------------------------------------------

PLAY_PAUSE.x1   = pass
PLAY_PAUSE.x2   = say: toque duplo
PLAY_PAUSE.x3   = say: toque triplo
PLAY_PAUSE.hold = say: segurou
NEXT.x1         = pass && say: próxima
PREV.x1         = pass && say: anterior

# Exemplos (tire o # para ativar):
# PLAY_PAUSE.hold = hotkey: win+h                         # abre o ditado por voz do Windows
# PLAY_PAUSE.x3   = run: start https://claude.ai
# PLAY_PAUSE.x2   = post: http://localhost:8787/gesto      # avisa um agente local
# [A9 Pro] NEXT.x1 = say: A9 pediu a próxima
# VOLABS_UP.x2    = say: volume duas vezes
";
    }

    // ------------------------------------------------------------------ Core Audio (volume do endpoint padrão)
    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorCo { }

    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDeviceEnumerator
    {
        [PreserveSig] int EnumAudioEndpoints(int dataFlow, int stateMask, out IntPtr devices);
        [PreserveSig] int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice endpoint);
    }

    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDevice
    {
        [PreserveSig] int Activate(ref Guid iid, int clsCtx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object iface);
        [PreserveSig] int OpenPropertyStore(int access, out IPropertyStore props);
        [PreserveSig] int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
        [PreserveSig] int GetState(out int state);
    }

    [StructLayout(LayoutKind.Sequential)] struct PROPERTYKEY { public Guid fmtid; public int pid; }
    [StructLayout(LayoutKind.Sequential)] struct PROPVARIANT { public ushort vt, r1, r2, r3; public IntPtr p1, p2; }

    [ComImport, Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore
    {
        [PreserveSig] int GetCount(out int c);
        [PreserveSig] int GetAt(int i, out PROPERTYKEY k);
        [PreserveSig] int GetValue(ref PROPERTYKEY k, out PROPVARIANT v);
    }

    [ComImport, Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioEndpointVolume
    {
        [PreserveSig] int RegisterControlChangeNotify(IAudioEndpointVolumeCallback cb);
        [PreserveSig] int UnregisterControlChangeNotify(IAudioEndpointVolumeCallback cb);
        [PreserveSig] int GetChannelCount(out int n);
        [PreserveSig] int SetMasterVolumeLevel(float db, ref Guid ctx);
        [PreserveSig] int SetMasterVolumeLevelScalar(float v, ref Guid ctx);
        [PreserveSig] int GetMasterVolumeLevel(out float db);
        [PreserveSig] int GetMasterVolumeLevelScalar(out float v);
        [PreserveSig] int SetChannelVolumeLevel(int ch, float db, ref Guid ctx);
        [PreserveSig] int SetChannelVolumeLevelScalar(int ch, float v, ref Guid ctx);
        [PreserveSig] int GetChannelVolumeLevel(int ch, out float db);
        [PreserveSig] int GetChannelVolumeLevelScalar(int ch, out float v);
        [PreserveSig] int SetMute([MarshalAs(UnmanagedType.Bool)] bool mute, ref Guid ctx);
        [PreserveSig] int GetMute([MarshalAs(UnmanagedType.Bool)] out bool mute);
    }

    [ComImport, Guid("657804FA-D6AD-4496-8A60-352752AF4F89"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioEndpointVolumeCallback { [PreserveSig] int OnNotify(IntPtr data); }

    [StructLayout(LayoutKind.Sequential)] struct AUDIO_VOLUME_NOTIFICATION_DATA { public Guid ctx; public int muted; public float master; public int channels; }

    class VolumeWatcher : IAudioEndpointVolumeCallback
    {
        [DllImport("ole32.dll")] static extern int PropVariantClear(ref PROPVARIANT pv);

        readonly IMMDeviceEnumerator enumr;
        IAudioEndpointVolume vol;
        public string DeviceId, DeviceName = "?";
        public Guid Ctx = Guid.NewGuid();
        public event Action<Guid, float, bool> Changed; // chamado numa thread do COM

        public VolumeWatcher() { enumr = (IMMDeviceEnumerator)(new MMDeviceEnumeratorCo()); }

        public string CurrentDefaultId()
        {
            IMMDevice d;
            if (enumr.GetDefaultAudioEndpoint(0, 1, out d) != 0 || d == null) return null;
            string id;
            d.GetId(out id);
            return id;
        }

        public bool Bind()
        {
            Unbind();
            IMMDevice d;
            if (enumr.GetDefaultAudioEndpoint(0, 1, out d) != 0 || d == null) { DeviceId = null; DeviceName = "(sem saída de áudio)"; return false; }
            d.GetId(out DeviceId);
            DeviceName = ReadName(d);
            Guid iid = typeof(IAudioEndpointVolume).GUID;
            object o;
            if (d.Activate(ref iid, 23, IntPtr.Zero, out o) != 0) return false;
            vol = (IAudioEndpointVolume)o;
            vol.RegisterControlChangeNotify(this);
            return true;
        }

        public void Unbind()
        {
            if (vol != null) { try { vol.UnregisterControlChangeNotify(this); } catch { } vol = null; }
        }

        public float Level { get { float v = 0; if (vol != null) vol.GetMasterVolumeLevelScalar(out v); return v; } }
        public bool Muted { get { bool m = false; if (vol != null) vol.GetMute(out m); return m; } }
        public void SetLevel(float v) { if (vol != null) vol.SetMasterVolumeLevelScalar(Math.Max(0f, Math.Min(1f, v)), ref Ctx); }
        public void SetMute(bool m) { if (vol != null) vol.SetMute(m, ref Ctx); }

        public int OnNotify(IntPtr data)
        {
            var d = (AUDIO_VOLUME_NOTIFICATION_DATA)Marshal.PtrToStructure(data, typeof(AUDIO_VOLUME_NOTIFICATION_DATA));
            var h = Changed;
            if (h != null) h(d.ctx, d.master, d.muted != 0);
            return 0;
        }

        static string ReadName(IMMDevice d)
        {
            try
            {
                IPropertyStore ps;
                if (d.OpenPropertyStore(0, out ps) != 0 || ps == null) return "?";
                var k = new PROPERTYKEY { fmtid = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0"), pid = 14 };
                PROPVARIANT v;
                if (ps.GetValue(ref k, out v) != 0) return "?";
                string s = v.vt == 31 ? Marshal.PtrToStringUni(v.p1) : "?";
                PropVariantClear(ref v);
                return s;
            }
            catch { return "?"; }
        }
    }

    // ------------------------------------------------------------------ dispositivos
    class DeviceInfo { public string Path, Name, Chain, Hid; public bool IsHid; }

    static class DeviceResolver
    {
        static readonly Dictionary<IntPtr, DeviceInfo> cache = new Dictionary<IntPtr, DeviceInfo>();

        public static DeviceInfo Get(IntPtr h)
        {
            DeviceInfo d;
            if (cache.TryGetValue(h, out d)) return d;
            d = new DeviceInfo { Path = "", Chain = "", Hid = "" };
            if (h == IntPtr.Zero) d.Name = "(sem dispositivo / injetado)";
            else
            {
                try
                {
                    d.Path = Native.RawDeviceName(h);
                    var chain = Native.DevNodeChain(PathToInstanceId(d.Path));
                    d.Chain = string.Join(" < ", chain);
                    d.Name = PickName(chain, d.Path);
                    var info = Native.RawDeviceInfo(h);
                    if (info != null && info[0] == 2)
                    {
                        d.IsHid = true;
                        d.Hid = string.Format("VID {0:X4} PID {1:X4} page 0x{2:X2} usage 0x{3:X2}", info[1], info[2], info[3], info[4]);
                    }
                }
                catch (Exception ex) { d.Name = "(erro: " + ex.Message + ")"; }
            }
            cache[h] = d;
            return d;
        }

        static string PathToInstanceId(string p)
        {
            if (string.IsNullOrEmpty(p)) return "";
            string s = p;
            if (s.StartsWith(@"\\?\")) s = s.Substring(4);
            int i = s.LastIndexOf("#{");
            if (i > 0) s = s.Substring(0, i);
            return s.Replace('#', '\\');
        }

        static string PickName(List<string> chain, string path)
        {
            foreach (var n in chain)
            {
                string l = n.ToLowerInvariant();
                if (l.Contains("avrcp") || l.Contains("hands-free") || l.Contains("headset") || l.Contains("fone")) return Clean(n);
            }
            string[] generic = { "hid", "entrada", "input", "consumer", "compat", "teclado", "keyboard", "usb", "enumera", "root", "raiz" };
            foreach (var n in chain)
            {
                string l = n.ToLowerInvariant();
                if (!generic.Any(g => l.Contains(g))) return Clean(n);
            }
            return chain.Count > 0 ? chain[0] : path;
        }

        static string Clean(string n)
        {
            foreach (var suf in new[] { "Transporte de Avrcp", "AVRCP Transport", "Avrcp Transport" })
            {
                int i = n.IndexOf(suf, StringComparison.OrdinalIgnoreCase);
                if (i > 0) return n.Substring(0, i).Trim() + " (Bluetooth AVRCP)";
            }
            return n;
        }
    }

    class RawRef { public long T; public string Device, Key; public bool IsHid; }

    class DBListView : ListView
    {
        public DBListView() { DoubleBuffered = true; View = View.Details; FullRowSelect = true; HideSelection = false; GridLines = true; }
    }

    // ------------------------------------------------------------------ janela principal
    class MainForm : Form
    {
        IntPtr hookId = IntPtr.Zero;
        Native.LowLevelKeyboardProc hookProc;
        uint shellMsg;
        readonly GestureEngine engine = new GestureEngine();
        RuleSet rules = new RuleSet();
        DateTime rulesStamp;
        VolumeWatcher volume;
        StreamWriter log;
        string logPath;
        object voice;
        readonly string mapPath, logDir;
        readonly List<RawRef> recentRaw = new List<RawRef>();
        readonly Dictionary<IntPtr, int> lastUsage = new Dictionary<IntPtr, int>();
        readonly Dictionary<string, ListViewItem> profile = new Dictionary<string, ListViewItem>();
        long lastVolKeyAt = -100000, lastSlowTick;
        float volBaseline, volLast;
        bool volLastMuted;
        volatile bool captureMedia, captureVolume;
        string hookStatus = "?", rawStatus = "?", volStatus = "?";
        readonly float scale;

        CheckBox chkMedia, chkVol, chkVolTrigger, chkBeep;
        NumericUpDown numTap, numHold;
        DBListView lvRaw, lvGest, lvProf;
        SplitContainer splitMain, splitBottom;
        ToolStripStatusLabel status;
        System.Windows.Forms.Timer timer;

        int S(int px) { return (int)(px * scale); }

        public MainForm()
        {
            using (var g = Graphics.FromHwnd(IntPtr.Zero)) scale = g.DpiX / 96f;
            Text = "Headset Probe — POC de captura dos botões do fone";
            Font = new Font("Segoe UI", 9f);
            Size = new Size(S(1280), S(820));
            StartPosition = FormStartPosition.CenterScreen;
            mapPath = Path.Combine(Program.BaseDir, "mapeamento.txt");
            logDir = Path.Combine(Program.BaseDir, "logs");
            BuildUi();
        }

        // ---------------- UI
        void BuildUi()
        {
            var tips = new ToolTip { AutoPopDelay = 20000 };
            var top = new FlowLayoutPanel { Dock = DockStyle.Top, AutoSize = true, Padding = new Padding(S(6)), WrapContents = true };

            chkMedia = new CheckBox { Text = "Capturar mídia (play/pause, próxima, anterior)", AutoSize = true };
            tips.SetToolTip(chkMedia, "O app passa a ter prioridade: o player NÃO recebe o comando.\nO que não estiver mapeado (ou estiver como 'pass') é repassado ao player depois que o gesto é identificado.");
            chkMedia.CheckedChanged += (s, e) => { captureMedia = chkMedia.Checked; UpdateStatus(); };

            chkVol = new CheckBox { Text = "Capturar teclas de volume", AutoSize = true };
            tips.SetToolTip(chkVol, "Bloqueia VOL_UP / VOL_DOWN / MUTE quando chegam como tecla.\nAtenção: vale também para as teclas de volume do teclado.");
            chkVol.CheckedChanged += (s, e) => { captureVolume = chkVol.Checked; UpdateStatus(); };

            chkVolTrigger = new CheckBox { Text = "Volume absoluto do fone vira gatilho (reverte o volume)", AutoSize = true };
            tips.SetToolTip(chkVolTrigger, "Muitos fones Bluetooth mudam o volume do Windows direto (AVRCP Absolute Volume), sem gerar tecla.\nCom isso marcado, o app desfaz a mudança e trata como gesto VOLABS_UP / VOLABS_DOWN.\nEnquanto marcado, o slider de volume do Windows também fica travado.");
            chkVolTrigger.CheckedChanged += (s, e) => { if (volume != null) volBaseline = volume.Level; UpdateStatus(); };

            chkBeep = new CheckBox { Text = "Bip a cada gesto", AutoSize = true, Checked = false };

            top.Controls.Add(chkMedia);
            top.Controls.Add(chkVol);
            top.Controls.Add(chkVolTrigger);
            top.Controls.Add(chkBeep);
            top.SetFlowBreak(chkBeep, true);

            numTap = AddNumber(top, "Janela multi-toque (ms):", 150, 1500, 400);
            numTap.ValueChanged += (s, e) => engine.TapWindowMs = (int)numTap.Value;
            numHold = AddNumber(top, "Segurar a partir de (ms):", 300, 3000, 700);
            numHold.ValueChanged += (s, e) => engine.HoldMs = (int)numHold.Value;

            AddButton(top, "Editar mapeamento", (s, e) => { EnsureMapFile(); Process.Start("notepad.exe", "\"" + mapPath + "\""); });
            AddButton(top, "Recarregar", (s, e) => LoadMapping(true));
            AddButton(top, "Exportar perfil", (s, e) => ExportProfile());
            AddButton(top, "Abrir pasta de logs", (s, e) => Process.Start("explorer.exe", "\"" + logDir + "\""));
            AddButton(top, "Limpar", (s, e) => { lvRaw.Items.Clear(); lvGest.Items.Clear(); lvProf.Items.Clear(); profile.Clear(); });

            var help = new Label
            {
                Dock = DockStyle.Top, AutoSize = false, Height = S(40), Padding = new Padding(S(8), S(2), S(8), S(2)),
                ForeColor = Color.FromArgb(70, 70, 70), BackColor = Color.FromArgb(245, 245, 240),
                Text = "Como descobrir o seu fone: deixe sem captura, aperte cada botão 1x, 2x, 3x e segurando, um gesto por vez, com uma pausa entre eles. " +
                       "'Eventos brutos' mostra o que chegou ao Windows e de qual dispositivo. 'Gestos' mostra o que o app entendeu e a ação executada. " +
                       "Depois use 'Exportar perfil' e 'Editar mapeamento'."
            };

            lvRaw = new DBListView { Dock = DockStyle.Fill };
            AddCols(lvRaw, new[] { "Hora", "Origem", "Tecla / evento", "Estado", "Dispositivo", "Detalhes" }, new[] { 95, 75, 170, 70, 260, 560 });
            lvGest = new DBListView { Dock = DockStyle.Fill };
            AddCols(lvGest, new[] { "Hora", "Gesto", "Dispositivo", "Ação" }, new[] { 95, 170, 210, 330 });
            lvProf = new DBListView { Dock = DockStyle.Fill };
            AddCols(lvProf, new[] { "Dispositivo", "Gesto", "Vezes", "Último", "Mapeado para" }, new[] { 200, 150, 50, 90, 200 });

            splitMain = new SplitContainer { Dock = DockStyle.Fill, Orientation = Orientation.Horizontal };
            splitMain.Panel1.Controls.Add(Titled(lvRaw, "Eventos brutos (o que o Windows recebeu)"));
            splitBottom = new SplitContainer { Dock = DockStyle.Fill, Orientation = Orientation.Vertical };
            splitBottom.Panel1.Controls.Add(Titled(lvGest, "Gestos reconhecidos"));
            splitBottom.Panel2.Controls.Add(Titled(lvProf, "Perfil do fone (o que cada fone sabe fazer)"));
            splitMain.Panel2.Controls.Add(splitBottom);

            var strip = new StatusStrip();
            status = new ToolStripStatusLabel { Spring = true, TextAlign = ContentAlignment.MiddleLeft };
            strip.Items.Add(status);

            Controls.Add(splitMain);
            Controls.Add(help);
            Controls.Add(top);
            Controls.Add(strip);
        }

        NumericUpDown AddNumber(FlowLayoutPanel p, string label, int min, int max, int val)
        {
            p.Controls.Add(new Label { Text = label, AutoSize = true, Margin = new Padding(S(6), S(7), 0, 0) });
            var n = new NumericUpDown { Minimum = min, Maximum = max, Value = val, Increment = 50, Width = S(70) };
            p.Controls.Add(n);
            return n;
        }

        void AddButton(FlowLayoutPanel p, string text, EventHandler click)
        {
            var b = new Button { Text = text, AutoSize = true, Margin = new Padding(S(6), S(2), 0, 0) };
            b.Click += click;
            p.Controls.Add(b);
        }

        void AddCols(ListView lv, string[] names, int[] widths)
        {
            for (int i = 0; i < names.Length; i++) lv.Columns.Add(names[i], S(widths[i]));
        }

        Control Titled(Control c, string title)
        {
            var panel = new Panel { Dock = DockStyle.Fill };
            var l = new Label { Text = title, Dock = DockStyle.Top, Height = S(22), Font = new Font(Font, FontStyle.Bold), Padding = new Padding(S(4), S(3), 0, 0) };
            panel.Controls.Add(c);
            panel.Controls.Add(l);
            return panel;
        }

        // ---------------- ciclo de vida
        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            var devs = new[] {
                new Native.RAWINPUTDEVICE { usUsagePage = 0x0C, usUsage = 0x01, dwFlags = 0x100, hwndTarget = Handle }, // Consumer Control (mídia)
                new Native.RAWINPUTDEVICE { usUsagePage = 0x01, usUsage = 0x06, dwFlags = 0x100, hwndTarget = Handle }, // Teclado
                new Native.RAWINPUTDEVICE { usUsagePage = 0x0B, usUsage = 0x05, dwFlags = 0x100, hwndTarget = Handle }, // Telephony: Headset
                new Native.RAWINPUTDEVICE { usUsagePage = 0x0B, usUsage = 0x01, dwFlags = 0x100, hwndTarget = Handle }, // Telephony: Phone
            };
            bool ok = Native.RegisterRawInputDevices(devs, (uint)devs.Length, (uint)Marshal.SizeOf(typeof(Native.RAWINPUTDEVICE)));
            rawStatus = ok ? "OK" : ("FALHOU (" + Marshal.GetLastWin32Error() + ")");
            shellMsg = Native.RegisterWindowMessage("SHELLHOOK");
            Native.RegisterShellHookWindow(Handle);
        }

        protected override void OnLoad(EventArgs e)
        {
            base.OnLoad(e);
            Directory.CreateDirectory(logDir);
            logPath = Path.Combine(logDir, "eventos_" + DateTime.Now.ToString("yyyyMMdd_HHmmss") + ".csv");
            log = new StreamWriter(logPath, false, new UTF8Encoding(true)) { AutoFlush = true };
            log.WriteLine("data_hora;tipo;origem;tecla_gesto;estado;dispositivo;detalhes");

            AddRaw("SISTEMA", "início", "", "", "Raw Input: " + rawStatus + " | log: " + logPath);

            hookProc = HookCallback;
            hookId = Native.SetWindowsHookEx(Native.WH_KEYBOARD_LL, hookProc, Native.GetModuleHandle(null), 0);
            hookStatus = hookId != IntPtr.Zero ? "OK" : ("FALHOU (" + Marshal.GetLastWin32Error() + ")");
            AddRaw("SISTEMA", "gancho de teclado", "", "", hookStatus);

            try
            {
                volume = new VolumeWatcher();
                volume.Changed += (ctx, v, m) => BeginInvoke(new Action(() => OnVolumeChanged(ctx, v, m)));
                BindVolume();
            }
            catch (Exception ex) { volume = null; volStatus = "FALHOU (" + ex.Message + ")"; AddRaw("SISTEMA", "volume", "", "", volStatus); }

            engine.GestureDetected += OnGesture;
            LoadMapping(true);

            timer = new System.Windows.Forms.Timer { Interval = 15 };
            timer.Tick += (s, ev) => OnTick();
            timer.Start();
            UpdateStatus();
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            try { splitMain.SplitterDistance = (int)(splitMain.Height * 0.55); splitBottom.SplitterDistance = (int)(splitBottom.Width * 0.55); } catch { }
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            if (timer != null) timer.Stop();
            if (hookId != IntPtr.Zero) Native.UnhookWindowsHookEx(hookId);
            try { Native.DeregisterShellHookWindow(Handle); } catch { }
            if (volume != null) volume.Unbind();
            if (log != null) log.Dispose();
            base.OnFormClosed(e);
        }

        void OnTick()
        {
            long now = Clock.Now;
            engine.Tick(now);
            if (now - lastSlowTick < 2000) return;
            lastSlowTick = now;
            // troca de saída de áudio (ex.: conectou outro fone) e alteração do mapeamento
            try
            {
                if (volume != null && volume.CurrentDefaultId() != volume.DeviceId) BindVolume();
            }
            catch { }
            try
            {
                if (File.Exists(mapPath) && File.GetLastWriteTime(mapPath) != rulesStamp) LoadMapping(false);
            }
            catch { }
            if (recentRaw.Count > 300) recentRaw.RemoveRange(0, recentRaw.Count - 300);
        }

        void BindVolume()
        {
            bool ok = volume.Bind();
            volLast = volume.Level;
            volLastMuted = volume.Muted;
            volBaseline = volLast;
            volStatus = ok ? (volume.DeviceName + " " + (int)Math.Round(volLast * 100) + "%") : "sem saída";
            AddRaw("SISTEMA", "saída de áudio", "", volume.DeviceName, ok ? "monitorando volume" : "não foi possível monitorar");
            UpdateStatus();
        }

        // ---------------- gancho de teclado (prioridade)
        bool IsCaptured(string key)
        {
            if (KeyMap.Media.Contains(key)) return captureMedia;
            if (KeyMap.Volume.Contains(key)) return captureVolume;
            if (key.StartsWith("VOLABS")) return chkVolTrigger.Checked;
            return false;
        }

        IntPtr HookCallback(int nCode, IntPtr wParam, IntPtr lParam)
        {
            if (nCode >= 0)
            {
                var k = (Native.KBDLLHOOKSTRUCT)Marshal.PtrToStructure(lParam, typeof(Native.KBDLLHOOKSTRUCT));
                string name;
                if (KeyMap.TryName(k.vkCode, out name))
                {
                    int msg = wParam.ToInt32();
                    bool down = msg == 0x100 || msg == 0x104;
                    bool ours = k.dwExtraInfo.ToUInt64() == Input.Marker;
                    bool suppress = !ours && (KeyMap.Media.Contains(name) ? captureMedia : KeyMap.Volume.Contains(name) && captureVolume);
                    long t = Clock.Now;
                    uint scan = k.scanCode, flags = k.flags;
                    BeginInvoke(new Action(() => OnHookKey(name, down, t, ours, suppress, scan, flags)));
                    if (suppress) return (IntPtr)1;
                }
            }
            return Native.CallNextHookEx(hookId, nCode, wParam, lParam);
        }

        void OnHookKey(string name, bool down, long t, bool ours, bool suppressed, uint scan, uint flags)
        {
            if (ours) { AddRaw("REPLAY", name, down ? "down" : "up", "(gerado pelo app)", "repassado ao player/sistema"); return; }
            string det = "scan=0x" + scan.ToString("X2") + " flags=0x" + flags.ToString("X2") +
                         ((flags & 0x10) != 0 ? " injetado-por-software" : "") + (suppressed ? "  BLOQUEADO (captura)" : "  seguiu para o player");
            AddRaw("HOOK", name, down ? "down" : "up", "", det);
            if (KeyMap.Volume.Contains(name)) lastVolKeyAt = t;
            engine.Feed(name, down, t);
        }

        // ---------------- Raw Input (identifica o dispositivo)
        protected override void WndProc(ref Message m)
        {
            if (m.Msg == Native.WM_INPUT) { try { HandleRawInput(m.LParam); } catch (Exception ex) { AddRaw("SISTEMA", "erro raw input", "", "", ex.Message); } }
            else if (shellMsg != 0 && m.Msg == (int)shellMsg && m.WParam.ToInt64() == 12) // HSHELL_APPCOMMAND
            {
                int cmd = (int)((m.LParam.ToInt64() >> 16) & 0x0FFF);
                AddRaw("APPCMD", KeyMap.AppCmdName(cmd), "", "", "comando de app que nenhum programa tratou");
            }
            base.WndProc(ref m);
        }

        void HandleRawInput(IntPtr hRaw)
        {
            uint hdr = (uint)(8 + IntPtr.Size * 2);
            uint size = 0;
            Native.GetRawInputData(hRaw, Native.RID_INPUT, IntPtr.Zero, ref size, hdr);
            if (size == 0) return;
            IntPtr buf = Marshal.AllocHGlobal((int)size);
            try
            {
                if (Native.GetRawInputData(hRaw, Native.RID_INPUT, buf, ref size, hdr) != size) return;
                int type = Marshal.ReadInt32(buf, 0);
                IntPtr hDev = Marshal.ReadIntPtr(buf, 8);
                int off = (int)hdr;
                long now = Clock.Now;

                if (type == 1) // teclado
                {
                    ushort make = (ushort)Marshal.ReadInt16(buf, off);
                    ushort flags = (ushort)Marshal.ReadInt16(buf, off + 2);
                    ushort vk = (ushort)Marshal.ReadInt16(buf, off + 6);
                    string name;
                    if (!KeyMap.TryName(vk, out name)) return;
                    var dev = DeviceResolver.Get(hDev);
                    recentRaw.Add(new RawRef { T = now, Device = dev.Name, Key = name, IsHid = false });
                    AddRaw("RAW-KBD", name, (flags & 1) != 0 ? "up" : "down", dev.Name, "make=0x" + make.ToString("X2") + " | " + dev.Chain);
                }
                else if (type == 2) // HID genérico (consumer control, telefonia)
                {
                    int sz = Marshal.ReadInt32(buf, off);
                    int count = Marshal.ReadInt32(buf, off + 4);
                    if (sz <= 0 || count <= 0) return;
                    var data = new byte[sz * count];
                    Marshal.Copy(IntPtr.Add(buf, off + 8), data, 0, data.Length);
                    var dev = DeviceResolver.Get(hDev);
                    bool consumer = dev.Hid.Contains("page 0x0C");
                    for (int i = 0; i < count; i++)
                    {
                        var r = new byte[sz];
                        Array.Copy(data, i * sz, r, 0, sz);
                        string hex = BitConverter.ToString(r);
                        if (!consumer)
                        {
                            AddRaw("RAW-HID", "relatório", "", dev.Name, hex + " | " + dev.Hid + " | " + dev.Chain);
                            recentRaw.Add(new RawRef { T = now, Device = dev.Name, Key = "", IsHid = true });
                            continue;
                        }
                        int usage = sz >= 3 ? (r[1] | (r[2] << 8)) : (sz == 2 ? r[1] : -1);
                        string key = usage > 0 ? KeyMap.UsageToKey(usage) : "(soltou)";
                        AddRaw("RAW-HID", key, usage > 0 ? "down" : "up", dev.Name,
                               "bytes " + hex + (usage >= 0 ? "  usage 0x" + usage.ToString("X3") : "") + " | " + dev.Hid + " | " + dev.Chain);
                        recentRaw.Add(new RawRef { T = now, Device = dev.Name, Key = usage > 0 ? key : "", IsHid = true });
                        FeedHidUsage(hDev, usage, now);
                    }
                }
            }
            finally { Marshal.FreeHGlobal(buf); }
        }

        // Usages sem tecla virtual (Play, Pause, FF, Rewind, Voice Command...) não chegam ao gancho; alimentamos o motor por aqui.
        void FeedHidUsage(IntPtr hDev, int usage, long now)
        {
            if (usage < 0) return;
            int last;
            lastUsage.TryGetValue(hDev, out last);
            if (usage == last) return;
            if (last > 0 && !KeyMap.UsagesWithVk.Contains(last)) engine.Feed(KeyMap.UsageToKey(last), false, now);
            if (usage > 0 && !KeyMap.UsagesWithVk.Contains(usage)) engine.Feed(KeyMap.UsageToKey(usage), true, now);
            lastUsage[hDev] = usage;
        }

        // ---------------- volume absoluto (AVRCP)
        void OnVolumeChanged(Guid ctx, float v, bool muted)
        {
            if (volume == null) return;
            if (ctx == volume.Ctx) { volLast = v; volLastMuted = muted; return; } // mudança feita por nós
            long now = Clock.Now;
            float delta = v - volLast;
            bool muteChanged = muted != volLastMuted;
            bool viaKey = now - lastVolKeyAt < 500;
            volLast = v;
            volLastMuted = muted;
            volStatus = volume.DeviceName + " " + (int)Math.Round(v * 100) + "%";
            UpdateStatus();

            string what = muteChanged ? (muted ? "mudo ligado" : "mudo desligado") : (delta > 0 ? "subiu" : "desceu");
            AddRaw("VOLUME", what, (int)Math.Round(v * 100) + "%", volume.DeviceName,
                   viaKey ? "causado por tecla de volume" : "sem tecla: fone (AVRCP volume absoluto) ou slider do Windows");

            if (viaKey) { volBaseline = v; return; }

            string key = null;
            if (Math.Abs(delta) >= 0.001f) { key = delta > 0 ? "VOLABS_UP" : "VOLABS_DOWN"; engine.Tap(key, now, delta); }
            else if (muteChanged) { key = "VOLABS_MUTE"; engine.Tap(key, now, 0); }
            if (key != null) recentRaw.Add(new RawRef { T = now, Device = "Saída: " + volume.DeviceName, Key = key, IsHid = true });

            if (chkVolTrigger.Checked)
            {
                volume.SetLevel(volBaseline);
                if (muteChanged) volume.SetMute(!muted);
            }
            else volBaseline = v;
        }

        // ---------------- gestos -> ações
        string GestureDevice(Gesture g)
        {
            RawRef best = null;
            int bestScore = -1;
            foreach (var r in recentRaw)
            {
                if (r.T < g.Start - 300 || r.T > g.End + 300) continue;
                int score = (r.Key == g.Key ? 2 : 0) + (r.IsHid ? 1 : 0);
                if (score >= bestScore) { best = r; bestScore = score; }
            }
            return best != null ? best.Device : "(não identificado)";
        }

        void OnGesture(Gesture g)
        {
            string device = GestureDevice(g);
            var rule = rules.Find(g.Name, device);
            bool pass;
            string done = RunActions(rule, g, device, out pass);
            bool captured = IsCaptured(g.Key);
            if (captured && pass) { Replay(g); done += "  → repassado ao player"; }
            else if (!captured && !g.Key.StartsWith("VOLABS") && !g.Key.StartsWith("HID_")) done += "  (player também recebeu: sem captura)";

            if (chkBeep.Checked) SystemSounds.Asterisk.Play();

            var it = new ListViewItem(new[] { DateTime.Now.ToString("HH:mm:ss.fff"), g.Name, device, done });
            it.ForeColor = rule != null ? Color.DarkGreen : Color.DimGray;
            lvGest.Items.Insert(0, it);
            Trim(lvGest, 1000);
            Log("GESTO", "", g.Name, g.Taps + " toque(s)", device, done);

            string pkey = device + "|" + g.Name;
            ListViewItem p;
            if (!profile.TryGetValue(pkey, out p))
            {
                p = new ListViewItem(new[] { device, g.Name, "0", "", "" });
                profile[pkey] = p;
                lvProf.Items.Add(p);
            }
            p.SubItems[2].Text = (int.Parse(p.SubItems[2].Text) + 1).ToString();
            p.SubItems[3].Text = DateTime.Now.ToString("HH:mm:ss");
            p.SubItems[4].Text = rule != null ? rule.Action : "—";
        }

        string RunActions(Rule rule, Gesture g, string device, out bool pass)
        {
            pass = false;
            if (rule == null) { pass = true; return "(sem mapeamento)"; }
            var done = new List<string>();
            foreach (var part in rule.Action.Split(new[] { "&&" }, StringSplitOptions.RemoveEmptyEntries))
            {
                string a = part.Trim(), kind, arg = "";
                int c = a.IndexOf(':');
                if (c > 0 && a.Substring(0, c).Trim().All(char.IsLetter)) { kind = a.Substring(0, c).Trim().ToLowerInvariant(); arg = a.Substring(c + 1).Trim(); }
                else kind = a.ToLowerInvariant();
                try
                {
                    switch (kind)
                    {
                        case "pass": pass = true; done.Add("pass"); break;
                        case "block": done.Add("block"); break;
                        case "beep": SystemSounds.Beep.Play(); done.Add("beep"); break;
                        case "say": Say(Fill(arg, g, device, false)); done.Add("say \"" + arg + "\""); break;
                        case "run": RunCmd(Fill(arg, g, device, false)); done.Add("run " + arg); break;
                        case "hotkey": Input.Hotkey(arg); done.Add("hotkey " + arg); break;
                        case "post": Post(arg, g, device); done.Add("post " + arg.Split('|')[0].Trim()); break;
                        default: done.Add("ação desconhecida: " + a); break;
                    }
                }
                catch (Exception ex) { done.Add(kind + " ERRO: " + ex.Message); }
            }
            return string.Join(", ", done);
        }

        void Replay(Gesture g)
        {
            uint vk = KeyMap.VkOf(g.Key);
            if (vk != 0)
            {
                for (int i = 0; i < Math.Max(1, g.Taps); i++) { Input.Key(vk, true); Input.Key(vk, false); }
            }
            else if (g.Key.StartsWith("VOLABS") && volume != null && Math.Abs(g.VolDelta) > 0)
            {
                volBaseline = Math.Max(0f, Math.Min(1f, volBaseline + g.VolDelta));
                volume.SetLevel(volBaseline);
            }
        }

        void Say(string text)
        {
            if (voice == null) voice = Activator.CreateInstance(Type.GetTypeFromProgID("SAPI.SpVoice"));
            voice.GetType().InvokeMember("Speak", BindingFlags.InvokeMethod, null, voice, new object[] { text, 3 }); // async + purge
        }

        static void RunCmd(string cmd)
        {
            Process.Start(new ProcessStartInfo("cmd.exe", "/c " + cmd) { UseShellExecute = false, CreateNoWindow = true });
        }

        void Post(string arg, Gesture g, string device)
        {
            string url = arg, body = null;
            int bar = arg.IndexOf('|');
            if (bar >= 0) { url = arg.Substring(0, bar).Trim(); body = arg.Substring(bar + 1).Trim(); }
            if (string.IsNullOrEmpty(body))
                body = "{\"gesture\":\"{gesture}\",\"key\":\"{key}\",\"taps\":{taps},\"device\":\"{device}\",\"time\":\"{time}\"}";
            body = Fill(body, g, device, true);
            ThreadPool.QueueUserWorkItem(_ =>
            {
                string res;
                try
                {
                    ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072; // TLS 1.2
                    using (var wc = new WebClient())
                    {
                        wc.Encoding = Encoding.UTF8;
                        wc.Headers[HttpRequestHeader.ContentType] = "application/json";
                        res = wc.UploadString(url, "POST", body);
                        res = "OK " + (res.Length > 150 ? res.Substring(0, 150) + "…" : res);
                    }
                }
                catch (Exception ex) { res = "ERRO " + ex.Message; }
                BeginInvoke(new Action(() => AddRaw("POST", url, "", "", res)));
            });
        }

        static string Fill(string s, Gesture g, string device, bool json)
        {
            Func<string, string> e = v => json ? JsonEsc(v) : v;
            return s.Replace("{gesture}", e(g.Name)).Replace("{key}", e(g.Key)).Replace("{taps}", g.Taps.ToString())
                    .Replace("{device}", e(device)).Replace("{time}", e(DateTime.Now.ToString("o")));
        }

        static string JsonEsc(string s)
        {
            var sb = new StringBuilder();
            foreach (char c in s)
            {
                if (c == '"' || c == '\\') sb.Append('\\').Append(c);
                else if (c < 0x20) sb.Append("\\u").Append(((int)c).ToString("x4"));
                else sb.Append(c);
            }
            return sb.ToString();
        }

        // ---------------- mapeamento / perfil
        void EnsureMapFile()
        {
            if (!File.Exists(mapPath)) File.WriteAllText(mapPath, RuleSet.DefaultText, new UTF8Encoding(true));
        }

        void LoadMapping(bool announce)
        {
            try
            {
                EnsureMapFile();
                rules = RuleSet.Parse(File.ReadAllLines(mapPath, Encoding.UTF8));
                rulesStamp = File.GetLastWriteTime(mapPath);
                AddRaw("SISTEMA", "mapeamento", "", "", rules.Rules.Count + " regra(s) carregada(s)" +
                       (rules.Errors.Count > 0 ? " | ERROS: " + string.Join("; ", rules.Errors) : "") + (announce ? "" : " (arquivo alterado)"));
            }
            catch (Exception ex) { AddRaw("SISTEMA", "mapeamento", "", "", "ERRO: " + ex.Message); }
            UpdateStatus();
        }

        void ExportProfile()
        {
            var sb = new StringBuilder();
            sb.AppendLine("# Perfil gerado em " + DateTime.Now.ToString("dd/MM/yyyy HH:mm"));
            sb.AppendLine("# Gestos que cada dispositivo produziu. Copie as linhas para o mapeamento.txt e complete a ação.");
            sb.AppendLine();
            foreach (var grp in profile.Values.GroupBy(i => i.SubItems[0].Text))
            {
                string dev = grp.Key;
                string filter = dev.Replace(" (Bluetooth AVRCP)", "").Replace("Saída: ", "");
                sb.AppendLine("# ---- " + dev);
                foreach (var it in grp.OrderBy(i => i.SubItems[1].Text))
                    sb.AppendLine("[" + filter + "] " + it.SubItems[1].Text + " = " + (it.SubItems[4].Text == "—" ? "" : it.SubItems[4].Text) +
                                  "      # visto " + it.SubItems[2].Text + "x");
                sb.AppendLine();
            }
            string path = Path.Combine(logDir, "perfil_" + DateTime.Now.ToString("yyyyMMdd_HHmmss") + ".txt");
            File.WriteAllText(path, sb.ToString(), new UTF8Encoding(true));
            Process.Start("notepad.exe", "\"" + path + "\"");
        }

        // ---------------- utilidades de UI/log
        void AddRaw(string origin, string key, string state, string device, string details)
        {
            var it = new ListViewItem(new[] { DateTime.Now.ToString("HH:mm:ss.fff"), origin, key, state, device, details });
            switch (origin)
            {
                case "HOOK": it.ForeColor = Color.RoyalBlue; break;
                case "RAW-HID": it.ForeColor = Color.Purple; break;
                case "RAW-KBD": it.ForeColor = Color.SlateBlue; break;
                case "VOLUME": it.ForeColor = Color.SeaGreen; break;
                case "APPCMD": it.ForeColor = Color.DarkOrange; break;
                case "REPLAY": it.ForeColor = Color.Gray; break;
                case "SISTEMA": it.ForeColor = Color.Black; it.BackColor = Color.FromArgb(250, 248, 230); break;
            }
            if (lvRaw != null) { lvRaw.Items.Insert(0, it); Trim(lvRaw, 2000); }
            Log("EVENTO", origin, key, state, device, details);
        }

        static void Trim(ListView lv, int max)
        {
            while (lv.Items.Count > max) lv.Items.RemoveAt(lv.Items.Count - 1);
        }

        void Log(params string[] cols)
        {
            if (log == null) return;
            log.WriteLine(DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") + ";" +
                          string.Join(";", cols.Select(c => (c ?? "").Replace(";", ",").Replace("\r", " ").Replace("\n", " "))));
        }

        void UpdateStatus()
        {
            if (status == null) return;
            string mode = (captureMedia || captureVolume || chkVolTrigger.Checked) ? "CAPTURA (app tem prioridade)" : "OBSERVAÇÃO (player também recebe)";
            status.Text = "Modo: " + mode + "   |   Gancho de teclado: " + hookStatus + "   |   Raw Input: " + rawStatus +
                          "   |   Saída de áudio: " + volStatus + "   |   Mapeamento: " + rules.Rules.Count + " regra(s)" +
                          (rules.Errors.Count > 0 ? " (" + rules.Errors.Count + " erro(s))" : "");
        }
    }

    // ------------------------------------------------------------------ autoteste do motor e das regras (sem tocar no sistema)
    static class SelfTest
    {
        public static int Run()
        {
            var outp = new StringBuilder();
            int fails = 0;
            Action<string, string, string> check = (name, expected, actual) =>
            {
                bool ok = expected == actual;
                if (!ok) fails++;
                outp.AppendLine((ok ? "OK    " : "FALHA ") + name + "  esperado=[" + expected + "] obtido=[" + actual + "]");
            };

            Func<Action<GestureEngine>, string> run = script =>
            {
                var e = new GestureEngine();
                var got = new List<string>();
                e.GestureDetected += g => got.Add(g.Name + (g.VolDelta != 0 ? "(" + g.VolDelta.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture) + ")" : ""));
                script(e);
                return string.Join(",", got);
            };

            check("toque simples", "PLAY_PAUSE.x1", run(e => { e.Feed("PLAY_PAUSE", true, 0); e.Feed("PLAY_PAUSE", false, 80); e.Tick(300); e.Tick(600); }));
            check("toque duplo", "PLAY_PAUSE.x2", run(e => { e.Feed("PLAY_PAUSE", true, 0); e.Feed("PLAY_PAUSE", false, 80); e.Tick(150); e.Feed("PLAY_PAUSE", true, 200); e.Feed("PLAY_PAUSE", false, 280); e.Tick(500); e.Tick(800); }));
            check("toque triplo", "NEXT.x3", run(e => { for (int i = 0; i < 3; i++) { e.Feed("NEXT", true, i * 200); e.Feed("NEXT", false, i * 200 + 60); e.Tick(i * 200 + 100); } e.Tick(1200); }));
            check("segurar", "PLAY_PAUSE.hold", run(e => { e.Feed("PLAY_PAUSE", true, 0); e.Tick(500); e.Tick(800); e.Feed("PLAY_PAUSE", false, 1500); e.Tick(2500); }));
            check("toca e segura", "PLAY_PAUSE.x1+hold", run(e => { e.Feed("PLAY_PAUSE", true, 0); e.Feed("PLAY_PAUSE", false, 80); e.Feed("PLAY_PAUSE", true, 200); e.Tick(1000); e.Feed("PLAY_PAUSE", false, 1200); e.Tick(2000); }));
            check("auto-repeat ignorado", "VOL_UP.x1", run(e => { e.Feed("VOL_UP", true, 0); e.Feed("VOL_UP", true, 30); e.Feed("VOL_UP", true, 60); e.Feed("VOL_UP", false, 90); e.Tick(600); }));
            check("volume absoluto 3 passos", "VOLABS_UP.x3(0.06)", run(e => { e.Tap("VOLABS_UP", 0, 0.02f); e.Tap("VOLABS_UP", 150, 0.02f); e.Tap("VOLABS_UP", 300, 0.02f); e.Tick(500); e.Tick(800); }));
            check("teclas independentes", "NEXT.x1,PREV.x1", run(e => { e.Feed("NEXT", true, 0); e.Feed("NEXT", false, 50); e.Feed("PREV", true, 100); e.Feed("PREV", false, 150); e.Tick(1000); }));

            var rs = RuleSet.Parse(RuleSet.DefaultText.Split('\n').Concat(new[] { "[A9 Pro] PLAY_PAUSE.x2 = beep", "linha ruim" }));
            check("regra genérica", "say: toque duplo", rs.Find("PLAY_PAUSE.x2", "M10 (Bluetooth AVRCP)").Action);
            check("regra do fone tem prioridade", "beep", rs.Find("play_pause.x2", "A9 Pro (Bluetooth AVRCP)").Action);
            check("sem regra", "null", rs.Find("STOP.x1", "x") == null ? "null" : "achou");
            check("erros de sintaxe", "1", rs.Errors.Count.ToString());

            outp.AppendLine(fails == 0 ? "TUDO OK" : (fails + " FALHA(S)"));
            File.WriteAllText(Path.Combine(Program.BaseDir, "selftest_result.txt"), outp.ToString(), new UTF8Encoding(true));
            return fails == 0 ? 0 : 1;
        }
    }
}

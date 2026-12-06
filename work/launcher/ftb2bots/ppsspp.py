"""The package's own PPSSPP: portable-mode guards, the config the launcher owns, start and close.

PPSSPP runs in portable mode (no installed.txt next to the exe: the memory stick is
ppsspp\\memstick). If that folder cannot be written PPSSPP silently falls back to
Documents\\PPSSPP, which is the player's own install with its own (possibly public) ad hoc
server setting; the guards below make that impossible before PPSSPP is started.
"""

import ctypes
import ctypes.wintypes as w
import json
import struct
import subprocess
import sys
from pathlib import Path

DISC_ID = b"UCUS-98645"
PER_GAME_INI = "UCUS98645_ppsspp.ini"

# Network lines that must be in the config exactly (read back after writing).
NETWORK = [
    ("EnableWlan", "True"),
    ("proAdhocServer", "127.0.0.1"),
    # The launcher serves the ad hoc lobby itself on 127.0.0.1:27312 before PPSSPP starts. With
    # this key on, PPSSPP first probes that port, finds our server and does not start its own
    # (which would listen on every network interface): the combination proven on the test rig
    # with one PPSSPP and 15 bots. The session refuses to start if the port is not ours.
    ("EnableAdhocServer", "True"),
    ("AdhocServerRelayMode", "2"),           # direct sockets; PPSSPP never consults a server list
    ("PortOffset", "10000"),
    ("EnableUPnP", "False"),
    ("InfrastructureAutoDNS", "False"),
    ("PrimaryDNSServer", "127.0.0.1"),
    ("EnableNetworkChat", "False"),
]

GENERAL = [
    ("FirstRun", "False"),
    ("CheckForNewVersion", "False"),
    ("DiscordRichPresence", "False"),
    ("PauseOnLostFocus", "False"),
    ("PauseWhenMinimized", "False"),
    ("RunBehindPauseMenu", "True"),
    ("RemoteShareOnStartup", "False"),
    ("RemoteDebuggerOnStartup", "False"),
    ("RemoteDebuggerLocal", "True"),
]

GRAPHICS_BEST = [
    ("GraphicsBackend", "3 (VULKAN)"),
    ("MultiSampleLevel", "2"),
    ("AnisotropyLevel", "4"),
    ("TexScalingLevel", "1"),
    ("VerticalSync", "True"),
    ("LowLatencyPresent", "True"),
    ("InflightFrames", "2"),
    ("RenderDuplicateFrames", "True"),
    ("FrameSkip", "0"),
    ("AutoFrameSkip", "False"),
    ("SoftwareRenderer", "False"),
]

# FTB271: the internal resolution (multiples of the PSP's 480x272) by screen height. "best" draws
# above the screen and scales down (supersampling: cleaner edges and far detail, the same look;
# 6x at 1080p is 2880x1632, well inside a mid-range card). "standard" is the earlier choice, kept
# as the fallback: settings.json "graphics": "standard".
RESOLUTION = {
    "best": ((2000, "10"), (1400, "8"), (0, "6")),
    "standard": ((2000, "8"), (1400, "6"), (0, "4")),
    "compatibility": ((2000, "8"), (1400, "6"), (0, "4")),
}


def internal_resolution(preset, height):
    for least, level in RESOLUTION.get(preset, RESOLUTION["standard"]):
        if height >= least:
            return level
    return "4"


GRAPHICS_COMPAT = [
    ("GraphicsBackend", "2 (DIRECT3D11)"),
    ("MultiSampleLevel", "0"),
    ("LowLatencyPresent", "False"),
    ("FrameSkip", "0"),
    ("AutoFrameSkip", "False"),
    ("SoftwareRenderer", "False"),
]

# The tune (settings.json "tune", on by default): what the one-folder version has no use for is
# switched off, and the few engine settings its smooth running depends on are pinned. Settings
# only; with "tune": false the launcher leaves every one of these keys as PPSSPP has it.
# Left alone on purpose: controller back ends (the player's pad may be any of the three),
# everything the player can see and may want to change himself (resolution, filtering,
# post-processing), the refresh rate PPSSPP detects, and every network key (NETWORK above).
TUNE = {
    "General": [
        ("Enable Logging", "False"),         # no log lines formatted for a console nobody reads
        ("EnablePlugins", "False"),          # no plugins in this folder
        ("LoadPlugins", "False"),
        ("EnableCheats", "False"),
        ("ReportingHost", ""),               # no compatibility reports to PPSSPP's server: nothing leaves this PC
        ("ShowDebuggerOnLoad", "False"),
        ("AutoLoadSaveState", "0"),
        ("RewindSnapshotInterval", "0"),     # no rewind snapshots (a save state of the whole machine every N frames)
        ("CacheFullIsoInRam", "False"),      # the disc is read from the drive, not held in memory (0.9 GB)
    ],
    "CPU": [
        ("CPUCore", "1"),                    # dynarec
        ("FastMemoryAccess", "True"),
        ("FunctionReplacements", "True"),
        ("SeparateSASThread", "True"),       # sound mixing off the emulation thread
        ("IOTimingMethod", "0"),
        ("CPUSpeed", "0"),                   # the PSP's own clock: the game's timing is what the bots are built on
        ("HideSlowWarnings", "True"),        # no overlay
    ],
    "Graphics": [
        ("iShowStatusFlags", "0"),           # no FPS or speed overlay
        ("LogFrameDrops", "False"),
        ("GpuLogProfiler", "False"),
        ("ReplaceTextures", "False"),        # no texture pack here: skip the hashing and the folder look-ups
        ("SaveNewTextures", "False"),
        ("ShaderCache", "True"),             # shaders compiled once, kept between sessions: no hitching
        ("UberShaderVertex", "True"),
        ("UberShaderFragment", "True"),
        ("MultiThreading", "True"),          # rendering on its own thread
    ],
    "Achievements": [
        ("AchievementsEnableRAIntegration", "False"),
        ("AchievementsSoundEffects", "False"),
    ],
    "Debugger": [
        ("ShowDeveloperMenu", "False"),
    ],
}

# FTB354 controller feel (switch psp_stick, on by default): the analog stick shaped like the PSP's
# nub. A real nub reaches the corners of its range (full on both axes at a diagonal) while a modern
# pad's round gate gives only 0.71 a side, so the round range is stretched to the square one
# (AnalogIsCircular). The game keeps its own centre dead zone, so PPSSPP's is cut to what a worn
# pad's drift needs (0.15 -> 0.10), and the response stays linear like the nub, with just enough
# sensitivity (1.1 -> 1.05) that every pad still reaches full deflection. Package PPSSPP only;
# with the switch off the values PPSSPP had before are put back (stick-before.json).
PSP_STICK = {
    "Control": [
        ("AnalogIsCircular", "True"),
        ("AnalogDeadzone", "0.100000"),
        ("AnalogInverseDeadzone", "0.000000"),
        ("AnalogSensitivity", "1.050000"),
    ],
}

# for the hidden self-test only: no GPU window, nothing to see or hear
GRAPHICS_TEST = [
    ("GraphicsBackend", "0 (OPENGL)"),
    ("SoftwareRenderer", "True"),
    ("FrameSkip", "0"),              # frame skipping makes the menus lag behind scripted key presses
    ("FrameSkipType", "0"),
    ("AutoFrameSkip", "False"),
    ("InternalResolution", "1"),
]


class Problem(Exception):
    """Something the player has to fix; the text is shown as it is."""


def exe(root):
    return root / "ppsspp" / "PPSSPPWindows64.exe"


def system_dir(root):
    return root / "ppsspp" / "memstick" / "PSP" / "SYSTEM"


def check_portable(root):
    """Guards 1, 2 and 4 of the design: portable mode is certain, no per-game config."""
    pp = root / "ppsspp"
    if not exe(root).exists():
        raise Problem("PPSSPP is missing from this folder (ppsspp\\PPSSPPWindows64.exe).")
    marker = pp / "installed.txt"
    if marker.exists():
        try:
            marker.unlink()
        except OSError:
            raise Problem("This folder is read-only. Copy it to a drive you can write to.")
    sysdir = system_dir(root)
    try:
        sysdir.mkdir(parents=True, exist_ok=True)
        probe = pp / "memstick" / "_write_test.tmp"       # the same test PPSSPP runs
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError:
        raise Problem("This folder is read-only. Copy it to a drive you can write to.")
    per_game = sysdir / PER_GAME_INI
    if per_game.exists():
        per_game.unlink()


def _screen_height():
    try:
        return ctypes.windll.user32.GetSystemMetrics(1)
    except Exception:                               # noqa: BLE001
        return 1080


def build_ini(settings, existing=""):
    """The whole ppsspp.ini as text. Keys the launcher owns are set; every other line of an
    existing file (window position, the player's own tweaks to things we do not care about)
    is kept. Returns (text, required network lines)."""
    preset = settings.get("graphics", "best")
    graphics = list({"best": GRAPHICS_BEST, "standard": GRAPHICS_BEST, "compatibility": GRAPHICS_COMPAT,
                     "test": GRAPHICS_TEST}[preset])
    if preset != "test":
        graphics.append(("InternalResolution", internal_resolution(preset, _screen_height())))
        graphics.append(("FullScreen", "True" if settings.get("fullscreen", True) else "False"))
    general = list(GENERAL)
    port = settings.get("debugger_port")
    if port:                                        # self-test only (drives the menus); the plugin host
                                                    # reads process memory instead (FTB363): debugger off
        general = [(k, v) for k, v in general if k != "RemoteDebuggerOnStartup"]   # 127.0.0.1 only (RemoteDebuggerLocal)
        general += [("RemoteDebuggerOnStartup", "True"), ("RemoteISOPort", str(int(port)))]
    sound = [("Enable", "True" if settings.get("sound", True) and preset != "test" else "False")]
    owned = {"General": general, "Graphics": graphics, "Network": list(NETWORK), "Sound": sound,
             "Achievements": [("AchievementsEnable", "False")]}
    if settings.get("psp_stick", True):
        for name, pairs in PSP_STICK.items():
            owned[name] = list(pairs)
    if settings.get("tune", True):
        for name, pairs in TUNE.items():             # the tune first: a preset or a test key of the same name wins
            mine = {k for k, _ in owned.get(name, [])}
            owned[name] = [kv for kv in pairs if kv[0] not in mine] + owned.get(name, [])

    sections, order, current = {}, [], None
    for raw in existing.splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
            if current not in sections:
                sections[current] = []
                order.append(current)
        elif current is not None and "=" in line:
            key, value = line.split("=", 1)
            sections[current].append((key.strip(), value.strip()))
    for name, pairs in owned.items():
        if name not in sections:
            sections[name] = []
            order.append(name)
        keys = {k for k, _ in pairs}
        sections[name] = [(k, v) for k, v in sections[name] if k not in keys] + pairs
    out = []
    for name in order:
        out.append("[%s]" % name)
        out += ["%s = %s" % kv for kv in sections[name]]
    return "\r\n".join(out) + "\r\n"


def write_ini(root, settings):
    """Guard 3 and 5: write the config fresh, read it back, check the network lines."""
    path = system_dir(root) / "ppsspp.ini"
    try:
        existing = path.read_text(encoding="utf-8-sig", errors="replace") if path.exists() else ""
        existing = tune_switch(root, settings, existing)
        existing = stick_switch(root, settings, existing)
        path.write_bytes(b"\xef\xbb\xbf" + build_ini(settings, existing).encode("utf-8"))
        back = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        raise Problem("This folder is read-only. Copy it to a drive you can write to.")
    verify_ini(back)
    return path


def _ini_values(text):
    values, section = {}, None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
        elif section is not None and "=" in line:
            key, value = line.split("=", 1)
            values[(section, key.strip())] = value.strip()
    return values


def tune_switch(root, settings, existing):
    """Makes the tune a real switch. The first time it is applied, what PPSSPP had under the
    tuned keys is written to tune-before.json beside the ini; with "tune": false in
    settings.json those values are put back (once) and the file is removed. Returns the ini
    text to build from."""
    return _recorded_switch(root, settings.get("tune", True), TUNE, "tune-before.json", existing)


def stick_switch(root, settings, existing):
    """The same record-and-put-back for the controller feel (switch psp_stick, FTB354)."""
    return _recorded_switch(root, settings.get("psp_stick", True), PSP_STICK, "stick-before.json", existing)


def _recorded_switch(root, on, groups, record, existing):
    keep = system_dir(root) / record
    if on:
        if not keep.exists() and existing:
            had = _ini_values(existing)
            before = {"%s/%s" % (s, k): had.get((s, k)) for s, pairs in groups.items() for k, _ in pairs}
            keep.write_text(json.dumps(before, indent=1), encoding="utf-8")
        return existing
    if not keep.exists():
        return existing
    try:
        before = json.loads(keep.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        before = {}
    out, section = [], None
    for raw in existing.splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
        elif section is not None and "=" in line:
            name = "%s/%s" % (section, line.split("=", 1)[0].strip())
            if name in before:
                if before[name] is None:            # PPSSPP had no such line: drop ours, its default is back
                    continue
                raw = "%s = %s" % (line.split("=", 1)[0].strip(), before[name])
        out.append(raw)
    keep.unlink()
    return "\r\n".join(out) + "\r\n"


def verify_ini(text):
    """Every required network line present, in the Network section, with nothing overriding it."""
    net, current = {}, None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("["):
            current = line.strip("[]")
        elif current == "Network" and "=" in line:
            key, value = line.split("=", 1)
            net.setdefault(key.strip(), []).append(value.strip())
    for key, value in NETWORK:
        if net.get(key) != [value]:
            raise Problem("The PPSSPP network settings could not be locked to this PC (%s). Not starting." % key)


def find_iso(root):
    folder = root / "iso"
    found = sorted(p for p in folder.glob("*") if p.suffix.lower() in (".iso", ".cso"))
    if not found:
        raise Problem("No game disc image found. Put your FTB2 ISO in the iso folder.")
    return found[0]


def disc_id(iso):
    """The disc id from UMD_DATA.BIN of a plain ISO (read only). None for a CSO or when unreadable."""
    try:
        with open(iso, "rb") as f:
            f.seek(0x8000)
            pvd = f.read(2048)
            if pvd[1:6] != b"CD001":
                return None
            lba, size = struct.unpack_from("<I", pvd, 156 + 2)[0], struct.unpack_from("<I", pvd, 156 + 10)[0]
            f.seek(lba * 2048)
            root = f.read(min(size, 8192))
            pos = 0
            while pos < len(root) and root[pos]:
                n = root[pos]
                name_len = root[pos + 32]
                name = root[pos + 33:pos + 33 + name_len]
                if name.upper().startswith(b"UMD_DATA.BIN"):
                    f.seek(struct.unpack_from("<I", root, pos + 2)[0] * 2048)
                    return f.read(10)
                pos += n
    except OSError:
        return None
    return None


def check_iso(root):
    iso = find_iso(root)
    found = disc_id(iso)
    if found is not None and found != DISC_ID:
        raise Problem("The disc image in the iso folder is not SOCOM Fireteam Bravo 2 (US, UCUS-98645).")
    return iso


def others_running(root):
    """PPSSPP processes that are not this package's own copy."""
    from . import jobs
    ours = str(exe(root)).lower()
    return [(pid, path) for pid, path in jobs.processes_named("PPSSPPWindows64.exe", "PPSSPPWindows.exe")
            if path.lower() != ours]


class _StartupInfo(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR), ("lpTitle", w.LPWSTR),
                ("dwX", w.DWORD), ("dwY", w.DWORD), ("dwXSize", w.DWORD), ("dwYSize", w.DWORD),
                ("dwXCountChars", w.DWORD), ("dwYCountChars", w.DWORD), ("dwFillAttribute", w.DWORD),
                ("dwFlags", w.DWORD), ("wShowWindow", w.WORD), ("cbReserved2", w.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", w.HANDLE), ("hStdOutput", w.HANDLE),
                ("hStdError", w.HANDLE)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE), ("dwProcessId", w.DWORD), ("dwThreadId", w.DWORD)]


class Running:
    """The PPSSPP process the launcher started."""

    def __init__(self, handle, pid):
        self.handle, self.pid = handle, pid

    def alive(self):
        if self.handle is None:
            return False
        code = w.DWORD()
        ctypes.windll.kernel32.GetExitCodeProcess(w.HANDLE(self.handle), ctypes.byref(code))
        return code.value == 259

    def close(self, wait=6.0):
        """WM_CLOSE to its main window so it writes config and saves; the job object ends
        whatever is left when the launcher exits."""
        import time
        u32 = ctypes.windll.user32
        proto = ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)

        def each(hwnd, _):
            pid = w.DWORD()
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == self.pid:
                u32.PostMessageW(hwnd, 0x0010, 0, 0)
            return True
        cb = proto(each)
        if self.desktop:
            u32.EnumDesktopWindows(w.HANDLE(self.desktop), cb, 0)
        else:
            u32.EnumWindows(cb, 0)
        end = time.time() + wait
        while time.time() < end and self.alive():
            time.sleep(0.2)
        return not self.alive()

    desktop = None


def adopt_restarted(root, old_pid):
    """PPSSPP restarts itself under a new process when its graphics backend fails to start.
    Returns a Running for a PPSSPP from this package's folder that is not old_pid, or None."""
    from . import jobs
    ours = str(exe(root)).lower()
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = w.HANDLE
    for pid, path in jobs.processes_named("PPSSPPWindows64.exe"):
        if pid != old_pid and path.lower() == ours:
            handle = k32.OpenProcess(0x1000 | 0x00100000, False, pid)     # query limited information, synchronize
            if handle:
                return Running(handle, pid)
    return None


def copy_controls(root):
    """First run only: start from the player's own button mapping. Reads
    Documents/PPSSPP/PSP/SYSTEM/controls.ini (never writes there) and copies it into the
    package; after that the package's own file is left alone, so remapping in PPSSPP sticks."""
    dst = system_dir(root) / "controls.ini"
    if dst.exists():
        return False
    src = Path.home() / "Documents" / "PPSSPP" / "PSP" / "SYSTEM" / "controls.ini"
    try:
        if src.is_file():
            dst.write_bytes(src.read_bytes())
            return True
    except OSError:
        pass
    return False


def start(root, iso, settings, hidden=False):
    """Start the package's PPSSPP with the disc image. hidden=True (self-test only) puts it on
    a separate desktop that is never shown and cannot take focus."""
    args = [str(exe(root)), str(iso)]
    if settings.get("fullscreen", True) and not hidden:
        args.insert(1, "--fullscreen")
    if sys.platform != "win32":
        raise Problem("This package runs on Windows.")
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    si = _StartupInfo()
    si.cb = ctypes.sizeof(si)
    desktop = None
    if hidden:
        u32.CreateDesktopW.restype = w.HANDLE
        desktop = u32.CreateDesktopW("ftb2-bots-test", None, None, 0, 0x10000000, None)
        si.lpDesktop = "WinSta0\\ftb2-bots-test"
    pi = _ProcessInfo()
    cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))
    if not k32.CreateProcessW(None, cmd, None, None, False, 0, None, str(exe(root).parent),
                              ctypes.byref(si), ctypes.byref(pi)):
        raise Problem("PPSSPP could not be started (error %d)." % ctypes.get_last_error())
    k32.CloseHandle(w.HANDLE(pi.hThread))
    running = Running(pi.hProcess, pi.dwProcessId)
    running.desktop = desktop
    return running

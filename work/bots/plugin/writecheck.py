"""One-time check that the plugin host can write the package PPSSPP's game memory on this PC
(FTB363 procmem, before switch plugin_writes goes on). No debugger, no change that lasts.

Run with the package PPSSPP at the game's title screen or main menu (the profile is loaded):

    <package>\\runtime\\python.exe -B <package>\\app\\bots\\plugin\\writecheck.py --package <package>

Add --desktop ftb2-bots-test when PPSSPP was started on that hidden test desktop: a process only
sees the windows of its own desktop, so the check moves its thread there first. Real play needs
none of this: PPSSPP and the launcher's plugin host are both on the player's own desktop.

What it writes: one byte of padding in the game's in-memory copy of the profile name (after the
name's terminating zero, so nothing on screen reads it), set to 0x5A, read back, then put back to
what it was, all within a few milliseconds. It refuses to write if the name fills its 32 bytes.
Last line: "WRITECHECK PASS ..." or "WRITECHECK FAIL: <reason>".
"""
import argparse
import os
import struct
import sys
import time
from pathlib import Path


def fail(why):
    print("WRITECHECK FAIL: %s" % why)
    return 1


def move_to_desktop(name):
    import ctypes
    u32 = ctypes.windll.user32
    u32.OpenDesktopW.restype = ctypes.c_void_p
    desk = u32.OpenDesktopW(name, 0, False, 0x01FF)          # DESKTOP_* access for enumerating windows
    if not desk:
        return "OpenDesktopW(%s) failed, error %d" % (name, ctypes.GetLastError())
    u32.SetThreadDesktop.argtypes = [ctypes.c_void_p]
    if not u32.SetThreadDesktop(desk):
        return "SetThreadDesktop(%s) failed, error %d" % (name, ctypes.GetLastError())
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", required=True, help="the package folder (holds app\\bots, ppsspp, runtime)")
    ap.add_argument("--exe", default=None, help="the package PPSSPP (default <package>\\ppsspp\\PPSSPPWindows64.exe)")
    ap.add_argument("--desktop", default=None, help="the desktop PPSSPP runs on, when it is not this one")
    a = ap.parse_args(argv)
    pkg = Path(a.package).resolve()
    sys.path.insert(0, str(pkg / "app" / "bots") if (pkg / "app" / "bots").is_dir() else str(pkg / "bots"))
    from plugin import procmem
    from plugin import names

    exe = Path(a.exe) if a.exe else pkg / "ppsspp" / "PPSSPPWindows64.exe"
    print("writecheck: python %s, %s" % (sys.version.split()[0], sys.platform))
    print("writecheck: package PPSSPP %s" % exe)
    if a.desktop:
        why = move_to_desktop(a.desktop)
        if why:
            return fail(why)
        print("writecheck: moved to desktop %s" % a.desktop)

    if sys.platform == "win32":                    # (elsewhere: the rig's Linux backend, for testing this script)
        pids = procmem._win_pids(str(exe))
        print("writecheck: package PPSSPP processes %s" % pids)
        if len(pids) != 1:
            return fail("need exactly one running package PPSSPP, found %d" % len(pids))
        if procmem._win_main_window(pids[0]) is None:
            return fail("no PPSSPP window visible from this desktop (hidden test desktop? add --desktop ftb2-bots-test)")

    ro = procmem.attach(str(exe), writable=False)
    if ro is None:
        return fail("read-only attach: %s (game not running or not FTB2 UCUS98645?)" % (procmem.last_why or "None"))
    print("writecheck: read-only attach OK, pid %s" % getattr(ro, "pid", "?"))
    ro.close()

    mem = procmem.attach(str(exe), writable=True)
    if mem is None:
        return fail("write attach refused: %s (OpenProcess with VM write rights blocked: Defender / "
                    "Controlled folder access / antivirus?)" % (procmem.last_why or "None"))
    print("writecheck: write attach OK")
    try:
        prof = names.MyName(pkg / "logs" / "writecheck-unused.txt")
        if not prof.find_profile(mem):
            return fail("profile not found in game memory (go to the title screen or main menu, then rerun)")
        name_at = prof.profile_at + 4
        raw = mem.read(name_at, 32)
        end = raw.find(b"\0")
        if end < 0 or end >= 31:
            return fail("profile name fills its 32 bytes: no padding byte to test on")
        pad = name_at + 31
        before = mem.read(pad, 1)
        print("writecheck: profile name %r at 0x%08x, test byte 0x%08x = %s" % (
            raw[:end].decode("utf-8", "replace"), name_at, pad, before.hex()))
        t0 = time.perf_counter()
        try:
            mem.write(pad, b"\x5a")
            got = mem.read(pad, 1)
        finally:
            mem.write(pad, before)                 # always put it back
        back = mem.read(pad, 1)
        ms = (time.perf_counter() - t0) * 1000
        if got != b"\x5a":
            return fail("write did not land: wrote 5a, read back %s" % got.hex())
        if back != before or mem.read(name_at, 32) != raw:
            return fail("restore did not land: byte now %s, was %s" % (back.hex(), before.hex()))
        print("writecheck: wrote 5a, read 5a, restored %s in %.1f ms" % (back.hex(), ms))
        if not mem.alive():
            return fail("PPSSPP exited during the check")
    except PermissionError as e:
        return fail("write refused: %s" % e)
    except Exception as e:                         # noqa: BLE001
        return fail("%s: %s" % (type(e).__name__, e))
    finally:
        mem.close()
    print("WRITECHECK PASS: write and restore through process memory work on this PC")
    return 0


if __name__ == "__main__":
    sys.exit(main())

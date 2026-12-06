"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

Show or set Command Equity and Local Influence in a SOCOM Fireteam Bravo 2 profile save (UCUS98645).

set_ce.py <save folder>                 show the profile
set_ce.py <save folder> --ce 999999     set Command Equity (0..999999, the game's own limits)
set_ce.py <save folder> --li 800        set Local Influence (-50..800, the game's own limits)
        [--keys <psp_keys.json>]        user-supplied PSP/game keys JSON (default: work/save/psp_keys.json)
        [--game-key <32-hex-chars>]     or set FTB2_SAVE_GAME_KEY env var
        [--backup <folder>]             where the untouched copy goes (default: backups\\UCUS98645-<time>
                                        next to this tool, never on the memory stick)

<save folder> is ...\\memstick\\PSP\\SAVEDATA\\UCUS98645 and holds SOCOMFT2.BIN and PARAM.SFO.
The tool refuses to write while a PPSSPP started from the same folder tree is running.

Record (SOCOMFT2.BIN after decryption, 0x11DAC bytes):
  +0x00 u32 version 0x33        +0x04 u32 CRC32 of the record with this field zeroed
  +0x08 16 bytes: MAC address of the console (6 bytes, then zeros)
  +0x18 u32 current profile     +0x30 the profile (0x11D70 bytes)     +0x11DA8 u32 flags
Profile:
  +0x00 u32 0x2A   +0x04 name (32)   +0x24 name again (32)
  +0x119B4 s32 Command Equity (0..999999)   +0x119B8 s32 Local Influence (-50..800)
  +0x119BC 64 x (u32 count, u32 item id): items bought   +0x11BBC u32 how many are used
  +0x11CD3 bit table: customization and extras bought with Command Equity
"""
import argparse
import ctypes
import json
import os
import shutil
import struct
import sys
import time
import zlib
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import psp_save  # noqa: E402

DATA_FILE = "SOCOMFT2.BIN"
RECORD_SIZE = 0x11DAC
VERSION = 0x33
PROFILE = 0x30
PROFILE_SIZE = 0x11D70
CE = 0x119B4
LI = 0x119B8
CE_MAX = 999999
LI_MIN, LI_MAX = -50, 800


def sfo_entries(sfo):
    magic, _ver, keys, data, count = struct.unpack_from("<4sIIII", sfo, 0)
    if magic != b"\0PSF":
        raise SystemExit("PARAM.SFO: not a PSF file")
    out = {}
    for i in range(count):
        key_off, _fmt, size, _room, data_off = struct.unpack_from("<HHIII", sfo, 20 + 16 * i)
        name = sfo[keys + key_off:sfo.index(b"\0", keys + key_off)].decode()
        out[name] = (data + data_off, size)
    return out


def file_list_slot(sfo, entries):
    off, size = entries["SAVEDATA_FILE_LIST"]
    for p in range(off, off + size, 32):
        if sfo[p:p + 13].rstrip(b"\0") == DATA_FILE.encode():
            return p + 13
    raise SystemExit("PARAM.SFO: %s is not in the file list" % DATA_FILE)


def load_game_key(cli_key=None, keys_path=None):
    raw = cli_key or os.environ.get("FTB2_SAVE_GAME_KEY")
    if not raw:
        path = keys_path or os.environ.get("PSP_SAVE_KEYS_FILE") or psp_save.DEFAULT_KEYS_FILE
        if path and os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                raw = data.get("game_key") or data.get("GAME_KEY")
    if not raw:
        raise SystemExit(
            "Missing FTB2 savedata game key. Pass --game-key <32 hex chars>, set FTB2_SAVE_GAME_KEY, "
            "or set 'game_key' in work/save/psp_keys.json (see work/save/psp_keys.example.json)."
        )
    try:
        key = bytes.fromhex(str(raw).strip())
    except ValueError as exc:
        raise SystemExit("Invalid --game-key hex string") from exc
    if len(key) != 16:
        raise SystemExit("Game key must be 16 bytes (32 hex characters)")
    return key


def load(folder, game_key, keys):
    with open(os.path.join(folder, DATA_FILE), "rb") as fh:
        blob = fh.read()
    with open(os.path.join(folder, "PARAM.SFO"), "rb") as fh:
        sfo = fh.read()
    entries = sfo_entries(sfo)
    params = entries["SAVEDATA_PARAMS"][0]
    if sfo[params] != 0x41:
        raise SystemExit("PARAM.SFO: save mode 0x%02x, this tool handles 0x41 only" % sfo[params])
    slot = file_list_slot(sfo, entries)
    if psp_save.file_hash(blob, game_key, keys=keys) != sfo[slot:slot + 16]:
        raise SystemExit("the save file does not match the hash in PARAM.SFO; nothing changed")
    rec = psp_save.decrypt(blob, game_key, keys=keys)
    check(rec)
    return blob, sfo, rec, params, slot


def crc(rec):
    return zlib.crc32(rec[:4] + bytes(4) + rec[8:]) & 0xFFFFFFFF


def check(rec):
    if len(rec) != RECORD_SIZE:
        raise SystemExit("record is %d bytes, expected %d" % (len(rec), RECORD_SIZE))
    version, stored = struct.unpack_from("<II", rec, 0)
    if version != VERSION:
        raise SystemExit("record version 0x%x, expected 0x%x" % (version, VERSION))
    if stored != crc(rec):
        raise SystemExit("record checksum does not match")
    index = struct.unpack_from("<I", rec, 0x18)[0]
    if index != 0 or struct.unpack_from("<I", rec, PROFILE)[0] != 0x2A:
        raise SystemExit("unexpected profile layout (index %d)" % index)


def describe(rec):
    name = rec[PROFILE + 4:PROFILE + 0x24].split(b"\0")[0].decode("latin1")
    ce, li = struct.unpack_from("<ii", rec, PROFILE + CE)
    items = struct.unpack_from("<I", rec, PROFILE + 0x11BBC)[0]
    return "profile %s: Command Equity %d, Local Influence %d, %d items bought" % (name, ce, li, items)


def running_ppsspp(folder):
    """Exe paths of running PPSSPP processes that live in the folder tree above the save."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("prio", ctypes.c_long), ("flags", wintypes.DWORD),
                    ("exe", ctypes.c_wchar * 260)]

    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                               ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    here = os.path.normcase(os.path.abspath(folder))
    found = []
    snap = k32.CreateToolhelp32Snapshot(2, 0)
    entry = Entry()
    entry.dwSize = ctypes.sizeof(Entry)
    more = k32.Process32FirstW(snap, ctypes.byref(entry))
    while more:
        if entry.exe.lower().startswith("ppsspp"):
            path = ""
            handle = k32.OpenProcess(0x1000, False, entry.pid)
            if handle:
                buf = ctypes.create_unicode_buffer(1024)
                size = wintypes.DWORD(1024)
                if k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                    path = buf.value
                k32.CloseHandle(handle)
            root = os.path.normcase(os.path.dirname(path)) if path else ""
            if not root or here.startswith(root + os.sep):
                found.append(path or "pid %d (path not readable)" % entry.pid)
        more = k32.Process32NextW(snap, ctypes.byref(entry))
    k32.CloseHandle(snap)
    return found


def build(rec, sfo, params, slot, ce, li, game_key, keys):
    new = bytearray(rec)
    if ce is not None:
        struct.pack_into("<i", new, PROFILE + CE, ce)
    if li is not None:
        struct.pack_into("<i", new, PROFILE + LI, li)
    struct.pack_into("<I", new, 4, crc(bytes(new)))
    blob = psp_save.encrypt(bytes(new), game_key, os.urandom(16), keys=keys)
    out = bytearray(sfo)
    out[slot:slot + 16] = psp_save.file_hash(blob, game_key, keys=keys)
    return blob, psp_save.sfo_hashes(bytes(out), params, keys=keys), bytes(new)


def main():
    ap = argparse.ArgumentParser(description="Show or set Command Equity and Local Influence in an FTB2 profile save.")
    ap.add_argument("folder")
    ap.add_argument("--ce", type=int)
    ap.add_argument("--li", type=int)
    ap.add_argument("--keys", help="path to user-supplied PSP savedata keys JSON")
    ap.add_argument("--game-key", help="32-hex-char game savedata key (or FTB2_SAVE_GAME_KEY env var)")
    ap.add_argument("--backup")
    args = ap.parse_args()
    folder = os.path.abspath(args.folder)
    try:
        keys = psp_save.load_keys(args.keys)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
    game_key = load_game_key(args.game_key, args.keys)
    blob, sfo, rec, params, slot = load(folder, game_key, keys)
    print(describe(rec))
    if args.ce is None and args.li is None:
        return
    if args.ce is not None and not 0 <= args.ce <= CE_MAX:
        raise SystemExit("--ce must be 0..%d" % CE_MAX)
    if args.li is not None and not LI_MIN <= args.li <= LI_MAX:
        raise SystemExit("--li must be %d..%d" % (LI_MIN, LI_MAX))
    busy = running_ppsspp(folder)
    if busy:
        raise SystemExit("PPSSPP is running from this folder (%s); close it first. Nothing changed." % busy[0])
    new_blob, new_sfo, new_rec = build(rec, sfo, params, slot, args.ce, args.li, game_key, keys)
    # the new files must read back clean before anything on disk changes
    if psp_save.decrypt(new_blob, game_key, keys=keys) != new_rec or len(new_blob) != len(blob) or len(new_sfo) != len(sfo):
        raise SystemExit("self-check failed; nothing changed")
    check(new_rec)
    diff = [i for i in range(RECORD_SIZE) if rec[i] != new_rec[i]]
    allowed = [(4, 8)]
    if args.ce is not None:
        allowed.append((PROFILE + CE, PROFILE + CE + 4))
    if args.li is not None:
        allowed.append((PROFILE + LI, PROFILE + LI + 4))
    if any(not any(a <= i < b for a, b in allowed) for i in diff):
        raise SystemExit("self-check failed (unexpected bytes changed); nothing changed")
    backup = args.backup or os.path.join(os.path.dirname(os.path.abspath(__file__)), "backups", "%s-%s" % (
        os.path.basename(folder), time.strftime("%Y%m%d-%H%M%S")))
    shutil.copytree(folder, backup)
    for name, data in ((DATA_FILE, new_blob), ("PARAM.SFO", new_sfo)):
        tmp = os.path.join(folder, name + ".new")
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, os.path.join(folder, name))
    print("backup: " + backup)
    print(describe(load(folder, game_key, keys)[2]))


if __name__ == "__main__":
    main()

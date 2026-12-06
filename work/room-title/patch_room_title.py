"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

Room title without the "AD HOC: " prefix.

The game builds the room title shown in the lobby with the format string
"AD HOC: %s" (SOCOMPSP.PRX, file offset 0x491BD0, one reference, written with
a 64-byte bounded print). This tool swaps that format for "%s" inside a copy
of the disc image, so the title reads "<name>'s Game" like an online room.
Twelve bytes change, nothing moves, the image keeps its size.

Usage (work copies only, never the original image):
    python -I patch_room_title.py check  <image.iso>
    python -I patch_room_title.py apply  <image.iso>
    python -I patch_room_title.py revert <image.iso>

apply and revert refuse to run when the image is outside work\\, when another
program has it open, or when the bytes found are not the expected ones.
"""
import ctypes
import struct
import sys
from pathlib import Path

SECTOR = 2048
PRX_PATH = ("PSP_GAME", "USRDIR", "SOCOMPSP.PRX")
PRX_SIZE = 6273904
OFFSET = 0x491BD0
ORIGINAL = b"AD HOC: %s\x00\x00"
PATCHED = b"%s" + b"\x00" * 10
WORK = Path(__file__).resolve().parents[1]


def _record(buf, o):
    extent = struct.unpack_from("<I", buf, o + 2)[0]
    size = struct.unpack_from("<I", buf, o + 10)[0]
    nlen = buf[o + 32]
    name = buf[o + 33:o + 33 + nlen].decode("latin1").split(";")[0]
    return extent, size, name


def prx_extent(fh):
    """Byte offset of SOCOMPSP.PRX inside the image."""
    fh.seek(16 * SECTOR)
    pvd = fh.read(SECTOR)
    if pvd[1:6] != b"CD001":
        raise ValueError("not an ISO9660 image")
    extent, size, _ = _record(pvd, 156)
    for part in PRX_PATH:
        fh.seek(extent * SECTOR)
        buf = fh.read(size)
        o = 0
        found = None
        while o < len(buf):
            ln = buf[o]
            if ln == 0:
                o = (o // SECTOR + 1) * SECTOR
                continue
            e, s, name = _record(buf, o)
            if name.upper() == part:
                found = (e, s)
                break
            o += ln
        if found is None:
            raise FileNotFoundError("/".join(PRX_PATH))
        extent, size = found
    if size != PRX_SIZE:
        raise ValueError("SOCOMPSP.PRX has an unexpected size: %d" % size)
    return extent * SECTOR


def state(fh):
    pos = prx_extent(fh) + OFFSET
    fh.seek(pos)
    found = fh.read(len(ORIGINAL))
    if found == ORIGINAL:
        return pos, "original"
    if found == PATCHED:
        return pos, "patched"
    return pos, "unknown: %r" % found


def in_use(path):
    """True when another program holds the file open (Windows sharing check)."""
    if sys.platform != "win32":
        return False
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k32.CreateFileW(str(path), 0xC0000000, 0, None, 3, 0, None)   # read+write, no sharing, open existing
    if handle is None or handle == ctypes.c_void_p(-1).value:
        return True
    k32.CloseHandle(handle)
    return False


def write(path, want_from, want_to):
    path = Path(path).resolve()
    if WORK not in path.parents:
        return "refused: %s is not under %s" % (path, WORK)
    if in_use(path):
        return "refused: the image is open in another program"
    with open(path, "r+b") as fh:
        pos, st = state(fh)
        if st == ("patched" if want_to == PATCHED else "original"):
            return "nothing to do: already %s" % st
        if st != ("original" if want_from == ORIGINAL else "patched"):
            return "refused: bytes at 0x%X are %s" % (pos, st)
        fh.seek(pos)
        fh.write(want_to)
        fh.flush()
        pos, st = state(fh)
    return "done: 0x%X is now %s" % (pos, st)


def main(argv):
    if len(argv) != 3 or argv[1] not in ("check", "apply", "revert"):
        print(__doc__)
        return 2
    if argv[1] == "check":
        with open(argv[2], "rb") as fh:
            pos, st = state(fh)
        print("0x%X: %s" % (pos, st))
        return 0 if not st.startswith("unknown") else 1
    if argv[1] == "apply":
        msg = write(argv[2], ORIGINAL, PATCHED)
    else:
        msg = write(argv[2], PATCHED, ORIGINAL)
    print(msg)
    return 0 if msg.startswith(("done", "nothing")) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

Shared byte-patch engine for SOCOMPSP.PRX inside a copy of the disc image.

A patch is a list of (prx file offset, original bytes, patched bytes). The PRX sits on the
disc as a plain ELF, so a patch changes bytes in place: nothing moves, the image keeps its
size. Each tool that uses this engine is one switch: apply turns it on, revert turns it off.

Rules kept from work\\room-title\\patch_room_title.py: apply and revert refuse an image outside
work\\, an image another program has open, and any bytes that are neither the original nor the
patched ones (so a half-patched or foreign image is never touched).
"""
import ctypes
import struct
import sys
from pathlib import Path

SECTOR = 2048
PRX_PATH = ("PSP_GAME", "USRDIR", "SOCOMPSP.PRX")
PRX_SIZE = 6273904
WORK = Path(__file__).resolve().parents[1]
TEXT_BASE = 0x80          # file offset of the first loaded byte (segment 0)


def addr_to_offset(ghidra_addr, base=0x08804000):
    """PRX file offset of a code or data address as the project's Ghidra listing shows it."""
    return ghidra_addr - base + TEXT_BASE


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


def state(fh, patches):
    """'original', 'patched' or 'unknown: ...' for the whole patch list."""
    base = prx_extent(fh)
    kinds = []
    for off, old, new in patches:
        fh.seek(base + off)
        found = fh.read(len(old))
        if found == old:
            kinds.append("original")
        elif found == new:
            kinds.append("patched")
        else:
            return "unknown: bytes at PRX+0x%X are %s" % (off, found.hex())
    if all(k == "original" for k in kinds):
        return "original"
    if all(k == "patched" for k in kinds):
        return "patched"
    return "unknown: mixed (%d of %d patched)" % (kinds.count("patched"), len(kinds))


def in_use(path):
    """True when another program holds the file open (Windows sharing check)."""
    if sys.platform != "win32":
        return False
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k32.CreateFileW(str(path), 0xC0000000, 0, None, 3, 0, None)   # read+write, no sharing
    if handle is None or handle == ctypes.c_void_p(-1).value:
        return True
    k32.CloseHandle(handle)
    return False


def write(path, patches, to_patched, work=None):
    path = Path(path).resolve()
    work = Path(work).resolve() if work else WORK
    if work not in path.parents:
        return "refused: %s is not under %s" % (path, work)
    if in_use(path):
        return "refused: the image is open in another program"
    want, have = ("patched", "original") if to_patched else ("original", "patched")
    with open(path, "r+b") as fh:
        st = state(fh, patches)
        if st == want:
            return "nothing to do: already %s" % st
        if st != have:
            return "refused: %s" % st
        base = prx_extent(fh)
        for off, old, new in patches:
            fh.seek(base + off)
            fh.write(new if to_patched else old)
        fh.flush()
        st = state(fh, patches)
    return "done: now %s" % st


def main(argv, patches, doc):
    if len(argv) != 3 or argv[1] not in ("check", "apply", "revert"):
        print(doc)
        return 2
    if argv[1] == "check":
        with open(argv[2], "rb") as fh:
            st = state(fh, patches)
        print(st)
        return 0 if not st.startswith("unknown") else 1
    msg = write(argv[2], patches, argv[1] == "apply")
    print(msg)
    return 0 if msg.startswith(("done", "nothing")) else 1

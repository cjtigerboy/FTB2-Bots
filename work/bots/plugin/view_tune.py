"""View and lock-on tuning for the player's own game (FTB510 cam_pullback, FTB511 lock_tune, FTB512 wide_fov).

    python -I view_tune.py check <image>
    python -I view_tune.py apply <image> [cam_pullback] [lock_tune] [wide_fov]
    python -I view_tune.py revert <image>

The launcher calls apply(image, wanted, log) on the package's own disc copy before PPSSPP starts,
with the switches cam_pullback, lock_tune and wide_fov (brain/switches.py).

The values live in the game's own settings file dynamics.rdr (inside PSP_GAME\\USRDIR\\RUN\\AUX_ZRDR.ZDB),
not in the program. Each value is one 8-byte float node of that tree, so a change rewrites 4 bytes in place
and the ZDB entry's CRC-32; nothing moves and the image keeps its size. wide_fov is the one change in the
program (SOCOMPSP.PRX): the camera's field-of-view constant 2.0 becomes 2.5 in the projection setup
(Ghidra 0x08B3977C, lui a2,0x4000 -> 0x4020), so every view is 25% wider: about 65 x 40 degrees becomes
about 78 x 50 degrees. The disc-setup fingerprint (isosetup.py) is unaffected because the launcher applies
this after setup, at each start, and takes it back off when the switch is off. Only the player's game reads these
values: the bots aim in bot code and never use the game's lock-on or camera.

apply sets every tune named on the command line and puts every other one back to the original, so the
launcher can call it with exactly the switches that are on. revert puts everything back. Both refuse an
image outside the folder it is given (the package iso folder), an image another program holds open, and any value that is
neither the original nor one of our tuned values.
"""
import ctypes
import struct
import sys
import zlib
from pathlib import Path

SECTOR = 2048
PRX_PATH = ("PSP_GAME", "USRDIR", "SOCOMPSP.PRX")
PRX_SIZE = 6273904
ZDB_PATH = ("PSP_GAME", "USRDIR", "RUN", "AUX_ZRDR.ZDB")
CHUNK = "dynamics.rdr"
CLEAN_CRC = 0x0209104F          # dynamics.rdr of the US release (UCUS-98645)

# tune name -> {(key path): (original, tuned)}
TUNES = {
    # FTB510: third-person camera sits farther back so more of the player's soldier shows
    "cam_pullback": {
        ("cam_offset_stand_z",): (18.0, 24.0),     # the live player camera (cam_back/side/first_dist
        ("cam_offset_crouch_z",): (18.0, 24.0),    # did nothing in play: rig test 11-19)
        ("cam_offset_prone_z",): (18.0, 24.0),
    },
    # FTB511: the R lock picks up targets in a wider cone and weights the chest over the hips
    "lock_tune": {
        ("TARGET_LOCK_MP", "horizTargetHalfAngleMax"): (35.0, 45.0),
        ("TARGET_LOCK_MP", "vertTargetHalfAngleMax"): (47.0, 55.0),
        ("TARGET_LOCK_MP", "chest_value_max"): (1.5, 3.0),
        ("TARGET_LOCK_MP", "hips_value_max"): (3.0, 1.5),
    },
}


def addr_to_offset(ghidra_addr, base=0x08804000):
    """SOCOMPSP.PRX file offset of an address as the project's Ghidra listing shows it."""
    return ghidra_addr - base + 0x80


# FTB512: wider field of view (program patch; prx file offset, original, tuned)
CODE_TUNES = {
    "wide_fov": [(addr_to_offset(0x08B3977C), bytes.fromhex("0040063c"), bytes.fromhex("2040063c"))],
}
ALL_TUNES = list(TUNES) + list(CODE_TUNES)


def _f(v):
    return struct.pack("<f", v)


def float_nodes(chunk):
    """{key path: byte offset of the float VALUE (node+4)} for every 'key ( float )' in the tree."""
    out = {}

    def walk(off, path):
        typ, cnt, val = struct.unpack_from("<HHI", chunk, off)
        if typ & 0x7F != 4:
            return
        kids = [val + 8 * i for i in range(cnt)]
        for i, k in enumerate(kids):
            t, _c, v = struct.unpack_from("<HHI", chunk, k)
            if t & 0x7F == 3 and i + 1 < len(kids):
                name = chunk[v:chunk.index(b"\0", v)].decode("latin1")
                nt, nc, nv = struct.unpack_from("<HHI", chunk, kids[i + 1])
                if nt & 0x7F == 4:
                    if nc == 1:
                        ft, _, _ = struct.unpack_from("<HHI", chunk, nv)
                        if ft & 0x7F == 2:
                            out[path + (name,)] = nv + 4
                    walk(kids[i + 1], path + (name,))
            elif t & 0x7F == 4:
                walk(k, path)

    walk(0, ())
    return out


def _record(buf, o):
    extent = struct.unpack_from("<I", buf, o + 2)[0]
    size = struct.unpack_from("<I", buf, o + 10)[0]
    nlen = buf[o + 32]
    name = buf[o + 33:o + 33 + nlen].decode("latin1").split(";")[0]
    return extent, size, name


def find_file(fh, parts):
    """(byte offset, size) of a file in an ISO 9660 image."""
    fh.seek(16 * SECTOR)
    pvd = fh.read(SECTOR)
    if pvd[1:6] != b"CD001":
        raise ValueError("not an ISO9660 image")
    extent, size, _ = _record(pvd, 156)
    for part in parts:
        fh.seek(extent * SECTOR)
        buf = fh.read(size)
        o, found = 0, None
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
            raise FileNotFoundError("/".join(parts))
        extent, size = found
    return extent * SECTOR, size


def prx_extent(fh):
    base, size = find_file(fh, PRX_PATH)
    if size != PRX_SIZE:
        raise ValueError("SOCOMPSP.PRX has an unexpected size: %d" % size)
    return base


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


def locate(fh):
    """(entry offset in image, chunk offset in image, chunk size) of dynamics.rdr."""
    base, _size = find_file(fh, ZDB_PATH)
    fh.seek(base)
    head = fh.read(0x100)
    hdr, ent, _ver, _one, data_start = struct.unpack_from("<5I", head, 0)
    count = struct.unpack_from("<I", head, hdr - 4)[0]
    fh.seek(base + hdr)
    table = fh.read(ent * count)
    for i in range(count):
        o = i * ent
        if table[o:o + 64].split(b"\0")[0].decode("latin1") == CHUNK:
            _kind, off, csize = struct.unpack_from("<3I", table, o + 68)
            return base + hdr + o, base + data_start + off, csize
    raise FileNotFoundError(CHUNK)


def plan(fh):
    """(entry offset, chunk offset, chunk bytes, {path: value offset in chunk})."""
    ent, start, size = locate(fh)
    fh.seek(start)
    chunk = bytearray(fh.read(size))
    nodes = float_nodes(chunk)
    for tune in TUNES.values():
        for path in tune:
            if path not in nodes:
                raise KeyError("dynamics.rdr has no %s" % "/".join(path))
    return ent, start, chunk, nodes


def state(fh):
    """{tune: 'original' | 'tuned'} or raises ValueError on foreign bytes."""
    _ent, _start, chunk, nodes = plan(fh)
    out = {}
    for name, tune in TUNES.items():
        kinds = set()
        for path, (old, new) in tune.items():
            got = bytes(chunk[nodes[path]:nodes[path] + 4])
            if got == _f(old):
                kinds.add("original")
            elif got == _f(new):
                kinds.add("tuned")
            else:
                raise ValueError("%s holds %r" % ("/".join(path), struct.unpack("<f", got)[0]))
        out[name] = kinds.pop() if len(kinds) == 1 else "mixed"
    base = prx_extent(fh)
    for name, spots in CODE_TUNES.items():
        kinds = set()
        for off, old, new in spots:
            fh.seek(base + off)
            got = fh.read(len(old))
            if got == old:
                kinds.add("original")
            elif got == new:
                kinds.add("tuned")
            else:
                raise ValueError("%s: program bytes at +0x%X are %s" % (name, off, got.hex()))
        out[name] = kinds.pop() if len(kinds) == 1 else "mixed"
    return out


def write(path, wanted, work):
    """Set exactly the tunes in `wanted`; every other tune goes back to the original. `work` is the
    folder the image must sit in (the package's own iso folder): any other image is refused."""
    path = Path(path).resolve()
    work = Path(work).resolve()
    if work not in path.parents:
        return "refused: %s is not under %s" % (path, work)
    unknown = [w for w in wanted if w not in ALL_TUNES]
    if unknown:
        return "refused: unknown tune %s" % ", ".join(unknown)
    if in_use(path):
        return "refused: the image is open in another program"
    with open(path, "r+b") as fh:
        try:
            before = state(fh)
        except (ValueError, KeyError, FileNotFoundError) as e:
            return "refused: %s" % e
        ent, start, chunk, nodes = plan(fh)
        for name, tune in TUNES.items():
            for p, (old, new) in tune.items():
                chunk[nodes[p]:nodes[p] + 4] = _f(new if name in wanted else old)
        crc = zlib.crc32(bytes(chunk)) & 0xFFFFFFFF
        if not wanted and crc != CLEAN_CRC:
            return "refused: the settings file differs from the US release in other places"
        changed = {n: s for n, s in before.items() if s != ("tuned" if n in wanted else "original")}
        if not changed:
            return "nothing to do: %s" % (", ".join(sorted(wanted)) or "all original")
        fh.seek(start)
        fh.write(chunk)
        fh.seek(ent + 80)                       # entry: name[64] tag[4] kind offset size HASH
        fh.write(struct.pack("<I", crc))
        base = prx_extent(fh)
        for name, spots in CODE_TUNES.items():
            for off, old, new in spots:
                fh.seek(base + off)
                fh.write(new if name in wanted else old)
        fh.flush()
        after = state(fh)
    return "done: " + ", ".join("%s %s" % (n, s) for n, s in sorted(after.items()))


def apply(iso, wanted, log):
    """Launcher hook: the package's disc copy gets exactly the tunes switched on. Never raises; a
    refusal only means the game starts with what the image already holds."""
    try:
        msg = write(iso, sorted(wanted), Path(iso).resolve().parent)
    except Exception as e:                          # noqa: BLE001
        msg = "failed: %r" % (e,)
    log("view tune (%s): %s" % (", ".join(sorted(wanted)) or "all off", msg))
    return msg


def main(argv):
    if len(argv) < 3 or argv[1] not in ("check", "apply", "revert"):
        print(__doc__)
        return 2
    if argv[1] == "check":
        with open(argv[2], "rb") as fh:
            try:
                st = state(fh)
            except (ValueError, KeyError, FileNotFoundError) as e:
                print("unknown: %s" % e)
                return 1
        print(", ".join("%s %s" % (n, s) for n, s in sorted(st.items())))
        return 0
    msg = write(argv[2], argv[3:] if argv[1] == "apply" else [], Path(argv[2]).resolve().parent)
    print(msg)
    return 0 if msg.startswith(("done", "nothing")) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

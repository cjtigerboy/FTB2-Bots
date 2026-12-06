"""FTB510-512 view_tune: finds the values in a disc image, applies and reverts exactly, refuses foreign bytes."""
import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from plugin import view_tune as vt  # noqa: E402

SECTOR = 2048


def rdr_tree(entries):
    """A ZRDR tree: root list of [key, (value)] pairs; a value may be a float or a nested entries list."""
    nodes, strings = [], bytearray()

    def string(s):
        off = len(strings)
        strings.extend(s.encode() + b"\0")
        return off

    def lst(items):                       # items already node tuples; returns index of the list's first child
        first = len(nodes)
        nodes.extend(items)
        return first

    def build(pairs):
        kids = []
        for k, v in pairs:
            kids.append(("s", string(k)))
            if isinstance(v, list):
                kids.append(("l", build(v)))
            else:
                kids.append(("l", [("f", v)]))
        return kids

    # flatten: every list is (kind 'L', children) placed after the root
    out = []

    def place(children):
        idx = len(out)
        out.extend([None] * len(children))
        for i, c in enumerate(children):
            if c[0] == "l":
                sub = place(c[1])
                out[idx + i] = ("L", sub, len(c[1]))
            else:
                out[idx + i] = c
        return idx

    top = build(entries)
    out.append(None)                      # root node
    first = place(top)
    out[0] = ("L", first, len(top))
    base_str = 8 * len(out)
    buf = bytearray()
    for n in out:
        if n[0] == "L":
            buf += struct.pack("<HHI", 4, n[2], 8 * n[1])
        elif n[0] == "s":
            buf += struct.pack("<HHI", 3, 0, base_str + n[1])
        else:
            buf += struct.pack("<HHf", 2, 0, n[1])
    return bytes(buf + strings)


def zdb(chunk):
    hdr, ent = 0xC8, 0x58
    data_start = hdr + ent
    head = bytearray(hdr)
    struct.pack_into("<7I", head, 0, hdr, ent, 7, 1, data_start, len(chunk), 0)
    struct.pack_into("<I", head, hdr - 4, 1)
    e = bytearray(ent)
    e[0:12] = b"dynamics.rdr"
    e[64:68] = b"ZRDR"
    struct.pack_into("<5I", e, 68, 2, 0, len(chunk), zlib.crc32(chunk) & 0xFFFFFFFF, 0)
    return bytes(head + e + chunk)


def image(prx, zdbfile):
    def rec(name, extent, size, is_dir):
        n = name.encode()
        ln = 33 + len(n) + (1 - len(n) % 2)
        r = bytearray(ln)
        r[0] = ln
        struct.pack_into("<I", r, 2, extent)
        struct.pack_into("<I", r, 10, size)
        r[25] = 2 if is_dir else 0
        r[32] = len(n)
        r[33:33 + len(n)] = n
        return bytes(r)
    root, game, usr, run, z, data = 20, 21, 22, 23, 24, 30
    img = bytearray(SECTOR * data + len(prx) + SECTOR)
    pvd = bytearray(SECTOR)
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    pvd[156:156 + 34] = rec("\x00", root, SECTOR, True)[:34].ljust(34, b"\0")
    img[16 * SECTOR:17 * SECTOR] = pvd
    img[root * SECTOR:root * SECTOR + 80] = rec("PSP_GAME", game, SECTOR, True).ljust(80, b"\0")
    img[game * SECTOR:game * SECTOR + 80] = rec("USRDIR", usr, SECTOR, True).ljust(80, b"\0")
    d = rec("RUN", run, SECTOR, True) + rec("SOCOMPSP.PRX;1", data, len(prx), False)
    img[usr * SECTOR:usr * SECTOR + len(d)] = d
    r = rec("AUX_ZRDR.ZDB;1", z, len(zdbfile), False)
    img[run * SECTOR:run * SECTOR + len(r)] = r
    img[z * SECTOR:z * SECTOR + len(zdbfile)] = zdbfile
    img[data * SECTOR:data * SECTOR + len(prx)] = prx
    return bytes(img)


def clean_parts():
    pairs = [("cam_back_dist", 13.0), ("cam_offset_stand_x", 2.0), ("cam_offset_stand_z", 18.0),
             ("cam_offset_crouch_z", 18.0), ("cam_offset_prone_z", 18.0),
             ("TARGET_LOCK_SP", [("horizTargetHalfAngleMax", 35.0)]),
             ("TARGET_LOCK_MP", [("head_value_max", 0.4), ("chest_value_max", 1.5), ("hips_value_max", 3.0),
                                 ("horizTargetHalfAngleMax", 35.0), ("vertTargetHalfAngleMax", 47.0)])]
    chunk = rdr_tree(pairs)
    prx = bytearray(vt.PRX_SIZE)
    for spots in vt.CODE_TUNES.values():
        for off, old, _new in spots:
            prx[off:off + len(old)] = old
    return bytes(prx), chunk


class ViewTuneTest(unittest.TestCase):
    def setUp(self):
        prx, chunk = clean_parts()
        self.saved_crc = vt.CLEAN_CRC
        vt.CLEAN_CRC = zlib.crc32(chunk) & 0xFFFFFFFF
        self.tmp = tempfile.mkdtemp()
        self.iso = Path(self.tmp) / "FTB2.iso"
        self.clean = image(prx, zdb(chunk))
        self.iso.write_bytes(self.clean)

    def tearDown(self):
        vt.CLEAN_CRC = self.saved_crc
        self.iso.unlink()
        os.rmdir(self.tmp)

    def state(self):
        with open(self.iso, "rb") as fh:
            return vt.state(fh)

    def value(self, path):
        with open(self.iso, "rb") as fh:
            _ent, start, chunk, nodes = vt.plan(fh)
        return struct.unpack_from("<f", chunk, nodes[path])[0]

    def test_finds_every_value(self):
        self.assertEqual(self.state(), {"cam_pullback": "original", "lock_tune": "original", "wide_fov": "original"})

    def test_apply_some_then_revert_is_exact(self):
        msg = vt.write(self.iso, ["cam_pullback", "wide_fov"], self.tmp)
        self.assertTrue(msg.startswith("done"), msg)
        self.assertEqual(self.state(), {"cam_pullback": "tuned", "lock_tune": "original", "wide_fov": "tuned"})
        self.assertEqual(self.value(("cam_offset_stand_z",)), 24.0)
        self.assertEqual(self.value(("cam_back_dist",)), 13.0)
        self.assertEqual(self.value(("TARGET_LOCK_SP", "horizTargetHalfAngleMax")), 35.0)   # single player untouched
        with open(self.iso, "rb") as fh:                   # the entry CRC follows the tuned chunk
            ent, start, chunk, _ = vt.plan(fh)
            fh.seek(ent + 80)
            self.assertEqual(struct.unpack("<I", fh.read(4))[0], zlib.crc32(bytes(chunk)) & 0xFFFFFFFF)
        self.assertTrue(vt.write(self.iso, ["lock_tune"], self.tmp).startswith("done"))
        self.assertEqual(self.state(), {"cam_pullback": "original", "lock_tune": "tuned", "wide_fov": "original"})
        self.assertEqual(self.value(("TARGET_LOCK_MP", "chest_value_max")), 3.0)
        self.assertTrue(vt.write(self.iso, [], self.tmp).startswith("done"))
        self.assertEqual(self.iso.read_bytes(), self.clean)
        self.assertTrue(vt.write(self.iso, [], self.tmp).startswith("nothing"))

    def test_refuses_outside_folder_unknown_and_foreign(self):
        self.assertTrue(vt.write(self.iso, ["wide_fov"], HERE).startswith("refused"))
        self.assertTrue(vt.write(self.iso, ["zoom_hack"], self.tmp).startswith("refused"))
        b = bytearray(self.clean)
        with open(self.iso, "rb") as fh:
            _ent, start, _chunk, nodes = vt.plan(fh)
        struct.pack_into("<f", b, start + nodes[("cam_offset_prone_z",)], 99.0)
        self.iso.write_bytes(bytes(b))
        self.assertTrue(vt.write(self.iso, ["cam_pullback"], self.tmp).startswith("refused"))
        self.assertEqual(self.iso.read_bytes(), bytes(b))

    def test_apply_hook_never_raises(self):
        lines = []
        vt.apply(Path(self.tmp) / "missing.iso", ["wide_fov"], lines.append)
        self.assertTrue(lines and "failed" in lines[0])


if __name__ == "__main__":
    unittest.main()

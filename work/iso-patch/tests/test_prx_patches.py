"""The package image patches: well formed, and the engine applies and reverts them exactly."""
import io
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import prx_patch  # noqa: E402
import patch_menu_modes  # noqa: E402

SECTOR = 2048


def fake_image(prx):
    """A minimal ISO9660 image holding PSP_GAME/USRDIR/SOCOMPSP.PRX = prx."""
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
    root, game, usr, data = 20, 21, 22, 23
    img = bytearray(SECTOR * data + len(prx) + SECTOR)
    pvd = bytearray(SECTOR)
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    pvd[156:156 + 34] = rec("\x00", root, SECTOR, True)[:34].ljust(34, b"\0")
    img[16 * SECTOR:17 * SECTOR] = pvd
    img[root * SECTOR:root * SECTOR + 80] = rec("PSP_GAME", game, SECTOR, True).ljust(80, b"\0")
    img[game * SECTOR:game * SECTOR + 80] = rec("USRDIR", usr, SECTOR, True).ljust(80, b"\0")
    img[usr * SECTOR:usr * SECTOR + 80] = rec("SOCOMPSP.PRX;1", data, len(prx), False).ljust(80, b"\0")
    img[data * SECTOR:data * SECTOR + len(prx)] = prx
    return bytes(img)


class PatchListTest(unittest.TestCase):
    def test_menu_patches_well_formed(self):
        seen = []
        for off, old, new in patch_menu_modes.PATCHES:
            self.assertEqual(len(old), len(new))
            self.assertNotEqual(old, new)
            self.assertEqual(off % 4, 0)
            self.assertLess(off + len(old), prx_patch.PRX_SIZE)
            for a, b in seen:
                self.assertTrue(off + len(old) <= a or b <= off, "patches overlap")
            seen.append((off, off + len(old)))

    def test_menu_filter_keeps_only_demolition(self):
        # each filter copy now compares the type against 0x0800 (2, Demolition) only
        for off, old, new in patch_menu_modes.PATCHES[:4]:
            imms = {struct.unpack_from("<I", new, i)[0] & 0xFFFF for i in range(0, len(new), 4)
                    if struct.unpack_from("<I", new, i)[0] >> 26 == 0x0D}
            self.assertEqual(imms - {0}, {0x0800})

    def test_apply_and_revert_round_trip(self):
        prx = bytearray(prx_patch.PRX_SIZE)
        for off, old, _new in patch_menu_modes.PATCHES:
            prx[off:off + len(old)] = old
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            path = work / "FTB2.iso"
            path.write_bytes(fake_image(bytes(prx)))
            before = path.read_bytes()
            with open(path, "rb") as fh:
                self.assertEqual(prx_patch.state(fh, patch_menu_modes.PATCHES), "original")
            self.assertTrue(prx_patch.write(path, patch_menu_modes.PATCHES, True, work).startswith("done"))
            with open(path, "rb") as fh:
                self.assertEqual(prx_patch.state(fh, patch_menu_modes.PATCHES), "patched")
            self.assertEqual(len(path.read_bytes()), len(before))
            self.assertTrue(prx_patch.write(path, patch_menu_modes.PATCHES, False, work).startswith("done"))
            self.assertEqual(path.read_bytes(), before)

    def test_refuses_outside_work_and_foreign_bytes(self):
        prx = bytearray(prx_patch.PRX_SIZE)       # all zero: neither original nor patched
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            path = work / "FTB2.iso"
            path.write_bytes(fake_image(bytes(prx)))
            self.assertTrue(prx_patch.write(path, patch_menu_modes.PATCHES, True, work).startswith("refused"))
            other = Path(tmp) / "FTB2.iso"
            other.write_bytes(b"x")
            self.assertTrue(prx_patch.write(other, patch_menu_modes.PATCHES, True, work).startswith("refused"))


if __name__ == "__main__":
    unittest.main()

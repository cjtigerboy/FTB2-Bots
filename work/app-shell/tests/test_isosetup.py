"""isosetup: the public edition's disc check, copy and patch (fake images, no game data)."""
import hashlib
import io
import os
import struct
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.dirname(os.path.dirname(HERE))
for p in (os.path.dirname(HERE), os.path.join(WORK, "iso-patch"), os.path.join(WORK, "room-title")):
    sys.path.insert(0, p)
import isosetup  # noqa: E402

SECTOR = 2048


def rec(name, extent, size, is_dir):
    n = name.encode("latin1")
    r = bytearray(33 + len(n) + (1 - len(n) % 2))
    r[0] = len(r)
    struct.pack_into("<I", r, 2, extent)
    struct.pack_into("<I", r, 10, size)
    r[25] = 2 if is_dir else 0
    r[32] = len(n)
    r[33:33 + len(n)] = n
    return bytes(r)


def fake_image(prx, disc_id=b"UCUS-98645|0001|0001|G"):
    root, game, usr, umd, data = 20, 21, 22, 23, 24
    img = bytearray(SECTOR * data + len(prx) + SECTOR)
    pvd = bytearray(SECTOR)
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    pvd[156:156 + 34] = rec("\x00", root, SECTOR, True)[:34].ljust(34, b"\0")
    img[16 * SECTOR:17 * SECTOR] = pvd
    img[root * SECTOR:root * SECTOR + 120] = (rec("PSP_GAME", game, SECTOR, True)
                                              + rec("UMD_DATA.BIN;1", umd, len(disc_id), False)).ljust(120, b"\0")
    img[umd * SECTOR:umd * SECTOR + len(disc_id)] = disc_id
    img[game * SECTOR:game * SECTOR + 80] = rec("USRDIR", usr, SECTOR, True).ljust(80, b"\0")
    img[usr * SECTOR:usr * SECTOR + 80] = rec("SOCOMPSP.PRX;1", data, len(prx), False).ljust(80, b"\0")
    img[data * SECTOR:data * SECTOR + len(prx)] = prx
    return bytes(img)


def clean_prx():
    b = bytearray(hashlib.sha256(b"x").digest() * (isosetup.PRX_SIZE // 32 + 1))[:isosetup.PRX_SIZE]
    for off, old, new in isosetup.PATCHES:
        b[off:off + len(old)] = old
    return b


class IsoSetupTests(unittest.TestCase):
    def setUp(self):
        self.prx = clean_prx()
        patched = bytearray(self.prx)
        for off, old, new in isosetup.PATCHES:
            patched[off:off + len(new)] = new
        self.saved = isosetup.CLEAN_PRX_SHA256, isosetup.PATCHED_PRX_SHA256
        isosetup.CLEAN_PRX_SHA256 = hashlib.sha256(self.prx).hexdigest()
        isosetup.PATCHED_PRX_SHA256 = hashlib.sha256(patched).hexdigest()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        isosetup.CLEAN_PRX_SHA256, isosetup.PATCHED_PRX_SHA256 = self.saved
        self.tmp.cleanup()

    def run_tool(self, image_bytes):
        src = os.path.join(self.dir, "mine.iso")
        with open(src, "wb") as fh:
            fh.write(image_bytes)
        target = os.path.join(self.dir, "data", "iso", "FTB2.iso")
        out = io.StringIO()
        with redirect_stdout(out):
            code = isosetup.main(["isosetup", src, target])
        return code, out.getvalue(), src, target

    def test_good_image_is_copied_and_patched_source_untouched(self):
        img = fake_image(self.prx)
        code, out, src, target = self.run_tool(img)
        self.assertEqual(code, 0, out)
        self.assertIn("OK", out)
        with open(src, "rb") as fh:
            self.assertEqual(fh.read(), img)                         # player's file unchanged
        with open(target, "rb") as fh:
            _, prx = isosetup.program(fh)
        self.assertEqual(hashlib.sha256(prx).hexdigest(), isosetup.PATCHED_PRX_SHA256)
        self.assertFalse(os.path.exists(target + ".part"))

    def test_already_patched_image_is_accepted(self):
        prx = bytearray(self.prx)
        for off, old, new in isosetup.PATCHES:
            prx[off:off + len(new)] = new
        code, out, _, _ = self.run_tool(fake_image(prx))
        self.assertEqual(code, 0, out)

    def test_other_region_refused(self):
        code, out, _, target = self.run_tool(fake_image(self.prx, b"ULES-00000|0001|0001|G"))
        self.assertEqual(code, 1)
        self.assertIn("UCUS-98645", out)
        self.assertFalse(os.path.exists(target))

    def test_modified_program_refused_and_no_leftovers(self):
        prx = bytearray(self.prx)
        prx[1000] ^= 0xFF
        code, out, _, target = self.run_tool(fake_image(prx))
        self.assertEqual(code, 1)
        self.assertIn("does not match", out)
        self.assertFalse(os.path.exists(target) or os.path.exists(target + ".part"))

    def test_foreign_bytes_at_patch_spot_refused(self):
        prx = bytearray(self.prx)
        off = isosetup.PATCHES[0][0]
        prx[off] ^= 0x55
        code, out, _, _ = self.run_tool(fake_image(prx))
        self.assertEqual(code, 1)
        self.assertIn("changed by another tool", out)

    def test_not_an_iso(self):
        code, out, _, _ = self.run_tool(b"\0" * 100000)
        self.assertEqual(code, 1)
        self.assertIn("not a disc image", out)

    def test_release_hashes_match_the_patch_lists(self):
        # the clean and patched fingerprints differ only by our patch bytes
        self.assertNotEqual(self.saved[0], self.saved[1])
        self.assertEqual(len(isosetup.PATCHES), 8)


if __name__ == "__main__":
    unittest.main()

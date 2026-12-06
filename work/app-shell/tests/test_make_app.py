"""make_app: PPSSPP's recent-games list is cleared where the portable PPSSPP keeps its ini."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "launcher", "tools"))
import make_app  # noqa: E402

INI = ("[General]\r\nCurrentDirectory = x\r\n[Recent]\r\nMaxRecent = 60\r\n"
       "FileName0 = C:\\a\\ftb2-bots\\iso\\FTB2.iso\r\nFileName1 = C:\\a\\ftb2-app\\data\\iso\\FTB2.iso\r\n"
       "[Graphics]\r\nInternalResolution = 6\r\n")


class CleanRecentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ppsspp = Path(self.tmp.name) / "ppsspp"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel):
        p = self.ppsspp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(INI, encoding="utf-8")
        return p

    def test_memstick_ini_is_cleared(self):
        p = self.write(Path("memstick") / "PSP" / "SYSTEM" / "ppsspp.ini")
        self.assertEqual(make_app.clean_ppsspp_inis(self.ppsspp), 2)
        text = p.read_text(encoding="utf-8")
        self.assertNotIn("FileName", text)
        for keep in ("MaxRecent = 60", "InternalResolution = 6", "CurrentDirectory = x", "[Recent]"):
            self.assertIn(keep, text)

    def test_both_places_and_missing_files(self):
        self.assertEqual(make_app.clean_ppsspp_inis(self.ppsspp), 0)      # no ini at all: nothing to do
        self.write(Path("memstick") / "PSP" / "SYSTEM" / "ppsspp.ini")
        self.write("ppsspp.ini")
        self.assertEqual(make_app.clean_ppsspp_inis(self.ppsspp), 4)
        self.assertEqual(make_app.clean_ppsspp_inis(self.ppsspp), 0)      # second run: already clean

    def test_build_uses_the_memstick_path(self):
        src = Path(make_app.__file__).read_text(encoding="utf-8")
        self.assertIn("clean_ppsspp_inis(data / \"ppsspp\")", src)
        self.assertEqual(make_app.PPSSPP_INIS[0].as_posix(), "memstick/PSP/SYSTEM/ppsspp.ini")


class NameFileTests(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "bots"))
        from plugin import names
        self.names = names
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.pkg, self.app = d / "pkg-my-name.txt", d / "my-name.txt"
        self.custom = "tag: {*1}!{*2}FXH{*1}!\nfps: 3\nprofile: on\n{*1}Play{*2}er\n{*2}Play{*1}er\n"

    def tearDown(self):
        self.tmp.cleanup()

    def test_auto_made_app_copy_gives_way_to_the_package(self):
        self.pkg.write_text(self.custom, encoding="utf-8")
        self.app.write_text(self.names.template("Player"), encoding="utf-8")
        self.assertIn("restored", make_app.carry_name_file(self.pkg, self.app))
        self.assertEqual(self.app.read_text(encoding="utf-8"), self.custom)
        self.assertTrue(self.app.with_name("my-name.txt.auto-old").exists())

    def test_edited_app_copy_is_kept(self):
        self.pkg.write_text(self.custom, encoding="utf-8")
        edited = self.names.template("Player").replace("fps: 2", "fps: 4")
        self.app.write_text(edited, encoding="utf-8")
        self.assertIn("kept", make_app.carry_name_file(self.pkg, self.app))
        self.assertEqual(self.app.read_text(encoding="utf-8"), edited)

    def test_missing_and_same(self):
        self.pkg.write_text(self.custom, encoding="utf-8")
        self.assertIn("copied", make_app.carry_name_file(self.pkg, self.app))
        self.assertIn("same", make_app.carry_name_file(self.pkg, self.app))
        self.assertTrue(make_app.untouched_template(self.names.template("Player")))
        self.assertFalse(make_app.untouched_template(self.custom))


if __name__ == "__main__":
    unittest.main()

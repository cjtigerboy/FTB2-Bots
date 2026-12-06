"""FTB354 controller feel: the package PPSSPP's analog stick shaped like the PSP nub, behind the
switch psp_stick, with the values PPSSPP had put back when it is switched off. No PPSSPP is started.

  python -m unittest discover -s tests -t .      (from work/launcher)
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ftb2bots import ppsspp, session                # noqa: E402

BEFORE = "\r\n".join([
    "[General]", "WindowX = 472",
    "[Control]", "AllowXInput = True", "AnalogDeadzone = 0.150000", "AnalogSensitivity = 1.100000",
    "[Network]", "EnableWlan = False",
]) + "\r\n"


def values(text):
    return ppsspp._ini_values(text)


class PspStickTest(unittest.TestCase):
    def test_on_by_default(self):
        on = values(ppsspp.build_ini({"graphics": "best"}, BEFORE))
        self.assertEqual(on[("Control", "AnalogIsCircular")], "True")
        self.assertEqual(on[("Control", "AnalogDeadzone")], "0.100000")
        self.assertEqual(on[("Control", "AnalogInverseDeadzone")], "0.000000")
        self.assertEqual(on[("Control", "AnalogSensitivity")], "1.050000")
        self.assertEqual(on[("Control", "AllowXInput")], "True")       # the rest of Control is left alone

    def test_off_leaves_control_alone(self):
        off = values(ppsspp.build_ini({"graphics": "best", "psp_stick": False}, BEFORE))
        self.assertEqual(off[("Control", "AnalogDeadzone")], "0.150000")
        self.assertNotIn(("Control", "AnalogIsCircular"), off)

    def test_the_switch_goes_both_ways(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            system = ppsspp.system_dir(root)
            system.mkdir(parents=True)
            ini = system / "ppsspp.ini"
            ini.write_bytes(b"\xef\xbb\xbf" + BEFORE.encode("utf-8"))
            ppsspp.write_ini(root, {"graphics": "best"})
            self.assertEqual(values(ini.read_text(encoding="utf-8-sig"))[("Control", "AnalogDeadzone")], "0.100000")
            self.assertTrue((system / "stick-before.json").exists())
            ppsspp.write_ini(root, {"graphics": "best", "psp_stick": False})
            off = values(ini.read_text(encoding="utf-8-sig"))
            self.assertEqual(off[("Control", "AnalogDeadzone")], "0.150000")
            self.assertEqual(off[("Control", "AnalogSensitivity")], "1.100000")
            self.assertNotIn(("Control", "AnalogIsCircular"), off)       # PPSSPP had no line: its default is back
            self.assertFalse((system / "stick-before.json").exists())

    def test_switch_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertTrue(session.package_switch(root, "psp_stick"))
            (root / "switches.json").write_text(json.dumps({"psp_stick": False}), encoding="utf-8")
            self.assertFalse(session.package_switch(root, "psp_stick"))
            (root / "switches.json").write_text("{broken", encoding="utf-8")
            self.assertTrue(session.package_switch(root, "psp_stick"))


if __name__ == "__main__":
    unittest.main()

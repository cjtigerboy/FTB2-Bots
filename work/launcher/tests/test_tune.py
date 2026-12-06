"""The PPSSPP tune of the one-folder version: what it sets, what it never touches, and that the
switch goes both ways. No PPSSPP is started.

  python -m unittest discover -s tests -t .      (from work/launcher)
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ftb2bots import ppsspp                          # noqa: E402

BEFORE = "\r\n".join([
    "[General]", "Enable Logging = True", "EnablePlugins = True", "ReportingHost = default", "WindowX = 472",
    "[Graphics]", "ReplaceTextures = True", "TexScalingLevel = 3", "DisplayRefreshRate = 144",
    "[Network]", "EnableWlan = False", "proAdhocServer = socom.cc", "sMACAddress = 08:21:c4:09:dc:ea",
    "[Control]", "AllowXInput = True", "AllowDInput = True", "AllowHIDInput = True",
    "[CPU]", "HideSlowWarnings = False",
]) + "\r\n"


def values(text):
    return ppsspp._ini_values(text)


class TuneTest(unittest.TestCase):
    def test_what_the_tune_sets(self):
        on = values(ppsspp.build_ini({"graphics": "best"}, BEFORE))
        self.assertEqual(on[("General", "Enable Logging")], "False")
        self.assertEqual(on[("General", "EnablePlugins")], "False")
        self.assertEqual(on[("General", "ReportingHost")], "")          # nothing reported to PPSSPP's server
        self.assertEqual(on[("Graphics", "ReplaceTextures")], "False")
        self.assertEqual(on[("Graphics", "iShowStatusFlags")], "0")
        self.assertEqual(on[("CPU", "HideSlowWarnings")], "True")
        self.assertEqual(on[("CPU", "CPUSpeed")], "0")
        self.assertEqual(on[("Achievements", "AchievementsEnable")], "False")

    def test_what_it_leaves_alone(self):
        on = values(ppsspp.build_ini({"graphics": "best"}, BEFORE))
        off = values(ppsspp.build_ini({"graphics": "best", "tune": False}, BEFORE))
        for key in (("Control", "AllowXInput"), ("Control", "AllowDInput"), ("Control", "AllowHIDInput"),
                    ("Graphics", "DisplayRefreshRate"), ("General", "WindowX"), ("Network", "sMACAddress")):
            self.assertEqual(on[key], values(BEFORE)[key])
            self.assertEqual(off[key], values(BEFORE)[key])
        for key, value in ppsspp.NETWORK:                               # the network lines are the launcher's
            self.assertEqual(on[("Network", key)], value)               # with the tune on and off alike
            self.assertEqual(off[("Network", key)], value)
        self.assertFalse(any(section == "Network" for section in ppsspp.TUNE))
        self.assertFalse(any(section == "Control" for section in ppsspp.TUNE))

    def test_presets_win_over_the_tune(self):
        test = values(ppsspp.build_ini({"graphics": "test"}, BEFORE))
        self.assertEqual(test[("Graphics", "SoftwareRenderer")], "True")
        best = values(ppsspp.build_ini({"graphics": "best"}, BEFORE))
        self.assertEqual(best[("Graphics", "GraphicsBackend")], "3 (VULKAN)")

    def test_resolution_best_and_standard(self):
        """FTB271: best draws at 6x on a 1080p screen (8x at 1440p, 10x at 2160p); standard keeps the
        earlier 4x / 6x / 8x; both are Vulkan with 4x MSAA and 16x filtering, no texture scaling."""
        old = ppsspp._screen_height
        try:
            for height, best, standard in ((1080, "6", "4"), (1440, "8", "6"), (2160, "10", "8")):
                ppsspp._screen_height = lambda h=height: h
                b = values(ppsspp.build_ini({"graphics": "best"}, BEFORE))
                s = values(ppsspp.build_ini({"graphics": "standard"}, BEFORE))
                self.assertEqual(b[("Graphics", "InternalResolution")], best)
                self.assertEqual(s[("Graphics", "InternalResolution")], standard)
                for v in (b, s):
                    self.assertEqual(v[("Graphics", "GraphicsBackend")], "3 (VULKAN)")
                    self.assertEqual(v[("Graphics", "MultiSampleLevel")], "2")
                    self.assertEqual(v[("Graphics", "AnisotropyLevel")], "4")
                    self.assertEqual(v[("Graphics", "TexScalingLevel")], "1")
        finally:
            ppsspp._screen_height = old

    def test_off_changes_nothing_of_the_tuned_keys(self):
        off = values(ppsspp.build_ini({"graphics": "best", "tune": False}, BEFORE))
        self.assertEqual(off[("General", "Enable Logging")], "True")
        self.assertEqual(off[("General", "ReportingHost")], "default")
        self.assertEqual(off[("Graphics", "ReplaceTextures")], "True")
        self.assertEqual(off[("CPU", "HideSlowWarnings")], "False")

    def test_the_switch_goes_both_ways(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            system = ppsspp.system_dir(root)
            system.mkdir(parents=True)
            ini = system / "ppsspp.ini"
            ini.write_bytes(b"\xef\xbb\xbf" + BEFORE.encode("utf-8"))
            ppsspp.write_ini(root, {"graphics": "best"})                # tune on (the default)
            on = values(ini.read_text(encoding="utf-8-sig"))
            self.assertEqual(on[("General", "Enable Logging")], "False")
            self.assertTrue((system / "tune-before.json").exists())
            ppsspp.write_ini(root, {"graphics": "best"})                # a second start keeps the first record
            ppsspp.write_ini(root, {"graphics": "best", "tune": False})  # switched off: back as it was
            off = values(ini.read_text(encoding="utf-8-sig"))
            self.assertEqual(off[("General", "Enable Logging")], "True")
            self.assertEqual(off[("General", "ReportingHost")], "default")
            self.assertEqual(off[("Graphics", "ReplaceTextures")], "True")
            self.assertEqual(off[("CPU", "HideSlowWarnings")], "False")
            self.assertFalse((system / "tune-before.json").exists())
            self.assertEqual(off[("Network", "proAdhocServer")], "127.0.0.1")   # the launcher's lines stay


if __name__ == "__main__":
    unittest.main()

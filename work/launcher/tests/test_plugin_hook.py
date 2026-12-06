"""FTB355/FTB363: the launcher's side of the plugin host. The host reads the package PPSSPP's
process memory, so the debugger stays OFF for it (each debugger request stops the emulated
CPU); only the self-test turns the debugger on, and the host never runs beside the self-test.

  python -m unittest discover -s tests -t .      (from work/launcher)
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ftb2bots import ppsspp, session                # noqa: E402


def values(text):
    return ppsspp._ini_values(text)


class PluginHookTest(unittest.TestCase):
    def test_debugger_stays_off_with_the_host(self):
        on = values(ppsspp.build_ini({"graphics": "best", "plugin_host": True}, ""))
        self.assertEqual(on[("General", "RemoteDebuggerOnStartup")], "False")

    def test_debugger_off_without_it(self):
        off = values(ppsspp.build_ini({"graphics": "best"}, ""))
        self.assertEqual(off[("General", "RemoteDebuggerOnStartup")], "False")

    def test_self_test_keeps_its_port_and_no_host(self):
        t = values(ppsspp.build_ini({"graphics": "test", "debugger_port": 45001}, ""))
        self.assertEqual(t[("General", "RemoteISOPort")], "45001")
        self.assertEqual(t[("General", "RemoteDebuggerOnStartup")], "True")
        self.assertIsNone(session.start_plugins(Path("."), {"debugger_port": 45001, "plugin_host": True}, print))
        self.assertIsNone(session.start_plugins(Path("."), {}, print))


if __name__ == "__main__":
    unittest.main()

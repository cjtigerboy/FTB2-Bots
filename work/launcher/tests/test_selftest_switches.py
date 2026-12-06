"""FTB485: the self-test pins the chance draws it must not wait on to off, and they are real switch names."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "bots"))

from ftb2bots import session                         # noqa: E402
from brain import switches                           # noqa: E402


class SelftestSwitches(unittest.TestCase):
    def test_names(self):
        self.assertIn("lobby_life", session.SELFTEST_OFF)
        self.assertIn("mid_drop", session.SELFTEST_OFF)
        for name in session.SELFTEST_OFF:
            self.assertIn(name, switches.DEFAULTS)


if __name__ == "__main__":
    unittest.main()

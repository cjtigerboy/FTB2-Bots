"""FTB482 quick_fill: the room fills faster, and the switch goes back to the old trickle.

  python -m unittest discover -s tests -t .      (from work/launcher)
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ftb2bots import session                         # noqa: E402


class QuickFill(unittest.TestCase):
    def test_on_by_default_halves_the_stagger(self):
        s = dict(session.DEFAULTS)
        self.assertTrue(s["quick_fill"])
        self.assertAlmostEqual(session.fill_stagger(s), 3.5)
        self.assertAlmostEqual(session.fill_first_delay(s), 1.0)

    def test_off_keeps_the_old_trickle(self):
        s = dict(session.DEFAULTS, quick_fill=False)
        self.assertAlmostEqual(session.fill_stagger(s), 7.0)
        self.assertAlmostEqual(session.fill_first_delay(s), 3.0)

    def test_floor_and_instant(self):
        self.assertAlmostEqual(session.fill_stagger(dict(stagger=2.0, quick_fill=True)), 1.5)
        self.assertEqual(session.fill_stagger(dict(stagger=0, quick_fill=True)), 0)


if __name__ == "__main__":
    unittest.main()

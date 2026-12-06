"""FTB530 slope_body: the sent height keeps a bot's drawn feet on slopes between updates.

Guard (player report 2026-11-20, R lock-on fails against bots on slopes and ramps): uphill the
height went out only after a 1-unit change and the host carried the old height while the body
moved on, so the drawn feet sank into the slope."""
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import slope_body as SB
from brain import switches


class Ramp(object):
    """A floor rising 0.5 units per unit of x (about 27 degrees); a mesh-like _cast."""
    mat = [0]

    def floor(self, x, z):
        return 0.5 * x

    def _cast(self, a, b, any_hit, skip):
        f = self.floor(a[0], a[2])
        if not b[1] <= f <= a[1] or a[1] == b[1]:
            return None
        return (a[1] - f) / (a[1] - b[1]), 0


class Step(Ramp):
    """Flat floor at 0 with a 5-unit wall foot from x >= 10."""
    def floor(self, x, z):
        return 5.0 if x >= 10 else 0.0


class SlopeBody(unittest.TestCase):
    def test_switch_known(self):
        self.assertIn("slope_body", switches.DEFAULTS)

    def test_reads_exact_floor(self):
        y = SB.body_y({}, Ramp(), 7.3, 3.0, 0.0, 1.0)
        self.assertAlmostEqual(y, 0.5 * 7.3 + SB.SKIN, places=3)

    def test_uphill_leads_to_next_update(self):
        st, m = {}, Ramp()
        SB.body_y(st, m, 0.0, 0.0, 0.0, 0.0)
        y = SB.body_y(st, m, 1.0, 0.5, 0.0, 1 / 30.0)        # 30 units a second, uphill
        self.assertGreaterEqual(y, m.floor(1.0 + 30 * 0.13, 0))   # still over the floor one update on

    def test_downhill_no_lift(self):
        st, m = {}, Ramp()
        SB.body_y(st, m, 10.0, 5.0, 0.0, 0.0)
        y = SB.body_y(st, m, 9.0, 4.5, 0.0, 1 / 30.0)
        self.assertAlmostEqual(y, 4.5 + SB.SKIN, places=3)

    def test_wall_foot_ahead_lifts_little(self):
        st, m = {}, Step()
        SB.body_y(st, m, 8.0, 0.0, 0.0, 0.0)
        y = SB.body_y(st, m, 9.0, 0.0, 0.0, 1 / 30.0)
        self.assertLessEqual(y, SB.SKIN + SB.AHEAD_MAX)

    def test_no_mesh_keeps_base(self):
        self.assertEqual(SB.body_y({}, None, 1.0, 2.0, 3.0, 0.0, 2.5), 2.5)

    def test_resend_small_with_position(self):
        self.assertEqual(SB.resend_at(True), SB.Y_RESEND)
        self.assertEqual(SB.resend_at(False), 1.0)


if __name__ == "__main__":
    unittest.main()

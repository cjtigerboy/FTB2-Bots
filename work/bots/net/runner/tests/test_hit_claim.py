"""Hit claims (run-20261116-140417: 4 of 301 bullet Hits audited with the mesh line blocked).

* every round checks the line from the eye to the target's head or chest at the moment of the
  claim, against the position used for the claim: a target that steps behind a corner during a
  burst takes rounds for the sight grace but no Hit after the line closes;
* no Hit is claimed on a running target whose last position is older than STALE_POS_S.
"""
import random
import time
import types
import unittest

from runner import bot_runner as R
from brain import switches
from brain.interface import Vec3


class Target(R.Remote):
    pass


class Shooter:
    shoot_round = R.HuntBot.shoot_round
    body_in_line = R.HuntBot.body_in_line
    vec = R.HuntBot.vec
    shown_eye = R.HuntBot.shown_eye
    stance_shown = R.HuntBot.stance_shown
    claim_points = R.HuntBot.claim_points
    claim_eyes = R.HuntBot.claim_eyes
    claim_refused = R.HuntBot.claim_refused
    scope_jitter = R.HuntBot.scope_jitter

    def __init__(self, open_line):
        self.pos = (0.0, 0.0, 0.0)
        self.yaw, self.pitch, self.stance = 0.0, 0.0, "stand"
        self.rng = random.Random(1)
        self.ident = types.SimpleNamespace(skill=types.SimpleNamespace(level=0.9))
        self.aim_sigma = 0.0
        self.dazed_until = -1.0
        self.trigger = types.SimpleNamespace(cone=lambda spread, moving: 0.0)
        self.aim_error = lambda now: 0.0
        self.weapon_name = "M4A1"
        self.gun = "rifle"
        self.obj_base = 100
        self.stats, self.sent_msgs, self.notes = {}, [], []
        self.sent = {}
        self.link = types.SimpleNamespace(send_reliable=lambda msgs, bflags=0: self.sent_msgs.append(msgs),
                                          note=lambda text: self.notes.append(text))
        self.say = self.notes.append
        self.hit_part = lambda r, d: 0x13
        self.live = lambda: True
        self.open = open_line
        self.world = types.SimpleNamespace(line_of_sight=lambda a, b: self.open[0])
        t = Target(402)
        t.apply([(0, 100.0), (1, 0.0), (2, 0.0), (5, 2), (30, 1)])
        self.remotes = {402: t}

    def enemy(self, r):
        return True

    def stat(self, k, n=1):
        self.stats[k] = self.stats.get(k, 0) + n


class HitClaimTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, wall_rules=True)

    def tearDown(self):
        switches._values = None

    def test_corner_mid_burst(self):
        line = [True]
        b = Shooter(line)
        for i in range(10):
            if i == 4:
                line[0] = False                      # he steps behind the corner
            b.shoot_round(i * 0.1)
        self.assertEqual(len(b.sent_msgs), 4)             # Hits only while the line was open
        self.assertEqual(b.stats.get("rounds"), 10)

    def test_stale_running_target(self):
        b = Shooter([True])
        t = b.remotes[402]
        t.apply([(18, 127), (20, 0)])
        t.pos_t = time.time() - 1.0                  # last position a second old, sticks pushed
        b.shoot_round(0.0)
        self.assertEqual(b.sent_msgs, [])
        self.assertEqual(b.stats.get("rounds_stale"), 1)

    def test_still_target_with_old_position_is_hit(self):
        b = Shooter([True])
        t = b.remotes[402]
        t.apply([(18, 0), (20, 0)])
        t.pos_t = time.time() - 5.0                  # a camper sends no positions while still
        b.shoot_round(0.0)
        self.assertEqual(len(b.sent_msgs), 1)


class ShownTests(unittest.TestCase):
    """FTB163: other screens see the shooter where its last sent record put it."""

    def setUp(self):
        switches._values = dict(switches.DEFAULTS, wall_rules=True)

    def tearDown(self):
        switches._values = None

    def cover(self, b):
        # low cover: a line from an eye with x under 0.5 m (game x under 5) is blocked
        b.world = types.SimpleNamespace(line_of_sight=lambda a, c: a.x >= 0.5)

    def test_sent_position_behind_cover_no_hit(self):
        b = Shooter([True])
        self.cover(b)
        b.pos = (10.0, 0.0, 0.0)                     # live: stepped out, the line is clear
        b.sent = {0: 0.0, 1: 0.0, 2: 0.0, "stance": "crouch"}    # shown: still behind the crate
        b.shoot_round(0.0)
        self.assertEqual(len(b.sent_msgs), 0)
        self.assertEqual(b.stats.get('rounds_blocked_shown'), 1)

    def test_record_sent_then_hit(self):
        b = Shooter([True])
        self.cover(b)
        b.pos = (10.0, 0.0, 0.0)
        b.sent = {0: 10.0, 1: 0.0, 2: 0.0, "stance": "stand"}
        b.shoot_round(0.0)
        self.assertEqual(len(b.sent_msgs), 1)
        self.assertIn('| live', b.notes[-1])

    def test_stance_change_waits_for_its_record(self):
        b = Shooter([True])
        b.sent = {0: 0.0, 1: 0.0, 2: 0.0, "stance": "stand"}
        b.stance = "crouch"
        self.assertFalse(b.stance_shown())
        b.sent["stance"] = "crouch"
        self.assertTrue(b.stance_shown())


class Wall:
    """A wall across the line at x = 50 (game units) for every z below `edge`."""

    def __init__(self, edge):
        self.edge = edge

    def visible(self, a, b):
        if (a[0] - 50.0) * (b[0] - 50.0) > 0:
            return True
        k = (50.0 - a[0]) / (b[0] - a[0])
        return a[2] + (b[2] - a[2]) * k > self.edge


class MarginTests(unittest.TestCase):
    """FTB170: the last look before a Hit, in game units, with clear air either side."""

    def setUp(self):
        switches._values = dict(switches.DEFAULTS, wall_rules=True, hit_margin=True)

    def tearDown(self):
        switches._values = None

    def shooter(self, edge):
        b = Shooter([True])                          # the brain-side checks say the line is open
        b.world.mesh = Wall(edge)
        b.remotes[402].apply([(0, 100.0)])
        return b

    def test_open_line_with_room_is_a_hit(self):
        b = self.shooter(-5.0)
        b.shoot_round(0.0)
        self.assertEqual(len(b.sent_msgs), 1)

    def test_a_line_that_grazes_an_edge_is_no_hit(self):
        b = self.shooter(-0.2)                       # the line passes 0.2 units from the wall's end
        self.assertEqual(b.claim_refused(b.remotes[402]), 'margin')
        b.shoot_round(0.0)
        self.assertEqual(b.sent_msgs, [])
        self.assertEqual(b.stats.get('rounds_blocked_margin'), 1)
        self.assertEqual(b.stats.get('rounds_missed'), 1)

    def test_a_blocked_line_the_first_checks_let_through_is_no_hit_and_is_logged(self):
        b = self.shooter(1.0)                        # the wall covers the line itself
        self.assertEqual(b.claim_refused(b.remotes[402]), 'line')
        b.shoot_round(0.0)
        self.assertEqual(b.sent_msgs, [])
        self.assertEqual(b.stats.get('rounds_blocked_line'), 1)
        self.assertTrue(any(n.startswith('hit not claimed') and '| live' in n for n in b.notes), b.notes)

    def test_the_shown_position_counts_too(self):
        b = self.shooter(-5.0)
        b.sent = {0: 0.0, 1: 0.0, 2: -12.0, "stance": "stand"}    # other screens show us 12 units to the side, behind the wall
        self.assertEqual(b.claim_refused(b.remotes[402]), 'line')
        b.sent = {0: 0.0, 1: 0.0, 2: 0.0, "stance": "stand"}
        self.assertIsNone(b.claim_refused(b.remotes[402]))

    def test_switch_off_is_the_rule_before(self):
        switches._values = dict(switches.DEFAULTS, wall_rules=True, hit_margin=False)
        b = self.shooter(1.0)
        b.shoot_round(0.0)
        self.assertEqual(len(b.sent_msgs), 1)

    def test_no_mesh_no_last_look(self):
        b = Shooter([True])
        self.assertIsNone(b.claim_refused(b.remotes[402]))

    def test_the_note_carries_the_points_to_a_thousandth(self):
        b = self.shooter(-5.0)
        b.pos = (0.1234, 0.0, 0.0)
        b.shoot_round(0.0)
        self.assertIn('live 0.123 16.000 0.000', b.notes[-1])

    def test_the_rift_case(self):
        """Cloud run-20261117-025708, bot 04, 03:04:31 UTC: a Hit claimed at 10.8 m through a
        house wall (the note's own points, re-checked on the mesh: blocked)."""
        from runner.sight import load_mesh
        mesh = load_mesh('chile-neighborhood')
        if mesh is None:
            self.skipTest('no mesh for Rift')
        b = Shooter([True])
        b.world.mesh = mesh
        b.pos = (3113.9, 10.0, 1618.2)
        b.remotes[402].apply([(0, 3204.1), (1, 10.0), (2, 1677.4)])
        self.assertEqual(b.claim_refused(b.remotes[402]), 'line')


if __name__ == '__main__':
    unittest.main()

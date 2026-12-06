"""FTB173: a bomb carrier delivers. plan() scored every job by distance (score / (1 + d / 30)), so
a patient persona holding the bomb at its own base picked defend beside it (2.0 + 3.0 x patience
at 0 m) over the site 200 m away (about 2.6), and the sticky rule and the second-best draw kept
it there. Own fixed scene, no replay."""
import random
import unittest
from dataclasses import replace

from brain import objectives, switches
from brain.interface import (GameMode, MatchState, Objective, ObjectiveKind, PlayerView, RoundPhase,
                             SelfState, Slot, Snapshot, Stance, Team, Vec3, WeaponState)
from brain.personas import PERSONAS

BASE, SITE = Vec3(0.0, 0.0, 0.0), Vec3(200.0, 0.0, 0.0)


def scene(carrying, pos=BASE):
    gun = WeaponState(Slot.PRIMARY, 'M4A1', 30, 90, 30)
    me = SelfState(1, Team.MERC, True, pos, Vec3(), 0.0, 0.0, Stance.STAND, 1.0, Slot.PRIMARY,
                   {Slot.PRIMARY: gun}, carrying='bomb' if carrying else None)
    objs = [Objective('bomb', ObjectiveKind.PICKUP, pos if carrying else Vec3(100.0, 0.0, 0.0), Team.NONE,
                      'carried' if carrying else 'idle', 1 if carrying else None, 1.5),
            Objective('site_0', ObjectiveKind.DELIVER, SITE, Team.SEAL, 'idle', None, 1.0, Team.MERC),
            Objective('guard_1', ObjectiveKind.DEFEND, BASE, Team.MERC, 'idle', None, 8.0, Team.MERC)]
    mates = [PlayerView(2, Team.MERC, True, Vec3(150.0, 30.0, 0.0))]
    return Snapshot(1.0, me, mates, MatchState(GameMode.DEMOLITION, RoundPhase.LIVE, 300.0, False, objs))


def patient():
    base = max(PERSONAS.values(), key=lambda p: p.patience)
    return replace(base, patience=1.0)


class CarrierTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None
        objectives._grab.clear()

    def picks(self, carrying, sticky=None, on=True, seeds=200, persona=None):
        switches._values = dict(switches.DEFAULTS, carrier_delivers=on)
        out = []
        for seed in range(seeds):
            objectives._grab.clear()
            t = objectives.plan(scene(carrying), persona or patient(), random.Random(seed), sticky)
            out.append(None if t is None else t.note)
        return out

    def test_patient_carrier_always_delivers(self):
        for sticky in (None, 'guard_1'):
            got = self.picks(True, sticky)
            self.assertEqual(set(got), {'deliver'}, (sticky, sorted(set(got))))

    def test_switch_off_keeps_the_old_choice(self):
        got = self.picks(True, None, on=False)
        self.assertIn('defend', got)                  # the fault itself
        self.assertEqual(got, self.picks(True, None, on=False))

    def test_non_carrier_unchanged(self):
        for p in PERSONAS.values():
            self.assertEqual(self.picks(False, None, True, 50, p), self.picks(False, None, False, 50, p), p.key)

    def test_draws_unchanged(self):
        # the carrier's random stream is consumed as before (the choice is made after the draws)
        switches._values = dict(switches.DEFAULTS)
        a, b = random.Random(3), random.Random(3)
        objectives.plan(scene(True), patient(), a)
        switches._values = dict(switches.DEFAULTS, carrier_delivers=False)
        objectives.plan(scene(True), patient(), b)
        self.assertEqual(a.random(), b.random())


if __name__ == '__main__':
    unittest.main()

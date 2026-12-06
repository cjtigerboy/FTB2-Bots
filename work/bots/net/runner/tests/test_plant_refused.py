"""Guard: a plant the host never answers does not loop. Two refusals at a spot mark it bad for the
match, the next candidate is used (other spots of that base, then the tent node), and with none
left the carrier keeps the bomb and fights (no plant objective for that base)."""
import random
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path for the brain package)
from runner import objectives as O


def demo():
    sites = O.Sites("test-map", (0.0, 0.0, 0.0),
                    {0: [(100.0, 0.0, 0.0), (110.0, 0.0, 0.0)], 1: [(-100.0, 0.0, 0.0), (-110.0, 0.0, 0.0)]},
                    tents={0: (105.0, 0.0, 5.0), 1: (-105.0, 0.0, 5.0)})
    return O.Demolition(102, O.SEAL_MASK, sites, rng=random.Random(1))


class PlantRefusedTests(unittest.TestCase):
    def tearDown(self):
        from brain import switches
        switches._values = None

    def test_three_places_then_hold_and_ask_again(self):
        # site_reach (FTB162): no tour of the site; after three places the carrier holds at the
        # first one and keeps asking there
        from brain import switches
        switches._values = dict(switches.DEFAULTS, site_reach=True)
        d = demo()
        first = tuple(d.spot)
        for _ in range(3):
            spot = d.spot
            d._plant_refused(spot)
            d._plant_refused(spot)
        self.assertEqual(tuple(d.spot), first)
        self.assertFalse(getattr(d, 'no_plant', False))
        self.assertTrue(any("places tried" in o.text for o in d.outbox if o.kind == "note"))

    def test_spots_go_bad_then_fight(self):
        # the rule before site_reach (switch off)
        from brain import switches
        switches._values = dict(switches.DEFAULTS, site_reach=False)
        d = demo()
        base = 1 - d.side
        tried = set()
        for _ in range(12):
            spot = d.spot
            if spot is None:
                break
            tried.add(tuple(spot))
            d._plant_refused(spot)
            d._plant_refused(spot)
            self.assertNotEqual(d.spot, spot)
        self.assertIsNone(d.spot)
        self.assertTrue(d.no_plant)
        self.assertEqual(len(tried), 3, 'both spots and the tent node were tried once each')
        notes = [o.text for o in d.outbox if o.kind == "note"]
        self.assertTrue(any("marked bad" in n for n in notes))
        self.assertTrue(any("plant not answered at" in n for n in notes))
        # a new round does not bring a bad spot back
        d.new_round(10.0)
        self.assertIsNone(d.spot)
        # the brain gets no plant site for that base: the carrier plays as a fighter
        from brain.interface import Team, Vec3
        d.state, d.pos, d.holder = O.CARRIED, (0.0, 0.0, 0.0), 102
        objs = d.brain_objectives(lambda x, y, z: Vec3(x, y, z), lambda side: Team.SEAL if side == 0 else Team.MERC)
        self.assertNotIn("site_%d" % base, [o.obj_id for o in objs])

    def test_one_refusal_keeps_the_spot(self):
        d = demo()
        spot = d.spot
        d._plant_refused(spot)
        self.assertEqual(d.spot, spot)


if __name__ == '__main__':
    unittest.main()

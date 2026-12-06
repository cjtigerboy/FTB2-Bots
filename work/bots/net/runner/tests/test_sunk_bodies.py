"""FTB255 guards: a bot that dies in water sinks to the bed (switch sunk_bodies).

Player report, 2026-11-17: "make sure bodies dont float on water when someone dies". Bots walk on
the water's surface where the nav carries it (Getaway's sea, Rockslide's river), so their bodies
lay on top of the water. The player's own soldier stands on the bed (Getaway, y -56 under a -48
surface), so his body already lies there.
* the bed under Getaway's sea is 8 units under the surface; there is none on a dry map;
* a bot killed in Getaway's sea goes down to the bed over SINK_S, the last height sent reliably;
* a bot killed on dry ground or on the creek bed (Silent Canyon) is not moved;
* switch off: the body stays where it died.
"""
import os
import unittest

from runner import bot_runner as R
from runner import sight
from runner.tests import test_replay as T
from runner.tests.test_off_grid import bot_on
from brain import switches

SEA = ("villa", (-345.0, -48.0, 1000.0))                    # Getaway, the sea off the shore
CREEK = ("poppy-field", (527.0, -19.5, -561.0))            # Silent Canyon, on the creek's bed
DRY = ("villa", (-415.0, -40.0, 787.0))                     # Getaway, the SEAL spawn


class BedTests(unittest.TestCase):
    def test_the_bed_under_the_sea(self):
        m = sight.load_mesh("villa")
        self.assertAlmostEqual(R.bed_y(m, SEA[1][0], SEA[1][2]), -56.0, delta=0.5)
        self.assertIsNone(R.bed_y(sight.load_mesh("morocco-market"), 700.0, 1300.0))
        self.assertIsNone(R.bed_y(None, 0.0, 0.0))


@unittest.skipUnless(os.path.isfile(T.HUNT), 'live hunt log not present')
class SinkTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def kill_at(self, where):
        bot, _ = bot_on(where[0], where[1], secs=0.05)
        bot.pos = where[1]
        sent = []
        real_r, real_u = bot.link.send_reliable, bot.link.send_unreliable
        bot.link.send_reliable = lambda ps, *a, **k: (sent.append(('r', ps)), real_r(ps, *a, **k))[1]
        bot.link.send_unreliable = lambda p, *a, **k: (sent.append(('u', [p])), real_u(p, *a, **k))[1]
        bot.die(1102, weapon=58)
        t = bot.clock()
        for _ in range(300):
            t += 0.01
            bot.clock = (lambda v: (lambda: v))(t)
            bot.walk(t)
        ys = []
        self.order = []
        from ftb2proto.messages import parse_messages
        for kind, ps in sent:
            for p in ps:
                try:
                    for m in parse_messages(p):
                        d = m.decoded
                        if m.name == 'FieldUpdate' and d is not None and d.cls == 0 and d.obj == bot.obj_base + 2:
                            f = dict(d.fields)
                            if f.get(6) == R.SW.DEAD_FLAG:
                                self.order.append('dead')
                            if 1 in f and 0 not in f:
                                ys.append((kind, f[1]))
                                self.order.append('y')
                except Exception:
                    pass
        return bot, ys

    def test_a_body_in_the_sea_sinks_to_the_bed(self):
        bot, ys = self.kill_at(SEA)
        self.assertTrue(ys)
        self.assertEqual(ys[-1][0], 'r', 'where it rests goes reliably')
        self.assertAlmostEqual(ys[-1][1], -56.0, delta=0.5)
        self.assertAlmostEqual(bot.pos[1], -56.0, delta=0.5)
        self.assertEqual([y for _, y in ys], sorted((y for _, y in ys), reverse=True), 'only down')

    def test_the_dead_flag_goes_out_before_the_body_sinks(self):
        """FTB261: a live body under water would hold the player's lock-on (PRX trace)."""
        self.kill_at(SEA)
        self.assertIn('dead', self.order)
        self.assertLess(self.order.index('dead'), self.order.index('y'))

    def test_dry_ground_and_the_creek_bed_stay(self):
        for where in (DRY, CREEK):
            bot, ys = self.kill_at(where)
            self.assertEqual(ys, [], where[0])

    def test_switch_off_floats_as_before(self):
        switches._values = dict(switches.DEFAULTS, sunk_bodies=False)
        bot, ys = self.kill_at(SEA)
        self.assertEqual(ys, [])


if __name__ == "__main__":
    unittest.main()

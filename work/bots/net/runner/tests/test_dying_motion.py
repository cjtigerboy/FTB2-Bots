"""FTB269 guards: a bot killed keeps moving until its death goes out (switch dying_motion).

Smoothness card line (test rig, aa36239, 2026-11-17): a real victim's death message follows the
killing Hit in 0.066 s, still moving; a bot's waits 0.15-0.3 s (FTB038: the order delay between
bots) and its sticks were released at the Hit, so the host showed it standing still before it
fell (player report: bot-on-bot victims stand frozen).
* the sticks are not released before the death message; the death message releases them;
* the dead flag still goes out once, after the delay;
* switch off: the release at the Hit, as before.
"""
import unittest

from runner import bot_runner as R
from runner.tests.test_off_grid import bot_on
from brain import switches

DRY = ("villa", (-415.0, -40.0, 787.0))                     # Getaway, the SEAL spawn


class DyingMotionTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def kill(self, on):
        switches._values = dict(switches.DEFAULTS, dying_motion=on)
        bot, _ = bot_on(DRY[0], DRY[1], secs=0.05)
        bot.pos = DRY[1]
        bot.stick = (127, 0)
        sent = []
        real_r, real_u = bot.link.send_reliable, bot.link.send_unreliable
        bot.link.send_reliable = lambda ps, *a, **k: (sent.append(ps), real_r(ps, *a, **k))[1]
        bot.link.send_unreliable = lambda p, *a, **k: (sent.append([p]), real_u(p, *a, **k))[1]
        t0 = bot.clock()
        bot.die(1102, weapon=58)
        t = t0
        for _ in range(60):
            t += 0.01
            bot.clock = (lambda v: (lambda: v))(t)
            bot.walk(t)
        from ftb2proto.messages import parse_messages
        order = []
        for ps in sent:
            for p in ps:
                try:
                    for m in parse_messages(p):
                        d = m.decoded
                        if m.name == 'FieldUpdate' and d is not None and d.cls == 0 and d.obj == bot.obj_base + 2:
                            f = dict(d.fields)
                            dead = f.get(6) == R.SW.DEAD_FLAG
                            if dead:
                                order.append('dead')
                            if f.get(18) == 0 and f.get(19) == 0:
                                order.append('release with the death' if dead else 'release')
                except Exception:
                    pass
        return order

    def test_moving_until_the_death_goes_out(self):
        order = self.kill(True)
        self.assertEqual(order.count('dead'), 1, order)
        self.assertIn('release with the death', order)
        self.assertNotIn('release', order, 'no release before or apart from the death message')

    def test_switch_off_releases_at_the_hit(self):
        order = self.kill(False)
        self.assertEqual(order.count('dead'), 1, order)
        self.assertLess(order.index('release'), order.index('dead'), order)


if __name__ == "__main__":
    unittest.main()

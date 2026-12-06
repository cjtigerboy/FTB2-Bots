"""FTB254 guards: the victory dance on an enemy body (switch corpse_dance), and taunts on.

Player request, 2026-11-17: "after round wins to randomly have the chance to victory dance on an
enemy corpse just for lols", and taunts (FTB241, taunt_moments) in his build.
* a standing bot with a dead enemy close by, the enemy side all down, sometimes walks to the
  body and crouches and stands over it, then ends standing; not every round, one a room a round;
* no dance with an enemy still standing, with no body near, when dead, or switched off;
* in the bot: over the body the stance goes crouch, stand, crouch ... with no fire;
* taunt_moments and corpse_dance are on.
"""
import math
import os
import unittest

from runner import bot_runner as R
from runner import dance as D
from runner.tests.test_replay import HUNT, run_replay
from brain import switches

SEAL, MERC = 0x40000001, 0x80000100


class Remote:
    def __init__(self, x, z, team=MERC, life=2):
        self.x, self.y, self.z, self.team_mask, self.life, self.seen = x, 0.0, z, team, life, True


class Steer:
    def direction(self, pos, point, now, radius=0.0):
        dx, dz = point[0] - pos[0], point[2] - pos[2]
        n = math.hypot(dx, dz)
        return None if n <= max(radius, 1.0) else (dx / n, dz / n)


class Bot:
    def __init__(self, remotes, pos=(0.0, 0.0, 0.0), alive=True):
        self.pos, self.alive, self.team_mask, self.remotes, self.steer = pos, alive, SEAL, remotes, Steer()


def walk(dance, bot, t0, t1, dt=0.1, speed=50.0):
    out, t = [], t0
    while t < t1:
        s = dance.step(bot, t)
        if s is not None and s[0] == "move" and s[1] is not None:
            bot.pos = (bot.pos[0] + s[1][0] * speed * dt, bot.pos[1], bot.pos[2] + s[1][1] * speed * dt)
        out.append((t, s))
        t += dt
    return out


class DanceTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS)
        D._room.clear()

    def tearDown(self):
        switches._values = self.old
        D._room.clear()

    def test_on_by_default_with_taunts(self):
        self.assertIs(switches.DEFAULTS['corpse_dance'], True)
        self.assertIs(switches.DEFAULTS['taunt_moments'], True)

    def test_sometimes_a_dance_over_the_body_that_ends_standing(self):
        picked = 0
        for k in range(200):
            D._room.clear()
            d = D.CorpseDance('bot%d' % k)
            bot = Bot({1: Remote(80.0, 30.0), 2: Remote(900.0, 900.0)})
            if not d.round_end(bot, 10.0, host=k):
                continue
            picked += 1
            got = walk(d, bot, 10.0, 20.0)
            stances = [s[1] for _, s in got if s is not None and s[0] == "dance"]
            if stances:                                                 # FTB267: or no time for one
                self.assertGreaterEqual(len([1 for a, b in zip(stances, stances[1:]) if a != b]), D.FIT_LEAST - 1)
            self.assertFalse(d.active(), 'over within the round break')
            if not stances:
                continue
            self.assertLessEqual(math.hypot(bot.pos[0] - 80.0, bot.pos[2] - 30.0), D.DANCE_REACH)
            self.assertEqual(stances[-1], "stand")
            first = min(t for t, s in got if s is not None)
            self.assertGreaterEqual(first, 10.0 + D.FIT_DELAY[0] - 1e-6)
            self.assertLessEqual(max(t for t, s in got if s is not None), 10.0 + D.BREAK_S + 0.1)
        self.assertTrue(40 <= picked <= 100, picked)                  # about a third, not every round

    def test_one_dancer_a_room_a_round(self):
        n = 0
        for k in range(30):
            d = D.CorpseDance('bot%d' % k)
            n += d.round_end(Bot({1: Remote(50.0, 0.0)}), 10.0, host='room')
        self.assertEqual(n, 1)

    def test_no_dance_without_a_win_a_body_life_or_the_switch(self):
        for k in range(200):
            D._room.clear()
            d = D.CorpseDance('bot%d' % k)
            self.assertFalse(d.round_end(Bot({1: Remote(50.0, 0.0), 2: Remote(400.0, 0.0, life=1)}), 1.0, k))
            self.assertFalse(d.round_end(Bot({1: Remote(400.0, 0.0)}), 1.0, k))
            self.assertFalse(d.round_end(Bot({1: Remote(50.0, 0.0)}, alive=False), 1.0, k))
            self.assertFalse(d.round_end(Bot({1: Remote(50.0, 0.0, team=SEAL)}), 1.0, k))
        switches._values['corpse_dance'] = False
        for k in range(200):
            D._room.clear()
            self.assertFalse(D.CorpseDance('bot%d' % k).round_end(Bot({1: Remote(50.0, 0.0)}), 1.0, k))


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class FitTests(unittest.TestCase):
    """FTB267 (switch dance_fit), sweep run-20261117-133521: the host's reset 5.1-5.9 s after the
    round end cut a dance that started 4 s in. A dance is over by BREAK_S, ending standing,
    or does not start; the body is within FIT_RANGE; switch off: the FTB254 timing."""
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS)
        D._room.clear()

    def tearDown(self):
        switches._values = self.old
        D._room.clear()

    def test_over_before_the_next_round_or_not_started(self):
        ends = 0
        for k in range(300):
            D._room.clear()
            d = D.CorpseDance('fit%d' % k)
            bot = Bot({1: Remote(95.0, 0.0)})
            if not d.round_end(bot, 10.0, host=k):
                continue
            got = walk(d, bot, 10.0, 20.0, speed=35.0)
            dance = [(t, s[1]) for t, s in got if s is not None and s[0] == "dance"]
            self.assertFalse(d.active())
            if dance:
                ends += 1
                self.assertLessEqual(dance[-1][0], 10.0 + D.BREAK_S)
                self.assertEqual(dance[-1][1], "stand")
        self.assertGreater(ends, 50)

    def test_no_body_past_fit_range_and_switch_off(self):
        for k in range(200):
            D._room.clear()
            self.assertFalse(D.CorpseDance('far%d' % k).round_end(Bot({1: Remote(120.0, 0.0)}), 1.0, k))
        switches._values['dance_fit'] = False
        n = 0
        for k in range(200):
            D._room.clear()
            d = D.CorpseDance('far%d' % k)
            if d.round_end(Bot({1: Remote(120.0, 0.0)}), 1.0, k):
                n += 1
                self.assertEqual(d.ends, 0.0)
                self.assertGreaterEqual(d.start_t, 1.0 + D.DANCE_DELAY[0])
        self.assertGreater(n, 30)


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class InTheBotTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS)
        D._room.clear()

    def tearDown(self):
        switches._values = self.old
        D._room.clear()

    def test_over_the_body_the_bot_crouches_and_stands_and_holds_fire(self):
        bot, _ = run_replay(HUNT, until=200)
        bot.dance.body = (bot.pos[0] + 3.0, bot.pos[1], bot.pos[2])
        now = bot.clock()
        bot.dance.start_t, bot.dance.until, bot.dance.left = now, now + 5.0, 8
        seen = []
        t = now
        for _ in range(60):
            if not bot.dance.active():
                break
            it = bot.intent
            it.fire = True
            bot.decide(it, t)
            if not bot.dance.active():
                break                                   # the tick that ends it plays as usual
            seen.append(bot.stance)
            self.assertFalse(it.fire)
            t += 0.1
        self.assertFalse(bot.dance.active(), 'the dance ends')
        changes = len([1 for a, b in zip(seen, seen[1:]) if a != b])
        self.assertGreaterEqual(changes, 6, seen)
        self.assertIn("crouch", seen)
        self.assertEqual(seen[-1], "stand")


if __name__ == '__main__':
    unittest.main()

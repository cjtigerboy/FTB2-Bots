"""FTB226 guards: in a room with RESPAWN STYLE Classic a dead bot comes back (switch classic_respawn).

Player report, 2026-11-16: with Respawn Style on Classic the bots stayed dead until the round
ended. The room screen shows what Classic means: Respawn Timer 10 sec, Team Kill Penalty 30 sec,
Suicide Penalty 30 sec. The bots only ever respawned at the round reset.

* in a Classic room a dead bot does what the player's own soldier did (session 2026-11-16 23:28):
  3 s after the death the dead soldier is put on a spawn of its own base (position, waiting flags,
  heading), and 10.5 s after the death one record makes it live, on full health, with no position
  in it, no full soldier and no y = 1.0 (which readers take for a round reset);
* not before the timer, and a bot that killed itself waits 30 s;
* its score is kept (no new round), and no round-start voice line;
* not in a room with respawn Off, in a Captive room (revives), in a room we know nothing of,
  outside a live round, or with the switch off;
* it dies and comes back again, each time on its own timer;
* the round reset is as before.
"""
import os
import unittest

from runner import bot_runner as R
from runner.tests.test_replay import HUNT, run_replay
from runner.tests.test_revive import lobby, soldier_fields, step
from brain import switches


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class ClassicRespawnTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, classic_respawn=True)
        self.bot, self.sent = run_replay(HUNT, until=200)
        self.bot.phase = 3
        self.seal = self.bot.obj_base + 2
        lobby(self.bot, R.RESPAWN_STYLE_TIMED)

    def tearDown(self):
        switches._values = self.old

    def kill(self, killer=1102):
        self.bot.die(killer, weapon=58)
        step(self.bot, 1.0)                          # the death message and record go out
        self.assertFalse(self.bot.alive)

    def spawns(self):
        try:
            key = R.MAPS.NAV_KEYS.get(self.bot.match.current().mode, "DEM")
        except Exception:
            key = "DEM"
        side = 0 if self.bot.team_mask == 0x40000001 else 1
        return [(s['x'], s['y'], s['z']) for s in self.bot.nav.spawns(key, side=side)]

    def test_back_at_its_base_when_the_timer_runs_out(self):
        bot = self.bot
        self.kill()
        fell = bot.pos
        t0 = len(self.sent)
        step(bot, 1.5)                               # 2.5 s dead
        self.assertFalse([f for f in soldier_fields(self.sent, self.seal, t0) if f.get(6) == R.WAITING_FLAGS])
        step(bot, 1.5)                               # 4 s dead: the dead soldier is on its spawn
        put = [f for f in soldier_fields(self.sent, self.seal, t0) if f.get(6) == R.WAITING_FLAGS]
        self.assertEqual(len({repr(sorted(f.items())) for f in put}), 1, 'one update (a re-send is the same one)')
        spot = (put[0][0], put[0][1], put[0][2])
        self.assertIn((round(spot[0], 1), round(spot[2], 1)), [(round(s[0], 1), round(s[2], 1)) for s in self.spawns()])
        self.assertNotEqual((round(fell[0]), round(fell[2])), (round(spot[0]), round(spot[2])))
        self.assertNotEqual(spot[1], 1.0, 'the real height, not the round reset mark')
        for got, want in zip(bot.pos, spot):
            self.assertAlmostEqual(got, want, places=3)
        self.assertFalse(bot.alive)
        step(bot, R.RESPAWN_TIMER_S - 4.5)           # 10 s dead
        self.assertFalse(bot.alive, 'not before the timer')
        t1 = len(self.sent)
        said = []
        bot.say = said.append
        step(bot, 1.0)
        self.assertTrue(bot.alive)
        self.assertEqual(bot.health, 1.0)
        self.assertEqual(bot.stance, 'stand')
        fields = soldier_fields(self.sent, self.seal, t1)
        up = [f for f in fields if f.get(30) == 1]
        self.assertEqual(len({repr(sorted(f.items())) for f in up}), 1, 'one live record')
        self.assertEqual(up[0].get(6), 0, 'the dead flag is off')
        self.assertEqual((up[0].get(10), up[0].get(31), up[0].get(25)), (65535, 255, 255))
        self.assertFalse({0, 1, 2} & set(up[0]), 'no position in it: the soldier is on its spawn')
        self.assertTrue(any(n.startswith('respawn timer: back at') for n in said), said)
        self.assertFalse(any(n.startswith('round reset') for n in said))
        self.assertEqual(bot.stats.get('timed_respawns'), 1)
        self.assertTrue(bot.snapshot().me.alive)
        self.assertLess(((bot.pos[0] - spot[0]) ** 2 + (bot.pos[2] - spot[2]) ** 2) ** 0.5, 70.0,
                        'from its spawn (walked up to a second since)')

    def test_no_full_soldier_and_no_round_reset_mark(self):
        """Other bots read a reliable update with x, z and y = 1.0 as a soldier's reset."""
        from ftb2proto.frames import parse_frame
        from ftb2proto.messages import parse_messages
        bot = self.bot
        self.kill()
        t0 = len(self.sent)
        step(bot, R.RESPAWN_TIMER_S)
        self.assertTrue(bot.alive)
        names = []
        for _, d in self.sent[t0:]:
            f = parse_frame(d)
            if f.channel == 'unreliable':
                continue
            for b in f.blocks:
                try:
                    msgs = parse_messages(b.payload)
                except Exception:
                    continue
                for m in msgs:
                    if getattr(m.decoded, 'cls', None) == 0 and getattr(m.decoded, 'obj', None) == self.seal:
                        names.append(m.name)
                        self.assertNotEqual(dict(m.decoded.fields).get(1), 1.0)
        self.assertNotIn('ObjectUpdate', names)

    def test_the_score_is_kept_and_no_round_start_line(self):
        bot = self.bot
        calls = []
        bot.voice.round_start = lambda now: calls.append(now)
        self.kill()
        deaths = bot.score.fields()
        step(bot, R.RESPAWN_TIMER_S)
        self.assertTrue(bot.alive)
        self.assertEqual(bot.score.fields(), deaths, 'a respawn is not a new round')
        self.assertEqual(calls, [])

    def test_a_bot_that_killed_itself_waits_for_the_penalty(self):
        bot = self.bot
        self.kill(killer=self.seal)
        step(bot, R.RESPAWN_TIMER_S + 5.0)
        self.assertFalse(bot.alive)
        step(bot, R.SUICIDE_PENALTY_S - R.RESPAWN_TIMER_S - 5.0)
        self.assertTrue(bot.alive)

    def test_only_in_a_classic_room(self):
        bot = self.bot
        for style in (0, 2, 3):
            lobby(bot, style)
            self.kill()
            step(bot, R.RESPAWN_TIMER_S + 5.0)
            self.assertFalse(bot.alive, 'respawn style %d' % style)
            bot.reset_t = -99.0
            bot.new_round('test')
            self.assertTrue(bot.alive)
        bot.match.lobby = None
        self.kill()
        step(bot, R.RESPAWN_TIMER_S + 5.0)
        self.assertFalse(bot.alive, 'a room we know nothing of')

    def test_not_between_rounds(self):
        bot = self.bot
        self.kill()
        bot.phase = 4                                # round over
        step(bot, R.RESPAWN_TIMER_S + 5.0)
        self.assertFalse(bot.alive)
        bot.phase = 3
        step(bot, 0.1)
        self.assertTrue(bot.alive, 'the timer ran: back as soon as play is on')

    def test_switch_off(self):
        switches._values['classic_respawn'] = False
        self.kill()
        step(self.bot, R.RESPAWN_TIMER_S + 5.0)
        self.assertFalse(self.bot.alive)

    def test_again_and_again(self):
        bot = self.bot
        for n in (1, 2, 3):
            self.kill()
            step(bot, R.RESPAWN_TIMER_S - 2.0)
            self.assertFalse(bot.alive, n)
            step(bot, 1.5)
            self.assertTrue(bot.alive, n)
            step(bot, 2.0)
        self.assertEqual(bot.stats.get('timed_respawns'), 3)

    def test_the_round_reset_is_as_before(self):
        bot = self.bot
        self.kill()
        said = []
        bot.say = said.append
        t0 = len(self.sent)
        bot.reset_t = -99.0
        bot.new_round('test')
        self.assertTrue(bot.alive)
        self.assertTrue(any(n.startswith('round reset: respawned at') for n in said))
        self.assertTrue([f for f in soldier_fields(self.sent, self.seal, t0) if f.get(30) == 1])
        step(bot, R.RESPAWN_TIMER_S + 2.0)
        self.assertIsNone(bot.stats.get('timed_respawns'), 'alive: no timer')


if __name__ == '__main__':
    unittest.main()

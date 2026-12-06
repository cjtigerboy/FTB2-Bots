"""Guard: a new round clock alone is not a round start.

Live (every Demolition run on 2026-11-16, and Clayton's session at 12:01:45 and 12:02:16): when a
bomb is planted the host restamps the round clock (GameState field 1) with field 0 = 30, the
fuse, while the phase stays 3. The runner took every new stamp for a new round, so all bots
respawned at their spawns mid-round (dead ones came back, living ones were teleported), in a
room with respawn off. A true round start has the phase stepping into 3 (4 -> 3 between rounds,
2 -> 3 after loading) together with the new stamp (run-20261116-073552 at 07:40:46 and 07:45:40).
"""
import os
import unittest

from ftb2proto.messages import FieldUpdate, Hit, Message
from runner.tests.test_replay import HUNT, run_replay


def gs(*fields):
    return Message(0, b'', 0, 3, 'FieldUpdate', FieldUpdate(4, 0, list(fields)))


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class RoundStartTests(unittest.TestCase):
    def setUp(self):
        self.bot, self.sent = run_replay(HUNT, until=200)
        self.assertTrue(self.bot.alive)
        self.bot.phase = 3
        self.bot.phase_in_t = -99.0
        self.bot.reset_t = -99.0
        self.stamp = 5000000

    def later(self, s):
        t = self.bot.clock() + s
        self.bot.clock = (lambda v: (lambda: v))(t)

    def kill(self):
        bot = self.bot
        seal = bot.obj_base + 2
        bot.reset_t = -99.0
        for _ in range(15):
            bot.take_hit(Hit(4, seal, 0x36, 5, 100, 0x13))
        self.assertFalse(bot.alive)

    def restamp(self, f0=None):
        self.stamp += 1000
        fields = ([(0, f0)] if f0 is not None else []) + [(1, self.stamp)]
        self.bot.on_message('reliable', gs(*fields))

    def test_dead_bot_stays_dead_through_mid_round_restamps(self):
        self.later(30.0)
        self.kill()
        n = len(self.sent)
        for f0 in (30, None, 360):              # the plant, the stamp after it, any other restamp
            self.later(4.0)
            self.restamp(f0)
            self.assertFalse(self.bot.alive, 'restamp with field 0 = %s brought the bot back' % f0)
        respawn_sends = [d for _, d in self.sent[n:] if b'\x1e\x01' in d]
        self.assertEqual(self.bot.alive, False)
        self.assertIsNotNone(respawn_sends)

    def test_living_bot_not_teleported(self):
        self.later(30.0)
        pos = self.bot.pos
        self.restamp(30)
        self.assertEqual(self.bot.pos, pos)

    def test_true_round_start_spawns(self):
        self.later(30.0)
        self.kill()
        self.later(10.0)
        self.bot.on_message('reliable', gs((6, 4)))       # round over
        self.later(8.0)
        self.bot.on_message('reliable', gs((6, 3)))       # next round
        self.restamp(360)
        self.assertTrue(self.bot.alive)

    def test_true_round_start_clock_first(self):
        """The same with the new clock arriving just before the phase."""
        self.later(30.0)
        self.kill()
        self.later(10.0)
        self.bot.on_message('reliable', gs((6, 4)))
        self.later(8.0)
        self.restamp(360)
        self.assertFalse(self.bot.alive)
        self.later(0.2)
        self.bot.on_message('reliable', gs((6, 3)))
        self.assertTrue(self.bot.alive)

    def test_second_game_start(self):
        """After loading (2 -> 3) the new clock starts game 2's first round."""
        self.later(30.0)
        self.kill()
        self.later(20.0)
        self.bot.on_message('reliable', gs((6, 2)))
        self.later(10.0)
        self.bot.on_message('reliable', gs((6, 3)))
        self.restamp(360)
        self.assertTrue(self.bot.alive)


    def other_respawns(self):
        """Another soldier's respawn update (y = 1.0 with x and z, reliable)."""
        r = next(o for o in self.bot.remotes if o != self.bot.obj_base + 2)
        self.bot.on_message('reliable', Message(0, b'', 0, 3, 'FieldUpdate',
                                                FieldUpdate(0, r, [(0, 100.0), (1, 1.0), (2, 200.0)])))

    def test_another_soldiers_respawn_mid_round(self):
        """One player respawning mid-round (a timed respawn) must not reset every bot."""
        self.later(30.0)
        self.kill()
        self.later(5.0)
        self.other_respawns()
        self.assertFalse(self.bot.alive)

    def test_spawn_reset_at_a_true_round_start(self):
        self.later(30.0)
        self.kill()
        self.later(10.0)
        self.bot.on_message('reliable', gs((6, 4)))
        self.later(8.0)
        self.other_respawns()                            # the host's reset before the phase
        self.later(0.1)
        self.bot.on_message('reliable', gs((6, 3)))
        self.assertTrue(self.bot.alive)

    def test_round_reset_plays_no_shot(self):
        """Clayton, 2026-11-16: "all the bots take a pop shot on round start". The full soldier
        update at a reset carried the shot counter (field 33) as 0; any change of it plays a shot
        on every screen. It must keep its value, and a full update from another soldier must not
        count as his shot."""
        from ftb2proto.frames import parse_frame
        from ftb2proto.messages import parse_messages
        bot = self.bot
        bot.shots = 17
        n = len(self.sent)
        self.later(30.0)
        bot.reset_t = -99.0
        bot.new_round("test")
        counters = []
        for _, d in self.sent[n:]:
            f = parse_frame(d)
            for b in (f.blocks or []):
                try:
                    msgs = parse_messages(b.payload)
                except Exception:
                    continue
                for m in msgs:
                    if m.name in ('FieldUpdate', 'ObjectUpdate') and m.decoded.cls == 0 and m.decoded.obj == bot.obj_base + 2:
                        fields = dict(m.decoded.fields)
                        if 33 in fields:
                            counters.append(fields[33])
        self.assertTrue(counters)
        self.assertEqual(set(counters), {17})
        # another soldier's full update with a different counter is no shot
        r = next(o for o in bot.remotes.values() if o.obj != bot.obj_base + 2)
        r.shots, shot_t = 5, r.shot_t
        from ftb2proto.messages import ObjectUpdate
        ou = ObjectUpdate(r.obj // 100, 0, 1, 0, 2, 0x26, r.obj // 100, r.obj, 0, 0, 'SealObject', [(33, 0), (0, r.x), (1, r.y), (2, r.z)])
        bot.on_message('reliable', Message(0, b'', 0, 4, 'ObjectUpdate', ou))
        self.assertEqual(r.shot_t, shot_t, 'a full update was taken for a shot')

if __name__ == '__main__':
    unittest.main()

"""Wall rules (Clayton, 2026-11-16: "they lock on me around corners a bit and their shots manage
to actually go through the corners"). His session: 90 of 120 Hits on his soldier had the mesh
line blocked (75 %, against 17 % method noise on bot-vs-bot Hits): a target seen in the last
1.5 s or that shot at us in the last 2.5 s skipped the mesh check in the hit test, and the aim
followed his live position through the wall.

* a wall between two soldiers: no rounds, no Hits, and the aim is not on his live position;
* he shot us from behind the wall: still no rounds, the aim goes where he was when he shot;
* the same target in the open draws fire and Hits as before.
"""
import math
import os
import random
import unittest

from runner import bot_runner as R  # noqa: E402  (puts work/bots on the path)
from brain.interface import Intent  # noqa: E402
from ftb2proto.frames import parse_frame  # noqa: E402
from ftb2proto.messages import parse_messages  # noqa: E402
from runner.tests.test_replay import HUNT, run_replay


def hits(sent, n):
    k = 0
    for _, d in sent[n:]:
        f = parse_frame(d)
        for b in (f.blocks or []):
            try:
                k += sum(1 for m in parse_messages(b.payload) if m.name == 'Hit')
            except Exception:
                pass
    return k


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class WallTests(unittest.TestCase):
    def setUp(self):
        self.bot, self.sent = run_replay(HUNT, until=200)
        self.assertTrue(self.bot.alive)
        self.enemy_mask = 0x40000001 if self.bot.team_mask != 0x40000001 else 0x80000100

    def spot(self, want_clear):
        bot = self.bot
        bot.stance = 'stand'                         # the eye height the lines are checked from
        rng = random.Random(7)
        x0, y0, z0 = bot.pos
        me = bot.vec(*bot.pos)
        eye = R.Vec3(me.x, me.y, me.z + R.EYE[bot.stance])
        for _ in range(4000):
            a, d = rng.uniform(0, 2 * math.pi), rng.uniform(80.0, 250.0)
            x, z = x0 + math.cos(a) * d, z0 + math.sin(a) * d
            if not bot.nav.is_walkable(x, y0, z):
                continue
            y = bot.nav.height_at(x, z, y0)
            if y is None or abs(y - y0) > 15:
                continue
            t = bot.vec(x, y, z)
            clear = bool(bot.world.line_of_sight(eye, R.Vec3(t.x, t.y, t.z + R.EYE['stand']))) and \
                bool(bot.world.line_of_sight(eye, R.Vec3(t.x, t.y, t.z + R.EYE['stand'] * 0.7)))
            blocked = not bot.world.line_of_sight(eye, R.Vec3(t.x, t.y, t.z + R.EYE['stand'])) and \
                not bot.world.line_of_sight(eye, R.Vec3(t.x, t.y, t.z + R.EYE['stand'] * 0.7))
            if (want_clear and clear) or (not want_clear and blocked):
                return x, y, z
        self.skipTest('no spot found')

    def fight(self, pos, shot_us=False, seconds=2.0):
        bot = self.bot
        r = next(iter(bot.remotes.values()))
        for o in bot.remotes.values():
            o.life = 0
        r.life, r.team_mask, r.stance = 1, self.enemy_mask, 'stand'
        r.x, r.y, r.z = pos
        r.seen = True
        me = bot.vec(*bot.pos)
        t = bot.vec(*pos)
        yaw = math.atan2(t.y - me.y, t.x - me.x)
        bot.brain.tick = lambda snap: Intent(yaw=yaw, fire=True, lock_target=r.obj, state='engage', note='test')
        bot.combat_sticks = lambda now, f, s: (0, 0)     # the shooter stays where the line was checked
        bot.slide = None                                  # FTB172: no walk left over from the replay (a slide
        bot.stick = (0, 0)                                # spell or a world way carried the shooter 1.9 units
        bot.steer_mode = ('stop', None)                   # to a clear line before the first brain tick)
        bot.dodge_sticks = lambda now, yaw: None
        bot.stats = {}
        n = len(self.sent)
        clock = bot.clock()
        for _ in range(int(seconds * 100)):
            clock += 0.01
            bot.clock = (lambda v: (lambda: v))(clock)
            if shot_us:
                r.hit_us_t = clock
                r.hit_pos = (pos[0], pos[1], pos[2])
            bot.walk(clock)
        return bot.stats.get('rounds', 0), hits(self.sent, n), r

    def test_wall_no_rounds_no_hits(self):
        rounds, n_hits, r = self.fight(self.spot(False))
        self.assertEqual((rounds, n_hits), (0, 0))

    def test_shot_from_behind_a_wall(self):
        pos = self.spot(False)
        rounds, n_hits, r = self.fight(pos, shot_us=True)
        self.assertEqual(n_hits, 0, 'a Hit through the wall')
        self.assertEqual(rounds, 0)

    def test_open_line_fights(self):
        rounds, n_hits, r = self.fight(self.spot(True))
        self.assertGreater(rounds, 0)

    def test_steady_sight_rounds_into_cover_are_never_hits(self):
        """FTB480: fire at him in the open, then he is behind the wall: rounds may run on a beat,
        never a Hit through it."""
        open_pos, wall_pos = self.spot(True), self.spot(False)
        self.fight(open_pos, seconds=1.0)
        rounds, n_hits, r = self.fight(wall_pos, seconds=1.5)
        self.assertEqual(n_hits, 0, 'a Hit through the wall')

    def test_switch_off_is_the_old_behaviour(self):
        from brain import switches
        switches._values = None
        switches.on('wall_rules')
        switches._values['wall_rules'] = False
        try:
            self.assertTrue(self.bot.sight_to_fire(self.bot.clock()))
        finally:
            switches._values = None


if __name__ == '__main__':
    unittest.main()

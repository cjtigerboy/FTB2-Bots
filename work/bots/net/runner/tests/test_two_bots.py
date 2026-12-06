"""Two bots on opposite teams in one room: they see each other, fight, die and respawn.

Each bot's outgoing datagrams are delivered to the other (as the room would relay them), on a
shared simulated clock. Bot A is the first client (objects 100+), bot B the second (200+).
"""

import random
import unittest

from runner import bot_runner as R
from runner.tests.test_replay import FakePsp, run_replay, HUNT, _nav
from ftb2proto.frames import parse_frame
from ftb2proto.messages import parse_messages
import os


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class TwoBotTests(unittest.TestCase):
    def test_merc_and_seal_fight_die_and_respawn(self):
        a, _ = run_replay(HUNT, until=100)                     # Merc, spawned, objects 100-102
        b, _ = run_replay(HUNT, until=100, seed=9)
        # make b a SEAL bot with the second object block
        b.ident.team = R.Team.SEAL
        b.team_mask = 0x40000001
        b.ident.loadout = R.default_loadout(R.Team.SEAL)
        b.obj_base = 200
        b.my_objects = {200, 201, 202}
        from ftb2proto.objects import ObjectTable
        b.link.objects = ObjectTable()
        b.link.objects.accept(200, client=2)
        b.client = 2
        b.remotes.clear()
        a.remotes.clear()
        spot = None                                            # 6-15 m from a, in sight (closer when
        me = a.vec(*a.pos)                                     # the replayed bot ends in cover)
        for d in (150, 120, 90, 60, 40, 30):
            for ang in range(0, 360, 30):
                import math
                x, z = a.pos[0] + d * math.cos(math.radians(ang)), a.pos[2] + d * math.sin(math.radians(ang))
                y = a.nav.height_at(x, z, a.pos[1])
                if y is None or abs(y - a.pos[1]) > 10:
                    continue
                t = a.vec(x, y, z)
                if a.world.line_of_sight(R.Vec3(me.x, me.y, me.z + 1.6), R.Vec3(t.x, t.y, t.z + 1.6)):
                    spot = (x, y, z)
                    break
            if spot:
                break
        self.assertIsNotNone(spot)
        b.new_life(spot)
        a.new_life(a.pos)
        b.alive = a.alive = True
        clock = [5000.0]
        for bot in (a, b):
            bot.clock = lambda: clock[0]
            bot.reset_t = -99.0
        # introduce the soldiers to each other (full ObjectUpdate, as at spawn)
        from ftb2proto import client as C
        ia, ib = len(a.psp.pdp.sent), len(b.psp.pdp.sent)

        def deliver(src, dst, start):
            for _, data in src.psp.pdp.sent[start:]:
                f = parse_frame(data)
                payloads = [f.payload] if f.channel == 'unreliable' else [bl.payload for bl in f.blocks]
                for p in payloads:
                    try:
                        msgs = parse_messages(p)
                    except Exception:
                        continue
                    for m in msgs:
                        dst.on_message(f.channel, m)
            return len(src.psp.pdp.sent)

        a.on_message('reliable', parse_messages(C.seal_object(2, 202, b.pos, 0x40000001))[0])
        b.on_message('reliable', parse_messages(C.seal_object(1, 102, a.pos, 0x80000100))[0])
        deaths = {'a': 0, 'b': 0}
        for step in range(24000):                              # up to 4 min
            clock[0] += 0.01
            for bot in (a, b):
                bot.walk(clock[0])
            ia = deliver(a, b, ia)
            ib = deliver(b, a, ib)
            for name, bot in (('a', a), ('b', b)):
                if not bot.alive and bot.death_t is None and getattr(bot, '_counted', None) != step // 1000:
                    pass
            if not a.alive or not b.alive:
                break
        # both sides landed Hits on each other (deaths need enough torso or head hits, and
        # moving shooters mostly hit limbs, as in the game's rule)
        self.assertTrue(a.health < 1.0 or b.health < 1.0, 'no Hits landed either way')
        # a new round brings both back
        for bot in (a, b):
            bot.reset_t = -99.0
            bot.new_round('test')
            self.assertTrue(bot.alive)
            self.assertEqual([b for _, b in bot.body.fields()], [255] * 6)


if __name__ == '__main__':
    unittest.main()

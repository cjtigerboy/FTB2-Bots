"""FTB175 guards: in team modes a bot starts its round on a base spawn (group 0 of its side).

* every map, Demolition and Suppression, both sides, 200 draws: the spawn is a group 0 point
  of that side; with the switch off the old point comes back;
* the bot's random stream is the same with the switch on and off (one draw either way);
* Free for all keeps every group.
"""
import random
import types
import unittest

from runner import bot_runner as R
from runner import maps as M
from brain import switches

import sys
sys.path.insert(0, str(R.BOTS.parent / 'nav'))
from navmap import NavMap  # noqa: E402

MAPS = ('poppy-field', 'morocco-market', 'heroin-complex', 'chile-neighborhood', 'villa', 'border-town',
        'water-rig', 'poland-winter', 'soviet-base', 'dam', 'fort', 'morocco-rockslide')
SEAL, MERC = 0x40000001, 0x80000100


def bot(nav, mode, mask, seed):
    b = types.SimpleNamespace()
    b.nav = nav
    b.rng = random.Random(seed)
    b.team_mask = mask
    b.match = types.SimpleNamespace(current=lambda: types.SimpleNamespace(mode=mode))
    return b


def with_switch(value, fn):
    switches.on("base_spawns")                      # make sure the table is loaded
    old = switches._values.get("base_spawns", True)
    switches._values["base_spawns"] = value
    try:
        return fn()
    finally:
        switches._values["base_spawns"] = old


class BaseSpawnTests(unittest.TestCase):
    def test_team_modes_start_on_the_base(self):
        moved = 0
        for mid in MAPS:
            nav = NavMap.load(mid)
            for mode, key in (('DEMOLITION', 'DEM'), ('SUPPRESSION', 'SUP')):
                if key not in nav.modes():
                    continue
                for mask, side in ((SEAL, 0), (MERC, 1)):
                    base = {(s['x'], s['y'], s['z']) for s in nav.spawns(key, side=side, group=0)}
                    every = {(s['x'], s['y'], s['z']) for s in nav.spawns(key, side=side)}
                    self.assertTrue(base, (mid, key, side))
                    for seed in range(200):
                        on_b, off_b = bot(nav, mode, mask, seed), bot(nav, mode, mask, seed)
                        p_on = with_switch(True, lambda: R.HuntBot.pick_spawn(on_b))
                        p_off = with_switch(False, lambda: R.HuntBot.pick_spawn(off_b))
                        self.assertIn(p_on, base, (mid, key, side, seed))
                        self.assertIn(p_off, every, (mid, key, side, seed))
                        # the old draw, untouched: same point when it was a base point already
                        if p_off in base:
                            self.assertEqual(p_on, p_off)
                        else:
                            moved += 1
                        # one draw either way: the streams stay together
                        self.assertEqual(on_b.rng.random(), off_b.rng.random())
        self.assertGreater(moved, 1000)             # the fault was real: many draws lay off the base

    def test_free_for_all_keeps_every_group(self):
        seen = 0
        for mid in MAPS:
            nav = NavMap.load(mid)
            if 'FFA' not in nav.modes():
                continue
            groups = {s.get('group', 0) for s in nav.spawns('FFA', side=1)}
            if len(groups) < 2:
                continue
            seen += 1
            by_pos = {(s['x'], s['y'], s['z']): s.get('group', 0) for s in nav.spawns('FFA', side=1)}
            got = set()
            for seed in range(300):
                b = bot(nav, 'FREEFORALL', MERC, seed)
                got.add(by_pos[with_switch(True, lambda: R.HuntBot.pick_spawn(b))])
            self.assertGreater(len(got), 1, mid)
        self.assertGreater(seen, 0)

    def test_exchange_rule(self):
        spots = [dict(x=0.0, y=0.0, z=0.0, group=0, slot=3, alt=0), dict(x=9.0, y=0.0, z=0.0, group=0, slot=3, alt=1),
                 dict(x=50.0, y=0.0, z=0.0, group=0, slot=4, alt=0)]
        self.assertEqual(R.base_spawn(spots, dict(x=400.0, y=0.0, z=0.0, group=1, slot=3, alt=1))['x'], 9.0)
        self.assertEqual(R.base_spawn(spots, dict(x=400.0, y=0.0, z=0.0, group=1, slot=4, alt=1))['x'], 50.0)
        self.assertEqual(R.base_spawn(spots, dict(x=45.0, y=0.0, z=0.0, group=2, slot=9, alt=0))['x'], 50.0)
        lone = dict(x=1.0, y=0.0, z=0.0, group=1, slot=0, alt=0)
        self.assertIs(R.base_spawn([lone], lone), lone)


if __name__ == '__main__':
    unittest.main()

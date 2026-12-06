"""Guard: a 15-bot round on the real Silent Canyon nav must not bunch up.

Measure: the share of alive-bot samples (every second) with 2 or more teammates within 6 m
(3+ of a team inside a grenade radius; the manager's definition), overall and in the first
15 s of a life (spawn exits). Bars (average of 3 seeds): overall under 10 %, spawn exits under
20 %, no single round over 18 %.
Live baseline before the spacing rules (FTB070 run): 27-28 %; this sim without them: 29-47 %.
"""
import math
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOTS = os.path.abspath(os.path.join(HERE, '..', '..'))
NAV = os.path.abspath(os.path.join(BOTS, '..', 'nav'))


def bunching(seed, seconds=120.0):
    from brain.catalog import Catalog
    from brain.identity import make_lobby
    from brain.interface import GameMode
    from brain.worldmap import load_map
    from brain.sim.world import SimWorld
    from brain.sim.navgrid import NavGrid
    cat = Catalog.load()
    rng = random.Random(seed)
    mode = GameMode.SUPPRESSION
    bots = make_lobby(rng, 8, 7, 'DAM_MP', mode, 0.45, cat)
    w = SimWorld(NavGrid(load_map('poppy-field', mode.value)), bots, mode, seed=seed, catalog=cat, respawn=True)
    born, n, b, ns, bs, steps = {}, 0, 0, 0, 0, 0
    while w.time < seconds:
        w.step()
        steps += 1
        for p in w.players:
            if p.alive and p.pid not in born:
                born[p.pid] = w.time
            elif not p.alive:
                born.pop(p.pid, None)
        if steps % 20:
            continue
        alive = [p for p in w.players if p.alive]
        for p in alive:
            mates = sum(1 for q in alive if q is not p and q.team == p.team
                        and math.hypot(q.pos.x - p.pos.x, q.pos.y - p.pos.y) < 6.0)
            spawn = w.time - born.get(p.pid, -99.0) < 15.0
            n += 1
            ns += spawn
            if mates >= 2:
                b += 1
                bs += spawn
    return b / max(1, n), bs / max(1, ns)


@unittest.skipUnless(os.path.isdir(NAV), 'nav data not present')
class BunchingTests(unittest.TestCase):
    def test_round_stays_spread(self):
        runs = [bunching(seed) for seed in (1, 2, 3)]
        overall = sum(r[0] for r in runs) / len(runs)
        spawn = sum(r[1] for r in runs) / len(runs)
        self.assertLess(overall, 0.10, '%.3f of samples bunched (seeds 1-3: %s)' % (overall, runs))
        self.assertLess(spawn, 0.20, 'spawn exits %.3f bunched' % spawn)
        self.assertLess(max(r[0] for r in runs), 0.18, 'one round far over: %s' % runs)


if __name__ == '__main__':
    unittest.main()

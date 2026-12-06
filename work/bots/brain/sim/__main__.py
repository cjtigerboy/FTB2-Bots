"""Run a headless bot match and print what happened.

From the folder that holds the brain package (work\\bots):

    python -m brain.sim
    python -m brain.sim --mode DEMOLITION --seals 6 --mercs 6 --seconds 240 --seed 4 --feed
    python -m brain.sim --mode FREEFORALL --seals 8 --mercs 0 --map alleys
"""
import argparse
import random
import time

from ..catalog import Catalog
from ..identity import make_lobby
from ..interface import GameMode
from . import maps
from .world import SimWorld


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m brain.sim', description='Headless bot match.')
    ap.add_argument('--map', default='compound', choices=sorted(maps.MAPS))
    ap.add_argument('--mode', default='SUPPRESSION',
                    choices=['SUPPRESSION', 'FREEFORALL', 'DEMOLITION', 'CONTROL'])
    ap.add_argument('--seals', type=int, default=8)
    ap.add_argument('--mercs', type=int, default=8)
    ap.add_argument('--seconds', type=float, default=180.0)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--difficulty', type=float, default=0.45, help='0 (new players) to 1 (clan regulars)')
    ap.add_argument('--game-map', default='DAM_MP', help='which game map armory to draw kit from')
    ap.add_argument('--no-respawn', action='store_true', help='round based: dead until the round ends')
    ap.add_argument('--feed', action='store_true', help='print the kill feed')
    ap.add_argument('--quiet', action='store_true', help='only print the scoreboard')
    args = ap.parse_args(argv)

    catalog = Catalog.load()
    rng = random.Random(args.seed)
    mode = GameMode(args.mode)
    ffa = mode == GameMode.FREE_FOR_ALL
    kit_mode = mode
    bots = make_lobby(rng, args.seals, args.mercs, args.game_map, kit_mode, args.difficulty, catalog,
                      free_for_all=ffa)
    world = SimWorld(maps.load(args.map), bots, mode, seed=args.seed, catalog=catalog,
                     respawn=not args.no_respawn)

    if not args.quiet:
        print('lobby: %s on %s, %d players' % (mode.value, args.map, len(bots)))
        for b in bots:
            print('  ' + b.card(catalog))
        print()

    started = time.time()
    world.run(args.seconds)
    took = time.time() - started

    if args.feed:
        print('\n'.join(world.feed))
        print()
    print(world.scoreboard())
    if not args.quiet:
        print()
        print('scores: %s' % (world.scores or '-'))
        print('time in each state: ' + ', '.join('%s %.0f%%' % (k, v * 100) for k, v in world.state_share().items()))
        fastest = max(p.max_turn_rate for p in world.players)
        print('fastest turn asked of any body: %.0f deg/s' % (fastest * 57.2958))
        print('simulated %.0f s in %.1f s' % (args.seconds, took))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

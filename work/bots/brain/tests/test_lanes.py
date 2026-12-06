"""Lanes (Clayton, 2026-11-16: "They need to utilize all lanes of the map too").

The deal (DealTests, no map needed):
* no lane takes more than its cap (about 40 % of the team, never less than an even split), for
  every team size from 1 to 16 on 2, 3 and 4 lanes;
* no lane stays empty while the team has as many bots as lanes; a thinner team takes the
  shortest lanes, one bot each;
* the same seed gives the same deal, whatever order the roster comes in; another seed (the next
  round) gives another;
* personas lean (rushers to the shortest lane, flankers to the outer ones, snipers to the
  longest views) and are not locked.

The routes (LaneTests): the stored maps give two or more distinct routes, both ways; claims
outside a deal spread with a cap, roll on their own seed and forget players who left and
matches that are over; routes are per map and mode and the same whoever asks.

The brain's side (BrainLaneTests):
* a lane at every spawn, none with the switch off or on a map without lane data, and the bot's
  own random stream untouched;
* the lane is kept through the round; it changes only on the listed events (last alive, the
  lane's teammates all dead, the bomb planted elsewhere, the far end reached, carrying the
  bomb, the fail-safe), and a full lane refuses a move unless it is forced;
* every travel goal handed out lies outside the bases, at a stop point of the lane or in clear
  reach of one, and has a path;
* far noises are left to the lane they are on; nobody camps on another bot's lane; nobody
  creeps out of his own base;
* defenders stand on their lanes outside the base, a carrier and his hunters come down a lane.

The guard (MarketDayGuardTest): ten simulated minutes of 8 v 8 Suppression on Market Day with
lanes on keep the time within 30 m of the bases under 25 %, every lane at 10 % or more of its
team's traffic and nearly every lane walked by each team in every round.
"""
import os
import random
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
NAV = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'nav'))
MAPS = ('poppy-field', 'morocco-market', 'heroin-complex')


def lane_facts(length, side=None, sight=None):
    n = len(length)
    return {'length': list(length), 'side': list(side or [0.0] * n), 'sight': list(sight or [10.0] * n)}


class DealTests(unittest.TestCase):
    LENGTHS = {2: (120.0, 150.0), 3: (150.0, 120.0, 180.0), 4: (160.0, 120.0, 200.0, 140.0)}
    KINDS = ('rusher', 'flanker', 'sniper', 'camper', 'support', 'newbie', 'objective', 'sneaker')

    def setUp(self):
        from brain import switches
        switches.on('lanes')
        self._was = dict(switches._values)
        switches._values['lane_focus'] = False   # FTB525 leans the deal on purpose; these pin the even deal

    def tearDown(self):
        from brain import switches
        switches._values.clear()
        switches._values.update(self._was)

    def people(self, size):
        return {pid: self.KINDS[pid % len(self.KINDS)] for pid in range(1, size + 1)}

    def test_caps_and_no_empty_lane_for_every_team_size(self):
        from brain import lanes
        for n, lengths in self.LENGTHS.items():
            f = lane_facts(lengths, side=[(-1) ** i * 10.0 * i for i in range(n)], sight=range(10, 10 + n))
            short = sorted(range(n), key=lambda i: lengths[i])
            for size in range(1, 17):
                people = self.people(size)
                for seed in range(40):
                    d = lanes.deal(list(people), people, f, seed)
                    self.assertEqual(sorted(d), sorted(people))
                    counts = [list(d.values()).count(i) for i in range(n)]
                    what = '%d bots on %d lanes, seed %d: %s' % (size, n, seed, counts)
                    if size >= n:
                        self.assertGreaterEqual(min(counts), 1, what)
                        self.assertLessEqual(max(counts), lanes.cap_for(size, n), what)
                    else:
                        self.assertEqual(sorted(i for i in range(n) if counts[i]), sorted(short[:size]), what)
                        self.assertEqual(max(counts), 1, what)

    def test_the_cap_is_about_forty_percent(self):
        from brain import lanes
        self.assertEqual([lanes.cap_for(8, n) for n in (2, 3, 4)], [4, 3, 3])
        self.assertEqual([lanes.cap_for(s, 3) for s in (1, 3, 5, 6, 10, 16)], [1, 1, 2, 2, 4, 6])
        self.assertEqual(lanes.cap_for(8, 0), 0)

    def test_same_seed_same_deal_another_seed_another(self):
        from brain import lanes
        f = lane_facts(self.LENGTHS[3], side=(0.0, 30.0, -30.0), sight=(10.0, 12.0, 30.0))
        people = self.people(8)
        ids = list(people)
        a = lanes.deal(ids, people, f, 77)
        self.assertEqual(a, lanes.deal(ids, people, f, 77))
        self.assertEqual(a, lanes.deal(ids[::-1], people, f, 77))          # the roster's order is no input
        self.assertGreater(len({tuple(sorted(lanes.deal(ids, people, f, s).items())) for s in range(20)}), 5)

    def test_the_deal_uses_its_own_generator(self):
        from brain import lanes
        f = lane_facts(self.LENGTHS[3])
        random.seed(5)
        want = random.random()
        random.seed(5)
        lanes.deal(range(1, 9), self.people(8), f, 3)
        self.assertEqual(random.random(), want)

    def test_personas_lean_and_are_not_locked(self):
        from brain import lanes
        # lane 1 is the shortest, lanes 2 and 3 the outer ones, lane 0 has the longest views
        f = lane_facts((160.0, 120.0, 200.0, 180.0), side=(5.0, -5.0, 40.0, -40.0), sight=(30.0, 10.0, 12.0, 14.0))
        people = {1: 'rusher', 2: 'rusher', 3: 'flanker', 4: 'flanker', 5: 'sniper', 6: 'camper', 7: 'support',
                  8: 'newbie'}
        rounds = 400
        hit = {'rusher': 0, 'flanker': 0, 'sniper': 0, 'camper': 0}
        for seed in range(rounds):
            d = lanes.deal(list(people), people, f, seed)
            hit['rusher'] += (d[1] == 1) + (d[2] == 1)
            hit['flanker'] += (d[3] in (2, 3)) + (d[4] in (2, 3))
            hit['sniper'] += d[5] == 0
            hit['camper'] += d[6] == 1
        self.assertGreater(hit['rusher'] / (2.0 * rounds), 0.5)          # one lane of four by chance: 0.25
        self.assertLess(hit['rusher'] / (2.0 * rounds), 0.95)
        self.assertGreater(hit['flanker'] / (2.0 * rounds), 0.7)         # two lanes of four by chance: 0.5
        self.assertLess(hit['flanker'] / (2.0 * rounds), 0.98)
        self.assertGreater(hit['sniper'] / float(rounds), 0.5)
        self.assertLess(hit['sniper'] / float(rounds), 0.95)
        self.assertLess(hit['camper'] / float(rounds), 0.4)              # no leaning: no favourite

    # ------------------------------------------------------------ flank lanes (flank_lanes, FTB124 part 11)
    def flank_facts(self):
        """Three main lanes and two flank lanes (the last two: long, furthest out)."""
        f = lane_facts((150.0, 120.0, 180.0, 280.0, 300.0), side=(0.0, 20.0, -20.0, 60.0, -60.0),
                       sight=(10.0, 12.0, 30.0, 40.0, 50.0))
        f['flank'] = [False, False, False, True, True]
        return f

    def test_without_flank_lanes_the_deal_is_as_before(self):
        from brain import lanes
        for n, lengths in self.LENGTHS.items():
            f = lane_facts(lengths, side=[(-1) ** i * 10.0 * i for i in range(n)])
            g = dict(f, flank=[False] * n)
            for size in (3, 5, 8, 12):
                people = self.people(size)
                for seed in range(20):
                    self.assertEqual(lanes.deal(list(people), people, f, seed),
                                     lanes.deal(list(people), people, g, seed))

    def test_one_or_two_flankers_and_every_main_lane_filled(self):
        from brain import lanes
        f = self.flank_facts()
        used = 0
        for size in range(1, 17):
            people = self.people(size)
            for seed in range(60):
                d = lanes.deal(list(people), people, f, seed)
                self.assertEqual(sorted(d), sorted(people))
                counts = [list(d.values()).count(i) for i in range(5)]
                what = '%d bots, seed %d: %s' % (size, seed, counts)
                wide = counts[3] + counts[4]
                most = 0 if size < lanes.FLANK_MIN_TEAM else (2 if size >= lanes.FLANK_TWO else 1)
                self.assertLessEqual(wide, most, what)
                self.assertLessEqual(max(counts[3:]), lanes.FLANK_CAP, what)
                if size >= 3:
                    self.assertGreaterEqual(min(counts[:3]), 1, what)
                if size == 7:
                    used += wide > 0
        self.assertGreater(used / 60.0, 0.4)           # most rounds someone goes wide, not all
        self.assertLess(used / 60.0, 1.0)

    def test_only_the_outer_leaning_takes_a_flank_lane(self):
        from brain import lanes
        f = self.flank_facts()
        rng = random.Random(1)
        for _ in range(20):
            self.assertEqual(lanes._leaning('rusher', f, rng), [1])
            self.assertEqual(lanes._leaning('sniper', f, rng), [2])       # the longest view of the main lanes
            self.assertEqual(sorted(lanes._leaning('flanker', f, rng)), [3, 4])
        people = {pid: 'sniper' for pid in range(1, 9)}
        for seed in range(40):
            d = lanes.deal(list(people), people, f, seed)
            self.assertLessEqual(sum(1 for v in d.values() if v >= 3), 2)

    def test_a_claim_takes_a_flank_lane_only_as_a_leaning_and_one_at_a_time(self):
        from brain import lanes
        from brain.interface import Team

        class M:
            map_id = 'flank-test'
            mode = 'DEMOLITION'
        lanes.reset()
        picks = [lanes.claim(M, Team.SEAL, pid, '', pid, 5, now=1.0, cap=3, flank={3, 4}) for pid in range(1, 10)]
        self.assertFalse(set(picks) & {3, 4}, picks)
        lanes.reset()
        picks = [lanes.claim(M, Team.SEAL, pid, 'flanker', pid, 5, now=1.0, cap=3, prefer=[3, 4], flank={3, 4})
                 for pid in range(1, 10)]
        self.assertEqual(picks.count(3), 1, picks)
        self.assertEqual(picks.count(4), 1, picks)
        lanes.reset()


class Detour:
    """Stands in for the runner's per-bot route wrapper: find_path must not be asked of it."""

    def __init__(self, world):
        self.world = world

    def __getattr__(self, name):
        return getattr(self.world, name)

    def find_path(self, start, goal):
        raise AssertionError('routes were planned through a bot\'s own route wrapper')


@unittest.skipUnless(os.path.isdir(NAV), 'nav data not present')
class LaneTests(unittest.TestCase):
    def setUp(self):
        from brain import lanes
        lanes.reset()

    def routes(self, map_id, mode='SUPPRESSION'):
        from brain import lanes
        from brain.interface import Team
        from brain.worldmap import load_map
        m = load_map(map_id, mode)
        return m, lanes.routes(m, Team.SEAL, Team.MERC), lanes.routes(m, Team.MERC, Team.SEAL)

    def test_distinct_routes_on_the_stored_maps(self):
        for map_id in MAPS:
            _, a, b = self.routes(map_id)
            self.assertGreaterEqual(len(a), 2, '%s SEAL routes: %d' % (map_id, len(a)))
            self.assertGreaterEqual(len(b), 2, '%s Merc routes: %d' % (map_id, len(b)))
            mids = [r[len(r) // 2] for r in a]
            self.assertTrue(all(p.dist2d(q) >= 10.0 for i, p in enumerate(mids) for q in mids[i + 1:]))

    def test_claims_spread_with_a_cap(self):
        from brain import lanes
        from brain.interface import Team
        m, a, _ = self.routes('poppy-field')
        rng = random.Random(2)
        picks = [lanes.claim(m, Team.SEAL, pid, 'rusher' if pid % 3 else 'flanker', rng, len(a)) for pid in range(1, 9)]
        counts = [picks.count(i) for i in range(len(a))]
        self.assertTrue(all(c >= 1 for c in counts), counts)
        self.assertLessEqual(max(counts), lanes.CAP)

    def test_next_point_is_ahead(self):
        from brain import lanes
        m, a, _ = self.routes('poppy-field')
        r = a[0]
        p = lanes.next_point(r, r[0])
        self.assertGreater(r.index(p), 0)
        self.assertGreaterEqual(r[0].dist2d(p), 10.0)

    def test_same_seed_same_lanes(self):
        from brain import lanes
        from brain.interface import Team
        m, a, _ = self.routes('morocco-market')

        def deal():
            lanes._claims.clear()
            return [lanes.claim(m, Team.SEAL, pid, '', pid * 7919, len(a), now=1.0) for pid in range(1, 9)]
        self.assertEqual(deal(), deal())

    def test_stale_claims_do_not_count(self):
        from brain import lanes
        from brain.interface import Team
        m, a, _ = self.routes('morocco-market')
        for pid in (1, 2, 3):
            lanes.claim(m, Team.SEAL, pid, '', pid, len(a), now=200.0)
        # a new match (the clock starts again): the old table is forgotten
        lanes.claim(m, Team.SEAL, 9, '', 9, len(a), now=5.0)
        self.assertEqual(set(lanes.table(m, Team.SEAL)), {9})
        # a player who left the room no longer holds a lane
        lanes.claim(m, Team.SEAL, 10, '', 10, len(a), now=6.0)
        lanes.claim(m, Team.SEAL, 11, '', 11, len(a), now=7.0, present={10, 11})
        self.assertEqual(set(lanes.table(m, Team.SEAL)), {10, 11})

    def test_routes_are_per_mode_and_the_same_for_everyone(self):
        from brain import lanes
        from brain.interface import Team
        from brain.worldmap import load_map
        m, a, _ = self.routes('morocco-market')
        self.assertIs(lanes.routes(Detour(Detour(m)), Team.SEAL, Team.MERC), a)       # same key, cached
        lanes.reset()
        b = lanes.routes(Detour(m), Team.SEAL, Team.MERC)                             # no path is asked for
        self.assertEqual([len(r) for r in a], [len(r) for r in b])
        dem = load_map('morocco-market', 'DEMOLITION')
        self.assertNotEqual(lanes._key(m), lanes._key(dem))

    def test_lane_types(self):
        from brain import lanes
        from brain.interface import Team
        for map_id in MAPS:
            m, a, _ = self.routes(map_id)
            f = lanes.facts(m, Team.SEAL, Team.MERC)
            self.assertEqual(len(f['length']), len(a))
            fl = f.get('flank') or [False] * len(a)
            wide = [i for i in range(len(a)) if fl[i]] or range(len(a))      # outer: a flank lane when there are any
            main = [i for i in range(len(a)) if not fl[i]]                   # shortest, long_sight: a main lane
            short = lanes.pick(m, Team.SEAL, Team.MERC, 'shortest')
            self.assertEqual(f['length'][short], min(f['length'][i] for i in main))
            outer = lanes.pick(m, Team.SEAL, Team.MERC, 'outer')
            self.assertEqual(abs(f['side'][outer]), max(abs(f['side'][i]) for i in wide))
            sight = lanes.pick(m, Team.SEAL, Team.MERC, 'long_sight')
            self.assertEqual(f['sight'][sight], max(f['sight'][i] for i in main))
            self.assertEqual(lanes.count(m, Team.SEAL, Team.MERC), len(a))
            for i in range(len(a)):
                self.assertLess(f['near'][i], f['far'][i])
                self.assertTrue(any(f['own'][i][f['near'][i]:f['far'][i] + 1]))
        with self.assertRaises(ValueError):
            lanes.pick(m, Team.SEAL, Team.MERC, 'scenic')


@unittest.skipUnless(os.path.isdir(NAV), 'nav data not present')
class BrainLaneTests(unittest.TestCase):
    """The brain's side: a lane at every spawn, kept for the round, and what the hooks hand out."""

    def setUp(self):
        from brain import lanes, switches
        from brain.interface import Team
        from brain.worldmap import load_map
        lanes.reset()
        switches.on('lanes')
        self._was = dict(switches._values)
        switches._values['lanes'] = True
        switches._values['lane_guards'] = True
        switches._values['lane_focus'] = False   # FTB525/526 change the deal and the goals on purpose;
        switches._values['wide_roam'] = False    # these tests pin the even deal and on-lane goals
        self.world = load_map('morocco-market', 'SUPPRESSION')
        self.home = lanes._centroid(self.world.spawn_points(Team.SEAL))
        self.away = lanes._centroid(self.world.spawn_points(Team.MERC))

    def tearDown(self):
        from brain import lanes, switches
        switches._values.clear()
        switches._values.update(self._was)
        lanes.reset()

    def snapshot(self, pid, pos, dead=(), enemies=8, objectives=(), time=0.05, time_left=0.0, respawn=False,
                 mode=None):
        from brain.interface import (GameMode, MatchState, PlayerView, RoundPhase, SelfState, Slot, Snapshot, Stance,
                                     Team, Vec3, WeaponState)
        gun = WeaponState(Slot.PRIMARY, 'M4A1', 30, 90, 30)
        me = SelfState(pid, Team.SEAL, True, pos, Vec3(), 0.0, 0.0, Stance.STAND, 1.0, Slot.PRIMARY,
                       {Slot.PRIMARY: gun})
        others = [PlayerView(q, Team.SEAL, q not in dead, self.home) for q in range(1, 9) if q != pid]
        others += [PlayerView(100 + q, Team.MERC, q < enemies, self.away) for q in range(8)]
        match = MatchState(mode or GameMode.SUPPRESSION, RoundPhase.LIVE, time_left, respawn, list(objectives))
        return Snapshot(time, me, others, match)

    def brain(self, world=None, pid=1, seed=3, persona='rusher', respawn=True):
        from brain.brain import BotBrain
        from brain.catalog import Catalog
        from brain.difficulty import Skill
        from brain.interface import Team
        from brain.personas import PERSONAS
        world = world or self.world
        b = BotBrain(PERSONAS[persona], Skill.from_level(0.5), world, random.Random(seed), Catalog.load())
        b.tick(self.snapshot(pid, world.spawn_points(Team.SEAL)[0], respawn=respawn))
        return b

    def team(self):
        """Eight SEAL bots dealt their lanes for a round."""
        kinds = ('rusher', 'flanker', 'sniper', 'camper', 'support', 'newbie', 'objective', 'sneaker')
        return [self.brain(pid=p, seed=p, persona=kinds[p - 1], respawn=False) for p in range(1, 9)]

    def look(self, b, pos, **kw):
        """Put the bot at pos with the world as given, without running its states."""
        snap = self.snapshot(b.me.player_id, pos, time=kw.pop('time', b.now + 1.0), **kw)
        b.snap, b.me, b.now = snap, snap.me, snap.time
        return b

    def facts(self):
        from brain import lanes
        from brain.interface import Team
        return lanes.routes(self.world, Team.SEAL, Team.MERC), lanes.facts(self.world, Team.SEAL, Team.MERC)

    def own_middle(self, lane):
        """A point of a lane that no other lane comes near, as far from them as it gets."""
        rs, f = self.facts()
        rest = [q for i, r in enumerate(rs) if i != lane for q in r]
        ks = [k for k in range(f['near'][lane], f['far'][lane] + 1) if f['own'][lane][k]]
        return max((rs[lane][k] for k in ks), key=lambda p: min(p.dist2d(q) for q in rest))

    # ---------------------------------------------------------------- at spawn
    def test_a_lane_at_spawn_and_none_when_switched_off(self):
        from brain import lanes, switches
        from brain.interface import Team
        b = self.brain()
        self.assertIsNotNone(b.route)
        self.assertEqual(lanes.table(self.world, Team.SEAL), {1: b.lane_index})
        self.assertEqual(b.lane_log[-1][1:], (b.lane_index, 'spawn'))
        switches._values['lanes'] = False
        off = self.brain(pid=2)
        self.assertIsNone(off.route)
        self.assertIsNone(off.lane_index)
        self.assertEqual(lanes.shape(off, 'push', 'hunt pick'), 'hunt pick')
        self.assertTrue(lanes.answers(off, self.away))
        self.assertFalse(lanes.off_lane(off))
        self.assertFalse(lanes.in_base(off))

    def test_a_map_without_lane_data_plays_without_lanes(self):
        import shutil
        import tempfile
        from brain import lane_data, lanes
        from brain.worldmap import load_map
        was, d = lane_data.DATA_DIR, tempfile.mkdtemp()       # (every stored map has lanes now)
        try:
            lane_data.DATA_DIR = d
            lane_data.forget()
            lanes.reset()
            b = self.brain(world=load_map('water-rig', 'SUPPRESSION'), respawn=False)
            self.assertIsNone(b.route)
            self.assertIsNone(b.lane_index)
        finally:
            lane_data.DATA_DIR = was
            lane_data.forget()
            lanes.reset()
            shutil.rmtree(d)

    def test_the_bots_own_rolls_do_not_change(self):
        from brain import switches
        on = self.brain(seed=11)
        switches._values['lanes'] = False
        off = self.brain(seed=11)
        self.assertIsNotNone(on.route)
        self.assertEqual(on.rng.getstate(), off.rng.getstate())               # after the spawn
        for b in (on, off):
            b.states['hunt']._pick_destination(b)
        self.assertEqual(on.rng.getstate(), off.rng.getstate())               # after a hunt pick
        self.assertEqual(on.rng.random(), off.rng.random())

    def test_eight_bots_cover_every_lane(self):
        from brain import lanes
        from brain.interface import Team
        for respawn in (True, False):                     # a claim per life, and a deal per round
            lanes.reset()
            bots = [self.brain(pid=p, seed=p, respawn=respawn) for p in range(1, 9)]
            n = lanes.count(self.world, Team.SEAL, Team.MERC)
            held = [b.lane_index for b in bots]
            self.assertEqual(set(held), set(range(n)))
            self.assertLessEqual(max(held.count(i) for i in range(n)), lanes.cap_for(8, n))
            self.assertEqual(lanes.table(self.world, Team.SEAL), {b.me.player_id: b.lane_index for b in bots})

    def test_a_new_round_is_a_new_deal(self):
        from brain import lanes
        from brain.interface import Team
        bots = self.team()
        n = lanes.count(self.world, Team.SEAL, Team.MERC)
        deals = [tuple(b.lane_index for b in bots)]
        for _ in range(5):
            for b in bots:
                b.on_spawn()                              # the game put everyone back at spawn
            held = [b.lane_index for b in bots]
            self.assertEqual(set(held), set(range(n)))
            self.assertLessEqual(max(held.count(i) for i in range(n)), lanes.cap_for(8, n))
            self.assertTrue(all(b.lane_log[-1][2] == 'spawn' for b in bots))
            deals.append(tuple(held))
        self.assertGreater(len(set(deals)), 1)

    def test_thin_teams_take_the_short_lanes(self):
        from brain import lanes
        from brain.interface import Team
        rs, f = self.facts()
        short = sorted(range(len(rs)), key=lambda k: (f['length'][k], k))
        # two bots, three lanes: the two shortest, whatever the seeds
        for seed in (1, 2, 3):
            lanes._claims.clear()
            got = [lanes.claim(self.world, Team.SEAL, pid, 'flanker', seed + pid, len(rs), short_first=short)
                   for pid in (1, 2)]
            self.assertEqual(got, short[:2])

    # ------------------------------------------------------- keeping the lane
    def test_switch_to_another_lane(self):
        from brain import lanes
        from brain.interface import Team
        b = self.brain()
        was = b.lane_index
        self.assertTrue(lanes.switch_for(b, reason='failsafe'))
        self.assertNotEqual(b.lane_index, was)
        self.assertIs(b.route, lanes.routes(self.world, Team.SEAL, Team.MERC)[b.lane_index])
        self.assertEqual(lanes.table(self.world, Team.SEAL)[1], b.lane_index)
        self.assertEqual(b.lane_log[-1][1:], (b.lane_index, 'failsafe'))
        short = lanes.pick(self.world, Team.SEAL, Team.MERC, 'shortest')
        before = b.lane_index
        self.assertEqual(lanes.switch_for(b, kind='shortest'), before != short)
        self.assertEqual(b.lane_index, short)
        self.assertFalse(lanes.switch_for(b, lane=b.lane_index))          # already there
        self.assertFalse(lanes.switch_for(b, lane=99))

    def test_a_full_lane_refuses_unless_forced(self):
        from brain import lanes
        from brain.interface import Team
        bots = self.team()
        n = lanes.count(self.world, Team.SEAL, Team.MERC)
        load = lanes.coverage(self.world, Team.SEAL)
        full = max(range(n), key=lambda i: load.get(i, 0))
        self.assertEqual(load[full], lanes.cap_for(8, n))
        b = next(x for x in bots if x.lane_index != full)
        was = b.lane_index
        self.assertFalse(lanes.switch_for(b, lane=full, reason='role'))
        self.assertEqual(b.lane_index, was)
        self.assertTrue(lanes.switch_for(b, lane=full, reason='role', force=True))
        self.assertEqual(b.lane_index, full)

    def test_the_lane_is_kept_through_the_round(self):
        from brain import lanes
        rs, f = self.facts()
        for b in self.team():
            lane, route = b.lane_index, b.route
            other = (lane + 1) % len(rs)
            for k in range(0, f['far'][lane] - 2, 3):                  # down the lane, short of its far end
                self.look(b, route[k])
                for kind in ('push', 'post', 'roam', 'flank'):
                    lanes.shape(b, kind, rs[other][len(rs[other]) // 2])
                for kind in ('heat', 'group'):
                    lanes.shape(b, kind, route[min(len(route) - 1, k + 5)])
            self.assertEqual(b.lane_index, lane)
            self.assertEqual([r for _, _, r in b.lane_log], ['spawn'])

    def test_the_lane_changes_only_on_the_listed_events(self):
        from brain import lanes
        from brain.interface import GameMode, Objective, ObjectiveKind
        from brain.objectives import Task
        rs, f = self.facts()
        n = len(rs)

        def fresh(pick=lambda b: True):
            lanes.reset()
            return next(b for b in self.team() if pick(b)), None

        # last alive, away from its lane: the lane it stands on
        b, _ = fresh()
        there = (b.lane_index + 1) % n
        self.look(b, self.own_middle(there), dead=range(1, 9))
        lanes.shape(b, 'push', None)
        self.assertEqual(b.lane_log[-1][1:], (there, 'last alive'))
        # ... and on its own lane it stays
        b, _ = fresh()
        lane = b.lane_index
        self.look(b, self.own_middle(lane), dead=range(1, 9))
        lanes.shape(b, 'push', None)
        self.assertEqual((b.lane_index, len(b.lane_log)), (lane, 1))

        # its lane's teammates all dead: the nearest lane with living teammates
        b, _ = fresh(lambda x: x.lane_shared)
        held = lanes.table(self.world, b.me.team)
        mates = [pid for pid, v in held.items() if v == b.lane_index and pid != b.me.player_id]
        self.assertTrue(mates)
        self.look(b, b.route[f['near'][b.lane_index]], dead=mates)
        lanes.shape(b, 'push', None)
        self.assertEqual(b.lane_log[-1][2], 'lane mates dead')
        self.assertNotIn(b.lane_index, [held[p] for p in mates])
        # ... but a lane mate that took another lane alive (a role, FTB127) is not followed:
        # the bot stays and its lane keeps a walker
        b, _ = fresh(lambda x: x.lane_shared)
        held = lanes.table(self.world, b.me.team)
        lane = b.lane_index
        mates = [pid for pid, v in held.items() if v == lane and pid != b.me.player_id]
        away = (lane + 1) % n
        for pid in mates:
            lanes._table(self.world, b.me.team)['held'][pid] = (away, b.now)
        self.look(b, b.route[f['near'][lane]])
        lanes.shape(b, 'push', None)
        self.assertEqual((b.lane_index, len(b.lane_log)), (lane, 1))

        # the bomb planted on another lane
        b, _ = fresh()
        there = (b.lane_index + 1) % n
        bomb = Objective('bomb', ObjectiveKind.DISARM, self.own_middle(there), state='planted')
        self.look(b, b.route[f['near'][b.lane_index]], objectives=[bomb], mode=GameMode.DEMOLITION)
        lanes.shape(b, 'push', None)
        self.assertEqual(b.lane_log[-1][1:], (there, 'bomb'))
        lanes.shape(b, 'push', None)                                   # the same bomb: no further change
        self.assertEqual(len(b.lane_log), 2)

        # the far end reached without meeting anyone: back along another lane
        b, _ = fresh()
        was = b.lane_index
        self.look(b, b.route[f['far'][was]])
        b.lane_at = f['far'][was]
        lanes.shape(b, 'push', None)
        self.assertEqual(b.lane_log[-1][2], 'lane clear')
        self.assertNotEqual(b.lane_index, was)
        self.assertEqual(b.lane_dir, -1)

        # carrying the bomb: the lane with the most living teammates
        b, _ = fresh(lambda x: lanes.coverage(self.world, x.me.team)[x.lane_index] == 2)
        crowd = max(range(n), key=lambda i: lanes.coverage(self.world, b.me.team)[i])
        got = lanes.via(self.look(b, b.route[0]), Task('goto', self.away, 'bomb', 2.0, True, 'deliver'))
        self.assertEqual(b.lane_log[-1][2], 'carrier')
        self.assertEqual(lanes.coverage(self.world, b.me.team)[b.lane_index], 4)
        self.assertIn(b.lane_index, [i for i in range(n) if i == crowd or
                                     lanes.coverage(self.world, b.me.team)[i] == 4])
        self.assertLess(got.dist2d(self.away), b.me.pos.dist2d(self.away))

        # every reason logged is a listed one
        self.assertTrue({'last alive', 'lane mates dead', 'bomb', 'lane clear', 'carrier'} < set(lanes.EVENTS))

    # ------------------------------------------------------------ the corridor
    def test_goals_lie_on_the_lane_outside_the_bases_in_clear_reach(self):
        from brain import lanes
        rs, f = self.facts()
        other = {0: 1, 1: 2, 2: 0}
        handed = 0
        for b in self.team()[:6]:
            lane, route = b.lane_index, b.route
            stops = [p for p, s in zip(route, lanes._stops[(lanes._key(self.world), 'seal')][lane]) if s]
            for k in range(0, f['far'][lane] - 6, 4):
                self.look(b, route[k])
                for kind, pick in (('push', None), ('post', rs[other[lane]][20]), ('roam', self.away),
                                   ('flank', self.home), ('group', self.home)):
                    p = lanes.shape(b, kind, pick)
                    handed += 1
                    what = 'lane %d at %d, %s: (%.1f, %.1f)' % (lane, k, kind, p.x, p.y)
                    self.assertGreater(p.dist2d(self.home), lanes.BASE_M, what)
                    self.assertGreater(p.dist2d(self.away), lanes.BASE_M, what)
                    q = min(stops, key=lambda s: s.dist2d(p))
                    self.assertLessEqual(q.dist2d(p), lanes.SPOT_M + 0.5, what)
                    self.assertTrue(q.dist2d(p) < 0.5 or lanes._reach(self.world, q, p), what)
                    self.assertLess(self.world.nearest_walkable(p).dist2d(p), 1.0, what)
                    self.assertTrue(self.world.find_path(route[k], p), what)
            self.assertEqual(b.lane_index, lane)
        self.assertGreater(handed, 100)

    def test_push_goes_out_of_the_base_along_the_lane(self):
        from brain import lanes
        rs, f = self.facts()
        b = self.brain()
        p = lanes.push_point(b, None)
        k = min(range(len(b.route)), key=lambda i: b.route[i].dist2d(p))
        self.assertLess(b.route[k].dist2d(p), lanes.PUSH_NEAR_M + 0.5)
        self.assertGreaterEqual(k, f['near'][b.lane_index])
        self.assertGreater(p.dist2d(self.home), lanes.BASE_M)
        # further down the lane the next goal is further still, the lane's way
        self.look(b, b.route[k])
        p2 = lanes.push_point(b, None)
        k2 = min(range(len(b.route)), key=lambda i: b.route[i].dist2d(p2))
        self.assertGreater(k2, k)
        b.route = None
        self.assertEqual(lanes.push_point(b, 'hunt pick'), 'hunt pick')

    def test_a_pick_in_the_corridor_ahead_is_kept_and_fights_are_free(self):
        from brain import lanes
        rs, f = self.facts()
        b = self.brain(respawn=False)
        lane, route = b.lane_index, b.route
        k = f['near'][lane] + 2
        self.look(b, route[k])
        ahead = route[min(f['far'][lane], k + 8)]
        self.assertIs(lanes.shape(b, 'post', ahead), ahead)                 # on the lane, ahead
        behind = route[max(0, k - 10)]
        self.assertIsNot(lanes.shape(b, 'post', behind), behind)            # behind: a goal ahead instead
        near = route[k + 3]
        self.assertIs(lanes.shape(b, 'heat', near), near)                   # a fight close by
        self.assertIs(lanes.shape(b, 'group', near), near)

    def test_far_noises_are_left_to_their_lane(self):
        from brain import lanes
        rs, f = self.facts()
        b = next(x for x in self.team() if x.lane_index == 1)             # the west lane, far from the others
        route = b.route
        k = f['near'][1] + 4
        far = self.own_middle(0)
        self.look(b, route[k])
        self.assertGreater(far.dist2d(route[k]), lanes.ANSWER_M)
        self.assertGreater(lanes._lane_distance(route, far), lanes.ANSWER_M)
        self.assertFalse(lanes.answers(b, far))                             # another lane's business
        self.assertIsNot(lanes.shape(b, 'heat', far), far)
        self.assertTrue(lanes.answers(b, route[k + 6]))                     # close by
        self.assertTrue(lanes.answers(b, route[f['far'][1]]))               # far, and on its own lane
        b.perception.last_hit_time = b.now                                  # being shot at
        self.assertTrue(lanes.answers(b, far))
        b.perception.last_hit_time = -99.0
        self.assertTrue(lanes.answers(self.look(b, route[k], time_left=60.0), far))       # late in the round
        self.assertTrue(lanes.answers(self.look(b, route[k], enemies=2), far))            # finishing it
        self.assertTrue(lanes.answers(self.look(b, route[k], dead=range(1, 9)), far))     # the last one

    def test_no_camping_on_another_lane_and_no_creeping_out_of_the_base(self):
        from brain import lanes
        rs, f = self.facts()
        b = next(x for x in self.team() if x.lane_index == 1)
        self.assertTrue(lanes.in_base(b))                                   # at spawn
        self.assertFalse(lanes.off_lane(b))
        self.look(b, b.route[len(b.route) // 2])
        self.assertFalse(lanes.in_base(b))
        self.assertFalse(lanes.off_lane(b))
        self.look(b, self.own_middle(0))
        self.assertTrue(lanes.off_lane(b))
        # the hold state ends at once there, and the hunt does not sneak inside the base
        from brain.states.hold import HoldState
        hold = HoldState()
        hold.enter(b)
        self.assertLessEqual(hold.until, b.now)
        self.look(b, b.route[len(b.route) // 2])
        hold.enter(b)
        self.assertGreater(hold.until, b.now)

    # ------------------------------------------------------------ the mode
    def test_defenders_stand_on_their_lanes_outside_the_base(self):
        from brain import lanes, switches
        from brain.objectives import Task
        rs, f = self.facts()
        site = self.home
        task = Task('hold', site, 'site', 10.0, False, 'defend')
        bots = self.team()
        first = {}
        for b in bots:
            spot = lanes.guard_point(b, task, 'own pick')
            lane = b.lane_index
            what = 'bot %d lane %d' % (b.me.player_id, lane)
            self.assertNotEqual(spot, 'own pick', what)
            k = min(range(len(b.route)), key=lambda i: b.route[i].dist2d(spot))
            self.assertLess(b.route[k].dist2d(spot), lanes.PUSH_NEAR_M + 0.5, what)
            self.assertGreater(spot.dist2d(site), lanes.BASE_M - lanes.PUSH_NEAR_M, what)
            self.assertTrue(f['near'][lane] - 2 <= k <= f['far'][lane] + 2, '%s point %d' % (what, k))
            if lane not in first:
                first[lane] = spot.dist2d(site)
                self.assertLess(spot.dist2d(site), lanes.GUARD_FAR_M + lanes.PUSH_NEAR_M + 6.0, what)
        self.assertEqual(set(first), set(range(len(rs))))                  # a first defender on every lane
        b = bots[0]
        self.assertEqual(lanes.guard_point(b, Task('hold', site, 'site', 10.0, False, 'guard'), 'own pick'), 'own pick')
        switches._values['lane_guards'] = False
        self.assertEqual(lanes.guard_point(b, task, 'own pick'), 'own pick')

    def test_guards_stay_back_from_the_bomb_and_behind_the_first(self):
        # Market Day lanes-on card (2026-11-17): SEAL defenders posted 7 to 25 m from the bomb,
        # in the open square the Mercs held; the second of a lane stood at its middle
        from brain import lanes, switches
        from brain.interface import Vec3
        from brain.objectives import Task
        rs, f = self.facts()
        site = self.home
        bomb = Vec3(86.1, 74.7, 0.5)                     # Market Day's bomb start
        cap = max(lanes.GUARD_OUT_M, site.dist2d(bomb) - lanes.GUARD_BOMB_M)
        task = Task('hold', site, 'site', 10.0, False, 'defend')
        for pull in (True, False):
            switches._values['guard_pullback'] = pull
            lanes.reset()
            bots = self.team()
            first, later = {}, []
            for b in bots:
                b.lane_bomb = bomb
                spot = lanes.guard_point(b, task, 'own pick')
                if b.lane_index in first:
                    later.append((b.lane_index, spot))
                else:
                    first[b.lane_index] = spot
            self.assertTrue(later)
            if pull:
                for lane, spot in first.items():
                    ok = [rs[lane][i] for i in range(f['near'][lane], f['far'][lane] + 1)
                          if lanes.GUARD_OUT_M <= rs[lane][i].dist2d(site) <= cap]
                    if ok:                               # (else the lane's first point out of the base)
                        self.assertLess(spot.dist2d(site), cap + lanes.PUSH_NEAR_M + 3.0, 'lane %d' % lane)
                for lane, spot in later:
                    self.assertLess(spot.dist2d(site), first[lane].dist2d(site) + 2 * lanes.PUSH_NEAR_M + 3.0)
            else:                                        # the old rule: the lane's middle
                self.assertTrue(any(spot.dist2d(bomb) < 20.0 for _, spot in later))

    def test_a_carrier_and_his_hunters_come_down_a_lane(self):
        from brain import lanes
        from brain.objectives import Task
        rs, f = self.facts()
        b = self.brain(respawn=False)
        for note in ('deliver', 'stop carrier', 'grab'):
            task = Task('goto', self.away, 'bomb', 2.0, True, note)
            self.look(b, b.route[2])
            p = lanes.via(b, task)
            self.assertIsNot(p, task.pos, note)
            self.assertIn(p, b.route, note)
            self.assertLess(p.dist2d(self.away), b.me.pos.dist2d(self.away) - 5.0, note)
            close = b.route[-8]
            self.assertLess(close.dist2d(self.away), lanes.VIA_MIN_M)
            self.assertIs(lanes.via(self.look(b, close), task), task.pos, note)       # close: straight for it
        urgent = Task('goto', self.away, 'bomb', 2.0, True, 'disarm')
        self.assertIs(lanes.via(self.look(b, b.route[2]), urgent), urgent.pos)

    def test_a_bot_gone_straight_does_not_flip_back_to_its_lane(self):
        # Thin Ice rig run, 11-17: a grabber 45 m from the bomb flipped every second between the
        # bomb and his lane point as he swayed across VIA_MIN_M, and the two paths started in
        # opposite directions; he stood a minute and nobody picked the bomb up all match
        from brain import lanes, switches
        from brain.objectives import Task
        from brain.interface import Vec3
        b = self.brain(respawn=False)
        task = Task('goto', self.away, 'bomb', 2.0, True, 'grab')
        far = b.route[2]
        self.assertIsNot(lanes.via(self.look(b, far), task), task.pos)            # far: its lane
        close = b.route[-8]
        self.assertIs(lanes.via(self.look(b, close), task), task.pos)              # close: straight
        for at in (far, close, far):
            self.assertIs(lanes.via(self.look(b, at), task), task.pos)             # and straight it stays
        moved = Task('goto', self.away + Vec3(10.0, 0.0, 0.0), 'bomb', 2.0, True, 'grab')
        self.assertIsNot(lanes.via(self.look(b, far), moved), moved.pos)          # the bomb moved: afresh
        other = Task('goto', self.away, 'bomb', 2.0, True, 'deliver')
        self.assertIsNot(lanes.via(self.look(b, far), other), other.pos)          # another job: afresh
        switches._values['via_hold'] = False
        lanes.via(self.look(b, close), task)
        self.assertIsNot(lanes.via(self.look(b, far), task), task.pos)            # off: as before

    def test_the_brain_takes_the_bomb_down_its_lane(self):
        # the whole brain, not the hook alone: a bot holding the bomb, with the site far off and
        # a post to guard at its feet, walks for a point of its lane nearer to the site whenever
        # its job is to deliver (with carrier_delivers, FTB173, that is always)
        from brain import lanes, objectives
        from brain.brain import BotBrain
        from brain.catalog import Catalog
        from brain.difficulty import Skill
        from brain.interface import (GameMode, MatchState, Objective, ObjectiveKind, PlayerView, RoundPhase,
                                     SelfState, Slot, Snapshot, Stance, Team, Vec3, WeaponState)
        from brain.personas import PERSONAS
        from brain.worldmap import load_map
        world = load_map('morocco-market', 'DEMOLITION')

        def snap(pos, t, carrying):
            gun = WeaponState(Slot.PRIMARY, 'M4A1', 30, 90, 30)
            me = SelfState(1, Team.SEAL, True, pos, Vec3(), 0.0, 0.0, Stance.STAND, 1.0, Slot.PRIMARY,
                           {Slot.PRIMARY: gun}, carrying='bomb' if carrying else None)
            others = [PlayerView(q, Team.SEAL, True, self.home) for q in range(2, 9)]
            others += [PlayerView(100 + q, Team.MERC, True, self.away) for q in range(8)]
            objs = [Objective('bomb', ObjectiveKind.PICKUP, pos, Team.NONE, 'carried', 1, 1.5),
                    Objective('site_0', ObjectiveKind.DELIVER, self.away, Team.MERC, 'idle', None, 1.0, Team.SEAL),
                    Objective('guard_1', ObjectiveKind.DEFEND, self.home, Team.SEAL, 'idle', None, 8.0, Team.SEAL)]
            return Snapshot(t, me, others, MatchState(GameMode.DEMOLITION, RoundPhase.LIVE, 300.0, False, objs))

        delivering = 0
        for name in sorted(PERSONAS):
            lanes.reset()
            objectives._grab.clear()
            b = BotBrain(PERSONAS[name], Skill.from_level(0.5), world, random.Random(2), Catalog.load())
            b.tick(snap(world.spawn_points(Team.SEAL)[0], 0.05, False))
            pos = b.route[3]
            for k in range(1, 80):
                want = b.tick(snap(pos, 0.05 + 0.1 * k, True))
            if want.note != 'deliver':
                continue
            delivering += 1
            goal = b.nav.goal
            self.assertIsNotNone(goal, name)
            self.assertLess(min(goal.dist2d(q) for q in b.route), 1.0, name)
            self.assertLess(goal.dist2d(self.away), pos.dist2d(self.away) - 5.0, name)
        self.assertGreaterEqual(delivering, len(PERSONAS) // 2)
        objectives._grab.clear()


@unittest.skipUnless(os.path.isdir(NAV), 'nav data not present')
class FlankBrainTests(unittest.TestCase):
    """Flank lanes (switch flank_lanes, FTB124 part 11) on Thin Ice, Demolition: four main lanes
    and four wide outer ones (two over raised ground, one through the boathouse). One or two bots of a team
    go wide, a carrier now and then takes a flank lane to plant, and a spare defender watches a
    flank lane that comes to his site. With the switch off there are no flank lanes."""

    snapshot = BrainLaneTests.snapshot
    brain = BrainLaneTests.brain
    look = BrainLaneTests.look

    def setUp(self):
        from brain import lanes, switches
        from brain.interface import Team
        from brain.worldmap import load_map
        lanes.reset()
        switches.on('lanes')
        self._was = dict(switches._values)
        switches._values.update(lanes=True, lane_guards=True, flank_lanes=True, learned_routes=False)   # (FTB327: Thin Ice's player lane would be lane 8)
        self.world = load_map('poland-winter', 'DEMOLITION')
        self.home = lanes._centroid(self.world.spawn_points(Team.SEAL))
        self.away = lanes._centroid(self.world.spawn_points(Team.MERC))

    tearDown = BrainLaneTests.tearDown

    def team(self, size=8, respawn=False):
        kinds = ('rusher', 'flanker', 'sniper', 'camper', 'support', 'newbie', 'objective', 'sneaker')
        return [self.brain(pid=p, seed=p, persona=kinds[(p - 1) % len(kinds)], respawn=respawn)
                for p in range(1, size + 1)]

    def test_off_no_flank_lanes(self):
        from brain import lanes, switches
        from brain.interface import Team
        n_on = lanes.count(self.world, Team.SEAL, Team.MERC)
        self.assertEqual(lanes.flanks(self.world, Team.SEAL), {4, 5, 6, 7})
        switches._values['flank_lanes'] = False
        lanes.reset()
        self.assertEqual(lanes.count(self.world, Team.SEAL, Team.MERC), n_on - 4)
        self.assertEqual(lanes.flanks(self.world, Team.SEAL), set())
        bots = self.team()
        self.assertEqual({b.lane_index for b in bots}, set(range(n_on - 4)))

    def test_one_or_two_go_wide_and_every_main_lane_is_walked(self):
        from brain import lanes
        from brain.interface import Team
        fl = {4, 5, 6, 7}
        for respawn in (False, True):
            lanes.reset()
            bots = self.team(respawn=respawn)
            held = [b.lane_index for b in bots]
            self.assertEqual(set(held) - fl, {0, 1, 2, 3}, held)
            self.assertLessEqual(sum(1 for i in held if i in fl), 2, held)
            self.assertLessEqual(max(held.count(i) for i in fl), lanes.FLANK_CAP, held)
        lanes.reset()
        small = self.team(size=3)
        self.assertFalse({b.lane_index for b in small} & fl)

    def test_a_carrier_sometimes_sneaks_down_a_flank_lane_to_plant(self):
        from brain import lanes
        from brain.interface import Team
        from brain.objectives import Task
        fl = {4, 5, 6, 7}

        class Roll:
            def __init__(self, x):
                self.x = x

            def random(self):
                return self.x
        task = Task('goto', self.away, 'bomb', 2.0, True, 'deliver')
        for x, sneaks in ((0.0, True), (0.99, False)):
            lanes.reset()
            bots = self.team()
            b = next(b for b in bots if b.lane_index not in fl)
            b.lane_rng = Roll(x)
            self.look(b, b.route[3])
            lanes.via(b, task)
            self.assertEqual(b.lane_index in fl, sneaks, b.lane_log[-1])
            if sneaks:
                self.assertEqual(b.lane_log[-1][2], 'sneak plant')

    def test_a_spare_defender_watches_a_flank_lane(self):
        from brain import lanes
        from brain.interface import Team
        from brain.objectives import Task
        fl = {4, 5, 6, 7}
        task = Task('hold', self.home, 'site', 10.0, False, 'defend')
        bots = self.team()
        self.assertEqual(lanes.flanks(self.world, Team.SEAL), fl)
        for b in bots:
            lanes.guard_point(b, task, 'own pick')
        guards = lanes._table(self.world, Team.SEAL)['guards']
        counter = [b for b in bots if b.lane_log[-1][2] == 'counter-flank']
        watched = {guards[b.me.player_id] for b in counter}
        self.assertTrue(counter)
        self.assertTrue(watched <= fl)
        self.assertEqual(len(watched), len(counter))                       # one each
        for i in fl:
            self.assertLessEqual(sum(1 for v in guards.values() if v == i), 2)


@unittest.skipUnless(os.path.isdir(NAV), 'nav data not present')
class MarketDayGuardTest(unittest.TestCase):
    """The fault this guards against: bots sitting on the two bases and one lane carrying the
    match (Clayton's Market Day session, 2026-11-16; without lanes this match spends 40 % of
    its time near the bases and its least used lane carries 3 % of a team's traffic).

    LANE_FLOOR is the floor this test holds, not the bar for switching lanes on (15 %): one
    ten-minute match swings by ten points on a lane, and over six matches the SEALs' east lane
    stands at 14 to 20 % (docs/changes/FTB124.md, part 2). So the floor is held by the mean of
    SEEDS matches, and every one of them stays over SEED_FLOOR, so a lane that really empties
    still fails. Over 40 seeds (B2 trial, 2026-11-18) the least used lane's share was 0.180 on
    average, sd 0.057, lowest 0.071; one seed alone sat under 0.10 about 1 time in 13, and any
    change to how fights go could tip it (FTB334). Asked by the audit thread."""
    BASE_BAR = 0.25
    LANE_FLOOR = 0.10
    SEED_FLOOR = 0.05
    SEEDS = (1, 2, 3)

    def test_ten_minutes_of_suppression_with_lanes_on(self):
        from brain import lanes, switches
        from brain.sim import lane_sim
        switches.on('lanes')
        was = dict(switches._values)
        runs = []
        try:
            for seed in self.SEEDS:
                runs.append(lane_sim.run('morocco-market', 'SUPPRESSION', seed=seed, seconds=600.0, lanes_on=True))
                switches._values.clear()
                switches._values.update(was)
                lanes.reset()
        finally:
            switches._values.clear()
            switches._values.update(was)
            lanes.reset()
        n = float(len(runs))
        for r in runs:
            self.assertEqual(r['routes'], {'seal': 3, 'terr': 3})
            self.assertGreater(r['kills_per_min'], 2.0, r)
        self.assertLess(sum(r['near_bases'] for r in runs) / n, self.BASE_BAR, runs)
        for team in ('seal', 'terr'):
            least = [min(r['traffic'][team]) for r in runs]
            self.assertGreaterEqual(sum(least) / n, self.LANE_FLOOR, '%s least used lane by seed %s' % (team, least))
            self.assertGreaterEqual(min(least), self.SEED_FLOOR, '%s least used lane by seed %s' % (team, least))
            used = [u for r in runs for u in r['lanes_used'][team]]
            self.assertGreaterEqual(sum(used), 2.5 * len(used), '%s lanes used per round %s' % (team, used))

    def test_one_seed_one_match_whatever_crowd_the_process_drew(self):
        """lane_sim draws the regulars' crowd from its seed: a crowd drawn before (each process
        draws its own in the project tree) does not change the match."""
        import random
        from brain import lanes, regulars, switches
        from brain.sim import lane_sim
        switches.on('lanes')
        was = dict(switches._values)
        out = []
        try:
            from brain.catalog import Catalog
            from brain.identity import make_lobby
            from brain.interface import GameMode
            names = [b.name for b in make_lobby(random.Random(7), 8, 8, 'DAM_MP', GameMode('SUPPRESSION'), 0.45,
                                                Catalog.load())]
            for k in (11, 12):
                w = regulars.make_world(random.Random(k))
                if k == 12:                              # a crowd with every one of the match's names in it
                    for g, n in zip(w.regulars, names):
                        g.name = n
                    w.reindex()
                regulars.reset(world_obj=w)
                out.append(lane_sim.run('morocco-market', 'SUPPRESSION', seed=7, seconds=60.0, lanes_on=True))
                switches._values.clear()
                switches._values.update(was)
                lanes.reset()
        finally:
            switches._values.clear()
            switches._values.update(was)
            lanes.reset()
        for r in out:
            r.pop('wall_s', None)                       # the wall clock the sim took
        self.assertEqual(out[0], out[1])

if __name__ == '__main__':
    unittest.main()

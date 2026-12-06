"""FTB229 and FTB247 guards: which way a bot faces on its spawn, and which spawn it takes.

Player report, 2026-11-17: "make sure spawns are facing the center of the map or facing each
other on all maps? Thin Ice Seal spawns are backwards", and "make spawn locations for each team
randomize ... also make sure spawn do not stack on top of each other".

Facing (switch spawn_facing). Every spawn record of the game carries a facing (0-7, 45 degrees
a step). The player's own soldier sent it as field 11 of each reset: -16383 on the Thin Ice
SEAL base (facing 2), 32766 on the Thin Ice Merc base and on Getaway (facing 4), 16383 on
Surge (facing 6). The bots sent 32766 on every spawn of every map.

* field 11 for a facing is what the real client sent;
* on all 12 maps and both sides a bot's reset carries its record's facing and the bot looks
  that way; on the Thin Ice SEAL base that is along +x, not +z;
* the Classic respawn and the first spawn carry it too; switch off: 32766 as before.

Places (switch spawn_spread). The game gives a client the record of its slot: the host is slot
1 (first set at a round start, second set at a respawn). The bots drew at random, so two could
get one record, and one could get the host's.

* a free record of the base is taken: never within 12 units of a soldier the bot sees, of a
  bot of the same match, or of the spot such a bot waits to respawn on; never the host's slot;
* a team of eight over many rounds never stacks and each bot starts from many different spots;
* with every record taken the old draw stands; switch off: the old draw, and the bot's own
  stream is drawn from once either way;
* Tripwire's two Mercenary records in the closed room over the oil-rig room (no way out on the
  nav) are never taken.

The host's own spot (switch host_spots, FTB251). Rig cards: at a match start a bot took the host's
spot itself (it picked on the host's first full update, before reading it), and at a round reset
one stood 1 m beside it (the host's reset came 0.1 s after the bot's). Records near the place the
host's game put him (first full update, a reset with y = 1.0, a Classic placement) are not taken.

A full base (switch spawn_widest, FTB253). Rig card, Cutoff: two Mercenaries stood 10 units apart,
because on a base of 32 records 10 units apart no record was 12 units from everyone and the old
draw stood. Now the record with the most room is taken: a team of eight on Cutoff never shares a
spot, and with the switch off the old draw stands as before.
"""
import math
import os
import random
import unittest
import weakref

from runner import bot_runner as R
from runner import coords
from runner import maps as M
from runner.tests.test_replay import HUNT, run_replay
from runner.tests.test_revive import lobby, soldier_fields, step
from ftb2proto.messages import build_field_update, parse_messages
from brain import switches

MAPS12 = ('poppy-field', 'heroin-complex', 'villa', 'dam', 'water-rig', 'fort', 'soviet-base', 'border-town',
          'morocco-market', 'morocco-rockslide', 'chile-neighborhood', 'poland-winter')
SEAL, MERC = 0x40000001, 0x80000100


def record_at(bot, spot):
    side = 0 if bot.team_mask == SEAL else 1
    return [s for s in bot.nav.spawns('DEM', side=side)
            if abs(s['x'] - spot[0]) < 0.01 and abs(s['z'] - spot[2]) < 0.01][0]


def turn(a, b):
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi)


class Mate:
    """A bot of the same match as the table of mates holds it."""
    def __init__(self, bot, pos, waiting=None):
        self.pos, self.respawn_spot, self.match_t0, self.clock, self.nav = pos, waiting, 1.0, bot.clock, bot.nav


class FacingValueTests(unittest.TestCase):
    def test_field_11_as_the_real_client_sent_it(self):
        self.assertEqual(R.facing_heading(2), -16383)      # Thin Ice, SEAL base
        self.assertEqual(R.facing_heading(4), 32766)       # Thin Ice Merc base, Getaway
        self.assertEqual(R.facing_heading(6), 16383)       # Surge
        self.assertEqual(R.facing_heading(0), 0)
        for k in range(8):
            want = math.radians((k - 2) * 45.0)            # the record's face vector
            self.assertLess(turn(coords.heading_to_yaw(R.facing_heading(k)), want), math.radians(0.1), k)


class FreeSpawnTests(unittest.TestCase):
    def setUp(self):
        self.spots = [dict(x=10.0 * i, y=0.0, z=10.0 * a, group=0, slot=i + 1, alt=a) for a in (0, 1) for i in range(16)]
        self.spots += [dict(x=5000.0 + 10.0 * i, y=0.0, z=0.0, group=1, slot=i + 1, alt=0) for i in range(16)]
        self.rng = random.Random(7)

    def test_never_on_a_soldier_never_the_host_slot_only_the_base(self):
        taken = [(30.0, 0.0, 0.0), (58.0, 0.0, 9.0)]
        for _ in range(400):
            s = R.free_spawn(self.spots, self.spots[0], taken, self.rng)
            self.assertEqual(s['group'], 0)
            self.assertNotEqual(s['slot'], R.HOST_SLOT)
            for p in taken:
                self.assertGreaterEqual(math.hypot(s['x'] - p[0], s['z'] - p[2]), R.SPAWN_GAP)

    def test_a_team_of_eight_never_stacks_and_the_starts_vary(self):
        seen = [set() for _ in range(8)]
        for _ in range(60):
            taken = []
            for i in range(8):
                s = R.free_spawn(self.spots, self.spots[0], taken, self.rng)
                for p in taken:
                    self.assertGreaterEqual(math.hypot(s['x'] - p[0], s['z'] - p[2]), R.SPAWN_GAP)
                taken.append((s['x'], s['y'], s['z']))
                seen[i].add((s['x'], s['z']))
        self.assertGreaterEqual(min(len(v) for v in seen), 15)

    def test_the_host_slot_before_stacking_and_the_old_draw_when_all_are_taken(self):
        base = [s for s in self.spots if s['group'] == 0]
        taken = [(s['x'], 0.0, s['z']) for s in base if not (s['slot'] == 1 and s['alt'] == 1)]
        s = R.free_spawn(self.spots, self.spots[5], taken + [(-500.0, 0.0, -500.0)], self.rng, gap=5.0)
        self.assertEqual((s['slot'], s['alt']), (1, 1))
        taken = [(s['x'], 0.0, s['z']) for s in base]
        self.assertIs(R.free_spawn(self.spots, self.spots[5], taken, self.rng), self.spots[5])

    def test_a_full_base_takes_the_record_with_most_room(self):
        base = [s for s in self.spots if s['group'] == 0]
        taken = [(s['x'], 0.0, s['z']) for s in base if s['x'] != 150.0] + [(149.0, 0.0, 0.0)]
        s = R.free_spawn(self.spots, self.spots[5], taken, self.rng, widest=True)
        self.assertEqual((s['x'], s['z']), (150.0, 10.0), 'the one record with a metre of room')


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class SpawnTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, spawn_facing=True, spawn_spread=True, classic_respawn=True)
        self.bot, self.sent = run_replay(HUNT, until=200)
        self.bot.phase = 3
        self.bot.__dict__.pop('pick_spawn', None)    # the replay keeps the recorded match's old draw: here the real one
        self.seal = self.bot.obj_base + 2
        self.mates = R._match_mates.setdefault(getattr(self.bot.link, 'peer', None), [])
        self.keep = list(self.mates)
        self.held = []

    def tearDown(self):
        switches._values = self.old
        self.mates[:] = self.keep

    def on(self, map_id, mask):
        bot = self.bot
        if map_id != bot.map_nav_id:
            bot.mission_changed(None, M.MissionTable.load().find(map_id, 'DEMOLITION'), 'test')
        bot.team_mask = mask
        for r in bot.remotes.values():
            r.seen = False

    def mate(self, pos, waiting=None):
        m = Mate(self.bot, pos, waiting)
        self.held.append(m)
        self.mates.append(weakref.ref(m))
        return m

    def test_every_map_and_side_faces_as_its_record_says(self):
        bot = self.bot
        for map_id in MAPS12:
            for mask in (SEAL, MERC):
                self.on(map_id, mask)
                for _ in range(6):
                    t0 = len(self.sent)
                    bot.round_reset()
                    rec = record_at(bot, bot.pos)
                    want = math.atan2(rec['face_dz'], rec['face_dx'])
                    self.assertLess(turn(bot.yaw, want), math.radians(0.1), (map_id, mask))
                    resets = [f for f in soldier_fields(self.sent, self.seal, t0) if f.get(30) == 1 and f.get(1) == 1.0]
                    self.assertTrue(resets)
                    self.assertEqual(resets[-1][11], R.facing_heading(rec['facing']), (map_id, mask))

    def test_thin_ice_seals_look_along_x(self):
        bot = self.bot
        self.on('poland-winter', SEAL)
        t0 = len(self.sent)
        bot.round_reset()
        self.assertGreater(bot.pos[2], 1500.0, 'the SEAL base')
        self.assertLess(turn(bot.yaw, 0.0), 0.01)
        self.assertEqual([f[11] for f in soldier_fields(self.sent, self.seal, t0) if f.get(30) == 1][-1], -16383)
        self.on('poland-winter', MERC)
        bot.round_reset()
        self.assertLess(bot.pos[2], 500.0, 'the Merc base')
        self.assertLess(turn(bot.yaw, math.pi / 2.0), 0.01)

    def test_the_classic_respawn_carries_it(self):
        bot = self.bot
        self.on('poland-winter', SEAL)
        bot.round_reset()
        lobby(bot, R.RESPAWN_STYLE_TIMED)
        bot.die(1102, weapon=58)
        step(bot, 1.0)
        t0 = len(self.sent)
        step(bot, R.RESPAWN_TIMER_S)
        self.assertTrue(bot.alive)
        fields = soldier_fields(self.sent, self.seal, t0)
        put = [f for f in fields if f.get(6) == R.WAITING_FLAGS]
        live = [f for f in fields if f.get(30) == 1]
        self.assertEqual(put[0][11], -16383)
        self.assertEqual(live[-1][11], -16383)

    def test_facing_switch_off(self):
        bot = self.bot
        switches._values['spawn_facing'] = False
        self.on('poland-winter', SEAL)
        t0 = len(self.sent)
        bot.round_reset()
        self.assertEqual([f[11] for f in soldier_fields(self.sent, self.seal, t0) if f.get(30) == 1][-1], 32766)
        self.assertLess(turn(bot.yaw, math.pi / 2.0), 0.01)

    def test_never_on_a_soldier_or_a_mate_or_the_host_slot(self):
        bot = self.bot
        self.on('poland-winter', MERC)
        base = [s for s in bot.nav.spawns('DEM', side=1) if s['group'] == 0]
        seen = next(iter(bot.remotes.values()))
        got = set()
        for i in range(150):
            a, b, c = base[(3 * i) % 32], base[(3 * i + 7) % 32], base[(3 * i + 13) % 32]
            seen.seen, seen.x, seen.y, seen.z = True, a['x'], a['y'], a['z']
            self.mates[:] = self.keep
            self.mate((b['x'], b['y'], b['z']))
            self.mate((0.0, 0.0, 0.0), waiting=(c['x'], c['y'], c['z']))
            spot = bot.pick_spawn()
            rec = record_at(bot, spot)
            self.assertEqual(rec['group'], 0)
            self.assertNotEqual(rec['slot'], R.HOST_SLOT)
            for p in (a, b, c):
                self.assertGreaterEqual(math.hypot(spot[0] - p['x'], spot[2] - p['z']), R.SPAWN_GAP)
            got.add((rec['slot'], rec['alt']))
        self.assertGreaterEqual(len(got), 20, 'the starts vary')

    def test_tripwire_never_the_closed_room_over_the_oil_rig_room(self):
        bot = self.bot
        self.on('water-rig', MERC)
        base = [s for s in bot.nav.spawns('DEM', side=1) if s['group'] == 0]
        self.assertEqual(len([s for s in base if R.spawn_barred('water-rig', s)]), 2)
        got = set()
        for _ in range(400):
            spot = bot.pick_spawn()
            self.assertFalse(abs(spot[1] - 84.9) < 3.0 and abs(spot[0] + 176.6) < 1.0, spot)
            got.add((round(spot[0]), round(spot[2])))
        self.assertGreaterEqual(len(got), 26, 'every other record is still used (the host slot aside)')
        self.on('water-rig', SEAL)
        self.assertFalse([s for s in bot.nav.spawns('DEM', side=0) if R.spawn_barred('water-rig', s)])

    def test_spread_switch_off_is_the_old_draw_and_the_stream_is_the_same(self):
        bot = self.bot
        self.on('poland-winter', MERC)
        state = bot.rng.getstate()
        bot.pick_spawn()
        after_on = bot.rng.getstate()
        switches._values['spawn_spread'] = False
        bot.rng.setstate(state)
        spot = bot.pick_spawn()
        self.assertEqual(bot.rng.getstate(), after_on)
        bot.rng.setstate(state)
        self.assertEqual(bot.pick_spawn(), spot, 'the draw of the bot alone')
        self.assertEqual(record_at(bot, spot)['group'], 0)

    def host_update(self, spot, y=None, extra=()):
        values = [(0, float(spot[0])), (1, float(spot[1] if y is None else y)), (2, float(spot[2]))] + list(extra)
        return parse_messages(build_field_update(0, 4, values))[0]

    def test_the_host_spot_is_kept_from_his_reset(self):
        bot = self.bot
        for map_id, mask, side in (('morocco-market', SEAL, 0), ('poland-winter', MERC, 1)):
            self.on(map_id, mask)
            for r in list(bot.remotes):
                if r < 100:
                    del bot.remotes[r]
            base = [s for s in bot.nav.spawns('DEM', side=side) if s['group'] == 0]
            host = base[0] if map_id == 'morocco-market' else base[5]
            bot.on_message('reliable', self.host_update((host['x'], host['y'], host['z']), y=1.0))
            bot.remotes[4].seen = False                          # only the kept spot holds it
            for _ in range(200):
                spot = bot.pick_spawn()
                self.assertGreaterEqual(math.hypot(spot[0] - host['x'], spot[2] - host['z']), R.SPAWN_GAP, map_id)

    def test_a_classic_placement_is_kept_too_and_the_switch_off(self):
        bot = self.bot
        self.on('poland-winter', MERC)
        base = [s for s in bot.nav.spawns('DEM', side=1) if s['group'] == 0]
        host = base[9]
        bot.on_message('reliable', self.host_update((host['x'], host['y'] + 3.0, host['z']), extra=[(6, R.WAITING_FLAGS)]))
        bot.remotes[4].seen = False
        for _ in range(100):
            spot = bot.pick_spawn()
            self.assertGreaterEqual(math.hypot(spot[0] - host['x'], spot[2] - host['z']), R.SPAWN_GAP)
        switches._values['host_spots'] = False
        near = set()
        for _ in range(400):
            spot = bot.pick_spawn()
            near.add(math.hypot(spot[0] - host['x'], spot[2] - host['z']) < R.SPAWN_GAP)
        self.assertIn(True, near, 'switched off, the spot is free again')

    def test_a_full_cutoff_base_never_shares_a_spot(self):
        bot = self.bot
        self.on('border-town', MERC)
        spots = bot.nav.spawns('DEM', side=1)
        base = [s for s in spots if s['group'] == 0]
        xs = sorted({round(s['x']) for s in base})
        # soldiers on every other column: every record is 10 units from one, none 12 from all
        taken = [(s['x'], s['y'], s['z']) for s in base if xs.index(round(s['x'])) % 2 == 0]
        for k in range(50):
            rng = random.Random(k)
            drawn = base[k % len(base)]
            s = R.free_spawn(spots, drawn, taken, rng, bars='border-town', widest=True)
            self.assertGreaterEqual(min(math.hypot(s['x'] - p[0], s['z'] - p[2]) for p in taken), 10.0)
            self.assertIs(R.free_spawn(spots, drawn, taken, rng, bars='border-town', widest=False), drawn,
                          'switched off, the old draw')

    def test_the_first_spawn_reads_the_host_before_picking(self):
        bot = self.bot
        self.on('morocco-market', SEAL)
        base = [s for s in bot.nav.spawns('DEM', side=0) if s['group'] == 0]
        host = base[0]
        bot.host_spots = {}
        for r in list(bot.remotes):
            del bot.remotes[r]
        bot.spawn_hint = [(host['x'], host['y'], host['z'])]
        for _ in range(200):
            spot = bot.pick_spawn()
            self.assertGreaterEqual(math.hypot(spot[0] - host['x'], spot[2] - host['z']), R.SPAWN_GAP)
        bot.spawn_hint = None


if __name__ == '__main__':
    unittest.main()

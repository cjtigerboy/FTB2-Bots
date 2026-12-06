"""Demolition objective play (runner/objectives.py): wire layout against the captured Bomb
requests, pickup, plant, defuse with the fuse rule, the carrier's drop, roles, map sites."""

import math
import os
import random
import struct
import sys
import unittest

from runner import objectives as O
from runner import bot_runner as R
from brain.personas import PERSONAS

HERE = os.path.dirname(os.path.abspath(__file__))
CLIENT = os.path.join(HERE, '..', '..', '..', '..', 're', 'capture', 'play-20261116-022802', 'pdp-client.jsonl')

ME = 102
MERC = O.MERC_MASK
SEAL = O.SEAL_MASK
OWN = (0.0, 0.0, -500.0)       # a Mercenary's own base (side 1)
ENEMY = (0.0, 0.0, 500.0)      # where a Mercenary plants (side 0)


def sites():
    return O.Sites('test', (0.0, 0.0, 0.0), {0: [ENEMY], 1: [OWN]}, {0: [], 1: []})


def demo(role='carrier', mask=MERC, **kw):
    d = O.Demolition(ME, mask, sites(), PERSONAS['objective'], random.Random(1), **kw)
    d.role = role
    return d


def bombs(outs, req=None):
    return [o for o in outs if o.kind == 'bomb' and (req is None or o.request == req)]


def parsed(o):
    """The request body inside a bomb Out's DME block."""
    assert o.data[:4] == bytes((20, 0x50, 2, O.BOMB_APP_ID))
    return O.parse_bomb_payload(o.data[4:])


def carrying(d, now=0.0):
    d.on_bomb_state([(0, (0.0, 0.0, 0.0)), (1, O.GROUND), (2, 0), (3, 0)], now, full=True)
    d.on_bomb_state([(1, O.CARRIED), (2, ME)], now)
    assert d.carrying


class WireTests(unittest.TestCase):
    def test_payload_matches_captured_bytes(self):
        self.assertEqual(O.bomb_payload(None, 102, O.REQ_PICKUP).hex(), '00000000000000000000000066000200')
        cap = bytes.fromhex('31c9aa43000888c1f707d44366000300')
        r = O.parse_bomb_payload(cap)
        self.assertEqual((r.obj, r.request, r.pad), (102, O.REQ_PLANT, 0))
        for a, b in zip(r.pos, (341.572, -17.004, 424.062)):
            self.assertAlmostEqual(a, b, places=2)
        self.assertEqual(O.bomb_payload(r.pos, r.obj, r.request), cap)
        msg = O.bomb_message(r.pos, 102, O.REQ_PLANT)
        self.assertEqual(msg, bytes((20, 0x50, 2, 24)) + cap)
        self.assertEqual(len(O.bomb_payload((1, 2, 3), 4, 1)), O.BOMB_SIZE)

    @unittest.skipUnless(os.path.isfile(CLIENT), 'real client capture not present')
    def test_layout_and_id_from_capture(self):
        """Every Bomb the real client sent: kind 2 id 24, 16 bytes, block flags 4, our builder
        gives the same block bytes, and each plant's position is where the host put the bomb."""
        from ftb2proto.capture import read_capture
        from ftb2proto.messages import parse_messages
        seen, states = [], []
        for _, dg in read_capture(CLIENT):
            if dg.frame is None or not getattr(dg.frame, 'blocks', None):
                continue
            for b in dg.frame.blocks:
                try:
                    msgs = parse_messages(b.payload)
                except Exception:
                    continue
                for m in msgs:
                    if dg.direction == 'send' and m.kind == 2 and m.id == O.BOMB_APP_ID:
                        self.assertEqual(m.name, 'Bomb')
                        self.assertEqual(len(m.body), O.BOMB_SIZE)
                        self.assertEqual(b.flags, O.BOMB_BFLAGS)
                        r = O.parse_bomb_payload(m.body)
                        self.assertIn(O.bomb_message(r.pos, r.obj, r.request), b.payload)
                        seen.append((dg.t, r))
                    elif dg.direction == 'recv' and m.decoded is not None and getattr(m.decoded, 'cls', None) == 5:
                        states.append((dg.t, dict(m.decoded.fields)))
        self.assertEqual([r.request for _, r in seen], [2, 3, 2, 3, 2])
        self.assertTrue(all(r.obj == 102 for _, r in seen))
        for t, r in seen:
            if r.request == O.REQ_PICKUP:
                self.assertEqual(r.pos, (0.0, 0.0, 0.0))
            ans = next(f for ts, f in states if ts >= t)
            if r.request == O.REQ_PICKUP:
                self.assertEqual((ans[1], ans[2]), (O.CARRIED, 102))
            else:
                self.assertEqual(ans[1], O.PLANTED)
                for a, b in zip(ans[0], r.pos):
                    self.assertAlmostEqual(a, b, places=3)

    def test_host_only_send_uses_host_channel(self):
        calls = []

        from ftb2proto.link import Link

        host, peer = bytes.fromhex('0002aa000001'), bytes.fromhex('0002aa000002')

        class Pdp:
            def send(self, mac, port, data):
                calls.append(bytes(mac))
                return 1
        link = Link(Pdp(), host, 0x1C2, 0x1C3)
        link.connect_peer(peer)
        calls.clear()
        O.send_host_only(link, O.bomb_message((0.0, 0.0, 0.0), 102, 2))
        self.assertEqual(calls, [host], 'to the host only, never to peers')


class PickupTests(unittest.TestCase):
    def test_pickup_only_within_range_and_on_ground(self):
        d = demo('carrier')
        d.on_bomb_state([(0, (0.0, 0.0, 0.0)), (1, O.GROUND), (2, 0), (3, 0)], 0.0, full=True)
        g = d.goal(1.0, (0.0, 0.0, 40.0))
        self.assertEqual((g.kind, g.point), ('move', (0.0, 0.0, 0.0)))
        self.assertEqual(bombs(d.messages(1.0)), [])
        d.goal(1.1, (0.0, 20.0, 10.0))                       # close but 20 units above
        self.assertEqual(bombs(d.messages(1.1)), [])
        d.goal(1.2, (0.0, 0.0, 14.0))
        out = bombs(d.messages(1.2))
        self.assertEqual(len(out), 1)
        r = parsed(out[0])
        self.assertEqual((r.request, r.obj, r.pos), (O.REQ_PICKUP, ME, (0.0, 0.0, 0.0)))
        self.assertTrue(out[0].host_only)
        d.goal(1.5, (0.0, 0.0, 10.0))                        # waiting for the answer: no repeat
        self.assertEqual(bombs(d.messages(1.5)), [])
        d.goal(3.0, (0.0, 0.0, 10.0))                        # unanswered for 1.5 s: ask again
        self.assertEqual(len(bombs(d.messages(3.0), O.REQ_PICKUP)), 1)
        d.on_bomb_state([(1, O.CARRIED), (2, ME)], 3.05)
        self.assertTrue(d.carrying)
        g = d.goal(3.1, (0.0, 0.0, 10.0))
        self.assertEqual((g.kind, g.point), ('move', ENEMY))
        self.assertEqual(bombs(d.messages(3.1)), [])

    def test_no_pickup_when_carried_or_planted(self):
        for state, holder in ((O.CARRIED, 4), (O.PLANTED, 4), (O.EXPLODED, 0)):
            d = demo('carrier')
            d.on_bomb_state([(0, (0.0, 0.0, 0.0)), (1, state), (2, holder), (3, 0)], 0.0, full=True)
            for i in range(30):
                d.goal(0.1 * i, (0.0, 0.0, 5.0))
            self.assertEqual(bombs(d.messages(3.0), O.REQ_PICKUP), [], state)

    def test_hunter_grabs_only_a_close_bomb(self):
        d = demo('hunt')
        d.on_bomb_state([(0, (0.0, 0.0, 0.0)), (1, O.GROUND), (2, 0), (3, 0)], 0.0, full=True)
        self.assertEqual(d.goal(1.0, (0.0, 0.0, 400.0)).kind, 'none')
        self.assertEqual(d.goal(1.1, (0.0, 0.0, 100.0)).kind, 'move')


class PlantTests(unittest.TestCase):
    def test_plant_holds_five_seconds_then_requests(self):
        d = demo('escort')                                   # any role carries once it holds the bomb
        carrying(d)
        at = (1.0, 0.0, 499.0)
        g = d.goal(10.0, at)
        self.assertEqual(g.kind, 'plant')
        self.assertTrue(g.busy)
        self.assertAlmostEqual(g.remaining, 5.0)
        self.assertEqual(d.messages(10.0), [])               # capture: no record during the hold
        t = 10.0
        while t < 14.95:
            t += 0.1
            g = d.goal(t, at)
            self.assertEqual(g.kind, 'plant')
            self.assertEqual(bombs(d.messages(t)), [], t)
        g = d.goal(15.0, at)
        out = d.messages(15.0)
        self.assertEqual(len(bombs(out, O.REQ_PLANT)), 1)
        r = parsed(bombs(out)[0])
        self.assertEqual((r.request, r.obj), (O.REQ_PLANT, ME))
        for a, b in zip(r.pos, at):
            self.assertAlmostEqual(a, b, places=4)          # planted at the soldier's position
        # the host answers: the use record [39, 0] and the score, then the stance after 2.5 s
        d.on_bomb_state([(0, at), (1, O.PLANTED)], 15.05)
        out = d.messages(15.05)
        self.assertEqual([(o.kind, o.state, o.arg) for o in out if o.kind == 'record'], [('record', 39, 0)])
        self.assertEqual([o.points for o in out if o.kind == 'score'], [2])
        self.assertEqual(d.goal(16.0, at).kind, 'use')
        self.assertEqual(d.messages(16.0), [])
        g = d.goal(17.6, at)
        self.assertEqual([o.kind for o in d.messages(17.6)], ['stance'])
        self.assertEqual(d.goal(17.7, at).kind, 'hold')      # guard the bomb now
        self.assertAlmostEqual(d.fuse_left(17.7), O.FUSE - 2.65)

    def test_record_during_hold_variant(self):
        d = demo(record_during_hold=True)
        carrying(d)
        at = (0.0, 0.0, 500.0)
        d.goal(10.0, at)
        out = d.messages(10.0)
        self.assertEqual([(o.kind, o.state) for o in out], [('record', 39)])
        d.goal(14.9, at)
        self.assertEqual(bombs(d.messages(14.9)), [])
        d.goal(15.0, at)
        self.assertEqual(len(bombs(d.messages(15.0), O.REQ_PLANT)), 1)
        d.on_bomb_state([(1, O.PLANTED)], 15.1)
        self.assertEqual([o.kind for o in d.messages(15.1) if o.kind != 'note'], ['score'])     # no second record

    def test_record_waits_for_a_free_slot(self):
        d = demo()
        carrying(d)
        at = ENEMY
        d.goal(10.0, at)
        d.goal(15.0, at)
        d.messages(15.0)
        d.on_bomb_state([(1, O.PLANTED)], 15.05)
        self.assertEqual([o for o in d.messages(15.05, record_free=False) if o.kind != 'note'], [])
        self.assertEqual([o.kind for o in d.messages(15.15) if o.kind != 'note'], ['record', 'score'])

    def test_plant_aborted_when_moving_away(self):
        d = demo()
        carrying(d)
        d.goal(10.0, ENEMY)
        self.assertEqual(d.goal(12.0, ENEMY).kind, 'plant')
        g = d.goal(13.0, (5.0, 0.0, 500.0))                 # walked 5 units off
        self.assertEqual(g.kind, 'move')
        t = 13.0
        while t < 18.45:
            t += 0.1
            d.goal(t, ENEMY if t >= 13.5 else (5.0, 0.0, 500.0))
            self.assertEqual(bombs(d.messages(t)), [], t)   # not at 15.0: the hold restarted
        d.goal(18.6, ENEMY)
        self.assertEqual(len(bombs(d.messages(18.6), O.REQ_PLANT)), 1)

    def test_plant_aborted_when_out_of_range(self):
        d = demo()
        carrying(d)
        d.goal(10.0, (0.0, 0.0, 500.0))
        g = d.goal(11.0, (0.0, 0.0, 520.0))
        self.assertEqual(g.kind, 'move')
        d.goal(15.0, (0.0, 0.0, 520.0))
        self.assertEqual(bombs(d.messages(15.0)), [])

    def test_plant_aborted_when_hit(self):
        d = demo()
        carrying(d)
        d.goal(10.0, ENEMY)
        d.goal(12.0, ENEMY)
        d.on_hit(12.0)
        g = d.goal(12.1, ENEMY)
        self.assertEqual(g.kind, 'move')                     # back to the fight for a moment
        t = 12.1
        while t < 17.9:
            t += 0.1
            d.goal(t, ENEMY)
            self.assertEqual(bombs(d.messages(t)), [], t)
        d.goal(18.1, ENEMY)
        self.assertEqual(len(bombs(d.messages(18.1), O.REQ_PLANT)), 1)

    def test_unanswered_plant_is_sent_again(self):
        d = demo()
        carrying(d)
        d.goal(10.0, ENEMY)
        d.goal(15.0, ENEMY)
        self.assertEqual(len(bombs(d.messages(15.0))), 1)
        d.goal(16.0, ENEMY)
        self.assertEqual(bombs(d.messages(16.0)), [])
        d.goal(16.6, ENEMY)
        self.assertEqual(len(bombs(d.messages(16.6), O.REQ_PLANT)), 1)


class DefuseTests(unittest.TestCase):
    def planted(self, role='defend', at=100.0):
        d = demo(role)
        d.on_bomb_state([(0, OWN), (1, O.PLANTED), (2, 4), (3, 0)], at, full=True)
        return d

    def test_defuse_in_time(self):
        d = self.planted()
        me = (0.0, 0.0, -494.0)
        g = d.goal(110.0, me)
        self.assertEqual(g.kind, 'defuse')
        self.assertTrue(g.busy)
        d.goal(114.9, me)
        self.assertEqual(bombs(d.messages(114.9)), [])
        d.goal(115.0, me)
        out = bombs(d.messages(115.0))
        self.assertEqual(len(out), 1)
        r = parsed(out[0])
        self.assertEqual((r.request, r.obj, r.pos), (O.REQ_DEFUSE, ME, OWN))   # at the bomb
        d.on_bomb_state([(1, O.DEFUSED), (3, ME)], 115.05)
        self.assertEqual([(o.kind, o.state) for o in d.messages(115.05)], [('record', 39)])

    def test_no_defuse_when_it_cannot_finish(self):
        me = (0.0, 0.0, -494.0)
        d = self.planted()
        g = d.goal(125.0, me)                                # 5.0 s left: too late
        self.assertNotEqual(g.kind, 'defuse')
        self.assertEqual(g.kind, 'avoid')
        for i in range(60):
            d.goal(125.0 + 0.1 * i, me)
        self.assertEqual(bombs(d.messages(131.0)), [])
        d = self.planted()
        self.assertEqual(d.goal(124.5, me).kind, 'defuse')    # 5.5 s left: it just fits
        d.goal(129.5, me)
        self.assertEqual(len(bombs(d.messages(129.5), O.REQ_DEFUSE)), 1)

    def test_far_defender_runs_only_if_he_can_make_it(self):
        d = self.planted(at=100.0)
        g = d.goal(101.0, (0.0, 0.0, 300.0))                 # 800 units: 17.7 s run + 5 s
        self.assertEqual(g.kind, 'move')
        self.assertEqual(g.point, OWN)
        d = self.planted(at=100.0)
        g = d.goal(110.0, (0.0, 0.0, 300.0))                 # 20 s left: cannot make it
        self.assertEqual(g.kind, 'none')                     # far from the blast: just play on
        self.assertEqual(bombs(d.messages(110.0)), [])

    def test_defuse_aborted_when_hit(self):
        d = self.planted()
        me = (0.0, 0.0, -495.0)
        d.goal(105.0, me)
        d.on_hit(107.0)
        self.assertNotEqual(d.goal(107.1, me).kind, 'defuse')
        d.goal(110.0, me)
        self.assertEqual(bombs(d.messages(110.0)), [])

    def test_attackers_guard_then_clear_the_blast(self):
        d = demo('escort')
        d.on_bomb_state([(0, ENEMY), (1, O.PLANTED), (2, 4), (3, 0)], 100.0, full=True)
        g = d.goal(110.0, (0.0, 0.0, 450.0))
        self.assertEqual((g.kind, g.point), ('hold', ENEMY))
        g = d.goal(125.0, (0.0, 0.0, 450.0))
        self.assertEqual(g.kind, 'avoid')
        self.assertGreater(O.hdist(g.point, ENEMY), O.BLAST_SAFE)


class DeathTests(unittest.TestCase):
    def test_carrier_death_drops_the_bomb(self):
        d = demo()
        carrying(d)
        out = d.on_death((12.5, -3.0, 40.0), 20.0)
        self.assertEqual(len(out), 1)
        r = parsed(out[0])
        self.assertEqual((r.request, r.obj, r.pos), (O.REQ_DROP, ME, (12.5, -3.0, 40.0)))
        self.assertEqual(d.goal(20.1, (12.5, -3.0, 40.0)).kind, 'none')

    def test_others_drop_nothing(self):
        d = demo()
        d.on_bomb_state([(0, (0.0, 0.0, 0.0)), (1, O.CARRIED), (2, 4), (3, 0)], 0.0, full=True)
        self.assertEqual(d.on_death((1.0, 0.0, 1.0), 5.0), [])

    def test_new_round_brings_the_bot_back(self):
        d = demo()
        carrying(d)
        d.on_death((0.0, 0.0, 0.0), 1.0)
        d.on_bomb_state([(0, (0.0, 0.0, 0.0)), (1, O.GROUND), (2, 0), (3, 0)], 50.0, full=True)
        d.new_round(50.0)
        self.assertTrue(d.alive)
        self.assertIn(d.role, O.ROLES)


class RoleTests(unittest.TestCase):
    def shares(self, key, n=600):
        rng = random.Random(7)
        counts = dict.fromkeys(O.ROLES, 0)
        for _ in range(n):
            counts[O.pick_role(rng, PERSONAS[key])] += 1
        return {k: v / n for k, v in counts.items()}

    def test_persona_drives_roles(self):
        obj, rush, snipe = self.shares('objective'), self.shares('rusher'), self.shares('sniper')
        self.assertGreater(obj['carrier'], rush['carrier'] + 0.15)
        self.assertGreater(rush['hunt'], obj['hunt'] + 0.3)
        self.assertGreater(snipe['defend'], obj['defend'])
        self.assertLess(obj['carrier'], 0.6)                 # not everyone rushes the bomb
        for s in (obj, rush, snipe):
            self.assertTrue(all(v > 0.02 for v in s.values()), s)

    def test_seeded(self):
        a = [O.Demolition(ME, MERC, sites(), PERSONAS['support'], random.Random(3)).role for _ in range(3)]
        self.assertEqual(len(set(a)), 1)
        rolls = {O.Demolition(ME, MERC, sites(), PERSONAS['support'], random.Random(s)).role for s in range(40)}
        self.assertGreater(len(rolls), 2)


def load_nav():
    sys.path.insert(0, str(R.BOTS.parent / 'nav'))
    from navmap import NavMap
    return NavMap.load('poppy-field')


class BrainDrivenTests(unittest.TestCase):
    """FTB085: the brain plans and walks; act() only does the wire parts."""

    def team(self, side):
        return {None: 'none', 0: 'seal', 1: 'terr'}[side]

    def test_objectives_for_the_brain(self):
        d = demo('hunt')
        d.new_round(0.0)
        d.on_bomb_state([(0, (0.0, 0.0, 0.0)), (1, O.GROUND), (2, 0), (3, 0)], 0.0, full=True)
        kinds = [(o.obj_id, o.kind.value) for o in d.brain_objectives(lambda x, y, z: (x, y, z), self.team)]
        self.assertIn(('bomb', 'pickup'), kinds)
        self.assertIn(('site_0', 'deliver'), kinds)
        self.assertIn(('guard_1', 'defend'), kinds)
        d.on_bomb_state([(0, OWN), (1, O.PLANTED), (2, 4)], 50.0)
        kinds = [(o.obj_id, o.kind.value) for o in d.brain_objectives(lambda x, y, z: (x, y, z), self.team)]
        self.assertIn(('planted', 'disarm'), kinds)
        self.assertNotIn(('bomb', 'pickup'), kinds)

    def test_act_never_steers(self):
        d = demo('defend')
        d.new_round(0.0)
        d.on_bomb_state([(0, (0.0, 0.0, 0.0)), (1, O.GROUND), (2, 0), (3, 0)], 0.0, full=True)
        for t in (1.0, 10.0, 60.0):
            g = d.act(t, (0.0, 0.0, -300.0))
            self.assertEqual(g.kind, 'none')
            self.assertFalse(g.busy)

    def test_defuse_only_when_the_brain_interacts(self):
        d = demo('hunt')
        d.on_bomb_state([(0, OWN), (1, O.PLANTED), (2, 4), (3, 0)], 100.0, full=True)
        self.assertFalse(d.act(105.0, (0.0, 0.0, -300.0)).busy, 'away from the bomb: nothing')
        me = (0.0, 0.0, -494.0)
        g = d.act(105.1, me, interact=True)
        self.assertEqual(g.kind, 'defuse')
        self.assertTrue(g.busy)

    def test_pickup_request_when_walked_onto_it(self):
        d = demo('hunt')
        d.new_round(0.0)
        d.on_bomb_state([(0, (0.0, 0.0, 0.0)), (1, O.GROUND), (2, 0), (3, 0)], 0.0, full=True)
        d.act(1.0, (5.0, 0.0, 0.0))
        self.assertEqual(len(bombs(d.messages(1.0), O.REQ_PICKUP)), 1)


class SilentCanyonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from brain import switches
        cls.nav = load_nav()
        # the captured plant spots: the rule before plant_at_target (FTB179, its own test module)
        switches._values = dict(switches.DEFAULTS, plant_at_target=False)
        try:
            cls.sites = O.Sites.from_nav(cls.nav)
        finally:
            switches._values = None

    def setUp(self):
        from brain import switches
        switches._values = dict(switches.DEFAULTS, plant_at_target=False)

    def tearDown(self):
        from brain import switches
        switches._values = None

    def test_sites(self):
        s = self.sites
        self.assertEqual(s.source, 'captured plants')
        self.assertAlmostEqual(s.start[0], 146.74, places=1)
        self.assertGreater(s.tents[0][2], 300)               # seal_tent at the SEAL end (side 0)
        self.assertLess(s.tents[1][2], -400)                 # terrorist_tent at the Mercenary end
        self.assertTrue(all(p[2] > 400 for p in s.spots[0]))
        self.assertTrue(all(p[2] < -480 for p in s.spots[1]))
        self.assertTrue(s.cover[0] and s.cover[1])
        # the captured plants belong to the base they were planted at
        self.assertEqual(s.base_of((341.572, -17.004, 424.062)), 0)
        self.assertEqual(s.base_of((255.067, -8.965, -487.376)), 1)

    def test_each_team_attacks_the_other_base(self):
        m = O.Demolition.for_bot(ME, MERC, self.nav, PERSONAS['objective'], random.Random(2))
        s = O.Demolition.for_bot(4, SEAL, self.nav, PERSONAS['objective'], random.Random(2))
        self.assertIn(tuple(m.spot), [tuple(p) for p in self.sites.spots[0]] + self.sites.proven(0))           # Mercenaries plant at the SEAL base
        self.assertIn(tuple(s.spot), [tuple(p) for p in self.sites.spots[1]] + self.sites.proven(1))

    def test_steer_reaches_the_plant_spot(self):
        st = O.Steer(self.nav)
        d = O.Demolition.for_bot(ME, MERC, self.nav, PERSONAS['objective'], random.Random(2))
        pos = self.sites.start
        for i in range(400):
            v = st.direction(pos, d.spot, i * 0.2, radius=O.ARRIVE)
            if v is None:
                break
            nx, nz = pos[0] + v[0] * 6.0, pos[2] + v[1] * 6.0
            ny = self.nav.height_at(nx, nz, pos[1])
            pos = (nx, ny if ny is not None else pos[1], nz)
        self.assertLessEqual(O.hdist(pos, d.spot), O.PLANT_RANGE)

    def test_on_the_recorded_match(self):
        """A Mercenary bot from the recorded Silent Canyon match, fed the host's BombState as
        recorded: Clayton's SEAL soldier 4 takes the bomb and plants at the Mercenary base."""
        from runner.tests.test_replay import run_replay, HUNT
        from ftb2proto.capture import read_capture
        from ftb2proto.messages import parse_messages
        if not os.path.isfile(HUNT):
            self.skipTest('live hunt log not present')
        bot, _ = run_replay(HUNT, until=100)
        self.assertEqual(bot.team_mask, MERC)
        d = O.Demolition.for_bot(bot.obj_base + 2, bot.team_mask, bot.nav, bot.ident.persona, random.Random(5))
        kinds, sent = [], []
        for _, dg in read_capture(HUNT):
            if dg.t > 200:
                break
            if dg.direction != 'recv' or dg.frame is None:
                continue
            for b in dg.frame.blocks:
                try:
                    msgs = parse_messages(b.payload)
                except Exception:
                    continue
                for m in msgs:
                    if m.decoded is not None and getattr(m.decoded, 'cls', None) == 5:
                        d.on_bomb_state(m.decoded.fields, dg.t, full=m.name == 'ObjectUpdate')
                        if m.name == 'ObjectUpdate':
                            d.new_round(dg.t)
                        g = d.goal(dg.t, bot.pos, bot.remotes)
                        kinds.append((d.state, d.holder_team(bot.remotes), g.kind))
                        sent += [(d.state, o) for o in d.messages(dg.t)]
        self.assertTrue(any(k[:2] == (O.CARRIED, 'enemy') for k in kinds), kinds)
        self.assertIn(O.PLANTED, [k[0] for k in kinds])
        self.assertEqual(d.sites.base_of((255.067, -8.965, -487.376)), d.side)   # at our base
        planted = [k for k in kinds if k[0] == O.PLANTED]
        self.assertTrue(all(k[2] in ('move', 'defuse', 'avoid', 'none') for k in planted), planted)
        self.assertTrue(all(st == O.GROUND for st, o in sent if o.request == O.REQ_PICKUP))
        self.assertEqual([o for st, o in sent if o.request in (O.REQ_PLANT, O.REQ_DROP)], [])


if __name__ == '__main__':
    unittest.main()

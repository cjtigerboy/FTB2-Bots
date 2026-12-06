"""Voice lines and typed chat (runner/voice.py): byte layouts, the lines never sent, the per-bot
and per-side limits over a simulated 15-minute match, silent players, side audiences."""
import random
import struct
import unittest

from ftb2proto.messages import build_dme, parse_messages
from runner import voice as V

SEAL, MERC = 'seal', 'terr'


class LayoutTests(unittest.TestCase):
    def test_message_bytes(self):
        # u16 sender soldier, s16 audience, s16 line
        self.assertEqual(V.message_payload(102, V.TO_SEALS, V.COVER_ME), bytes.fromhex('6600fdff3800'))
        self.assertEqual(V.message_payload(205, V.TO_MERCS, V.DEFUSE_DONE), bytes.fromhex('cd00feff5200'))
        self.assertEqual(V.message_payload(102, V.TO_ALL, 71), bytes.fromhex('6600ffff4700'))
        self.assertEqual(V.message_payload(102, 205, V.HOLD_FIRE), bytes.fromhex('6600cd000600'))
        self.assertEqual(V.parse_message(V.message_payload(310, -2, 59)), (310, -2, 59))

    def test_chat_bytes(self):
        # u16 len(text) + 6, u16 scope, text, NUL, spare byte
        self.assertEqual(V.chat_payload('gg', V.CHAT_ALL), bytes.fromhex('0800 0000 6767 00 00'.replace(' ', '')))
        body = V.chat_payload('nice shot', V.CHAT_MERCS)
        n, scope = struct.unpack_from('<HH', body)
        self.assertEqual((n, scope, len(body)), (len('nice shot') + 6, 2, n))
        self.assertEqual(V.parse_chat(body), (2, 'nice shot'))

    def test_chat_text_is_cleaned(self):
        self.assertEqual(V.parse_chat(V.chat_payload('a$~béc'))[1], 'abc')
        self.assertLessEqual(len(V.parse_chat(V.chat_payload('x' * 300))[1]), V.CHAT_MAX)
        with self.assertRaises(ValueError):
            V.chat_payload('$~')
        with self.assertRaises(ValueError):
            V.chat_payload('hi', 3)

    def test_dme_wrapping(self):
        for app, body in ((V.MESSAGE_APP, V.message_payload(102, -3, 3)),
                          (V.CHAT_APP, V.chat_payload('x' * 100, 1))):
            m = parse_messages(build_dme(2, app, body))[0]
            self.assertEqual((m.kind, m.id, m.body), (2, app, body))
        self.assertEqual(parse_messages(build_dme(2, 9, b'\0' * 6))[0].name, 'Message')
        self.assertEqual(parse_messages(build_dme(2, 10, b'\0' * 6))[0].name, 'Chat')

    def test_never_sent_lines(self):
        for line in (49, 50, 65, 66, 67, 68, 69, 0, 54, 58, 100):
            with self.assertRaises(ValueError):
                V.message_payload(102, -1, line)
        self.assertFalse(V.SENDABLE & V.NEVER_SEND)

    def test_team_values(self):
        self.assertEqual((V.team_audience(SEAL), V.team_audience(MERC), V.team_audience('none')), (-3, -2, None))
        self.assertEqual((V.team_audience(0x40000001), V.team_audience(0x80000100)), (-3, -2))
        self.assertEqual((V.chat_scope(SEAL), V.chat_scope(MERC), V.chat_scope('none')), (1, 2, 0))

    def test_line_text_per_type(self):
        self.assertEqual(V.line_text('seal_normal_mp', 71), 'Hooyah!')
        self.assertEqual(V.line_text('terr_casual_mp', V.COVER_ME), 'COVER ME.')
        self.assertEqual(V.line_text(None, V.COVER_ME), 'COVER ME')


class Sim:
    """A loud 15-minute match: 90 s rounds, kills, hits, teammates near, bomb events, deaths."""

    def __init__(self, seed, tiers=None, personas=None, minutes=15.0, shared=True):
        rng = random.Random(seed)
        self.rng = rng
        keys = personas or ['tryhard', 'noobtuber', 'newbie', 'objective', 'rusher', 'support', 'tryhard', 'newbie']
        self.teams = {SEAL: V.TeamVoice(), MERC: V.TeamVoice()} if shared else {}
        self.bots = []
        for i, key in enumerate(keys):
            side = SEAL if i % 2 == 0 else MERC
            tier = tiers[i % len(tiers)] if tiers else 'chatty'
            vb = V.VoiceBox(key, side, random.Random(rng.getrandbits(32)), team_voice=self.teams.get(side),
                            tier=tier, char_type='seal_normal_mp' if side == SEAL else 'terr_light_mp')
            vb.taunter = vb.taunter or key in ('noobtuber', 'newbie')
            self.bots.append({'vb': vb, 'side': side, 'obj': 102 + 3 * i, 'alive': True, 'kills': [], 'out': []})
        self.minutes = minutes

    def run(self):
        rng = self.rng
        t, round_t0, live = 0.0, 0.0, True
        for b in self.bots:
            b['vb'].round_start(0.0)
        self.rounds = [(0.0, None)]
        while t < self.minutes * 60.0:
            t = round(t + 0.1, 3)
            if live and t - round_t0 >= 90.0:
                live = False
                self.rounds[-1] = (self.rounds[-1][0], t)
                for b in self.bots:
                    b['vb'].round_end(t, won=(b['side'] == SEAL))
            elif not live and t - round_t0 >= 100.0:
                live, round_t0 = True, t
                self.rounds.append((t, None))
                for b in self.bots:
                    b['alive'] = True
                    b['vb'].round_start(t)
            for b in self.bots:
                vb = b['vb']
                if live and b['alive']:
                    vb.teammates(t, mates_near=rng.randint(0, 2), contact=rng.random() < 0.3)
                    if rng.random() < 0.012:
                        b['kills'].append(t)
                        vb.kill(t, explosive=rng.random() < 0.2, mates_near=rng.randint(0, 2))
                    if rng.random() < 0.01:
                        vb.damaged(t, rng.uniform(0.1, 0.9), mates_near=1, friendly=rng.random() < 0.1)
                    if rng.random() < 0.002:
                        vb.bomb_planted(t, near=True, defender=b['side'] == MERC)
                    if rng.random() < 0.002:
                        vb.defused(t, by_me=True)
                    if rng.random() < 0.002:
                        vb.carrier_off(t)
                    if rng.random() < 0.004:
                        b['alive'] = False
                        vb.died(t, rng.choice(['', 'explosive', 'sniper']), rng.uniform(2, 80))
                for o in vb.tick(t, b['obj'], alive=b['alive'], live=live):
                    b['out'].append((o, b['alive'], live))
        return self


class MatchTests(unittest.TestCase):
    """The voice box's own limits (FTB076 kill taunt). Taunt moments (FTB241, on since FTB254)
    have their own delays and taunters (silent players too): runner/tests/test_taunt_moments.py."""
    SEEDS = (1, 2, 3, 4)

    def setUp(self):
        from brain import switches
        switches._values = dict(switches.DEFAULTS, taunt_moments=False)

    def tearDown(self):
        from brain import switches
        switches._values = None

    def sims(self, **kw):
        return [Sim(s, **kw).run() for s in self.SEEDS]

    def test_limits_hold_over_fifteen_minutes(self):
        total_voice = total_taunts = 0
        for sim in self.sims():
            team_lines = {SEAL: [], MERC: []}
            for b in sim.bots:
                vb = b['vb']
                voice = [o for o, _a, _l in b['out'] if o.kind == 'voice']
                times = [o.t for o in voice]
                total_voice += len(voice)
                team_lines[b['side']].extend(times)
                for a, c in zip(times, times[1:]):
                    self.assertGreaterEqual(c - a, vb.gap - 1e-6)
                for i, a in enumerate(times):
                    self.assertLessEqual(sum(1 for c in times[i:] if c - a < 60.0), vb.per_minute)
                for start, end in sim.rounds:
                    n = sum(1 for c in times if c >= start and (end is None or c <= end))
                    self.assertLessEqual(n, vb.per_round)
                for o in voice:
                    self.assertNotIn(o.line, V.NEVER_SEND)
                    self.assertEqual(len(o.payload), 6)
                    self.assertGreaterEqual(o.t - o.trigger_t, V.VOICE_DELAY[0] - 1e-6)
                    self.assertLessEqual(o.t - o.trigger_t, V.VOICE_DELAY[1] + 0.11)
                taunts = [o.t for o in voice if o.line in V.TAUNTS]
                total_taunts += len(taunts)
                self.assertLess(len(taunts), max(1, len(b['kills'])) * 0.5 + 1)
                for a, c in zip(taunts, taunts[1:]):
                    self.assertGreaterEqual(sum(1 for k in b['kills'] if a - 2.0 <= k <= c), 2)
                    self.assertGreaterEqual(c - a, V.TAUNT_GAP)
            for side, times in team_lines.items():
                times.sort()
                tv = sim.teams[side]
                for a, c in zip(times, times[1:]):
                    self.assertGreaterEqual(c - a, tv.gap - 1e-6)          # never two at once
                for i, a in enumerate(times):
                    self.assertLessEqual(sum(1 for c in times[i:] if c - a < 60.0), tv.per_minute)
        self.assertGreater(total_voice, 50)        # it does talk
        self.assertGreater(total_taunts, 0)

    def test_no_stacking_per_bot(self):
        for sim in self.sims():
            for b in sim.bots:
                per_tick = {}
                for o, _a, _l in b['out']:
                    per_tick.setdefault((o.t, o.kind), 0)
                    per_tick[(o.t, o.kind)] += 1
                self.assertTrue(all(n == 1 for n in per_tick.values()))

    def test_voice_alive_chat_dead_or_between_rounds(self):
        chats = 0
        for sim in self.sims():
            for b in sim.bots:
                for o, alive, live in b['out']:
                    if o.kind == 'voice':
                        self.assertTrue(alive and live)
                    else:
                        chats += 1
                        self.assertTrue(not alive or not live)
                        scope, text = V.parse_chat(o.payload)
                        self.assertIn(scope, (0, V.chat_scope(b['side'])))
                        self.assertTrue(0 < len(text) <= V.CHAT_MAX)
                        self.assertEqual(text, text.lower())
                n = sum(1 for o, _a, _l in b['out'] if o.kind == 'chat')
                self.assertLessEqual(n, b['vb'].chat_cap)
        self.assertEqual(chats, 0)               # no typed chat in FTB2 (Clayton, 2026-11-16)

    def test_team_audience_values(self):
        for sim in self.sims():
            for b in sim.bots:
                for o, _a, _l in b['out']:
                    if o.kind != 'voice':
                        continue
                    sender, audience, line = V.parse_message(o.payload)
                    self.assertEqual(sender, b['obj'])
                    if line in V.TAUNTS:
                        self.assertEqual(audience, V.TO_ALL)
                    else:
                        self.assertEqual(audience, -3 if b['side'] == SEAL else -2)

    def test_silent_stay_silent(self):
        for sim in self.sims(tiers=['silent']):
            for b in sim.bots:
                self.assertEqual(b['out'], [])
                self.assertFalse(b['vb'].brain_line(0.0, 'gg'))

    def test_default_lobby_is_mostly_quiet(self):
        rng = random.Random(7)
        keys = list(V.VOICE_PERSONA)
        tiers = [V.pick_tier(rng.choice(keys), rng) for _ in range(2000)]
        silent = tiers.count('silent') / len(tiers)
        chatty = tiers.count('chatty') / len(tiers)
        self.assertTrue(0.2 < silent < 0.5, silent)
        self.assertLess(chatty, 0.15)
        # sneakers mostly silent, tryhards mostly not
        sneak = [V.pick_tier('sneaker', rng) for _ in range(1000)].count('silent') / 1000
        tryh = [V.pick_tier('tryhard', rng) for _ in range(1000)].count('silent') / 1000
        self.assertGreater(sneak, tryh + 0.4)

    def test_mixed_tiers_without_team_limiter(self):
        for sim in self.sims(tiers=['quiet', 'normal', 'chatty', 'silent'], shared=False):
            for b in sim.bots:
                vb = b['vb']
                times = [o.t for o, _a, _l in b['out'] if o.kind == 'voice']
                if vb.silent:
                    self.assertEqual(b['out'], [])
                for a, c in zip(times, times[1:]):
                    self.assertGreaterEqual(c - a, vb.gap - 1e-6)


class EventTests(unittest.TestCase):
    def box(self, key='tryhard', side=SEAL, tier='chatty', seed=5, team=None):
        return V.VoiceBox(key, side, random.Random(seed), team_voice=team, tier=tier)

    def drain(self, vb, t0, t1, obj=102, alive=True, live=True):
        out, t = [], t0
        while t < t1:
            t = round(t + 0.1, 3)
            out += vb.tick(t, obj, alive=alive, live=live)
        return out

    def test_defuse_call_goes_to_own_side(self):
        got = []
        for seed in range(40):
            vb = self.box(side=MERC, seed=seed)
            vb.bomb_planted(10.0, near=True, defender=True)
            got += self.drain(vb, 10.0, 13.0)
        self.assertTrue(got)
        for o in got:
            self.assertEqual(V.parse_message(o.payload)[1:], (-2, V.DEFUSE_BOMB))

    def test_line_dropped_when_bot_dies(self):
        for seed in range(40):
            vb = self.box(seed=seed)
            vb.defused(10.0, by_me=True)
            vb.died(10.1)
            self.assertFalse([o for o in self.drain(vb, 10.1, 14.0, alive=False) if o.kind == 'voice'])

    def test_free_for_all_has_no_team_calls(self):
        for seed in range(40):
            vb = self.box(side='none', seed=seed)
            vb.carrier_off(5.0)
            vb.bomb_planted(5.0)
            for o in self.drain(vb, 5.0, 8.0):
                self.assertIn(V.parse_message(o.payload)[2], V.TAUNTS)

    def test_two_bots_one_side_do_not_overlap(self):
        team = V.TeamVoice()
        a, b = self.box(seed=1, team=team), self.box(seed=2, team=team)
        a.pending = (11.0, V.COVER_ME, -3, 3, 10.0)
        b.pending = (11.5, V.DEFUSE_BOMB, -3, 3, 10.0)
        out = self.drain(a, 10.0, 13.0) + self.drain(b, 10.0, 13.0, obj=105)
        self.assertEqual(len(out), 1)

    def test_brain_line_waits_for_death(self):
        vb = self.box()
        self.assertTrue(vb.brain_line(0.0, 'GG $~ez'))
        self.assertFalse(self.drain(vb, 0.0, 5.0, alive=True, live=True))
        vb = self.box()
        vb.brain_line(0.0, 'gg ez')
        out = self.drain(vb, 0.0, 2.0, alive=False)
        self.assertEqual(V.parse_chat(out[0].payload), (0, 'gg ez'))


if __name__ == '__main__':
    unittest.main()


class NoTypedChatTests(unittest.TestCase):
    """Clayton, 2026-11-16: no typed chat in FTB2 for players, so bots never send app 10."""

    def test_no_app_10_over_a_replayed_match(self):
        import os
        from runner.tests.test_replay import HUNT, run_replay
        if not os.path.isfile(HUNT):
            self.skipTest('live hunt log not present')
        from ftb2proto.frames import parse_frame
        from ftb2proto.messages import parse_messages
        bot, sent = run_replay(HUNT)
        apps = []
        for _, d in sent:
            f = parse_frame(d)
            for b in (f.blocks or []):
                try:
                    apps += [m.id for m in parse_messages(b.payload) if m.kind == 2]
                except Exception:
                    pass
        self.assertNotIn(10, apps, 'a bot typed in chat')

"""Guards for reviving (FTB200 a bot can be revived, FTB201 a bot revives; switch revives).

Clayton, 2026-11-16: walk over a downed friendly and press Square; any team mate, no medkit, no
time limit; the revived player is on low health and has to heal. Wire as read in the game's code
(briefs/revive-wire-facts.md): the reviver sends Support Effect (app 29: item 214, target, user,
-1.0) to the owner of the downed soldier; the owner sends Player Revive (app 31: user, target) to
everyone and stands its soldier up. Only in a room whose RESPAWN STYLE is on its third choice.
* the two bodies pack and parse as read;
* the press: only within a body length, a second after the fall, a reaction later, again after
  2 s, three times a round at most, the nearest body first;
* a downed bot that gets the message stands up where it fell on half health, tells everyone, and
  its brain sees a living soldier; alive, in the lobby or with the switch off it does nothing;
* a bot standing over a downed mate in a revive room sends the message to the host that owns
  it; not in a room with respawn off, not for an enemy, not with the switch off.
"""
import os
import random
import struct
import unittest

from ftb2proto.frames import parse_frame
from ftb2proto.messages import Message, build_dme, parse_messages
from runner import bot_runner as R
from runner import maps as MAPS
from runner import revive as RV
from runner.tests.test_replay import HUNT, run_replay
from brain import switches


def app_messages(sent, start):
    """[(time, name, body)] of app messages among the datagrams we sent from index start on."""
    out = []
    for t, d in sent[start:]:
        f = parse_frame(d)
        blocks = f.blocks if f.channel != 'unreliable' else []
        for p in ([b.payload for b in blocks] if blocks else [f.payload]):
            try:
                msgs = parse_messages(p)
            except Exception:
                continue
            out += [(t, m.name, m.body) for m in msgs if m.kind == 2]
    return out


def soldier_fields(sent, seal, start):
    out = []
    for t, d in sent[start:]:
        f = parse_frame(d)
        if f.channel == 'unreliable':
            continue
        for b in f.blocks:
            try:
                msgs = parse_messages(b.payload)
            except Exception:
                continue
            out += [dict(m.decoded.fields) for m in msgs
                    if m.name == 'FieldUpdate' and m.decoded.cls == 0 and m.decoded.obj == seal]
    return out


class WireTests(unittest.TestCase):
    def test_support_effect_body(self):
        body = RV.support_payload(402, 1102)
        self.assertEqual(body, struct.pack('<IIIf', 214, 402, 1102, -1.0))
        self.assertEqual(len(body), 16)
        self.assertEqual(RV.parse_support(body), (214, 402, 1102, -1.0))
        self.assertTrue(RV.is_revive(RV.parse_support(body), 402))
        self.assertFalse(RV.is_revive(RV.parse_support(body), 502), 'for another soldier')
        heal = RV.parse_support(RV.support_payload(402, 402, value=0.5))
        self.assertFalse(RV.is_revive(heal, 402), 'a medkit heal is not a revive')
        self.assertIsNone(RV.parse_support(b'\x00' * 8))

    def test_player_revive_body(self):
        self.assertEqual(RV.revive_payload(1102, 402), struct.pack('<HH', 1102, 402))
        self.assertEqual(RV.parse_revive(RV.revive_payload(1102, 402)), (1102, 402))

    def test_names_in_the_message_table(self):
        for app, name in ((RV.SUPPORT_APP_ID, 'Support Effect'), (RV.REVIVE_APP_ID, 'Player Revive'),
                          (RV.REQUEST_APP_ID, 'Request Revive')):
            m = parse_messages(build_dme(2, app, b'\x00' * 16))[0]
            self.assertEqual(m.name, name)


class PressTests(unittest.TestCase):
    ME = (100.0, 0.0, 100.0)

    def press_time(self, rv, downed, t0=10.0, t1=20.0, me=None):
        t = t0
        while t <= t1:
            got = rv.step(t, me or self.ME, downed)
            if got is not None:
                return round(t, 2), got
            t += 0.05
        return None, None

    def test_presses_a_reaction_after_reaching_the_body(self):
        rv = RV.Reviver(random.Random(1))
        t, obj = self.press_time(rv, [(402, (108.0, 0.0, 100.0), 0.0)])
        self.assertEqual(obj, 402)
        self.assertGreaterEqual(t, 10.0 + RV.REACT[0] - 0.06)
        self.assertLessEqual(t, 10.0 + RV.REACT[1] + 0.06)

    def test_not_from_farther_than_a_body_length(self):
        rv = RV.Reviver(random.Random(1))
        self.assertEqual(self.press_time(rv, [(402, (100.0 + RV.REVIVE_RANGE + 2.0, 0.0, 100.0), 0.0)]), (None, None))
        self.assertEqual(self.press_time(rv, [(402, (105.0, 40.0, 100.0), 0.0)]), (None, None), 'another floor')

    def test_not_while_the_mate_is_still_falling(self):
        rv = RV.Reviver(random.Random(1))
        t, obj = self.press_time(rv, [(402, (105.0, 0.0, 100.0), 9.8)])
        self.assertGreaterEqual(t, 9.8 + RV.DOWN_FIRST)

    def test_asks_again_after_a_pause_and_three_times_at_most(self):
        rv = RV.Reviver(random.Random(1))
        downed = [(402, (105.0, 0.0, 100.0), 0.0)]
        times, t = [], 10.0
        while t < 40.0:
            if rv.step(t, self.ME, downed) is not None:
                times.append(t)
            t += 0.05
        self.assertEqual(len(times), RV.TRIES)
        self.assertGreaterEqual(times[1] - times[0], RV.RETRY)
        rv.new_round()
        self.assertIsNotNone(self.press_time(rv, downed, 40.0, 45.0)[1], 'a new round asks again')

    def test_stood_up_is_forgotten(self):
        rv = RV.Reviver(random.Random(1))
        downed = [(402, (105.0, 0.0, 100.0), 0.0)]
        self.press_time(rv, downed)
        rv.done(402)
        self.assertEqual(rv.asked, {})

    def test_a_mate_that_just_stood_up_and_fell_again_is_left_for_a_while(self):
        rv = RV.Reviver(random.Random(1))
        downed = [(402, (105.0, 0.0, 100.0), 9.0)]
        rv.stood_up(402, 8.0)                        # revived at 8, down again at 9
        t, obj = self.press_time(rv, downed, 10.0, 8.0 + RV.AGAIN + 5.0)
        self.assertEqual(obj, 402)
        self.assertGreaterEqual(t, 8.0 + RV.AGAIN - 0.06)

    def test_one_mate_is_revived_twice_a_round_at_most(self):
        rv = RV.Reviver(random.Random(1))
        downed = [(402, (105.0, 0.0, 100.0), 0.0)]
        for t in (1.0, 2.0):
            rv.stood_up(402, t)
        self.assertEqual(self.press_time(rv, downed, 10.0, 90.0), (None, None))
        rv.new_round()
        self.assertEqual(self.press_time(rv, downed, 90.0, 95.0)[1], 402)

    def test_the_walk_to_a_body_ends_after_a_while(self):
        rv = RV.Reviver(random.Random(1))
        self.assertTrue(rv.walk(402, 10.0))
        self.assertTrue(rv.walk(402, 10.0 + RV.WALK_S - 0.1))
        self.assertFalse(rv.walk(402, 10.0 + RV.WALK_S + 0.1))
        self.assertEqual(rv.asked[402][0], RV.TRIES, 'left for the round')
        self.assertTrue(rv.walk(502, 30.0), 'another body starts its own clock')

    def test_the_nearest_body_first(self):
        rv = RV.Reviver(random.Random(1))
        _, obj = self.press_time(rv, [(402, (112.0, 0.0, 100.0), 0.0), (502, (103.0, 0.0, 100.0), 0.0)])
        self.assertEqual(obj, 502)


def lobby(bot, respawn):
    """The host's lobby record as the tracker keeps it, with the room's respawn style."""
    number = bot.match.current().number
    bot.match.lobby = MAPS.LobbyInfo(number, 0, [MAPS.Slot(number & 0xFF, 11, 6, respawn)], ['room'])


def step(bot, seconds):
    clock = bot.clock
    t = bot.clock()
    end = t + seconds
    while t < end:
        t += 0.01
        bot.clock = (lambda v: (lambda: v))(t)
        bot.walk(t)
    return clock


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, revives=True)
        self.bot, self.sent = run_replay(HUNT, until=200)
        self.bot.phase = 3
        self.seal = self.bot.obj_base + 2

    def tearDown(self):
        switches._values = self.old

    def support(self, target=None, user=1102, value=-1.0):
        body = RV.support_payload(self.seal if target is None else target, user, value=value)
        return parse_messages(build_dme(2, RV.SUPPORT_APP_ID, body))[0]

    def kill(self):
        bot = self.bot
        bot.die(1102, weapon=58)
        step(bot, 1.0)                               # the death message and record go out
        self.assertFalse(bot.alive)

    def test_a_downed_bot_stands_up_on_half_health(self):
        bot = self.bot
        self.kill()
        where = bot.pos
        t0 = len(self.sent)
        bot.on_message('reliable', self.support())
        self.assertTrue(bot.alive)
        self.assertAlmostEqual(bot.health, RV.REVIVED_HEALTH, places=2)
        self.assertEqual(bot.pos, where, 'where it fell')
        self.assertTrue(bot.demo.alive)
        apps = [(n, b) for _, n, b in app_messages(self.sent, t0)]
        self.assertIn(('Player Revive', RV.revive_payload(1102, self.seal)), apps)
        fields = soldier_fields(self.sent, self.seal, t0)
        up = [f for f in fields if f.get(30) == 1]
        self.assertTrue(up, 'the soldier is sent alive')
        self.assertEqual(up[0].get(6), 0, 'the dead flag is off')
        self.assertTrue(100 <= up[0].get(25, 0) <= 140, 'torso byte about half: %s' % up[0].get(25))
        self.assertEqual((round(up[0][0]), round(up[0][2])), (round(where[0]), round(where[2])))
        step(bot, 1.0)
        self.assertTrue(bot.snapshot().me.alive)

    def test_the_note_says_how_long_it_lay(self):
        bot = self.bot
        self.kill()
        step(bot, R.DEAD_TO_SPECTATE + 2.0)          # the death clock is cleared when the body goes to spectate
        said = []
        bot.say = said.append
        bot.on_message('reliable', self.support())
        note = [n for n in said if n.startswith('revived by soldier 1102')]
        self.assertEqual(len(note), 1)
        down = float(note[0].split(' after ')[1].split(' s down')[0])
        self.assertGreaterEqual(down, R.DEAD_TO_SPECTATE + 2.0)

    def test_nothing_while_alive_in_the_lobby_or_switched_off(self):
        bot = self.bot
        t0 = len(self.sent)
        bot.on_message('reliable', self.support())           # alive
        self.assertEqual(bot.health, 1.0)
        self.kill()
        bot.phase = 4
        bot.on_message('reliable', self.support())           # round over
        self.assertFalse(bot.alive)
        bot.phase = 3
        switches._values = dict(switches.DEFAULTS, revives=False)
        bot.on_message('reliable', self.support())           # switched off
        self.assertFalse(bot.alive)
        switches._values = dict(switches.DEFAULTS, revives=True)
        bot.on_message('reliable', self.support(target=self.seal + 100))   # another soldier
        bot.on_message('reliable', self.support(value=0.5))               # a medkit heal
        self.assertFalse(bot.alive)
        self.assertNotIn('Player Revive', [n for _, n, _ in app_messages(self.sent, t0)])

    def mate(self, down=True, enemy=False, dist=8.0):
        bot = self.bot
        r = bot.remotes.setdefault(42, R.Remote(42))         # a soldier in the host's block
        r.x, r.y, r.z = bot.pos[0] + dist, bot.pos[1], bot.pos[2]
        r.team_mask = bot.team_mask if not enemy else (0x40000001 if bot.team_mask != 0x40000001 else 0x80000100)
        r.seen = True
        r.life = 2 if down else 1
        r.down_t = bot.clock() - 5.0
        r.owner = bot.link.host.mac
        return r

    def asked(self, seconds=3.0):
        t0 = len(self.sent)
        step(self.bot, seconds)
        return [b for _, n, b in app_messages(self.sent, t0) if n == 'Support Effect']

    def test_a_bot_over_a_downed_mate_presses(self):
        lobby(self.bot, RV.RESPAWN_STYLE_REVIVE)
        self.assertTrue(self.bot.revive_rule())
        self.mate()
        got = self.asked()
        self.assertEqual(got[:1], [RV.support_payload(42, self.seal)])

    def test_not_in_a_room_without_the_rule(self):
        for style in (0, 1):
            lobby(self.bot, style)
            self.assertFalse(self.bot.revive_rule())
            self.mate()
            self.assertEqual(self.asked(), [], 'respawn style %d' % style)
        self.bot.match.lobby = None
        self.assertFalse(self.bot.revive_rule(), 'unknown counts as off')

    def test_not_an_enemy_not_a_living_mate_not_switched_off(self):
        lobby(self.bot, RV.RESPAWN_STYLE_REVIVE)
        self.mate(enemy=True)
        self.assertEqual(self.asked(), [])
        self.mate(down=False)
        self.assertEqual(self.asked(), [])
        self.mate()
        switches._values = dict(switches.DEFAULTS, revives=False)
        self.assertEqual(self.asked(), [])

    # FTB202 ---------------------------------------------------------------------------------
    def requests(self, seconds):
        t0 = len(self.sent)
        step(self.bot, seconds)
        got = [b for _, n, b in app_messages(self.sent, t0) if n == 'Request Revive']
        copies = 1 + len(self.bot.link.peers)                # to everyone: the host and each connected client
        self.assertEqual(len(got) % copies, 0, 'every ask reaches everyone')
        return got[::copies]

    def test_a_downed_bot_asks_for_a_revive_twice_at_most(self):
        lobby(self.bot, RV.RESPAWN_STYLE_REVIVE)
        self.mate(down=False, dist=200.0)
        self.kill()                                          # 1.0 s pass in here
        got = self.requests(RV.REQUEST_FIRST[1])
        self.assertEqual(got, [RV.request_payload(self.seal)], 'one ask within the first seconds')
        got = self.requests(RV.REQUEST_AGAIN[1] + 1.0)
        self.assertEqual(got, [RV.request_payload(self.seal)], 'one more, later')
        self.assertEqual(self.requests(40.0), [], 'and no third')

    def test_no_ask_without_the_rule_a_mate_or_a_live_round(self):
        self.mate(down=False, dist=200.0)
        lobby(self.bot, 0)
        self.kill()
        self.assertEqual(self.requests(8.0), [], 'respawn style off')
        self.bot.new_life(self.bot.pos)
        lobby(self.bot, RV.RESPAWN_STYLE_REVIVE)
        self.mate(down=False, dist=RV.REQUEST_MATES + 300.0)
        self.kill()
        self.assertEqual(self.requests(8.0), [], 'nobody near enough to come')
        self.mate(down=False, dist=200.0)
        self.bot.phase = 4
        self.assertEqual(self.requests(8.0), [], 'the round is over')

    def test_no_ask_after_standing_up(self):
        lobby(self.bot, RV.RESPAWN_STYLE_REVIVE)
        self.mate(down=False, dist=200.0)
        self.kill()
        self.bot.on_message('reliable', self.support())
        self.assertTrue(self.bot.alive)
        self.assertEqual(self.requests(40.0), [])

    def test_a_team_killed_bot_stands_up_on_less_health(self):
        bot = self.bot
        mate = self.mate(down=False, dist=30.0)
        bot.die(mate.obj, weapon=58)
        step(bot, 1.0)
        bot.on_message('reliable', self.support(user=mate.obj))
        self.assertTrue(bot.alive)
        self.assertAlmostEqual(bot.health, RV.REVIVED_TK_HEALTH, places=2)
        self.kill()                                          # an enemy this time
        bot.on_message('reliable', self.support())
        self.assertAlmostEqual(bot.health, RV.REVIVED_HEALTH, places=2)

    def test_a_request_from_another_soldier_is_a_note(self):
        notes = []
        self.bot.link.note = notes.append
        self.bot.on_message('reliable', parse_messages(build_dme(2, RV.REQUEST_APP_ID, RV.request_payload(42)))[0])
        self.assertIn('revive requested by soldier 42', notes)

    def test_the_brain_gets_a_revive_job_for_a_mate_in_walking_range(self):
        lobby(self.bot, RV.RESPAWN_STYLE_REVIVE)
        self.mate(dist=120.0)
        self.bot.spotted = None
        self.bot.last_hit_t = -99.0
        jobs = [o for o in self.bot.snapshot().match.objectives if o.kind == R.ObjectiveKind.REVIVE]
        self.assertEqual(len(jobs), 1)
        self.mate(dist=R.REVIVE_WALK + 50.0)
        self.assertEqual([o for o in self.bot.snapshot().match.objectives if o.kind == R.ObjectiveKind.REVIVE], [])


if __name__ == '__main__':
    unittest.main()

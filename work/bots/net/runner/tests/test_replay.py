"""Drive HuntBot offline with the host traffic recorded during the first live bot match."""

import math
import os
import random
import unittest

from runner import bot_runner as R
from ftb2proto.capture import read_capture
from ftb2proto.frames import parse_frame
from ftb2proto.messages import parse_messages
from ftb2proto.frames import parse_frame

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, '..', '..', '..', '..', 're', 'capture', 'bot-20261116-025449', 'bot.jsonl')


class FakePdp:
    def __init__(self):
        self.sent = []

    def send(self, mac, port, data):
        self.sent.append((bytes(mac), data))
        return 1

    def recv(self, timeout=0.0):
        return None


class FakePsp:
    def __init__(self):
        self.pdp = FakePdp()
        self.mac = bytes.fromhex('5c3cfea9cca0')


@unittest.skipUnless(os.path.isfile(LOG), 'recorded bot match not present')
class ReplayTests(unittest.TestCase):
    def test_hunt_bot_runs_on_recorded_host(self):
        rng = random.Random(4)
        cat = R.Catalog.load()
        ident = R.make_bot(rng, R.Team.MERC, 'TestBot', 0.6, None, cat, None, 'DEMOLITION')
        world = R.load_map('poppy-field', 'SUPPRESSION')
        import sys
        sys.path.insert(0, str(R.BOTS.parent / 'nav'))
        from navmap import NavMap
        nav = NavMap.load('poppy-field')
        bot = R.HuntBot(FakePsp(), bytes.fromhex('040707070707'), ident, world, nav, None, rng, cat)
        now = 1000.0
        bot.clock = lambda: now
        for _, dg in read_capture(LOG):
            if dg.direction != 'recv' or dg.frame is None:
                continue
            for b in dg.frame.blocks:
                try:
                    msgs = parse_messages(b.payload)
                except Exception:
                    continue
                for m in msgs:
                    bot.on_message(dg.frame.channel, m)
            if bot.state == 'match':
                for _ in range(3):
                    now += 0.1
                    bot.walk(now)
        self.assertEqual(bot.obj_base, 100)
        self.assertTrue(bot.spawned)
        self.assertIn(4, bot.remotes)
        sends = bot.psp.pdp.sent
        self.assertGreater(len(sends), 50)
        # the bot moved or turned during the replay
        self.assertTrue(any(k in bot.sent for k in (0, 2, 11)))
        hits = [d for _, d in sends if b'P' in d]
        print('bot Hit datagrams:', len(hits))


if __name__ == '__main__':
    unittest.main()


CLIENT = os.path.join(HERE, '..', '..', '..', '..', 're', 'capture', 'play-20261116-022802', 'pdp-client.jsonl')


@unittest.skipUnless(os.path.isfile(CLIENT), 'hands-on capture not present')
class DeathSequenceTests(unittest.TestCase):
    """The bot's death and respawn updates use the same fields, order and channel as a real client."""

    def real(self, t0, t1):
        out = []
        for _, dg in read_capture(CLIENT):
            if t0 < dg.t < t1 and dg.direction == 'send':
                for m in dg.messages:
                    if m.name == 'FieldUpdate' and m.decoded.cls == 0 and dg.frame.channel == 'reliable':
                        out.append(m)
        return out

    def test_death(self):
        real = self.real(663.9, 664.01)[0]
        mine = parse_messages(R.death_fields(102, 255, 154))[0]
        self.assertEqual([i for i, _ in mine.decoded.fields], [i for i, _ in real.decoded.fields])
        self.assertEqual(mine.decoded.fields, real.decoded.fields)

    def test_respawn(self):
        real = self.real(684.2, 684.3)[0]
        f = dict(real.decoded.fields)
        mine = parse_messages(R.respawn_fields(102, (f[0], 0.0, f[2])))[0]
        self.assertEqual(mine.decoded.fields, real.decoded.fields)


HUNT = os.path.join(HERE, '..', '..', '..', '..', 're', 'capture', 'hunt-20261116-030642', 'bot.jsonl')


def recorded_spawns(bot):
    """The recordings were made when a round start drew from every spawn group (before FTB175's
    base_spawns). A replay bot keeps that draw, so each replay stays the scene it was recorded as;
    the base spawn rule has its own test (test_base_spawns)."""
    from brain import switches

    def pick():
        switches.on("base_spawns")
        old = switches._values.get("base_spawns", True)
        switches._values["base_spawns"] = False
        try:
            return R.HuntBot.pick_spawn(bot)
        finally:
            switches._values["base_spawns"] = old
    bot.pick_spawn = pick


def run_replay(log, until=None, seed=4, sink=None):
    """Feed a recorded bot log's received traffic to a fresh HuntBot on a simulated clock.
    Returns (bot, [(time, datagram bytes sent)])."""
    # a replay starts from a clean process state: what earlier tests' bots learned (refused cells,
    # the team grab table) must not move it (FTB167)
    R.LEVELS.reset_learned()
    try:
        from brain import objectives as _bo
        _bo._grab.clear()
    except Exception:
        pass
    rng = random.Random(seed)
    cat = R.Catalog.load()
    ident = R.make_bot(rng, R.Team.MERC, 'TestBot', 0.6, None, cat, None, 'DEMOLITION')
    world = R.load_map('poppy-field', 'SUPPRESSION')
    import sys
    sys.path.insert(0, str(R.BOTS.parent / 'nav'))
    from navmap import NavMap
    bot = R.HuntBot(FakePsp(), bytes.fromhex('040909090909'), ident, world, NavMap.load('poppy-field'), None, rng, cat)
    bot.say = lambda text: None
    recorded_spawns(bot)
    clock = [1000.0]
    bot.clock = lambda: clock[0]
    sent = []
    pdp = bot.psp.pdp
    orig = pdp.send
    pdp.send = lambda mac, port, data: (sent.append((clock[0], data)), orig(mac, port, data))[1]
    for _, dg in read_capture(log):
        if until is not None and dg.t > until:
            break
        target = 1000.0 + dg.t
        while bot.state == 'match' and clock[0] + 0.01 < target:   # main loop runs every 10 ms
            clock[0] += 0.01
            bot.walk(clock[0])
        clock[0] = max(clock[0], target)
        if dg.direction != 'recv' or dg.frame is None:
            continue
        for b in dg.frame.blocks:
            try:
                msgs = parse_messages(b.payload)
            except Exception:
                continue
            for m in msgs:
                bot.on_message(dg.frame.channel, m)
    return bot, sent


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class RoundAndMotionTests(unittest.TestCase):
    def test_dead_then_round_reset_then_moves(self):
        bot, sent = run_replay(HUNT, until=200)
        self.assertTrue(bot.alive, 'bot should be alive again after the round reset at 189.2 s')
        after = [d for t, d in sent if t > 1000 + 189.3]
        moved = False
        for d in after:
            f = parse_frame(d)
            for b in f.blocks:
                for m in parse_messages(b.payload):
                    if m.name == 'FieldUpdate' and m.decoded.cls == 0 and any(i in (0, 2) for i, _ in m.decoded.fields):
                        moved = True
        self.assertTrue(moved, 'bot should send positions after respawning')

    def test_remote_extrapolation_matches(self):
        """Model the remote game: extrapolate from the last position along heading/sticks at the
        pad speed, then compare with each new position update. Corrections must stay small."""
        bot, sent = run_replay(HUNT, until=180)
        import math
        from runner import coords
        pos = None
        head = 0
        sticks = {18: 0, 20: 0}
        last_t = None
        errors = []
        scale = 1.0
        from runner import soldier_wire as SW
        for t, d in sent:
            f = parse_frame(d)
            if f.channel != 'unreliable':
                # the stance (body state record) scales the pad speed on the receiving side too
                for b in f.blocks:
                    for m in parse_messages(b.payload):
                        if m.name == 'FieldUpdate' and m.decoded.cls == 0 and 36 in dict(m.decoded.fields):
                            st = SW.STATE_STANCE.get(bytes(dict(m.decoded.fields)[36])[0])
                            if st:
                                scale = R.STANCE_SCALE[st]
                continue
            msgs = parse_messages(f.payload)
            # extrapolate up to now
            if pos is not None and last_t is not None:
                dt = t - last_t
                fwd, side = sticks[18] / 127.0, sticks[20] / 127.0
                if fwd or side:
                    yaw = coords.heading_to_yaw(head)
                    fx, fy = math.cos(yaw), math.sin(yaw)
                    dx, dy = fwd * fx - side * fy, fwd * fy + side * fx
                    k = math.hypot(dx, dy)
                    v = R.direction_speed(sticks[18], sticks[20]) * scale
                    pos = (pos[0] + dx / k * v * dt, pos[1] + dy / k * v * dt)
            last_t = t
            for m in msgs:
                fields = dict(m.decoded.fields) if m.name == 'FieldUpdate' else {}
                if 11 in fields:
                    head = fields[11]
                for k in (18, 20):
                    if k in fields:
                        sticks[k] = fields[k]
                if 0 in fields and 2 in fields:
                    new = (fields[0], fields[2])
                    if pos is not None:
                        errors.append(math.dist(pos, new))
                    pos = new
        self.assertGreater(len(errors), 20)
        errors.sort()
        p95 = errors[int(len(errors) * 0.95)]
        print('extrapolation error units: median %.2f p95 %.2f max %.2f' % (errors[len(errors) // 2], p95, errors[-1]))
        self.assertLess(p95, 5.0)


class DeathPathTests(unittest.TestCase):
    """One death path and one respawn path, whatever killed the bot."""

    def make(self):
        bot, _ = run_replay(HUNT, until=100)         # joined and spawned (match starts at 77 s)
        self.assertTrue(bot.spawned)
        return bot

    def death_message(self, bot):
        for _, d in reversed(bot.psp.pdp.sent):
            f = parse_frame(d)
            for b in f.blocks:
                for m in parse_messages(b.payload):
                    if m.name == 'FieldUpdate' and dict(m.decoded.fields).get(30) == 2:
                        return [i for i, _ in m.decoded.fields]
        return None

    @unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
    def test_splash_and_bullet_deaths_match(self):
        a = self.make()
        a.apply_damage(1.5, 4, blast_part=True)
        b = self.make()
        from ftb2proto.messages import Hit
        for _ in range(12):
            b.take_hit(Hit(4, 102, 0x36, 5, 100, 0x13))
        self.assertFalse(a.alive)
        self.assertFalse(b.alive)
        self.assertEqual(self.death_message(a), self.death_message(b))

    @unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
    def test_dead_bot_is_silent_then_respawns_and_takes_damage(self):
        bot = self.make()
        bot.apply_damage(1.5, 4, blast_part=True)
        n = len(bot.psp.pdp.sent)
        t = bot.clock()
        for i in range(300):                        # 3 s dead
            bot.walk(t + 0.01 * i)
        moved = False
        settle = []
        for _, d in bot.psp.pdp.sent[n:]:
            f = parse_frame(d)
            if f.channel == 'unreliable':
                for m in parse_messages(f.payload):
                    if m.name == 'FieldUpdate':
                        fields = dict(m.decoded.fields)
                        if set(fields) <= {0, 2} and fields:
                            settle.append(fields)        # the body coming to rest (real client does it)
                        elif any(i in (0, 2, 11) for i in fields):
                            moved = True
        self.assertFalse(moved, 'a dead bot sends no movement but its body settling')
        self.assertLessEqual(len(settle), 30, 'settling stops')
        bot.reset_t = -99.0
        bot.new_round('test')
        self.assertTrue(bot.alive)
        self.assertEqual(bot.stance, 'stand')
        self.assertEqual([b for _, b in bot.body.fields()], [255] * 6)
        from ftb2proto.messages import Hit
        bot.reset_t -= R.LATE_HIT_S            # a Hit just after the reset is from the last round (FTB089)
        bot.take_hit(Hit(4, 102, 0x36, 5, 100, 0x13))
        self.assertLess(bot.health, 1.0)


class ManyLivesTests(unittest.TestCase):
    @unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
    def test_five_lives_move_and_fire(self):
        from ftb2proto.messages import Hit
        bot, _ = run_replay(HUNT, until=100)
        self.assertTrue(bot.spawned)
        host = bot.remotes[4]
        t = bot.clock()
        for life in range(5):
            if life:
                bot.reset_t = -99.0
                bot.new_round('test life %d' % life)
            self.assertTrue(bot.alive)
            start_pos = bot.pos
            n = len(bot.psp.pdp.sent)
            # the enemy 12 m away (closer when the bot stands in cover) in a direction with a
            # clear line (the wall rules need one)
            off = (120.0, 0.0)
            me = bot.vec(*bot.pos)
            for ang, rr in [(a, r) for r in (120.0, 60.0, 30.0) for a in range(0, 360, 30)]:
                ox, oz = rr * math.cos(math.radians(ang)), rr * math.sin(math.radians(ang))
                tv = bot.vec(bot.pos[0] + ox, bot.pos[1], bot.pos[2] + oz)
                # clear by the bot's own sight rule, from the eye it really has (it may be crouched)
                eye = R.Vec3(me.x, me.y, me.z + R.EYE[bot.stance])
                host.x, host.y, host.z, host.stance = bot.pos[0] + ox, bot.pos[1], bot.pos[2] + oz, 'stand'
                if bot.body_in_line(eye, host) and bot.world.line_of_sight(
                        R.Vec3(me.x, me.y, me.z + 1.5), R.Vec3(tv.x, tv.y, tv.z + 1.5)):
                    off = (ox, oz)
                    break
            shots0 = getattr(bot, 'shots', 0)
            for i in range(600):                          # 6 s of play
                t += 0.01
                # the enemy stands 12 m in front and keeps shooting at us (always revealed)
                host.x, host.y, host.z = bot.pos[0] + off[0], bot.pos[1], bot.pos[2] + off[1]
                host.life, host.seen, host.stance = 1, True, 'stand'
                host.hit_us_t = t
                bot.clock = (lambda v: (lambda: v))(t)
                bot.walk(t)
            moved = bot.pos != start_pos or any(
                any(i in (0, 2) for i, _ in m.decoded.fields)
                for _, d in bot.psp.pdp.sent[n:]
                for f in [parse_frame(d)] if f.channel == 'unreliable'
                for m in parse_messages(f.payload) if m.name == 'FieldUpdate')
            fired = getattr(bot, 'shots', 0) != shots0
            self.assertTrue(moved or fired, 'life %d did nothing' % life)
            self.assertTrue(fired, 'life %d never fired' % life)
            for _ in range(15):
                bot.take_hit(Hit(4, 102, 0x36, 5, 100, 0x13))
            self.assertFalse(bot.alive)


class LoadoutTests(unittest.TestCase):
    def test_hit_weapon_matches_shown_kit(self):
        """The weapon id in the bot's Hits is the weapon its soldier shows (team default kit)."""
        from runner import weapons
        for team, shown in ((R.Team.MERC, None), (R.Team.SEAL, None)):
            for seed in range(20):
                rng = random.Random(seed)
                cat = R.Catalog.load()
                ident = R.make_bot(rng, team, 'T', 0.5, None, cat, None, 'DEMOLITION')
                bot = R.HuntBot(FakePsp(), bytes(6), ident, R.load_map('poppy-field', 'SUPPRESSION'),
                                _nav(), None, rng, cat)
                from runner import kit
                t = kit.table()
                self.assertEqual(t.decode(bot.loadout_bytes)['primary'], bot.ident.loadout.primary)
                self.assertEqual(weapons.hit_bytes(bot.ident.loadout.primary, 100)[0],
                                 weapons.get(bot.ident.loadout.primary)['id'])


def _nav():
    import sys
    sys.path.insert(0, str(R.BOTS.parent / 'nav'))
    from navmap import NavMap
    return NavMap.load('poppy-field')


@unittest.skipUnless(os.path.isfile(CLIENT) and os.path.isfile(HUNT), 'captures not present')
class DeathSequencePinTests(unittest.TestCase):
    """The death as the game reads it (cross-check of FTB2's receiver, FTB042): one reliable
    FieldUpdate with health 0, net life 2, weapon (31) before killer (10), empty hands (8 = 255),
    fire mode 0, the dead flag (field 6 bit 30) and the scoreboard; then [11, death code] for
    bullets, or [15, push] and [11] 0.5 s later for explosions; no movement after; both kill
    feed fields reset on respawn."""

    VALID = {0: set(range(0, 4)) | set(range(8, 11)) | set(range(16, 19)),
             3: set(range(72, 79)) | set(range(80, 84)) | set(range(88, 90))}

    def run_death(self, kill, stance='stand'):
        bot, _ = run_replay(HUNT, until=100)
        bot.stance = stance
        n = len(bot.psp.pdp.sent)
        kill(bot)
        t = bot.clock()
        for i in range(100):
            bot.walk(t + 0.01 * i)
        seq = []
        self.order = []
        for _, d in bot.psp.pdp.sent[n:]:
            f = parse_frame(d)
            payloads = [f.payload] if f.channel == 'unreliable' else [b.payload for b in f.blocks]
            for p in payloads:
                for m in parse_messages(p):
                    if m.name == 'FieldUpdate' and m.decoded.cls == 0:
                        seq.append((f.channel, dict(m.decoded.fields)))
                        if f.channel == 'reliable' and 31 in dict(m.decoded.fields):
                            self.order.append([i for i, _ in m.decoded.fields])
        rel = []
        for chan, fields in seq:
            if chan == 'reliable' and (not rel or rel[-1] != fields):
                rel.append(fields)
        moved = [f for chan, f in seq if chan == 'unreliable' and any(k in f for k in (0, 2, 11))]
        first = next((i for i, f in enumerate(rel) if 31 in f), len(rel))
        return bot, rel[first:], moved

    def test_bullet_deaths_per_part_and_stance(self):
        from ftb2proto.messages import Hit
        for part, partbyte in ((3, 0x13), (0, 0x10)):
            for stance in ('stand', 'crouch', 'prone'):
                def kill(bot):
                    for _ in range(20):
                        bot.take_hit(Hit(4, 102, 0x3A, 6, 200, partbyte))
                bot, rel, moved = self.run_death(kill, stance)
                d = rel[0]
                self.assertEqual((d[31], d[10]), (0x3A, 4), 'weapon and killer in one message')
                o = self.order[0]
                self.assertLess(o.index(31), o.index(10), 'weapon before killer')
                self.assertEqual([d[i] for i in range(24, 30)], [0] * 6)
                self.assertEqual((d[30], d[8], d[32], d[6]), (2, 255, 0, 1 << 30))
                self.assertEqual((d[12], d[15]), (1, 1), 'deaths counted by the owner')
                acts = [bytes(f[36]) for f in rel if 36 in f]
                self.assertEqual(acts[-1][0], 11)
                self.assertNotIn(15, [a[0] for a in acts])
                self.assertIn(acts[-1][1], self.VALID[part])
                st = {'crouch': 0, 'stand': 1, 'prone': 2}[stance]
                self.assertEqual((acts[-1][1] - part * 24) // 8, st)
                for f in moved:                  # only the body settling
                    self.assertLessEqual(set(f), {0, 2}, f)

    def test_explosive_death(self):
        def kill(bot):
            bot.apply_damage(1.5, 4, blast_part=True)
        bot, rel, moved = self.run_death(kill)
        self.assertEqual(rel[0][31], 121)        # the explosive's item id (captures: 121, 168, 171)
        acts = [bytes(f[36])[0] for f in rel if 36 in f]
        self.assertEqual(acts[-2:], [15, 11])
        self.assertEqual(bytes([f for f in rel if 36 in f][-2][36])[1] & 3, 2,
                         'no blast position: pushed from the front')

    def test_nothing_changes_after_death_but_the_death(self):
        """Generic guard (death cancels every delayed send: grenade windup, weapon swap, reload
        flag, stance, bursts): from die() to the respawn only the death sequence goes out."""
        from ftb2proto.messages import Hit
        allowed = {6, 8, 10, 12, 13, 14, 15, 16, 17, 18, 19, 20, 24, 25, 26, 27, 28, 29, 30, 31, 32, 36}
        for stance in ('stand', 'crouch'):
            def kill(bot):
                bot.thrower.count = 1
                bot.thrower.start(bot.clock(), (bot.pos[0] + 150.0, bot.pos[1], bot.pos[2]))
                bot.trigger.start_reload(bot.clock())
                for _ in range(20):
                    bot.take_hit(Hit(4, 102, 0x3A, 6, 200, 0x13))
            bot, rel, moved = self.run_death(kill, stance)
            seen = set()
            for f in rel:
                seen |= set(f)
                if 8 in f:
                    self.assertEqual(f[8], 255)
                if 36 in f:
                    self.assertIn(bytes(f[36])[0], (11, 15))
            self.assertLessEqual(seen, allowed, seen - allowed)
            # only the body settling: position updates near the death spot, no heading, no aim
            for f in moved:
                self.assertLessEqual(set(f), {0, 2}, f)

    def test_suicide_and_second_death(self):
        def kill(bot):
            bot.die(102, weapon=0xFD)
        bot, rel, _ = self.run_death(kill)
        self.assertEqual(rel[0][10], 102)
        bot.reset_t = -99.0
        n = len(bot.psp.pdp.sent)
        bot.new_round('test')
        reset = [dict(m.decoded.fields) for _, d in bot.psp.pdp.sent[n:] for f in [parse_frame(d)]
                 if f.channel == 'reliable' for b in f.blocks for m in parse_messages(b.payload)
                 if m.name == 'FieldUpdate' and m.decoded.cls == 0 and 30 in dict(m.decoded.fields)]
        self.assertEqual((reset[0][10], reset[0][31]), (65535, 255))
        bot.die(4, weapon=0x3A)
        self.assertFalse(bot.alive)


class TeamSoldierTests(unittest.TestCase):
    def test_seal_and_merc_soldiers(self):
        from ftb2proto import client as C
        seen = {}
        for team, mask in ((R.Team.SEAL, 0x40000001), (R.Team.MERC, 0x80000100)):
            for seed in range(40):
                rng = random.Random(seed)
                cat = R.Catalog.load()
                ident = R.make_bot(rng, team, 'T', 0.5, None, cat, None, 'DEMOLITION')
                bot = R.HuntBot(FakePsp(), bytes(6), ident, R.load_map('poppy-field', 'SUPPRESSION'),
                                _nav(), None, rng, cat)
                self.assertEqual(bot.team_mask, mask)
                msg = parse_messages(C.seal_object(1, 102, (0, 0, 0), bot.team_mask))[0]
                f = dict(msg.decoded.fields)
                want = C.TEAM_SOLDIER[mask]
                self.assertEqual((f[5] & 0xFFFFFFFF, f[9], bytes(f[34]), bytes(f[35])),
                                 (mask, 134, want['loadout'], want['look']))
                self.assertEqual(f[3], want['id_word'], 'field 3 = CRC32 of the look\'s character type')
                seen[mask] = (f[9], bytes(f[34]))
        self.assertNotEqual(seen[0x40000001], seen[0x80000100])


class LoadoutCodecTests(unittest.TestCase):
    def test_roundtrip_captured_defaults(self):
        from runner import kit
        t = kit.table()
        for raw in ('01401e0904c00800', '80401e0904c00000'):
            d = t.decode(bytes.fromhex(raw))
            back = t.encode(d['primary'], d['secondary'], d['primary_attachments'], d['secondary_attachments'],
                            d['equipment'])
            self.assertEqual(back.hex(), raw)

    def test_generated_loadouts_legal_and_consistent(self):
        from runner import kit, weapons
        t = kit.table()
        cat = R.Catalog.load()
        for team, mask in ((R.Team.SEAL, 0x40000001), (R.Team.MERC, 0x80000100)):
            for seed in range(250):
                rng = random.Random(seed)
                ident = R.make_bot(rng, team, 'T', 0.5, None, cat, None, 'DEMOLITION')
                lo = kit.legal_loadout(ident, cat, rng)
                self.assertIn(lo.primary, t.idx['primary'])
                self.assertIn(lo.secondary, t.idx['secondary'])
                armory = set(cat.armory(team))
                self.assertIn(lo.primary, armory)
                f34 = kit.field34(lo, mask)
                shown = t.decode(f34)['primary']
                self.assertEqual(shown, lo.primary)
                self.assertEqual(weapons.hit_bytes(shown, 100)[0], weapons.get(lo.primary)['id'])

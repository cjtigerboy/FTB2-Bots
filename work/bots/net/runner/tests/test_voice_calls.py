"""FTB435 voice_calls: radio lines at the moments players used them, inside the voice limits."""
import random
import unittest
from types import SimpleNamespace

from brain.interface import Vec3
from runner import voice as V
from runner import voice_calls as VC


class _Sites:
    def centre(self, side):
        return (0.0, 0.0, 0.0) if side == 0 else (1000.0, 0.0, 0.0)

    def base_of(self, pos):
        return 0 if abs(pos[0]) < 500 else 1


def _bot(tier='chatty', persona='tryhard', team='seal', mates=1):
    box = V.VoiceBox(persona, team, random.Random(3), team_voice=V.TeamVoice(), tier=tier)
    b = SimpleNamespace(alive=True, voice=box, spotted=None, pos=(0.0, 0.0, 0.0), remotes={},
                        trigger=SimpleNamespace(reload_until=0.0), brain=SimpleNamespace(state=None),
                        demo=SimpleNamespace(round_t0=1.0, state=None, pos=None, side=0, sites=_Sites()))
    b.mates_near = lambda m=15.0: mates
    b.vec = lambda x, y, z: Vec3(x / 10.0, z / 10.0, y / 10.0)
    b.enemy = lambda r: False
    return b


def _lines(b, until=30.0):
    out = []
    t = 0.0
    while t < until:
        for o in b.voice.tick(t, 7):
            out.append(o.line)
        t += 0.1
    return out


class VoiceCallTests(unittest.TestCase):
    def setUp(self):
        VC._sides.clear()

    def test_first_contact_once_a_round_per_side(self):
        got = 0
        for seed in range(40):
            VC._sides.clear()
            a, c = _bot(), _bot()
            a.voice.rng = random.Random(seed)
            vc_a, vc_c = VC.calls_for(a), VC.calls_for(c)
            vc_a.rng = random.Random(seed)
            a.spotted = object()
            vc_a.tick(a, 1.0)
            c.spotted = object()
            vc_c.tick(c, 1.2)
            self.assertIsNone(c.voice.pending)         # the side already met them this round
            got += a.voice.pending is not None and a.voice.pending[1] == V.FIRE_AT_WILL
        self.assertGreater(got, 15)

    def test_silent_never_talks(self):
        b = _bot(tier='silent')
        vc = VC.calls_for(b)
        b.spotted = object()
        vc.tick(b, 1.0)
        b.trigger.reload_until = 5.0
        vc.tick(b, 1.5)
        b.demo.state, b.demo.pos = 3, (10.0, 0.0, 0.0)
        vc.tick(b, 2.0)
        self.assertIsNone(b.voice.pending)

    def test_defuse_call_when_planted_at_home(self):
        hits = 0
        for seed in range(30):
            b = _bot()
            vc = VC.calls_for(b)
            vc.rng = random.Random(seed)
            b.demo.state, b.demo.pos = 3, (20.0, 0.0, 0.0)
            vc.tick(b, 2.0)
            hits += b.voice.pending is not None and b.voice.pending[1] == V.DEFUSE_BOMB
        self.assertGreater(hits, 10)
        b = _bot()
        vc = VC.calls_for(b)
        b.demo.state, b.demo.pos = 3, (1000.0, 0.0, 0.0)       # planted at the enemy base
        vc.tick(b, 2.0)
        self.assertIsNone(b.voice.pending)

    def test_cover_me_on_reload_in_a_fight_only(self):
        hits = 0
        for seed in range(30):
            VC._sides.clear()
            b = _bot()
            vc = VC.calls_for(b)
            vc.rng = random.Random(seed)
            VC._sides[V._side('seal')] = VC.Side(1.0, 0.0)  # first contact taken by a mate
            b.spotted = object()
            vc.tick(b, 1.0)
            b.trigger.reload_until = 4.0
            vc.tick(b, 1.1)
            hits += b.voice.pending is not None and b.voice.pending[1] == V.COVER_ME
        self.assertGreater(hits, 3)
        b = _bot()
        vc = VC.calls_for(b)
        b.trigger.reload_until = 4.0                          # a top-up with nobody around
        vc.tick(b, 30.0)
        self.assertIsNone(b.voice.pending)

    def test_lines_respect_the_box_limits(self):
        b = _bot(tier='quiet')
        vc = VC.calls_for(b)
        n = 0
        t = 0.0
        for i in range(200):
            b.demo.round_t0 = 1.0
            b.spotted = object() if i % 2 else None
            b.trigger.reload_until = 1.0 if i % 3 else 0.0
            vc.tick(b, t)
            n += len(b.voice.tick(t, 7))
            t += 0.5
        self.assertLessEqual(n, V.TIERS['quiet'][2])


if __name__ == '__main__':
    unittest.main()

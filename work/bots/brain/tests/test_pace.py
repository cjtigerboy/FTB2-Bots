"""FTB428 varied pace (brain/pace.py)."""
import collections
import unittest
from types import SimpleNamespace as NS

from brain import pace as P
from brain.personas import PERSONAS


def bot(persona='objective', pid=4):
    return NS(me=NS(player_id=pid), persona=PERSONAS[persona])


class PaceTests(unittest.TestCase):
    def rounds(self, persona, n=300):
        b = bot(persona)
        return [P.roll(b) for _ in range(n)]

    def test_personas_lean(self):
        r = collections.Counter(self.rounds('rusher'))
        c = collections.Counter(self.rounds('camper'))
        self.assertGreater(r['rush'], r['slow'])
        self.assertGreater(c['slow'], c['rush'])
        for k in P.KINDS:                                   # everyone plays every pace now and then
            self.assertGreater(r[k] + c[k], 10)

    def test_varies_round_to_round(self):
        seq = self.rounds('rusher', 200)
        longest = cur = 1
        for x, y in zip(seq, seq[1:]):
            cur = cur + 1 if x == y else 1
            longest = max(longest, cur)
        self.assertLess(longest, 6)
        repeats = sum(1 for x, y in zip(seq, seq[1:]) if x == y) / (len(seq) - 1.0)
        self.assertLess(repeats, 0.5)

    def test_holds_stay_inside_the_cap(self):
        b = bot('camper')
        for k in P.KINDS:
            b.pace = k
            self.assertLessEqual(P.hold_for(b, 44.0, 45.0), 45.0)
            self.assertLessEqual(P.hold_for(b, 19.0, 20.0), 20.0)
            self.assertEqual(P.hold_for(b, 0.0, 20.0), 0.0)  # a hold cut to nothing stays cut
        b.pace = 'rush'
        self.assertLess(P.hold_for(b, 20.0, 45.0), 20.0)

    def test_departure(self):
        b = bot()
        b.pace = 'rush'
        self.assertLess(P.depart(b, 4.0), 4.0)
        self.assertGreaterEqual(P.depart(b, 4.0), 0.3)
        b.pace = 'slow'
        for _ in range(50):
            self.assertLessEqual(P.depart(b, 7.5), P.DEPART_MAX_S)
            self.assertGreater(P.depart(b, 2.0), 2.0)
        b.pace = None
        self.assertEqual(P.depart(b, 3.0), 3.0)

    def test_weigh(self):
        b = bot()
        opts = [(1.0, 'push', 'a'), (1.0, 'post', 'b'), (1.0, 'roam', 'c')]
        b.pace = 'rush'
        w = {k: x for x, k, _ in P.weigh(b, opts)}
        self.assertGreater(w['push'], w['post'])
        self.assertEqual(w['roam'], 1.0)
        b.pace = 'normal'
        self.assertEqual(P.weigh(b, opts), opts)


if __name__ == '__main__':
    unittest.main()

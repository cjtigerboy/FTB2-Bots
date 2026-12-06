"""FTB496 tuned dials (brain/dials.py) and FTB499 copied decisions (brain/imitate.py). Player
report, 2026-11-19: match the player's play and copy his decisions, never his aim."""
import json
import os
import tempfile
import types
import unittest

from brain import dials as D
from brain import imitate as I
from brain import roles, switches
from brain.states import hunt


class Switched(unittest.TestCase):
    name = None

    def setUp(self):
        switches.on("lanes")
        self._was = dict(switches._values)
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        switches._values.clear()
        switches._values.update(self._was)
        D.reset()
        I.forget()

    def write(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            json.dump(data, f)
        return path


class DialTests(Switched):
    def test_off_by_default(self):
        self.assertFalse(switches.DEFAULTS["tuned_dials"])
        self.assertFalse(switches.DEFAULTS["imitate_decisions"])
        path = self.write("d.json", {"dials": {"brain.roles.LEAN_SHARE": 0.5}})
        self.assertEqual(D.apply(path), {})

    def test_apply_clamps_skips_and_resets(self):
        switches._values["tuned_dials"] = True
        share, stall = roles.LEAN_SHARE, hunt.STALL_S
        rusher = roles.LEAN["rusher"]["patience"]
        path = self.write("d.json", {"dials": {"brain.roles.LEAN_SHARE": 9.0,
                                               "brain.roles.LEAN.rusher.patience": 0.2,
                                               "brain.states.hunt.STALL_S": [1.0, 99.0],
                                               "brain.aim.ANYTHING": 1.0, "brain.roles.LEAN.nobody.patience": 1}})
        done = D.apply(path)
        self.assertEqual(roles.LEAN_SHARE, 0.85, "clamped to its bound")
        self.assertEqual(roles.LEAN["rusher"]["patience"], 0.2)
        self.assertEqual(hunt.STALL_S, (8.0, 60.0))
        self.assertNotIn("brain.aim.ANYTHING", done, "not in SPEC: never set")
        self.assertEqual(D.original()["brain.roles.LEAN_SHARE"], share)
        D.reset()
        self.assertEqual((roles.LEAN_SHARE, hunt.STALL_S, roles.LEAN["rusher"]["patience"]), (share, stall, rusher))

    def test_spec_has_no_aim(self):
        for name in D.SPEC:
            for bad in ("aim", "spread", "react", "damage", "sight"):
                self.assertFalse(bad in name.split(".")[-1].lower() or ".aim." in name, name)


TREE = {"f": "enemy_d", "le": 20.0,
        "lo": {"p": {"hold": 0.1, "peek": 0.0, "push": 0.6, "rotate": 0.3}, "n": 50},
        "hi": {"f": "round_s", "le": 30.0,
               "lo": {"p": {"hold": 0.2, "peek": 0.0, "push": 0.1, "rotate": 0.7}, "n": 50},
               "hi": {"p": {"hold": 0.7, "peek": 0.1, "push": 0.1, "rotate": 0.1}, "n": 50}}}


class _P:
    def __init__(self, x):
        self.x, self.y = x, 0.0

    def dist2d(self, o):
        return abs(self.x - o.x)


def ctx(now=100.0, enemy_x=None, live_at=None):
    contacts = {}
    if enemy_x is not None:
        c = types.SimpleNamespace(noticed=True, last_seen=now - 1.0, predicted=lambda t, p=_P(enemy_x): p)
        contacts[7] = c
    per = types.SimpleNamespace(contacts=contacts, last_hit_time=-100.0, best_suspect=lambda me, t: None)
    return types.SimpleNamespace(me=types.SimpleNamespace(pos=_P(0.0), player_id=3), now=now, perception=per,
                                 round_live_at=live_at, teammates_near=lambda pos, r: 2)


class ImitateTests(Switched):
    def setUp(self):
        super().setUp()
        self.path = self.write("t.json", {"tree": TREE, "shares": {"push": 0.3}})
        I.DATA = self.path

    def tearDown(self):
        super().tearDown()
        I.DATA = os.path.join(os.path.dirname(os.path.abspath(I.__file__)), "data", "learned", "decisions.json")

    def test_walk(self):
        self.assertEqual(I.walk(TREE, {"enemy_d": 5.0})["push"], 0.6)
        self.assertEqual(I.walk(TREE, {"enemy_d": 99.0, "round_s": 10.0})["rotate"], 0.7)
        self.assertEqual(I.walk(TREE, {"enemy_d": 99.0, "round_s": 999.0})["hold"], 0.7)

    def test_off_leaves_the_rule(self):
        self.assertEqual(I.hold_odds(ctx(), 0.4), 0.4)
        self.assertEqual(I.push_factor(ctx(enemy_x=5.0)), 1.0)

    def test_features(self):
        f = I.features(ctx(enemy_x=12.0, live_at=40.0))
        self.assertEqual((f["enemy_d"], f["enemies_30"], f["mates_15"], f["fighting"], f["round_s"]),
                         (12.0, 1, 1, 1, 60.0))
        f = I.features(ctx())
        self.assertEqual((f["enemy_d"], f["round_s"], f["fighting"]), (99.0, 999.0, 0))

    def test_blend(self):
        switches._values["imitate_decisions"] = True
        self.assertAlmostEqual(I.hold_odds(ctx(live_at=10.0), 0.4), 0.5 * 0.4 + 0.5 * 0.8)
        self.assertAlmostEqual(I.push_factor(ctx(enemy_x=5.0)), 0.5 + 0.5 * 2.0)
        self.assertAlmostEqual(I.push_factor(ctx(live_at=95.0)), max(I.PUSH_LIMIT[0], 0.5 + 0.5 / 3.0))

    def test_bad_file(self):
        switches._values["imitate_decisions"] = True
        I.DATA = self.write("bad.json", {"tree": "nope"})
        self.assertEqual(I.hold_odds(ctx(), 0.4), 0.4)

    def test_shipped_file_reads(self):
        I.DATA = os.path.join(os.path.dirname(os.path.abspath(I.__file__)), "data", "learned", "decisions.json")
        d = I.load()
        self.assertEqual(d["labels"], ["hold", "peek", "push", "rotate"])
        for needle in ("C:\\Users", "/Users/", "/home/"):
            self.assertNotIn(needle, json.dumps(d))
        p = I.walk(d["tree"], {k: 0 for k in d["features"]})
        self.assertAlmostEqual(sum(p.values()), 1.0, places=2)


if __name__ == "__main__":
    unittest.main()

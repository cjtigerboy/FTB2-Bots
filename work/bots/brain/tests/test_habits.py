"""FTB328 learned_habits: personas nudged toward the player's own habits, bounded a pass; the
enemy's pro at full strength. Player report, 2026-11-18."""
import json
import os
import tempfile
import unittest

from brain import habits as H
from brain import switches
from brain.personas import PERSONAS


class HabitTests(unittest.TestCase):
    def setUp(self):
        switches.on("lanes")
        self._was = dict(switches._values)
        switches._values["learned_habits"] = True
        H.forget()
        self.path = os.path.join(tempfile.mkdtemp(), "habits.json")
        self.write(1)

    def tearDown(self):
        switches._values.clear()
        switches._values.update(self._was)
        H.forget()

    def write(self, passes):
        with open(self.path, "w") as f:
            json.dump({"passes": passes,
                       "player": {"hold_share": 0.42, "open_range_m": 21.0, "prone_fight_share": 0.135},
                       "bots": {"hold_share": 0.14, "open_range_m": 26.0, "prone_fight_share": 0.045}}, f)
        H.forget()

    def persona(self):
        return next(p for p in PERSONAS.values() if p.prone_fight > 0 and p.patience > 0)

    def test_bounded_a_pass(self):
        p = self.persona()
        q = H.adjust(p, path=self.path)
        self.assertIsNot(q, p, "a copy: personas are shared")
        self.assertAlmostEqual(q.patience, min(1.0, p.patience * 1.1))
        self.assertAlmostEqual(q.prone_fight, min(1.0, p.prone_fight * 1.1))
        self.assertAlmostEqual(q.ideal_range[0], round(p.ideal_range[0] * 0.9, 2))
        self.assertAlmostEqual(q.camp_seconds[1], round(p.camp_seconds[1] * 1.1, 2))
        self.write(2)
        self.assertAlmostEqual(H.adjust(p, path=self.path).patience, min(1.0, p.patience * 1.21))

    def test_pro_full_strength_from_the_original(self):
        p = self.persona()
        q = H.adjust(p, path=self.path)
        r = H.pro_persona(q, path=self.path)
        self.assertAlmostEqual(r.prone_fight, min(1.0, p.prone_fight * 3.0), msg="0.135 / 0.045 = 3.0, from p, not q")
        self.assertAlmostEqual(r.camp_seconds[0], round(p.camp_seconds[0] * 3.0, 2))
        self.assertIs(H.original(r), p)

    def test_off_or_no_file_is_unchanged(self):
        p = self.persona()
        self.assertIs(H.adjust(p, path=self.path + ".none"), p)
        switches._values["learned_habits"] = False
        self.assertIs(H.adjust(p, path=self.path), p)

    def test_never_prone_stays_never(self):
        p = next((x for x in PERSONAS.values() if x.prone_fight == 0.0), None)
        if p is not None:
            self.assertEqual(H.adjust(p, path=self.path).prone_fight, 0.0)

    def test_stored_file(self):
        d = H.load()
        if d:
            for k in H.KNOBS:
                self.assertGreater(d["player"][k], 0)
                self.assertGreater(d["bots"][k], 0)
            for needle in ("C:\\Users", "/Users/", "/home/"):
                self.assertNotIn(needle, json.dumps(d))


if __name__ == "__main__":
    unittest.main()

"""FTB327 / FTB328 learning from the player's play: rig/mine_routes.py (his ways off every lane)
and rig/player_habits.py (how he moves and fights). Player report, 2026-11-18."""
import json
import os
import tempfile
import unittest

from rig import mine_routes as M
from rig import player_habits as H


def note(t, text):
    return json.dumps({"t": t, "ev": "note", "text": text}) + "\n"


MAP = "map: loaded Thin Ice Demolition (mission 231, poland-winter DEM) (lobby rotation)"


class TimelineTests(unittest.TestCase):
    def test_map_and_playing(self):
        tl = M.timeline([(0.0, MAP), (5.0, '"game phase 2 -> 3 (playing)'.strip('"')),
                         (100.0, "game phase 5 -> 6 (results)"), (130.0, "new round 1")])
        self.assertEqual(M.at(tl, 50.0), ("poland-winter", "DEM", True))
        self.assertFalse(M.at(tl, 120.0)[2], "after the match")
        self.assertTrue(M.at(tl, 131.0)[2])
        self.assertEqual(M.at(tl, -1.0), (None, None, False))


class LifeTests(unittest.TestCase):
    tl = [(0.0, "poland-winter", "DEM", True)]

    def test_death_and_jump_cut_lives(self):
        walk = [(float(t), 10.0 + t, 20.0, 1.0) for t in range(0, 20)]
        walk += [(20.0, 200.0, 20.0, 1.0)] + [(float(t), 180.0 + t, 20.0, 1.0) for t in range(21, 40)]
        got = M.lives(walk, [10.5], self.tl)[("poland-winter", "DEM")]
        self.assertEqual(len(got), 3, "died at 10.5 s, respawned far away at 20 s")

    def test_notes_walk(self):
        notes = [(1.0, "human pos 1.0 2.0 3.0 stand alive shots 0"), (2.0, "human pos 1.5 2.0 3.0 prone alive shots 3"),
                 (3.0, "human pos 1.5 2.0 3.0 prone dead shots 0"), (9.0, "human pos 50.0 2.0 3.0 stand alive shots 0")]
        walk, deaths = M.walk_from_notes(notes)
        self.assertEqual([w[0] for w in walk], [1.0, 2.0, 9.0])
        self.assertEqual(deaths, [3.0])
        self.assertEqual(walk[0][3], 3.0, "the height comes with the note")


class StretchTests(unittest.TestCase):
    def lane(self):
        return M.Near([(float(x), 0.0, 0.0) for x in range(0, 200, 5)])

    def test_off_stretch(self):
        life = [(float(x), 0.0, None) for x in range(0, 60, 2)] + [(60.0, float(z), None) for z in range(0, 80, 2)]
        st = M.stretches(life, self.lane())
        self.assertEqual(len(st), 1)
        self.assertGreaterEqual(st[0][0][1], M.OFF_M)

    def test_short_or_near_is_not(self):
        life = [(float(x), 10.0, None) for x in range(0, 100, 2)]
        self.assertEqual(M.stretches(life, self.lane()), [], "10 m from the lane all along")
        life = [(50.0, float(z), None) for z in range(0, 30, 2)]
        self.assertEqual(M.stretches(life, self.lane()), [], "only 16 m of it is off the lane")

    def test_other_floor_is_off(self):
        near = M.Near([(float(x), 0.0, 0.0) for x in range(0, 200, 5)])
        self.assertGreater(near.dist((50.0, 0.0, 6.0)), 1e8, "a roof over the lane is not the lane")
        self.assertEqual(near.dist((50.0, 0.0, None)), 0.0, "no height: on the map")

    def test_ways_need_two_lives(self):
        a = [(60.0, float(z), None) for z in range(20, 80, 2)]
        b = [(62.0, float(z), None) for z in range(22, 76, 2)]
        c = [(150.0, float(z), None) for z in range(20, 80, 2)]
        g = M.ways([("r1/0", "r1", a), ("r2/3", "r2", b), ("r1/4", "r1", c)])
        self.assertEqual([(x["lives"], x["runs"]) for x in g], [(2, 2), (1, 1)])

    def test_vias_along_the_stretch(self):
        st = [(0.0, float(z), None) for z in range(0, 62, 2)]
        v = M.vias(st)
        self.assertEqual(v[0][1], 4.0)
        self.assertEqual(v[-1][1], 56.0)
        self.assertTrue(all(abs(q[1] - p[1]) <= M.VIA_M + 2.0 for p, q in zip(v, v[1:])))


class HoldTests(unittest.TestCase):
    def test_holds(self):
        s = [(float(t), 0.0, 0.0) for t in range(0, 10)] + [(float(t), 3.0 * (t - 9), 0.0) for t in range(10, 20)]
        lens, alive = H.holds(s)
        self.assertEqual(lens, [9.0])
        self.assertEqual(alive, 19.0)

    def test_a_gap_breaks_a_hold(self):
        s = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0), (6.0, 0.0, 0.0), (7.0, 0.0, 0.0)]
        self.assertEqual(H.holds(s)[0], [], "4 s unheard: nothing known")


class VelocityTests(unittest.TestCase):
    def track(self):
        tr = H.Track()
        tr.t, tr.x, tr.z, tr.alive = [0.0, 5.0], [0.0, 10.0], [0.0, 0.0], [True, True]
        return tr

    def test_heard_without_a_move_is_still(self):
        tr = self.track()
        tr.heard = [0.0, 1.0, 1.4, 2.0, 2.5, 5.0]
        self.assertEqual(H.Track.velocity(tr, 2.0), (0.0, 0.0))

    def test_unheard_is_unknown(self):
        tr = self.track()
        tr.heard = [0.0, 5.0]
        self.assertIsNone(H.Track.velocity(tr, 2.0))


class RigRunTests(unittest.TestCase):
    def test_rig_runs_are_not_the_player(self):
        root = tempfile.mkdtemp()
        sess = os.path.join(root, "session-1")
        os.makedirs(os.path.join(sess, "run-1"))
        os.makedirs(os.path.join(root, "run-2"))
        open(os.path.join(sess, "session.log"), "w").close()
        self.assertTrue(M.player_run(os.path.join(sess, "run-1")))
        self.assertTrue(M.player_run(os.path.join(sess, "run-1") + "/"))
        self.assertFalse(M.player_run(os.path.join(root, "run-2")), "a rig run: soldier 4 is the rig host")


class NotesModeTests(unittest.TestCase):
    def test_player_from_notes(self):
        root = tempfile.mkdtemp()
        rows = [note(0.0, MAP), note(1.0, "game phase 2 -> 3 (playing)")]
        for t in range(2, 30):
            rows.append(note(float(t), "human pos 10.0 10.0 0.0 %s alive shots %d" % (
                "prone" if t < 12 else "stand", 3 if t == 5 else 0)))
            rows.append(note(float(t), "pos 0.0 0.0 0.0 hunt alive goal -"))
        with open(os.path.join(root, "bot-01.notes.jsonl"), "w") as f:
            f.writelines(rows)
        with open(os.path.join(root, "bot-02.notes.jsonl"), "w") as f:
            f.writelines([note(1.0, "game phase 2 -> 3 (playing)")] +
                         [note(float(t), "pos 30.0 10.0 0.0 hunt alive goal -") for t in range(2, 30)])
        with open(os.path.join(root, "status.json"), "w") as f:
            json.dump({"players": {"seal": 1, "terr": 0},
                       "bots": [{"number": 1, "team": "seal", "obj_base": 100, "skill": 0.5},
                                {"number": 2, "team": "terr", "obj_base": 200, "skill": 0.5}]}, f)
        acc = {}
        H.measure(root, os.path.join(root, "bot-01.jsonl"), acc)
        s = H.summary(acc)["player"]
        self.assertEqual(s["rounds"], 3)
        self.assertEqual(s["rounds_by_band"]["12-25 m"], 1.0, "bot 02 is the enemy, 20 m off")
        self.assertEqual(s["hold_median_s"], 27.0)
        self.assertAlmostEqual(s["stance_time"]["prone"], 10 / 27.0, places=2)


if __name__ == "__main__":
    unittest.main()

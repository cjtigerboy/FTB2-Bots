"""FTB497-499: the player's play second by second (rig/player_play.py), the dial tuner's numbers
(rig/tune_dials.py) and the decision labels (rig/imitate.py). Player report, 2026-11-19."""
import json
import os
import tempfile
import unittest

from rig import imitate as IM
from rig import player_play as PP
from rig import tune_dials as TD


def note(t, text):
    return json.dumps({"t": t, "ev": "note", "text": text}) + "\n"


MAP = "map: loaded Thin Ice Demolition (mission 231, poland-winter DEM) (lobby rotation)"


def run_dir(human, bot2=(), bot3=()):
    """bot 01 writes the human pos lines and is the player's mate; bot 02 is an enemy."""
    d = tempfile.mkdtemp()
    head = [note(0.0, MAP), note(1.0, "game phase 2 -> 3 (playing)"), note(1.5, "new round 1")]
    with open(os.path.join(d, "bot-01.notes.jsonl"), "w") as f:
        f.writelines(head + [note(0.2, "in the game lobby as 'A' (SEALs)"), note(0.3, "team mate 4 near")])
        f.writelines(note(t, "human pos %.1f %.1f 1.0 %s alive shots %d" % (x, z, st, s)) for t, x, z, st, s in human)
    with open(os.path.join(d, "bot-02.notes.jsonl"), "w") as f:
        f.writelines(head + [note(0.2, "in the game lobby as 'B' (Mercenaries)")])
        f.writelines(note(t, "pos %.1f %.1f 1.0 hunt alive roam" % (x, z)) for t, x, z in bot2)
    with open(os.path.join(d, "bot-03.notes.jsonl"), "w") as f:
        f.writelines(head + [note(0.2, "in the game lobby as 'C' (SEALs)")])
        f.writelines(note(t, "pos %.1f %.1f 1.0 hunt alive roam" % (x, z)) for t, x, z in bot3)
    return d


class PlayerPlayTests(unittest.TestCase):
    def test_timeline_and_stats(self):
        human = [(float(t), 0.0, 0.0, "stand", 0) for t in range(2, 12)]            # holds 9 s
        human += [(float(t), 3.0 * (t - 11), 0.0, "crouch", 2 if t in (14, 15) else 0) for t in range(12, 20)]
        bot2 = [(float(t), 40.0, 0.0) for t in range(2, 20)]
        bot3 = [(float(t), 5.0, 0.0) for t in range(2, 20)]
        rows = PP.timeline(run_dir(human, bot2, bot3))
        self.assertEqual(len(rows), 18)
        self.assertEqual(rows[0].enemy_d, 40.0, "bot 02 is a Merc, the player is a SEAL")
        self.assertEqual(rows[0].mates_15, 1)
        self.assertAlmostEqual(rows[0].round_s, 0.5)
        st = PP.stats(rows)
        self.assertEqual(st["hold_median_s"], 9.0)
        self.assertEqual(st["pace_ms"], 3.0)
        self.assertEqual((st["burst_s"], st["burst_rounds"]), (2.0, 4))

    def test_peeks(self):
        rows = [PP.Sec(t=float(t), x=x, z=0.0) for t, x in enumerate([0, 0, 0, 2, 2, 0.3, 0, 0])]
        self.assertEqual(PP._peeks(rows)[0], 3.0)


class TunerTests(unittest.TestCase):
    def test_loss_and_guard(self):
        target = {"hold_share": 0.4, "hold_median_s": 6.0, "pace_ms": 5.0}
        base = {"hits_per_round": 0.1, "kills_per_alive_min": 0.7}
        got = dict(target, hits_per_round=0.1, kills_per_alive_min=0.7)
        self.assertEqual(TD.loss(got, target, base), 0.0)
        self.assertTrue(TD.passes(got, base))
        more = dict(got, hits_per_round=0.12)
        self.assertAlmostEqual(TD.loss(more, target, base), TD.GUARD_W * 0.2)
        self.assertFalse(TD.passes(more, base), "more accurate than today: never kept")

    def test_dials_of(self):
        got = TD.dials_of({"brain.roles.LEAN_SHARE": 0.61234, "brain.states.hunt.STALL_S#lo": 10.0,
                           "brain.states.hunt.STALL_S#hi": 30.0})
        self.assertEqual(got, {"brain.roles.LEAN_SHARE": 0.612, "brain.states.hunt.STALL_S": [10.0, 30.0]})

    def test_run_stats(self):
        d = run_dir([], bot2=[(float(t), 0.0, 0.0) for t in range(2, 12)])
        with open(os.path.join(d, "stats.json"), "w") as f:
            json.dump({"totals": {"shots": 100, "hits": 10, "kills": 2}, "per_bot": [{"alive_s": 120}]}, f)
        st = TD.run_stats([d])
        self.assertAlmostEqual(st["hits_per_round"], 0.1)
        self.assertAlmostEqual(st["kills_per_alive_min"], 1.0)
        self.assertGreater(st["hold_share"], 0.8)


class LabelTests(unittest.TestCase):
    def rows(self, xs, enemy):
        return [PP.Sec(t=float(t), x=x, z=0.0, enemy_d=e, enemies_30=1, mates_15=0, hit=False, shots=0, round_s=t)
                for t, (x, e) in enumerate(zip(xs, enemy))]

    def test_labels(self):
        got = IM.examples(self.rows([0.0] * 8, [50.0] * 8))
        self.assertTrue(got and all(lab == "hold" for _, lab in got))
        got = IM.examples(self.rows([2.0 * t for t in range(8)], [50.0 - 4.0 * t for t in range(8)]))
        self.assertEqual(got[0][1], "push")
        got = IM.examples(self.rows([2.0 * t for t in range(8)], [50.0] * 8))
        self.assertEqual(got[0][1], "rotate")
        self.assertEqual(got[0][0]["round_s"], 0.0)

    def test_gap_is_skipped(self):
        rows = self.rows([0.0] * 8, [50.0] * 8)
        del rows[2]
        self.assertNotIn(0.0, [f["round_s"] for f, _ in IM.examples(rows)])


if __name__ == "__main__":
    unittest.main()

"""FTB330 card lines for campers (rig/camper_audit.py): deaths to a man lying in wait, his
streaks and how fast he is cleared, from a run's notes (and bot 01's raw log when there is one).
Player report, 2026-11-17: prone in a good spot he can often wipe the whole team."""
import json
import os
import tempfile
import unittest

from rig import camper_audit as C


def notes_file(root, n, rows):
    with open(os.path.join(root, 'bot-%02d.notes.jsonl' % n), 'w') as f:
        for t, text in rows:
            f.write(json.dumps({"t": t, "ev": "note", "text": text}) + "\n")


def pos_rows(t0, t1, at, state="hunt", alive="alive", step=1.0):
    out, t = [], t0
    while t <= t1 + 1e-9:
        x, z = at(t)
        out.append((t, "pos %.1f %.1f 0.0 %s %s goal -" % (x / 10.0, z / 10.0, state, alive)))
        t += step
    return out


class StillTests(unittest.TestCase):
    def sampled(self, at, t0=0.0, t1=20.0, step=1.0):
        s = C.Soldier(sampled=True)
        t = t0
        while t <= t1:
            x, z = at(t)
            s.track.append((t, x, z))
            t += step
        return s

    def test_lying_still_is_still(self):
        s = self.sampled(lambda t: (100.0, 200.0))
        self.assertTrue(s.still_at(10.0))

    def test_moving_is_not_still(self):
        s = self.sampled(lambda t: (100.0 + 20.0 * t, 200.0))
        self.assertFalse(s.still_at(10.0))

    def test_a_gap_in_the_notes_is_unknown(self):
        s = self.sampled(lambda t: (100.0, 200.0))
        s.track = [p for p in s.track if not 6.0 < p[0] < 10.0]
        self.assertIsNone(s.still_at(10.0), 'no pos notes for 4 s: nothing known')

    def test_prone_is_still_even_while_crawling(self):
        s = self.sampled(lambda t: (100.0 + 5.0 * t, 200.0))
        s.stance = [(0.0, "stand"), (5.0, "prone")]
        self.assertTrue(s.still_at(10.0))
        self.assertFalse(s.still_at(4.0))

    def test_change_track_holds_its_last_position(self):
        s = C.Soldier()
        s.track = [(0.0, 100.0, 100.0), (2.0, 105.0, 100.0)]
        self.assertTrue(s.still_at(9.0), 'raw tracks only carry changes: no change is no move')
        s.track.append((8.5, 160.0, 100.0))
        self.assertFalse(s.still_at(9.0))


class StreakTests(unittest.TestCase):
    def camper(self, at, deaths=()):
        s = C.Soldier(sampled=True)
        s.track = [(float(t), ) + at(t) for t in range(0, 120)]
        s.deaths = list(deaths)
        return s

    def test_three_kills_from_one_spot_then_cleared(self):
        sold = {502: self.camper(lambda t: (300.0, 300.0), deaths=[(40.0, 202)])}
        kills = [(10.0, 502, 202, True), (20.0, 502, 302, True), (30.0, 502, 402, True)]
        ss = C.streaks(kills, sold)
        self.assertEqual(len(ss), 1)
        self.assertEqual(ss[0]["n"], 3)
        self.assertAlmostEqual(ss[0]["cleared"] - ss[0]["t0"], 30.0)

    def test_moving_on_is_not_cleared(self):
        sold = {502: self.camper(lambda t: (300.0, 300.0) if t < 25 else (600.0, 300.0), deaths=[(40.0, 202)])}
        ss = C.streaks([(10.0, 502, 202, True), (20.0, 502, 302, True)], sold)
        self.assertEqual([s["n"] for s in ss], [2])
        self.assertIsNone(ss[0]["cleared"], 'he left the spot before he died')

    def test_a_moving_kill_ends_the_streak(self):
        sold = {502: self.camper(lambda t: (300.0, 300.0))}
        ss = C.streaks([(10.0, 502, 202, True), (20.0, 502, 302, False), (30.0, 502, 402, True)], sold)
        self.assertEqual(sorted(s["n"] for s in ss), [1, 1])

    def test_a_kill_from_a_new_spot_starts_a_new_streak(self):
        sold = {502: self.camper(lambda t: (300.0, 300.0) if t < 15 else (400.0, 300.0))}
        ss = C.streaks([(10.0, 502, 202, True), (20.0, 502, 302, True)], sold)
        self.assertEqual(sorted(s["n"] for s in ss), [1, 1])

    def test_death_between_kills_ends_the_streak(self):
        sold = {502: self.camper(lambda t: (300.0, 300.0), deaths=[(15.0, 202)])}
        ss = C.streaks([(10.0, 502, 202, True), (20.0, 502, 302, True)], sold)
        self.assertEqual(sorted(s["n"] for s in ss), [1, 1])
        self.assertEqual(sum(1 for s in ss if s["cleared"] is not None), 1)


class RunTests(unittest.TestCase):
    def run_folder(self):
        root = tempfile.mkdtemp()
        # bot 02 (soldier 202) lies still at (300, 300) and drops bots 03 and 04; bot 05 kills him
        # bot 03's clock runs 7 s behind bot 01's (it joined later): lined up on the phase notes
        phase = [(60.0, "game phase 2 -> 3 (playing)"), (200.0, "game phase 3 -> 4 (round over)")]
        notes_file(root, 1, phase + pos_rows(0, 150, lambda t: (0.0, 0.0)))
        notes_file(root, 2, phase + pos_rows(0, 150, lambda t: (300.0, 300.0)) +
                   [(70.0, "camper_answer: soldier 402 lies in wait at (1, 2, 3) (prone): round his lane for 30 s"),
                    (95.0, "killed by 502"),
                    (149.0, 'stats {"alive_s": 95, "camper_marked": 1}')])
        notes_file(root, 3, [(t - 7.0, x) for t, x in phase + pos_rows(10, 150, lambda t: (500.0, 0.0 + 30 * t))] +
                   [(80.0 - 7.0, "killed by 202")])
        notes_file(root, 4, phase + pos_rows(0, 150, lambda t: (700.0, 30.0 * t)) + [(90.0, "killed by 202"),
                   (91.0, "camper_answer: frag at soldier 202's spot 20.0 m away"),
                   (149.0, 'stats {"camper_nades": 1, "camper_marked": 2}')])
        notes_file(root, 5, phase + pos_rows(0, 150, lambda t: (900.0, 30.0 * t)))
        return root

    def test_clock_offsets_from_phase_notes(self):
        off = C.clock_offsets(C.read_notes(self.run_folder()))
        self.assertAlmostEqual(off[3], 7.0)
        self.assertAlmostEqual(off[2], 0.0)

    def test_card_numbers(self):
        o = C.audit(self.run_folder())
        self.assertFalse(o["raw"])
        self.assertEqual(o["bot_deaths"], 3)
        self.assertEqual(o["bot_deaths_by_killer"].get("bots still"), 2)
        self.assertEqual(o["bot_deaths_by_killer"].get("bots moving"), 1)
        self.assertEqual(o["streaks"]["count"], 1)
        self.assertEqual(o["streaks"]["mean"], 2.0)
        self.assertEqual(o["clear_s"]["cleared"], 1)
        self.assertAlmostEqual(o["clear_s"]["median"], 15.0)
        self.assertEqual(o["answer"], {"lies_in_wait": 1, "frag_at": 1, "camper_marked": 3, "camper_nades": 1})
        self.assertEqual(len(C.lines(o)), 3)

    def test_no_raw_player_kills_are_unknown(self):
        root = self.run_folder()
        with open(os.path.join(root, 'bot-05.notes.jsonl'), 'a') as f:
            f.write(json.dumps({"t": 120.0, "ev": "note", "text": "killed by 4"}) + "\n")
        o = C.audit(root)
        self.assertEqual(o["bot_deaths_by_killer"].get("human unknown"), 1)
        self.assertEqual(o["still_deaths_per_alive_min"]["human"], 0.0)


if __name__ == '__main__':
    unittest.main()

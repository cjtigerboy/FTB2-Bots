"""FTB286 (switch learned_cost): learned doubtful spots fade when later builds no longer show
them (rig/learn_cells.py recency by build) and rig/learn_refresh.py rewrites the files with a
report of what changed. The 2026-11-17 cloud runs span 15 builds: spots fixed since (the Market
Day awning, the Tripwire SEAL spawn) must not keep costing."""
import json
import os
import sys
import tempfile
import unittest

RIG = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'rig'))
sys.path.insert(0, RIG)
import learn_cells as L  # noqa: E402
import learn_refresh as LR  # noqa: E402

MAP = 'poppy-field'
SPOT = "45,45"


def run_dir(root, name, build, cells, notes=()):
    d = os.path.join(root, name)
    os.makedirs(d)
    with open(os.path.join(d, 'stats.json'), 'w') as f:
        json.dump({"map": MAP, "cell_m": 2.0, "cells": cells}, f)
    with open(os.path.join(d, 'bot-01.notes.jsonl'), 'w') as f:
        for t in notes:
            f.write(json.dumps({"t": 1.0, "ev": "note", "text": t}) + "\n")
    if build:
        with open(os.path.join(d, 'card.md'), 'w') as f:
            f.write("### Quick audit %s\n- run %s, commit %s +FTB135 (7 v 7 bots), x DEM\n" % (name, name, build))
    return d


def stuck(s):
    return {SPOT: [10, s, 0.0, 0], "10,10": [5, 0.0, 0.0, 0]}


class RecencyTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.n = 0

    def runs(self, plan):
        """plan: [(build, stuck seconds at SPOT or None for not visited)], oldest first."""
        out = []
        for build, s in plan:
            self.n += 1
            cells = stuck(s) if s is not None else {"10,10": [5, 0.0, 0.0, 0]}
            out.append(run_dir(self.root, 'run-20261117-%06d' % (100000 + self.n * 100), build, cells))
        return out

    def test_fixed_spot_drops_after_clean_newer_runs(self):
        rs = self.runs([('aaaaaaa', 8.0), ('aaaaaaa', 8.0), ('bbbbbbb', 7.0), ('ccccccc', 0.0), ('ccccccc', 0.0)])
        out = L.learn(rs, detail=True)[MAP]
        self.assertNotIn(SPOT, out["weights"])
        self.assertEqual(out["detail"][(45, 45)]["why"], "fixed")

    def test_one_clean_newer_run_is_not_enough(self):
        rs = self.runs([('aaaaaaa', 8.0), ('bbbbbbb', 7.0), ('ccccccc', 0.0)])
        self.assertIn(SPOT, L.learn(rs)[MAP]["weights"])

    def test_still_bad_on_the_newest_build_stays(self):
        rs = self.runs([('aaaaaaa', 8.0), ('bbbbbbb', 0.0), ('ccccccc', 0.0), ('ddddddd', 6.0)])
        self.assertIn(SPOT, L.learn(rs)[MAP]["weights"], 'bad again on the newest build')

    def test_old_spot_bots_no_longer_visit_fades(self):
        plan = [('aaaaaaa', 8.0), ('aaaaaaa', 8.0)] + [(b * 7, None) for b in 'bcdefgh']
        out = L.learn(self.runs(plan), detail=True)[MAP]
        self.assertNotIn(SPOT, out["weights"])
        self.assertEqual(out["detail"][(45, 45)]["why"], "faded")

    def test_spot_bad_on_the_last_build_does_not_fade(self):
        plan = [('aaaaaaa', 8.0)] + [(b * 7, None) for b in 'bcdefgh'] + [('iiiiiii', 8.0), ('jjjjjjj', None)]
        self.assertIn(SPOT, L.learn(self.runs(plan))[MAP]["weights"], 'bad one build ago')

    def test_recent_old_spot_keeps_lower_weight(self):
        plan = [('aaaaaaa', 8.0)] * 4 + [('bbbbbbb', None), ('ccccccc', None)]
        w = L.learn(self.runs(plan))[MAP]["weights"][SPOT]
        self.assertLess(w, 1.3, 'four bad runs two builds back weigh less than four now')
        self.assertGreaterEqual(w, L.BASE_W)

    def test_build_order_is_first_run_not_rerun(self):
        # an A/B re-run of the old build after the new one must not make the old build newest
        rs = self.runs([('aaaaaaa', 8.0), ('aaaaaaa', 8.0), ('bbbbbbb', 0.0), ('bbbbbbb', 0.0), ('aaaaaaa', 8.0)])
        out = L.learn(rs, detail=True)[MAP]
        self.assertEqual(out["detail"][(45, 45)]["last_bad"], 1)
        self.assertNotIn(SPOT, out["weights"])

    def test_long_stall_on_the_newest_build_counts_once(self):
        # 6e26445 Tripwire pocket: one run, 27 resets in two cells, never in the file before
        rs = self.runs([('aaaaaaa', 0.0), ('aaaaaaa', 0.0), ('bbbbbbb', 0.0), ('ccccccc', 25.0)])
        self.assertIn(SPOT, L.learn(rs)[MAP]["weights"])

    def test_many_resets_in_one_run_are_a_long_stall(self):
        rs = self.runs([('aaaaaaa', 0.0), ('aaaaaaa', 0.0)])
        resets = ["watchdog 4 after 1.5 s at (905, 8, 905) goal (1, 1): brain reset"] * L.LONG_EVENTS
        rs.append(run_dir(self.root, 'run-20261117-235900', 'bbbbbbb', stuck(0.0), resets))
        self.assertIn(SPOT, L.learn(rs)[MAP]["weights"])
        rs = self.runs([('aaaaaaa', 0.0), ('aaaaaaa', 0.0)])
        rs.append(run_dir(self.root, 'run-20261117-235901', 'bbbbbbb', stuck(0.0), resets[:1]))
        self.assertNotIn(SPOT, L.learn(rs)[MAP]["weights"], 'one reset in one run is not a spot')

    def test_long_stall_on_the_newest_build_is_never_dropped(self):
        rs = self.runs([('aaaaaaa', 0.0)] * 30 + [('bbbbbbb', 30.0)])
        out = L.learn(rs, detail=True)[MAP]
        self.assertIn(SPOT, out["weights"], 'busy cell, but a long stall now')
        self.assertIsNone(out["detail"][(45, 45)]["why"])

    def test_long_stall_several_builds_back_follows_the_usual_rules(self):
        rs = self.runs([('aaaaaaa', 30.0)] + [(b * 7, 0.0) for b in 'bcd'])
        self.assertNotIn(SPOT, L.learn(rs)[MAP]["weights"])

    def test_build_order_comes_from_all_maps(self):
        # an old build carded on another map first, then A/B re-run here after the new one
        early = run_dir(self.root, 'run-20261117-000001', 'aaaaaaa', {})
        with open(os.path.join(early, 'stats.json'), 'w') as f:
            json.dump({"map": "dam", "cell_m": 2.0, "cells": {"1,1": [3, 0.0, 0.0, 0]}}, f)
        rs = self.runs([('bbbbbbb', 8.0), ('bbbbbbb', 8.0), ('aaaaaaa', 0.0), ('aaaaaaa', 0.0), ('aaaaaaa', 0.0)])
        out = L.learn([early] + rs, detail=True)[MAP]
        self.assertEqual(out["detail"][(45, 45)]["last_bad"], 0, 'bbbbbbb is the newest build')
        self.assertIn(SPOT, out["weights"], 'clean runs of an older build do not clear it')

    def test_runs_without_cards_count_as_newest(self):
        rs = self.runs([(None, 8.0), (None, 7.0), (None, 6.0)])
        self.assertEqual(L.learn(rs)[MAP]["weights"].get(SPOT), 1.2)

    def test_files_keep_the_runner_format(self):
        rs = self.runs([('aaaaaaa', 8.0), ('aaaaaaa', 8.0)])
        d = tempfile.mkdtemp()
        L.write(d, L.learn(rs, detail=True))
        with open(os.path.join(d, MAP + '.json')) as f:
            data = json.load(f)
        self.assertEqual(sorted(data), ["cell_u", "runs", "weights"])
        self.assertEqual(data["weights"], {SPOT: 1.1})


class SessionTests(unittest.TestCase):
    """FTB324: the player's own sessions (manager session-*/run-* folders, no card.md) feed the
    learning too: their build is the package's "bots from X" line in session.log."""

    def session(self, root, name, build, runs):
        d = os.path.join(root, name)
        os.makedirs(d)
        with open(os.path.join(d, 'session.log'), 'w') as f:
            f.write("2026-11-17 14:03:17 build: 2026-11-17 10:00:26, bots from %s, batch %s\n" % (build, build))
            f.write("2026-11-17 14:03:54 bots: manager: 15 bots wanted\n")
        return [run_dir(d, r, None, cells) for r, cells in runs]

    def test_build_from_session_log(self):
        root = tempfile.mkdtemp()
        r = self.session(root, 'session-20261117-140317', 'e5fb9b2', [('run-20261117-140354', stuck(8.0))])
        self.assertEqual(L.run_build(r[0]), 'e5fb9b2')

    def test_named_package_build_line(self):
        root = tempfile.mkdtemp()
        d = os.path.join(root, 'session-20261117-223159')
        os.makedirs(d)
        with open(os.path.join(d, 'session.log'), 'w') as f:
            f.write("2026-11-17 22:31:59 FTB2 Bots B1, built 2026-11-17 22:30:36, bots from a3ce716, batch B1\n")
        self.assertEqual(L.run_build(run_dir(d, 'run-20261117-223223', None, stuck(8.0))), 'a3ce716')

    def test_card_wins_over_session_log(self):
        root = tempfile.mkdtemp()
        d = os.path.join(root, 'session-1')
        os.makedirs(d)
        with open(os.path.join(d, 'session.log'), 'w') as f:
            f.write("x build: y, bots from aaaaaaa, batch aaaaaaa\n")
        r = run_dir(d, 'run-20261117-100000', 'bbbbbbb', stuck(8.0))
        self.assertEqual(L.run_build(r), 'bbbbbbb')

    def test_no_card_no_log_is_no_build(self):
        root = tempfile.mkdtemp()
        self.assertIsNone(L.run_build(run_dir(root, 'run-20261117-100000', None, stuck(8.0))))

    def test_sessions_root_is_walked_and_counts_one_run_one_vote(self):
        root = tempfile.mkdtemp()
        sess = os.path.join(root, 'sessions')
        self.session(sess, 'session-20261117-140317', 'bbbbbbb', [('run-20261117-140354', stuck(8.0))])
        rigs = os.path.join(root, 'runs')
        os.makedirs(rigs)
        run_dir(rigs, 'run-20261117-090000', 'aaaaaaa', stuck(7.0))
        runs = LR.run_dirs([rigs, sess])
        self.assertEqual(len(runs), 2)
        out = L.learn(runs, detail=True)[MAP]
        self.assertEqual(out["runs"], 2)
        self.assertEqual(out["weights"].get(SPOT), 1.1, 'one rig run and one session: a repeat')

    def test_long_stall_in_a_session_counts_alone(self):
        root = tempfile.mkdtemp()
        runs = self.session(root, 'session-20261117-140317', 'aaaaaaa', [('run-20261117-140354', stuck(30.0))])
        self.assertIn(SPOT, L.learn(runs)[MAP]["weights"])


class MapRoundTests(unittest.TestCase):
    """FTB325: a two-game room (Rockslide then Rift) wrote Rift's fail-safe notes under
    Rockslide's stats: 8 false Rockslide cells, all Rift positions."""

    def make_run(self, root, name, notes):
        d = os.path.join(root, name)
        os.makedirs(d)
        with open(os.path.join(d, 'stats.json'), 'w') as f:
            json.dump({"map": MAP, "cell_m": 2.0, "cells": stuck(30.0)}, f)
        with open(os.path.join(d, 'bot-01.notes.jsonl'), 'w') as f:
            for t in notes:
                f.write(json.dumps({"t": 1.0, "ev": "note", "text": t}) + "\n")
        return d

    def test_notes_go_to_the_map_they_were_played_on(self):
        root = tempfile.mkdtemp()
        reset = "watchdog 4 after 1.5 s at (2287, -44, 2920) goal (1, 1): brain reset"
        d = self.make_run(root, 'run-20261118-065223', [
            "map: Silent Canyon Demolition (mission 101, poppy-field DEM) (lobby rotation)",
            "map: Silent Canyon Demolition (mission 101, poppy-field DEM) -> Rift Demolition (mission 211, chile-neighborhood DEM)",
            "map: loaded Rift Demolition (mission 211, chile-neighborhood DEM) (GameState rotation index)"] + [reset] * 4)
        got = {m: (bad, long_) for m, bad, seen, long_ in L.run_maps(d)}
        self.assertEqual(sorted(got), ['chile-neighborhood', MAP])
        self.assertIn((114, 146), got['chile-neighborhood'][1])
        self.assertNotIn((114, 146), got[MAP][0])
        self.assertEqual(got[MAP][0], set(), 'stats.json mixes the games: not used')

    def test_lobby_notes_are_left_out(self):
        root = tempfile.mkdtemp()
        reset = "watchdog 4 after 1.5 s at (2287, -44, 2920) goal (1, 1): brain reset"
        d = self.make_run(root, 'run-20261118-065224', [
            reset, "game phase 3 -> 4 (round over)", "game phase 6 -> 7", "game phase 7 -> 1 (lobby)",
            reset, reset, reset])
        bad = dict((m, (b, l)) for m, b, s, l in L.run_maps(d))[MAP]
        self.assertIn((114, 146), bad[0])
        self.assertNotIn((114, 146), bad[1], 'one note in a round; three in the lobby do not count')
        d = self.make_run(root, 'run-20261118-065225', [
            "game phase 3 -> 4 (round over)", reset, "game phase 7 -> 1 (lobby)", reset,
            "round reset: respawned at (1, 2, 3)", reset, reset])
        bad = dict((m, (b, l)) for m, b, s, l in L.run_maps(d))[MAP]
        self.assertIn((114, 146), bad[1], 'between rounds and after the next round start they count')

    def test_an_assumed_map_is_not_a_map_change(self):
        root = tempfile.mkdtemp()
        d = self.make_run(root, 'run-20261117-223605', [
            "map: nothing announced yet, assuming Silent Canyon Demolition (mission 101, chile-neighborhood DEM)",
            "map: Surge Demolition (mission 61, %s DEM) (lobby rotation)" % MAP])
        rows = L.run_maps(d)
        self.assertEqual([r[0] for r in rows], [MAP])
        self.assertIn((45, 45), rows[0][3], 'one map: stats.json cells count')


class RefreshTests(unittest.TestCase):
    def test_report_names_added_dropped_changed(self):
        root = tempfile.mkdtemp()
        data = tempfile.mkdtemp()
        with open(os.path.join(data, MAP + '.json'), 'w') as f:
            json.dump({"cell_u": 20.0, "runs": 3, "weights": {"10,10": 1.2, "30,30": 1.1, SPOT: 1.1}}, f)
        with open(os.path.join(data, 'dam.json'), 'w') as f:
            json.dump({"cell_u": 20.0, "runs": 3, "weights": {"1,1": 1.1}}, f)
        for i in range(3):
            run_dir(root, 'run-20261117-10%04d' % i, 'aaaaaaa',
                    {SPOT: [10, 8.0, 0.0, 0], "10,10": [5, 6.0, 0.0, 0], "30,30": [5, 0.0, 0.0, 0]})
        rep = os.path.join(root, 'report.md')
        LR.main([root, '--data', data, '--report', rep, '--quiet'])
        with open(rep) as f:
            text = f.read()
        self.assertIn("dropped (610, 610) was x1.1: not bad in any run", text)
        self.assertIn("changed (910, 910) x1.1 -> x1.2", text)
        with open(os.path.join(data, MAP + '.json')) as f:
            self.assertEqual(json.load(f)["weights"], {"10,10": 1.2, SPOT: 1.2})
        with open(os.path.join(data, 'dam.json')) as f:
            self.assertEqual(json.load(f)["weights"], {"1,1": 1.1}, 'a map with no runs keeps its file')

    def test_dry_run_writes_nothing(self):
        root = tempfile.mkdtemp()
        data = tempfile.mkdtemp()
        for i in range(2):
            run_dir(root, 'run-20261117-10%04d' % i, 'aaaaaaa', stuck(8.0))
        LR.main([root, '--data', data, '--dry', '--quiet'])
        self.assertEqual(os.listdir(data), [])


if __name__ == '__main__':
    unittest.main()

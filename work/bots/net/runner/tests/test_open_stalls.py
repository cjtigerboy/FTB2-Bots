"""FTB217 guard: the market stalls on Market Day are posts and a roof, not a box (switch open_stalls).

Each stall in the centre square stands inside a plain collision box 9.6 m tall. A player shoots
between the posts; the box stops bodies only.
* eyes and bullets pass between the posts, over the counter and under the roof;
* a post, the counter and the roof still block;
* body tests (visible, first_hit) still meet the box;
* switch off: the box blocks sight as before;
* the last look before a Hit follows the same rule.
"""
import json
import os
import types
import unittest

from runner import bot_runner as R
from runner import sight
from brain import switches

MAP = "morocco-market"
# the stall at x 828.5..863.5, z 674.4..694.4: floor 5, counter to 14, posts 2 wide at the corners, roof 28..35
MIDDLE = ((846.0, 21.0, 660.0), (846.0, 21.0, 708.0))
POST = ((829.5, 21.0, 660.0), (829.5, 21.0, 708.0))
ROOF = ((846.0, 31.0, 660.0), (846.0, 31.0, 708.0))
COUNTER = ((846.0, 8.0, 660.0), (846.0, 8.0, 708.0))
LONG_WAY = ((815.0, 21.0, 684.0), (875.0, 21.0, 684.0))


def mesh(on):
    switches._values = dict(switches.DEFAULTS, open_stalls=on)
    sight._meshes.pop(MAP, None)
    return sight.load_mesh(MAP)


class OpenStallTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None
        sight._meshes.pop(MAP, None)
        sight.load_mesh(MAP)                 # the shared mesh goes back to the default rule

    def test_between_the_posts_is_open(self):
        m = mesh(True)
        self.assertGreater(m.opened, 100)
        self.assertTrue(m.sight(*MIDDLE))
        self.assertTrue(m.sight(*LONG_WAY))

    def test_post_counter_and_roof_still_block(self):
        m = mesh(True)
        for line in (POST, ROOF, COUNTER):
            self.assertFalse(m.sight(*line))

    def test_bodies_still_meet_the_box(self):
        m = mesh(True)
        self.assertFalse(m.visible(*MIDDLE))
        self.assertIsNotNone(m.first_hit(*MIDDLE))

    def test_switch_off_is_the_rule_before(self):
        m = mesh(False)
        self.assertEqual(m.opened, 0)
        self.assertFalse(m.sight(*MIDDLE))

    def test_the_brain_side_line_follows(self):
        v = lambda p: types.SimpleNamespace(x=p[0] / 10, y=p[2] / 10, z=p[1] / 10)
        for on in (True, False):
            w = sight.RelaxedSight(types.SimpleNamespace(), None)
            w.mesh = mesh(on)
            self.assertEqual(w.line_of_sight(v(MIDDLE[0]), v(MIDDLE[1])), on)

    def test_the_last_look_before_a_hit_follows(self):
        for on, want in ((True, None), (False, "line")):
            b = types.SimpleNamespace(world=types.SimpleNamespace(mesh=mesh(on)))
            # shooter's eye south of the stall, his head and chest north of it
            b.claim_eyes = lambda r: (MIDDLE[0], MIDDLE[0], (846.0, 5.0, 708.0), 16.0, 11.2)
            self.assertEqual(R.HuntBot.claim_refused(b, None), want)

    def test_the_card_tool_gets_the_same_rule_without_the_runner(self):
        # FTB217b: rig\quick_audit.py loads the mesh from work\bots\net with no brain on its path; the
        # first Market Day card counted 84 of 286 Hits between the posts as blocked
        import subprocess
        import sys
        net = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(sight.__file__)), ".."))
        code = "from runner.sight import load_mesh; print(load_mesh('%s').opened)" % MAP
        out = subprocess.run([sys.executable, "-c", code], cwd=net, capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "170", out.stderr)

    def test_the_data_names_no_person_and_only_plain_boxes(self):
        here = os.path.dirname(os.path.abspath(sight.__file__))
        path = os.path.normpath(os.path.join(here, "..", "..", "..", "nav", "los", "open.json"))
        with open(path) as f:
            text = f.read()
        for needle in ("C:\\Users", "/Users/", "/home/"):
            self.assertNotIn(needle, text)
        doc = json.loads(text)
        m = mesh(True)
        self.assertEqual(sorted(doc["maps"]), [MAP])
        self.assertEqual(m.opened, 170)
        for k in range(len(m.mat)):
            if m.sight_skip[k] and not m.see_through[k]:
                self.assertEqual((m.mat[k] >> 8) & 0xFF, 0x08)


if __name__ == "__main__":
    unittest.main()

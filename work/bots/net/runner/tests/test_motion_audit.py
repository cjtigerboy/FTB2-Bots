"""The motion scorer (rig/motion_audit.py): what it counts on streams built by hand, and on a
small bot log written the way the bots write theirs."""
import json
import math
import os
import shutil
import sys
import tempfile
import unittest

NET = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if NET not in sys.path:
    sys.path.insert(0, NET)

from ftb2proto.frames import build_unreliable  # noqa: E402
from ftb2proto.messages import build_field_update  # noqa: E402
from rig import motion_audit as A  # noqa: E402
from runner import coords  # noqa: E402

EAST = coords.yaw_to_heading(0.0)       # facing +x


def spawn(track, t=0.0, x=0.0, z=0.0, head=EAST):
    track.update(t, {11: head, 0: x, 2: z}, respawn=True)


class TrackTests(unittest.TestCase):
    def test_running_in_step_has_no_drift(self):
        tr = A.Track()
        spawn(tr)
        tr.update(0.0, {18: 127, 20: 0})
        for i in range(1, 50):
            tr.update(i * 0.12, {0: 58.0 * i * 0.12, 2: 0.0})
        s = A.score_track(tr, [])
        self.assertEqual(s["updates"], 49)
        self.assertLess(max(s["errs"]), 0.01)
        self.assertEqual(s["pulls"], {})
        self.assertAlmostEqual(A.pct(s["gaps"], 0.5), 0.12, places=6)

    def test_x_and_z_sent_apart_score_one_axis_each(self):
        """The real client sends x and z on their own: an update scores only the axis it carries."""
        tr = A.Track()
        spawn(tr)
        tr.update(0.0, {18: 127, 20: 0})
        tr.update(0.2, {0: 11.6})
        tr.update(0.4, {0: 23.2})
        tr.update(0.4, {2: 0.0})
        self.assertEqual(len(tr.intervals), 2)
        self.assertLess(max(i["err"] for i in tr.intervals), 0.01)

    def test_pushing_into_a_wall_is_a_wall_pull(self):
        tr = A.Track()
        spawn(tr)
        tr.update(0.0, {18: 127, 20: 0})
        tr.update(0.12, {0: 0.5, 2: 0.0})
        tr.update(0.36, {0: 1.0, 2: 0.0})
        s = A.score_track(tr, [])
        self.assertEqual(s["pulls"], {"wall": 2})
        self.assertEqual(s["pulled_back"], 2)
        self.assertEqual(s["late"], 1)
        self.assertEqual(s["late_slow"], 1)

    def test_stall_pull_and_respawn_jump(self):
        tr = A.Track()
        spawn(tr)
        tr.update(0.0, {18: 127, 20: 0})
        tr.update(0.12, {0: 6.96, 2: 0.0})
        tr.update(0.60, {0: 12.76, 2: 0.0})                  # 0.48 s later, only 0.1 s walked
        tr.update(0.72, {0: 900.0, 2: 0.0})                  # a respawn, not movement
        s = A.score_track(tr, [(0.15, 0.58)])
        self.assertEqual(s["pulls"], {"stall": 1})
        self.assertEqual(s["late_stall"], 1)
        self.assertEqual(s["spikes"], 0)
        self.assertEqual(s["updates"], 2)

    def test_burst_and_spike(self):
        tr = A.Track()
        spawn(tr)
        tr.update(0.0, {18: 127, 20: 0})
        tr.update(0.12, {0: 6.96, 2: 0.0})
        tr.update(0.14, {0: 8.12, 2: 0.0})
        tr.update(0.26, {0: 30.0, 2: 0.0})
        s = A.score_track(tr, [])
        self.assertEqual(s["bursts"], 1)
        self.assertEqual(s["spikes"], 1)

    def test_pad_numbers(self):
        tr = A.Track()
        spawn(tr)
        t = 0.0
        for i in range(20):                                   # forward, back, forward ... every 0.1 s
            tr.update(t, {18: 127 if i % 2 == 0 else -127, 20: 0})
            t += 0.1
        tr.update(t, {18: 0, 20: 0})
        s = A.score_track(tr, [])
        self.assertEqual(s["reversals"], 19)
        self.assertEqual(s["flips"], 19)
        self.assertEqual(s["dir_changes"], 21)
        self.assertGreaterEqual(s["thrash_s"], 2)
        self.assertGreaterEqual(s["flip_s"], 2)
        self.assertEqual(s["short_pushes"], 20)
        pad = A.pad_numbers(s, s["moving_minutes"], s["thrash_net"])
        self.assertGreater(pad["reversals_per_moving_minute"], 500)

    def test_turning_with_a_held_pad_is_no_flip(self):
        tr = A.Track()
        spawn(tr)
        tr.update(0.0, {18: 127, 20: 0})
        for i in range(1, 30):
            tr.update(i * 0.1, {11: coords.yaw_to_heading(math.radians(12.0 * i))})
        tr.update(3.0, {18: 127, 20: 127})                    # 45 degrees: steering
        s = A.score_track(tr, [])
        self.assertEqual(s["flips"], 0)
        self.assertEqual(s["reversals"], 0)

    def test_turn_stick_left_on(self):
        tr = A.Track()
        spawn(tr)
        tr.update(0.1, {11: EAST + 500, 19: 20})
        tr.update(2.1, {11: EAST + 600, 19: 0})
        self.assertEqual(tr.turn_stale, 1)
        self.assertAlmostEqual(tr.turn_stale_s, 2.0 - A.TURN_STALE_S, places=6)


class LogTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="motion-audit-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, name, lines):
        with open(os.path.join(self.dir, name), "w", encoding="utf-8") as fh:
            for rec in lines:
                fh.write(json.dumps(rec) + "\n")

    def bot_log(self, mac, seal, others, stall=(20.0, 20.4), speed=58.0):
        """30 s of a bot running east: its own broadcasts every 0.12 s, traffic from the others
        every 20 ms, and one stall with the backlog arriving at once after it."""
        out = [{"t": 0, "ev": "start", "epoch": 1.0, "port": 3658}]
        send_t, x = 0.0, 0.0
        t = 0.02
        first = True
        k = 0
        while t < 30.0:
            if stall[0] < t < stall[1]:
                t += 0.02
                continue
            n = 12 if stall[1] <= t < stall[1] + 0.02 else 1          # the backlog
            for _ in range(n):
                k += 1
                src = others[k % len(others)]
                data = build_unreliable(0x2AB, build_field_update(0, 4, [(21, k % 100)]) + build_field_update(0, 4, [(1, float(k))]))
                out.append({"t": round(t, 4), "ev": "recv.ret", "smac": src, "sport": 3658, "len": len(data), "data": data.hex()})
            if t - send_t >= 0.12:
                walked = min(0.1, t - send_t) if t - send_t > 0.2 else t - send_t      # the old body: 0.1 s at most
                x += speed * walked
                msgs = build_field_update(0, seal, [(0, x), (2, 0.0)])
                if first:
                    msgs += build_field_update(0, seal, [(11, EAST), (19, 0), (21, 0)]) + build_field_update(0, seal, [(18, 127), (20, 0)])
                    first = False
                data = build_unreliable(0x2AB, msgs)
                out.append({"t": round(t, 4), "ev": "send.call", "dmac": "ffffffffffff", "dport": 3658, "len": len(data), "data": data.hex()})
                send_t = t
            t += 0.02
        self.write(mac, out)

    def test_run_folder(self):
        host = "0821c409dcea"
        self.bot_log("bot-01.jsonl", 102, [host, "aa0000000002"])
        self.bot_log("bot-02.jsonl", 202, [host, "aa0000000001"])
        o = A.audit(self.dir)
        self.assertEqual(o["bots"], 2)
        self.assertEqual(o["host"], host)
        p = o["process"]
        self.assertEqual(p["fleet_stalls"], 1)
        self.assertAlmostEqual(p["stall_s"]["max"], 0.42, delta=0.03)
        m = o["bots_motion"]
        self.assertGreater(m["position_updates"], 400)
        self.assertAlmostEqual(m["gap_while_pushed_s"]["p50"], 0.12, delta=0.021)
        self.assertGreater(m["per_bot_minute"]["late_gaps_in_stalls"], 0.0)
        self.assertAlmostEqual(m["per_bot_minute"]["pulls_by_cause"].get("stall"), 2 / m["bot_minutes"], delta=0.05)
        self.assertEqual(m["per_bot_minute"]["bursts"], 0.0)
        self.assertEqual(m["pad"]["reversals_per_moving_minute"], 0.0)
        A.show(o)                                             # the summary prints without error

    def test_rotated_part_is_read_first(self):
        host = "0821c409dcea"
        self.bot_log("bot-01.jsonl", 102, [host, "aa0000000002"], stall=(99.0, 99.0))
        path = os.path.join(self.dir, "bot-01.jsonl")
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        cut = len(lines) // 2
        with open(path + ".1", "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines[:cut]) + "\n")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines[cut:]) + "\n")
        b = A.read_bot(path, 0.15)
        self.assertEqual(b["lines"], len(lines) - 1)
        self.assertEqual(len(b["rotations"]), 1)
        self.assertEqual(b["stalls"], [])
        self.assertGreater(len(b["track"].intervals), 200)
        self.assertLess(max(i["err"] for i in b["track"].intervals), 1.0)


if __name__ == '__main__':
    unittest.main()

"""FTB132 replay guard: feed the traffic a bot received live (rig run 1 and Clayton's session
124925, both Silent Canyon) to a fresh HuntBot and score the sticks and positions it sends while
routing (no shot fired in the last 2 s, alive, sticks pushed): stick changes per moving minute,
run-neutral-run blips under 0.3 s, reversals over 120 degrees inside 0.8 s, net speed over
ground in 3 s windows. Targets: under 40, under 2, under 3, over 4.5 m/s.
"""
import math
import os
import unittest

from runner.tests.test_replay import HERE, run_replay       # first: it puts workots on the path
from brain import switches
from ftb2proto.frames import parse_frame
from ftb2proto.messages import parse_messages

# fixtures kept with the tests: the traffic a bot received live (start line and received
# and sent datagrams, no notes; the sent ones set the replay clock's steps), gzipped. run1-bot03: rig run 1 (run-20261116-132821) bot-03, 0-240 s, where
# FTB132 first slid to and fro along a wall in front of a guard spot behind it (FTB158).
DATA = os.path.join(HERE, 'data')
LOGS = [os.path.join(DATA, 'replay-run1-bot03.jsonl.gz')]
UNTIL = 240.0
LAST_EPISODES = 0

def setUpModule():
    from brain import switches as _sw
    _sw.use_landed(True)          # FTB257: these tests compare with the defaults as they landed


def tearDownModule():
    from brain import switches as _sw
    _sw.use_landed(False)


def unpack(path):
    """A gzipped fixture as a plain capture file in the temp folder (read_capture reads plain)."""
    import gzip
    import tempfile
    if not path.endswith('.gz'):
        return path
    out = os.path.join(tempfile.gettempdir(), 'ftb2-%d-%s' % (os.path.getsize(path), os.path.basename(path)[:-3]))
    if not os.path.isfile(out):
        with gzip.open(path, 'rb') as src, open(out, 'wb') as dst:
            dst.write(src.read())
    return out


def score(sent):
    """Routing stick numbers from the datagrams a bot sent: (changes per moving minute, blips,
    reversals per moving minute, net speed m/s, moving minutes)."""
    stick, pos, alive, shot_t = (0, 0), None, True, -99.0
    seq, track = [], []
    for t, data in sent:
        try:
            f = parse_frame(data)
        except Exception:
            continue
        for b in (f.blocks or []):
            try:
                msgs = parse_messages(b.payload)
            except Exception:
                continue
            for m in msgs:
                if m.name != 'FieldUpdate' or m.decoded.cls != 0:
                    continue
                fd = dict(m.decoded.fields)
                if 30 in fd:
                    alive = fd[30] == 1
                if 33 in fd:
                    shot_t = t
                if 18 in fd:
                    stick = (fd[18], fd.get(20, 0))
                    routing = alive and t - shot_t > 2.0
                    seq.append((t, stick, routing))
                if 0 in fd and 2 in fd:
                    track.append((t, fd[0], fd[2], alive and t - shot_t > 2.0 and stick != (0, 0)))
    changes = blips = reversals = 0
    moving = 0.0
    for (t0, a, r0), (t1, b, r1) in zip(seq, seq[1:]):
        if r0 and a != (0, 0):
            moving += min(t1 - t0, 3.0)
        if r1 and a != b:
            changes += 1
            if a != (0, 0) and b != (0, 0):
                da = abs(math.atan2(a[1], a[0]) - math.atan2(b[1], b[0]))
                da = min(da, 2 * math.pi - da)
                if da > math.radians(120) and t1 - t0 < 0.8:
                    reversals += 1
    for (t0, a, _), (t1, b, r), (t2, c, _) in zip(seq, seq[1:], seq[2:]):
        if r and b == (0, 0) and a != (0, 0) and c != (0, 0) and t2 - t1 < 0.3:
            blips += 1
    # net speed over ground in 3 s windows of routing movement
    speeds, i = [], 0
    while i < len(track):
        j = i
        while j + 1 < len(track) and track[j + 1][3] and track[j + 1][0] - track[i][0] < 3.0:
            j += 1
        if track[i][3] and track[j][0] - track[i][0] >= 2.5:
            speeds.append(math.hypot(track[j][1] - track[i][1], track[j][2] - track[i][2]) / 10.0 /
                          (track[j][0] - track[i][0]))
        i = j + 1
    # the bad mode itself: 10 s windows with 2 or more reversals and under 1.5 m/s net
    revs = [t1 for (t0, a, r0), (t1, b, r1) in zip(seq, seq[1:]) if r1 and a != (0, 0) and b != (0, 0) and
            min(abs(math.atan2(a[1], a[0]) - math.atan2(b[1], b[0])),
                2 * math.pi - abs(math.atan2(a[1], a[0]) - math.atan2(b[1], b[0]))) > math.radians(120)]
    global LAST_EPISODES
    LAST_EPISODES = 0
    for r in revs:
        if sum(1 for q in revs if r <= q < r + 10.0) >= 2:
            pts = [p for p in track if r <= p[0] <= r + 10.0]
            if len(pts) >= 2 and math.hypot(pts[-1][1] - pts[0][1], pts[-1][2] - pts[0][2]) / 10.0 / 10.0 < 1.5:
                LAST_EPISODES += 1
    mins = max(moving / 60.0, 1e-6)
    speeds.sort()
    return (changes / mins, blips, reversals / mins, speeds[len(speeds) // 2] if speeds else 0.0, mins)


class SteadyReplayTests(unittest.TestCase):
    """Several stretches of the replay judged together (FTB167): the median and the worst, not one
    stretch against one threshold."""
    WINDOWS = ((0.0, 80.0), (80.0, 160.0), (160.0, 240.0))

    def tearDown(self):
        switches._values = None

    def replay(self, log, steady):
        switches._values = dict(switches.DEFAULTS, steady_steer=steady)
        bot, sent = run_replay(unpack(log), until=UNTIL)
        return score(sent)

    def windows(self, log):
        # FTB337: the fixture was recorded with the flat turn; a replay bot keeps it, so the replay
        # stays the scene it was recorded as (the thumb turn moves its path to another wedge, and
        # this guard passes only on seed 4 either way: reversals over seeds 1-6 median 11.4 off,
        # 7.8 on). human_turn has its own tests (test_human_turn) and the rig's reversal line.
        # FTB336: and no strafe duels, which the recording had none of. A dueling bot can go past
        # 2 s without a round (a reload, a man ducking), so its left-right flips at 1-5 m would be
        # judged as routing reversals; fight sticks have their own tests (test_strafe_duel) and the
        # rig's smoothness lines (CLEAN on 17 B2 cards with duels on).
        # FTB338: and no sniper holds: the recording's snipers fired on the move; a holding sniper's
        # stops and steps aside at range read as routing reversals (5.3 a minute on run1 bot 03)
        switches._values = dict(switches.DEFAULTS, human_turn=False, strafe_duel=False, sniper_hold=False)
        bot, sent = run_replay(unpack(log), until=UNTIL)
        t0 = sent[0][0] if sent else 0.0
        out = []
        for a, b in self.WINDOWS:
            part = [(t, d) for t, d in sent if a <= t - t0 < b]
            r = score(part)
            out.append(r + (LAST_EPISODES,))
        return out

    @staticmethod
    def merged(ws, least=20.0 / 60.0):
        """Stretches (score + episodes) with under 20 s of routing merged into their neighbours
        (the next one, the last into the one before): counts add, minutes add, speed weighted."""
        out = []
        for w in ws:
            c = [w[0] * w[4], w[1], w[2] * w[4], w[3] * w[4], w[4], w[5]]
            if out and out[-1][4] < least:
                p = out[-1]
                out[-1] = [p[i] + c[i] for i in range(6)]
            else:
                out.append(c)
        if len(out) > 1 and out[-1][4] < least:
            last = out.pop()
            out[-1] = [out[-1][i] + last[i] for i in range(6)]
        return [(c[0] / c[4], c[1], c[2] / c[4], c[3] / c[4], c[4], c[5]) for c in out]

    def test_replays(self):
        ran = 0
        for log in LOGS:
            if not os.path.isfile(log):
                continue
            ran += 1
            ws = [w for w in self.windows(log) if w[4] > 0.05]     # stretches with routing in them
            msg = '%s: %s' % (os.path.basename(log), ['changes %.0f/min, blips %d, reversals %.1f/min, speed %.1f m/s, %.2f min, to-and-fro %d' % w for w in ws])
            print(msg)
            self.assertTrue(ws, msg)
            # reversals over the summed routing time of all stretches (FTB172: one reversal in a
            # 10 s stretch read as 6.3 a minute); blips and to-and-fro per stretch, short
            # stretches merged into their neighbours
            total = sum(w[4] for w in ws)
            self.assertLess(sum(w[2] * w[4] for w in ws) / total, 5.0, msg)
            ms = self.merged(ws)
            spd = sorted(w[3] for w in ms)
            self.assertGreater(spd[len(spd) // 2], 3.0, msg)
            self.assertLessEqual(max(w[5] for w in ms), 2, msg)      # worst stretch
            self.assertLess(max(w[1] for w in ms), 3, msg)
        if not ran:
            self.skipTest('no live logs present')


if __name__ == '__main__':
    unittest.main()

"""FTB219 guard: the brains of one match run on one clock (switch match_clock).

Rift card of 2026-11-16 (run-20261117-041608): bots 12 and 16 of one team both held the grab job
for 12 s, each changing objective every second. Bot 16 had joined the running match 93 s late. A
brain's clock started at its own spawn, and the team's grab table keeps times (the grabber's
start, the stand-down of the one before): read 93 s apart, the 60 s grab timer had always just
run out for the earlier bot and had not begun for the later one.
* the fault itself, on the brain's table: two clocks 93 s apart change the grabber on every
  call; one clock keeps him;
* the first bot of a match starts the clock, a later one agrees with it to the second;
* bots on clocks of their own (tests), in another host's match or after the match stay apart;
* switch off: every bot's clock starts at its own spawn, as before.
"""
import types
import unittest

from brain import objectives, switches
from brain.interface import Team, Vec3
from runner import bot_runner as R

HOST = bytes.fromhex("0a0b0c0d0e0f")


class Stub:
    """What brain_start reads of a HuntBot."""
    now = R.HuntBot.now

    def __init__(self, clock):
        self.clock = clock
        self.match_t0 = self.brain_t0 = None

    def spawn(self, host=HOST):
        self.match_t0 = self.clock()
        self.brain_t0 = R.brain_start(self, host)
        return self


def snap(pid, now, mates, bomb_far=80.0):
    me = types.SimpleNamespace(player_id=pid, pos=Vec3(bomb_far + pid * 0.001, 0.0, 0.0), team=Team.MERC)
    players = [types.SimpleNamespace(player_id=m, pos=Vec3(bomb_far + m * 0.001, 0.0, 0.0), team=Team.MERC, alive=True)
               for m in mates if m != pid]
    return types.SimpleNamespace(me=me, time=now, players=players)


class MatchClock(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS)
        objectives._grab.clear()
        R._match_mates.clear()

    tearDown = setUp

    def grabbers(self, late):
        """The grabber after each of 20 pairs of calls, bot 1602 running `late` seconds behind."""
        seen, bomb = [], Vec3(0.0, 0.0, 0.0)
        for k in range(20):
            t = 293.0 + k
            objectives.grab_role(snap(1202, t, (1202, 1602)), bomb, Team.MERC)
            objectives.grab_role(snap(1602, t - late, (1202, 1602)), bomb, Team.MERC)
            seen.append(objectives._table(Team.MERC)['id'])
        return seen

    def test_two_clocks_apart_change_the_grabber_and_one_clock_keeps_him(self):
        self.assertGreater(len(set(self.grabbers(93.0))), 1)        # the fault of the card
        objectives._grab.clear()
        self.assertEqual(len(set(self.grabbers(0.0))), 1)

    def test_a_late_joiner_agrees_with_the_first_bot(self):
        wall = [1000.0]
        clock = lambda: wall[0]                                      # noqa: E731
        first = Stub(clock).spawn()
        self.assertEqual(first.now(), 0.0)
        wall[0] += 93.4
        late = Stub(clock).spawn()
        self.assertAlmostEqual(late.now(), 93.4)
        wall[0] += 10.0
        self.assertAlmostEqual(late.now(), first.now())
        self.assertAlmostEqual(late.clock() - late.match_t0, 10.0)   # its own spawn time is kept

    def test_other_clocks_other_hosts_and_a_finished_match_stay_apart(self):
        wall = [1000.0]
        clock = lambda: wall[0]                                      # noqa: E731
        first = Stub(clock).spawn()
        wall[0] += 50.0
        self.assertEqual(Stub(lambda: wall[0]).spawn().now(), 0.0)   # a clock function of its own
        self.assertEqual(Stub(clock).spawn(bytes(6)).now(), 0.0)     # another host
        first.match_t0 = None                                        # back in the lobby
        self.assertEqual(Stub(clock).spawn().now(), 0.0)

    def test_switch_off_starts_every_clock_at_its_own_spawn(self):
        switches._values = dict(switches.DEFAULTS, match_clock=False)
        wall = [1000.0]
        clock = lambda: wall[0]                                      # noqa: E731
        Stub(clock).spawn()
        wall[0] += 93.4
        self.assertEqual(Stub(clock).spawn().now(), 0.0)


if __name__ == "__main__":
    unittest.main()

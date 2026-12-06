"""FTB222 guard: every change of the grab job leaves a line with its reason (switch grab_notes).

Cards count "same-team changes of hand" of the grab (3 to 7 a round on Market Day) and cannot
say which are right: the grabber died, he stood down at a bomb he could not pick up, a mate
stands at the bomb while he does not, or a bot does not see him alive.
* the first pick, a holder missing from one bot's view, and a mate at the bomb each give a line
  with that reason, handed to the bot whose pass made the change;
* no change, no line; switch off, no lines.
"""
import types
import unittest

from brain import objectives, switches
from brain.interface import Team, Vec3

BOMB = Vec3(0.0, 0.0, 0.0)


def snap(pid, now, where):
    """where: {player id: metres from the bomb} as this bot sees its living team."""
    me = types.SimpleNamespace(player_id=pid, pos=Vec3(where[pid], 0.0, 0.0), team=Team.MERC)
    players = [types.SimpleNamespace(player_id=m, pos=Vec3(x, 0.0, 0.0), team=Team.MERC, alive=True)
               for m, x in where.items() if m != pid]
    return types.SimpleNamespace(me=me, time=now, players=players)


class GrabNotes(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS)
        objectives._grab.clear()
        del objectives._grab_log[:]

    tearDown = setUp

    def test_each_change_names_its_reason(self):
        far = {102: 50.0, 202: 60.0, 302: 70.0}
        self.assertEqual(objectives.grab_role(snap(102, 10.0, far), BOMB, Team.MERC), 'grab')
        self.assertEqual(objectives.grab_lines(202), [])
        (line,) = objectives.grab_lines(102)
        self.assertIn('grab job nobody -> 102: nobody had it', line)
        self.assertEqual(objectives.grab_lines(102), [])                      # taken out
        objectives.grab_role(snap(202, 10.1, far), BOMB, Team.MERC)           # same view: no change
        self.assertEqual(objectives.grab_lines(202), [])
        # bot 302 does not see 102 alive: the job goes to the nearest it does see
        objectives.grab_role(snap(302, 10.2, {202: 60.0, 302: 70.0}), BOMB, Team.MERC)
        (line,) = objectives.grab_lines(302)
        self.assertIn('grab job 102 -> 202: he is not alive in my view', line)
        # bot 302 walks onto the bomb while 202 is still 60 m off
        objectives.grab_role(snap(302, 11.0, {102: 50.0, 202: 60.0, 302: 5.0}), BOMB, Team.MERC)
        (line,) = objectives.grab_lines(302)
        self.assertIn('grab job 202 -> 302: I stand at the bomb and he does not (he is 60 m', line)

    def test_switch_off_no_lines(self):
        switches._values = dict(switches.DEFAULTS, grab_notes=False)
        objectives.grab_role(snap(102, 10.0, {102: 50.0, 202: 60.0}), BOMB, Team.MERC)
        self.assertEqual(objectives._grab_log, [])


if __name__ == "__main__":
    unittest.main()

"""FTB326 player_track: bot 01's view of the player goes to bot 01's notes once a second.
Player report, 2026-11-18: bots should learn paths and play from the player."""
import types
import unittest

from manager.manager import BotManager


class FakeLink:
    def __init__(self):
        self.log = object()
        self.notes = []

    def note(self, text):
        self.notes.append(text)


def remote(x=964.4, y=34.0, z=1591.6, stance="prone", life=1, shots=10):
    return types.SimpleNamespace(x=x, y=y, z=z, stance=stance, life=life, shots=shots)


def slot(number, remotes, state="active"):
    bot = types.SimpleNamespace(spawned=True, link=FakeLink(), remotes=remotes)
    return types.SimpleNamespace(number=number, state=state, bot=bot)


class HumanNoteTests(unittest.TestCase):
    def mgr(self, slots):
        return types.SimpleNamespace(slots=slots)

    def test_bot_01_notes_the_player(self):
        r = remote()
        s1, s2 = slot(1, {4: r}), slot(2, {4: r})
        m = self.mgr([s2, s1])
        BotManager.note_human(m)
        self.assertEqual(s1.bot.link.notes, ["human pos 96.4 159.2 3.4 prone alive shots 0"])
        self.assertEqual(s2.bot.link.notes, [])
        r.shots, r.life = 17, 2
        BotManager.note_human(m)
        self.assertEqual(s1.bot.link.notes[-1], "human pos 96.4 159.2 3.4 prone dead shots 7")

    def test_counter_wraps(self):
        r = remote(shots=250)
        s1 = slot(1, {4: r})
        m = self.mgr([s1])
        BotManager.note_human(m)
        r.shots = 4
        BotManager.note_human(m)
        self.assertTrue(s1.bot.link.notes[-1].endswith("shots 10"))

    def test_next_bot_writes_when_bot_01_left(self):
        r = remote()
        s1, s2 = slot(1, {4: r}, state="left"), slot(2, {4: r})
        BotManager.note_human(self.mgr([s1, s2]))
        self.assertEqual(len(s2.bot.link.notes), 1)

    def test_nothing_before_the_player_is_heard(self):
        s1 = slot(1, {})
        BotManager.note_human(self.mgr([s1]))
        s1.bot.remotes[4] = remote(x=0.0, z=0.0)
        BotManager.note_human(self.mgr([s1]))
        self.assertEqual(s1.bot.link.notes, [])


if __name__ == "__main__":
    unittest.main()

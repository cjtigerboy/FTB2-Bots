"""FTB350 pro_bot: exactly one pro, on the side against the human, back to normal when he switches."""
import random
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import coords
from runner import pro_seat as PRO
from brain.identity import make_bot
from brain.interface import Team
from brain.tests.roles_rig import switched


class Link:
    def __init__(self):
        self.notes = []

    def note(self, s):
        self.notes.append(s)


class Bot:
    pass


def bot(name, team, level, seed):
    b = Bot()
    b.ident, b.link, b.remotes = make_bot(random.Random(seed), team, name, level), Link(), {}
    return b


def human(bots, team):
    r = types.SimpleNamespace(obj=4, team_mask=coords.mask_of(team))
    for b in bots:
        b.remotes = {4: r}


class ProSeatTest(unittest.TestCase):
    def room(self):
        bots = [bot("s%d" % i, Team.SEAL, 0.2 + 0.1 * i, i) for i in range(5)] + \
               [bot("m%d" % i, Team.MERC, 0.25 + 0.1 * i, 10 + i) for i in range(5)]
        return bots

    def setUp(self):
        PRO._rooms.clear()

    def run_all(self, bots, now, mates=None):
        for b in bots:
            b.pro_first = -100.0                  # settled
        for t in (now, now + PRO.CHECK_S):        # a change holds HOLD_CHECKS checks
            for b in bots:
                PRO.tick(b, t, bots if mates is None else mates)

    def test_one_pro_on_the_other_side(self):
        bots = self.room()
        human(bots, Team.SEAL)
        with switched(pro_bot=True):
            self.run_all(bots, 0.0)
        pros = [b for b in bots if PRO.is_pro(b)]
        self.assertEqual(len(pros), 1)
        self.assertEqual(pros[0].ident.team, Team.MERC)
        self.assertEqual(pros[0].ident.name, "m4")
        sk = pros[0].ident.skill
        self.assertLess(sk.reaction_time, sk.pro_was['reaction_time'] + 1e-9)
        self.assertGreaterEqual(sk.aim_error_deg, 1.1 - 1e-9)

    def test_switch_sides_moves_the_pro(self):
        bots = self.room()
        human(bots, Team.SEAL)
        with switched(pro_bot=True):
            self.run_all(bots, 0.0)
            m4 = [b for b in bots if b.ident.name == "m4"][0]
            before = dict(m4.ident.skill.pro_was)
            human(bots, Team.MERC)
            self.run_all(bots, 10.0)
        pros = [b for b in bots if PRO.is_pro(b)]
        self.assertEqual([b.ident.name for b in pros], ["s4"])
        self.assertEqual(m4.ident.skill.reaction_time, before['reaction_time'])

    def test_off_or_unknown_human_no_pro(self):
        bots = self.room()
        with switched(pro_bot=True):
            self.run_all(bots, 0.0)
        self.assertFalse(any(PRO.is_pro(b) for b in bots))
        human(bots, Team.SEAL)
        with switched(pro_bot=False):
            self.run_all(bots, 10.0)
        self.assertFalse(any(PRO.is_pro(b) for b in bots))

    def test_a_dead_best_seat_keeps_the_pro(self):
        """Rig 3 Tripwire: the match list drops a bot between death and spawn; no flicker."""
        bots = self.room()
        human(bots, Team.SEAL)
        with switched(pro_bot=True):
            self.run_all(bots, 0.0)
            short = [b for b in bots if b.ident.name != "m4"]
            for k in range(5):
                self.run_all(bots, 10.0 + 10.0 * k, mates=short)
        self.assertEqual([b.ident.name for b in bots if PRO.is_pro(b)], ["m4"])
        self.assertFalse(any("no longer" in n for b in bots for n in b.link.notes))

    def test_pro_takes_the_habits_and_gives_them_back(self):
        from brain import habits
        bots = self.room()
        m4 = [b for b in bots if b.ident.name == "m4"][0]
        own = m4.ident.persona
        human(bots, Team.SEAL)
        with switched(pro_bot=True, learned_habits=True):
            self.run_all(bots, 0.0)
            self.assertIsNot(m4.ident.persona, own)
            self.assertEqual(m4.ident.persona.key, own.key)
            human(bots, Team.MERC)
            self.run_all(bots, 10.0)
        self.assertIs(m4.ident.persona, own)

    def test_a_later_better_seat_takes_nothing(self):
        bots = self.room()
        human(bots, Team.SEAL)
        late = [b for b in bots if b.ident.name == "m4"][0]
        early = [b for b in bots if b is not late]
        with switched(pro_bot=True):
            self.run_all(early, 0.0, mates=early)
            first = [b.ident.name for b in early if PRO.is_pro(b)]
            self.assertEqual(first, ["m3"])
            self.run_all(bots, 10.0)
        self.assertEqual([b.ident.name for b in bots if PRO.is_pro(b)], ["m3"])

    def test_no_pick_while_the_room_fills(self):
        bots = self.room()
        human(bots, Team.SEAL)
        with switched(pro_bot=True):
            for t in (0.0, 2.0, 4.0, 10.0):
                for b in bots:
                    PRO.tick(b, t, bots)
            self.assertFalse(any(PRO.is_pro(b) for b in bots))
            for t in (PRO.SETTLE_S + 1.0, PRO.SETTLE_S + 3.0):
                for b in bots:
                    PRO.tick(b, t, bots)
        self.assertEqual([b.ident.name for b in bots if PRO.is_pro(b)], ["m4"])


if __name__ == "__main__":
    unittest.main()


class PersonaReachesRolesTest(unittest.TestCase):
    def test_swap_rebuilds_lean(self):
        from types import SimpleNamespace
        from brain import personas
        from brain.roles import lean_of
        from runner import pro_seat as P
        a, b = list(personas.PERSONAS.values())[:2]
        roles = SimpleNamespace(base=a, lean=lean_of(a, "rusher", 0.0), chooser=SimpleNamespace(role="rusher"), last_push=0.0)
        bot = SimpleNamespace(ident=SimpleNamespace(persona=a), brain=SimpleNamespace(persona=a, roles=roles))
        P._set_persona(bot, b)
        self.assertIs(roles.base, b)
        self.assertEqual(roles.lean, lean_of(b, "rusher", 0.0))
        roles.chooser.role = None
        P._set_persona(bot, a)
        self.assertIs(roles.lean, a)

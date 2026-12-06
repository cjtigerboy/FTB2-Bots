"""Situational roles and lanes together (FTB127 on FTB124's lane calls).

* a new role moves the bot to its kind of lane: flanker the outer one, sniper and camper the
  one with the longest views; the first role of a life waits for the bot's lane claim;
* a lane at the lanes' own cap is left alone, a team with fewer bots than lanes is left on the
  lanes it was given, and the last walker of a lane stays on it when the team has a walker for
  every lane (the roles must not undo the spread);
* roles without a say (support, defender, the bomb duties) keep the lane they have;
* with the lanes switch off, or in a tree without the lanes module, nothing is asked;
* a team of eight on Silent Canyon with both switches on: every lane move is logged with its
  role and goes to the role's lane, every lane has a walker, and after the first second a bot
  whose role has a lane is on it unless that lane is full or the bot is the last walker of its own;
  with flank_lanes on as well, every main lane still has a walker and the flank lanes hold at most
  the team's flankers (the other tests here pin flank_lanes off: they lay out the main lanes).

Skipped in a tree without brain\\lanes.py.
"""
import inspect
import os
import unittest
from types import SimpleNamespace

from brain import roles
from brain.interface import GameMode, Team, Vec3
from brain.tests.roles_rig import Rig, switched

try:
    from brain import lanes
except ImportError:
    lanes = None

HERE = os.path.dirname(os.path.abspath(__file__))
NAV = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'nav'))
MAP = None
if lanes is not None and os.path.isdir(NAV):
    try:
        from brain.worldmap import load_map
        MAP = load_map('poppy-field', 'DEMOLITION')
    except Exception:
        MAP = None


FORCE = {}
if lanes is not None and 'force' in inspect.signature(lanes.switch_for).parameters:
    FORCE = {'force': True}                    # the test lays lanes out past the cap


class Mind:
    """What the lane calls read of a brain."""

    def __init__(self, world, pid, team, mates):
        self.map, self.now, self.lives = world, 10.0, 1
        self.me = SimpleNamespace(player_id=pid, team=team, pos=Vec3())
        self.persona = SimpleNamespace(key='')
        self.snap = SimpleNamespace(match=SimpleNamespace(mode=GameMode.DEMOLITION, objectives=[]),
                                    players=[SimpleNamespace(player_id=m, team=team) for m in mates if m != pid])


@unittest.skipIf(MAP is None, 'lanes module or Silent Canyon nav not present')
class RoleLaneTest(unittest.TestCase):
    def setUp(self):
        lanes.reset()

    def tearDown(self):
        lanes.reset()

    def team(self, n=4):
        ids = list(range(1, n + 1))
        minds = [Mind(MAP, pid, Team.SEAL, ids) for pid in ids]
        for m in minds:
            lanes.claim_for(m)
        return minds

    def kind(self, kind):
        return lanes.pick(MAP, Team.SEAL, Team.MERC, kind)

    def put(self, mind, lane):
        if mind.lane_index != lane:
            lanes.switch_for(mind, lane=lane, reason='test', **FORCE)
        self.assertEqual(mind.lane_index, lane)

    def layout(self, want, plan):
        """A team of len(plan) with plan[i] the lane of bot i; returns the minds."""
        minds = self.team(len(plan))
        for m, lane in zip(minds, plan):
            self.put(m, lane)
        return minds

    def lanes_but(self, *skip):
        return [i for i in range(lanes.count(MAP, Team.SEAL, Team.MERC)) if i not in skip]

    def test_a_new_role_moves_the_bot_to_its_kind_of_lane(self):
        with switched(situational_roles=True, lanes=True, flank_lanes=False):
            n = lanes.count(MAP, Team.SEAL, Team.MERC)
            for role, kind in (('flanker', 'outer'), ('sniper', 'long_sight'), ('camper', 'long_sight')):
                lanes.reset()
                want = self.kind(kind)
                other = self.lanes_but(want)[0]
                rest = self.lanes_but(want)
                # the bot and a mate on another lane, one walker on the role's lane, the rest elsewhere
                bot = self.layout(want, [other, other, want] + [rest[k % len(rest)] for k in range(2 * n - 3)])[0]
                self.assertTrue(roles.take_lane(bot, role), role)
                self.assertEqual(bot.lane_index, want, role)
                self.assertEqual(lanes.table(MAP, Team.SEAL)[bot.me.player_id], want)
                self.assertEqual(bot.lane_log[-1][2], 'role ' + role)
                self.assertFalse(roles.take_lane(bot, role), 'already on it')

    def test_with_flank_lanes_a_flanker_goes_wide_and_the_spread_counts_main_lanes(self):
        # Silent Canyon: 3 main lanes and 2 flank lanes. A team of four on the main lanes is not
        # "thin" (the flank lanes need no walker), so the flanker role takes a flank lane, and
        # the last walker of a main lane still stays on it.
        with switched(situational_roles=True, lanes=True, flank_lanes=True):
            lanes.reset()
            n = lanes.count(MAP, Team.SEAL, Team.MERC)
            fl = lanes.flanks(MAP, Team.SEAL)
            self.assertEqual(len(fl), 2)
            main = sorted(set(range(n)) - fl)
            minds = self.layout(None, [main[0], main[0], main[1], main[2]])
            self.assertFalse(roles.take_lane(minds[2], 'flanker'), 'the last walker of a main lane')
            self.assertTrue(roles.take_lane(minds[0], 'flanker'))
            self.assertIn(minds[0].lane_index, fl)
            self.assertEqual(minds[0].lane_log[-1][2], 'role flanker')

    def test_the_first_role_of_a_life_waits_for_the_lane_claim(self):
        # the role of a new life is picked on its first live tick, before the respawn state
        # claims the bot's lane: the role's lane is asked once the lane is there
        with switched(situational_roles=True, lanes=True, flank_lanes=False):
            n = lanes.count(MAP, Team.SEAL, Team.MERC)
            want = self.kind('outer')
            other, rest = self.lanes_but(want)[0], self.lanes_but(want)
            bot = self.layout(want, [other, other, want] + [rest[k % len(rest)] for k in range(2 * n - 3)])[0]
            claimed, bot.lane_index = bot.lane_index, None
            wish = SimpleNamespace(lane_wish='flanker')
            roles.RoleMind._ask_lane(wish, bot)
            self.assertEqual(wish.lane_wish, 'flanker')
            self.assertIsNone(bot.lane_index)
            bot.lane_index = claimed
            roles.RoleMind._ask_lane(wish, bot)
            self.assertIsNone(wish.lane_wish)
            self.assertEqual(bot.lane_index, want)
            wish.lane_wish = 'rusher'                  # a role without a lane: nothing to wait for
            roles.RoleMind._ask_lane(wish, bot)
            self.assertIsNone(wish.lane_wish)

    def test_a_full_lane_is_left_alone(self):
        with switched(situational_roles=True, lanes=True, flank_lanes=False):
            n = lanes.count(MAP, Team.SEAL, Team.MERC)
            outer = self.kind('outer')
            size = 2 * n
            cap = roles.lane_cap(size, n)
            other, rest = self.lanes_but(outer)[0], self.lanes_but(outer)
            plan = [other, other] + [outer] * cap
            plan += [rest[k % len(rest)] for k in range(size - len(plan))]
            last = self.layout(outer, plan)[0]
            self.assertEqual(lanes.coverage(MAP, Team.SEAL).get(outer), cap)
            self.assertFalse(roles.take_lane(last, 'flanker'))
            self.assertEqual(last.lane_index, other)
            self.assertEqual(lanes.coverage(MAP, Team.SEAL).get(outer), cap)

    def test_a_thin_team_keeps_the_lanes_it_was_given(self):
        with switched(situational_roles=True, lanes=True, flank_lanes=False):
            bot = self.team(1)[0]
            before = bot.lane_index
            self.assertIsNotNone(before)
            if before != self.kind('outer'):
                self.assertFalse(roles.take_lane(bot, 'flanker'))
            self.assertEqual(bot.lane_index, before)

    def test_the_last_walker_of_a_lane_stays(self):
        with switched(situational_roles=True, lanes=True, flank_lanes=False):
            n = lanes.count(MAP, Team.SEAL, Team.MERC)
            minds = self.team(n)                       # one walker per lane
            for m, lane in zip(minds, range(n)):
                self.put(m, lane)
            self.assertEqual(len(lanes.coverage(MAP, Team.SEAL)), n)
            outer = self.kind('outer')
            for m in minds:
                if m.lane_index != outer:
                    self.assertFalse(roles.take_lane(m, 'flanker'))
            self.assertEqual(len(lanes.coverage(MAP, Team.SEAL)), n)
            extra = Mind(MAP, n + 1, Team.SEAL, list(range(1, n + 2)))
            for m in minds:
                m.snap.players.append(SimpleNamespace(player_id=n + 1, team=Team.SEAL))
            lanes.claim_for(extra)
            self.put(extra, self.lanes_but(outer)[0])  # a second walker on one lane: he may move
            self.assertTrue(roles.take_lane(extra, 'flanker'))
            self.assertEqual(extra.lane_index, outer)

    def test_roles_without_a_say_keep_their_lane(self):
        with switched(situational_roles=True, lanes=True, flank_lanes=False):
            bot = self.team(1)[0]
            before = bot.lane_index
            for role in ('rusher', 'support', 'defender', 'carrier', 'planter', 'defuser', 'escort'):
                self.assertFalse(roles.take_lane(bot, role), role)
                self.assertEqual(bot.lane_index, before)

    def test_lanes_switched_off_nothing_is_asked(self):
        with switched(situational_roles=True, lanes=False, flank_lanes=False):
            bot = self.team(1)[0]
            self.assertIsNone(bot.lane_index)
            self.assertFalse(roles.take_lane(bot, 'flanker'))
            self.assertIsNone(bot.lane_index)
            self.assertEqual(lanes.table(MAP, Team.SEAL), {})

    def test_without_the_lanes_module_roles_carry_on(self):
        with switched(situational_roles=True, lanes=True, flank_lanes=False):
            bot = self.team(1)[0]
            keep, roles.lanes = roles.lanes, None
            try:
                self.assertFalse(roles.take_lane(bot, 'flanker'))
            finally:
                roles.lanes = keep

    def test_a_team_of_eight_keeps_its_spread(self):
        self.eight(flanks=False)

    def test_with_flank_lanes_every_main_lane_still_has_a_walker(self):
        self.eight(flanks=True)

    def eight(self, flanks):
        from brain.sim import roles_sim
        marks = roles_sim.demolition_marks(MAP)
        with switched(situational_roles=True, lanes=True, flank_lanes=flanks):
            lanes.reset()
            rig = Rig(world=MAP)
            rig.sites = {Team.SEAL: marks['A'][0], Team.MERC: marks['B'][0]}
            rig.bomb['pos'] = marks['O'][0]
            personas = ('rusher', 'flanker', 'sniper', 'camper', 'support', 'objective', 'rusher', 'tryhard')
            for team in (Team.SEAL, Team.MERC):
                home = MAP.spawn_points(team)
                for k, persona in enumerate(personas):
                    rig.add(team, home[k % len(home)], persona, 'L96A1' if persona == 'sniper' else 'M4A1')
            n = lanes.count(MAP, Team.SEAL, Team.MERC)
            self.assertGreaterEqual(n, 2)
            rig.step(1.0)                              # the roles of the first life and their lanes
            for team in (Team.SEAL, Team.MERC):
                cover = lanes.coverage(MAP, team)
                for b in rig.team(team):
                    self.assertTrue(self.placed(b, team, cover, n), (b.role, b.brain.lane_index, cover))
            rig.step(19.0)
            for team in (Team.SEAL, Team.MERC):
                cover = lanes.coverage(MAP, team)
                self.assertEqual(sum(cover.values()), 8, cover)
                wide = lanes.flanks(MAP, team)
                self.assertEqual(bool(wide), flanks, wide)
                self.assertEqual(set(range(n)) - wide - set(cover), set(), 'a lane without a walker: %r' % cover)
                self.assertLessEqual(sum(cover.get(i, 0) for i in wide), lanes.flank_most(8), cover)
                if not flanks:
                    self.assertEqual(len(cover), n, 'a lane without a walker: %r' % cover)
                for b in rig.team(team):
                    moves = [e for e in getattr(b.brain, 'lane_log', []) if e[2].startswith('role ')]
                    for _, lane, why in moves:
                        kind = roles.LANE_KIND[why[5:]]
                        other = Team.MERC if team == Team.SEAL else Team.SEAL
                        self.assertEqual(lane, lanes.pick(MAP, team, other, kind), why)

    def placed(self, b, team, cover, n):
        """A bot whose role has a lane is on it, or that lane is full, or the bot holds its own."""
        kind = roles.LANE_KIND.get(b.role)
        if kind is None or not b.alive or b.brain.lane_index is None:
            return True
        other = Team.MERC if team == Team.SEAL else Team.SEAL
        lane, cur = lanes.pick(MAP, team, other, kind), b.brain.lane_index
        return lane == cur or cover.get(lane, 0) >= roles.lane_cap(sum(cover.values()), n) \
            or (cover.get(cur, 0) <= 1 and len(cover) >= n)


if __name__ == '__main__':
    unittest.main()

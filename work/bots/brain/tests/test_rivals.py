"""Rivals (brain/rivals.py, switch rivalries, FTB488) on Market Day's real nav:

* three deaths to the player a few minutes apart make him the bot's rival; two do not, three spread
  over most of an hour do not, deaths to other bots never count;
* the spot it goes to is only what it saw, heard (within its hearing) or where it fell, never his
  live position;
* the rivalry ends after the getbacks or the time; the back-off roll and the taunt scale follow it;
* the bot's own random stream is never drawn; switched off nothing happens.
"""
import random
import unittest

PLAYER = 4          # the room host's soldier (objects under 100)
BOT = 104           # another bot on the player's side


class RivalTests(unittest.TestCase):
    def setUp(self):
        from brain import lanes, switches
        from brain.worldmap import load_map
        lanes.reset()
        switches.on('rivalries')
        self._was = dict(switches._values)
        switches._values['rivalries'] = True
        switches._values['lanes'] = False
        self.world = load_map('morocco-market', 'DEMOLITION')

    def tearDown(self):
        from brain import lanes, switches
        switches._values.clear()
        switches._values.update(self._was)
        lanes.reset()

    def snap(self, b, t, pos, events=(), alive=True, player_at=None):
        from brain.interface import (GameMode, MatchState, PlayerView, RoundPhase, SelfState, Slot, Snapshot, Stance,
                                     Team, Vec3, WeaponState)
        gun = WeaponState(Slot.PRIMARY, 'M4A1', 30, 90, 30)
        me = SelfState(1, Team.SEAL, alive, pos, Vec3(), 0.0, 0.0, Stance.STAND, 1.0, Slot.PRIMARY, {Slot.PRIMARY: gun})
        far = player_at or self.world.spawn_points(Team.MERC)[0]
        others = [PlayerView(PLAYER, Team.MERC, True, far), PlayerView(BOT, Team.MERC, True, far)]
        match = MatchState(GameMode.DEMOLITION, RoundPhase.LIVE, 0.0, False, [])
        s = Snapshot(t, me, others, match, list(events))
        b.snap, b.me, b.now = s, s.me, t
        return s

    def brain(self):
        from brain.brain import BotBrain
        from brain.catalog import Catalog
        from brain.difficulty import Skill
        from brain.personas import PERSONAS
        from brain.interface import Team
        b = BotBrain(PERSONAS['rusher'], Skill.from_level(0.5), self.world, random.Random(5), Catalog.load())
        b.tick(self.snap(b, 0.05, self.world.spawn_points(Team.SEAL)[0]))
        return b

    def die(self, b, t, killer=PLAYER, where=None):
        from brain import rivals
        from brain.interface import Event, EventKind, Vec3
        where = where or Vec3(60.0, 60.0, 0.5)
        self.snap(b, t, where, [Event(EventKind.KILLED, t, None, killer)], alive=False)
        rivals.observe(b)

    def test_three_deaths_a_few_minutes_apart_make_a_rival(self):
        from brain import rivals
        b = self.brain()
        self.die(b, 10.0)
        self.die(b, 130.0)
        self.assertIsNone(rivals.active(b))           # two is not yet
        self.die(b, 250.0)
        self.assertEqual(rivals.active(b), PLAYER)
        self.assertTrue(any('rival: soldier 4' in l for l in rivals.lines(b)))

    def test_spread_deaths_and_bot_kills_do_not(self):
        from brain import rivals
        b = self.brain()
        for t in (10.0, 1200.0, 2400.0):              # 20 min apart: the count fades
            self.die(b, t)
        self.assertIsNone(rivals.active(b))
        c = self.brain()
        for t in (10.0, 40.0, 70.0, 100.0):
            self.die(c, t, killer=BOT)
        self.assertIsNone(rivals.active(c))

    def test_spot_is_where_it_fell_or_heard_never_his_live_position(self):
        from brain import rivals
        from brain.interface import Event, EventKind, Vec3
        b = self.brain()
        fell = Vec3(60.0, 60.0, 0.5)
        for t in (10.0, 60.0, 110.0):
            self.die(b, t, where=fell)
        live = Vec3(150.0, 20.0, 0.5)
        self.snap(b, 120.0, Vec3(40.0, 40.0, 0.5), player_at=live)
        rivals.observe(b)
        for _ in range(20):
            w, kind, pt = rivals.option(b, b.persona)
            self.assertEqual(kind, 'rival')
            self.assertLess(pt.dist2d(fell), pt.dist2d(live))
        # a shot heard beyond its hearing is not known; one within it is (blurred)
        here = Vec3(40.0, 40.0, 0.5)
        far_shot = Vec3(here.x + b.skill.hearing_radius + 20.0, here.y, 0.5)
        self.snap(b, 121.0, here, [Event(EventKind.SHOT_HEARD, 121.0, far_shot, PLAYER)], player_at=live)
        rivals.observe(b)
        self.assertEqual(rivals.book(b).spot[0], fell)
        near_shot = Vec3(here.x + 10.0, here.y + 5.0, 0.5)
        self.snap(b, 122.0, here, [Event(EventKind.SHOT_HEARD, 122.0, near_shot, PLAYER)], player_at=live)
        rivals.observe(b)
        self.assertLess(rivals.book(b).spot[0].dist2d(near_shot), 8.0)
        # stale knowledge sends nobody
        self.snap(b, 122.0 + rivals.FRESH_S + 1.0, here, player_at=live)
        self.assertIsNone(rivals.option(b, b.persona))

    def test_getbacks_and_time_end_it_and_scales_follow(self):
        from brain import rivals
        from brain.interface import Event, EventKind, Vec3
        b = self.brain()
        for t in (10.0, 60.0, 110.0):
            self.die(b, t)
        self.assertEqual(rivals.caution(b, PLAYER), rivals.CAUTION)
        self.assertEqual(rivals.caution(b, BOT), 1.0)
        self.assertEqual(rivals.taunt_boost(b, PLAYER), rivals.TAUNT_BOOST)
        self.assertEqual(rivals.taunt_boost(b, BOT), 1.0)
        need = rivals.book(b).need
        for k in range(need):
            self.assertEqual(rivals.active(b), PLAYER)
            self.snap(b, 120.0 + k, Vec3(40.0, 40.0, 0.5), [Event(EventKind.KILL, 120.0 + k, None, PLAYER)])
            rivals.observe(b)
        self.assertIsNone(rivals.active(b))
        self.assertEqual(rivals.taunt_boost(b, PLAYER), 1.0)
        c = self.brain()
        for t in (10.0, 60.0, 110.0):
            self.die(c, t)
        self.snap(c, 110.0 + rivals.RIVAL_S[1] + 1.0, Vec3(40.0, 40.0, 0.5))
        self.assertIsNone(rivals.active(c))

    def test_own_stream_untouched_and_off_does_nothing(self):
        from brain import rivals, switches
        b = self.brain()
        before = b.rng.getstate()
        for t in (10.0, 60.0, 110.0):
            self.die(b, t)
        rivals.option(b, b.persona)
        self.assertEqual(b.rng.getstate(), before)
        switches._values['rivalries'] = False
        c = self.brain()
        for t in (10.0, 60.0, 110.0):
            self.die(c, t)
        self.assertIsNone(getattr(c, 'rival_book', None))
        self.assertIsNone(rivals.option(c, c.persona))
        self.assertIsNone(rivals.active(b))

    def test_hunt_picks_the_rival_spot_sometimes(self):
        from brain import rivals
        from brain.interface import Vec3
        b = self.brain()
        for t in (10.0, 60.0, 110.0):
            self.die(b, t, where=Vec3(60.0, 60.0, 0.5))
        self.snap(b, 115.0, Vec3(40.0, 40.0, 0.5))
        h = b.states['hunt']
        h.enter(b)
        kinds = []
        for _ in range(60):
            h._pick_destination(b)
            kinds.append(h.dest_kind)
        self.assertIn('rival', kinds)
        self.assertIsNotNone(rivals.active(b))


if __name__ == '__main__':
    unittest.main()

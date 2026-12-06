"""Direct unit tests for brain.aim_floor, brain.gun_handling, and brain.nerve (FTB545)."""
import math
import random
import types
import unittest

from brain import aim_floor, gun_handling, nerve, switches


class _FakeMesh:
    def __init__(self, ground_fn):
        self._ground_fn = ground_fn
        self.calls = []

    def ground_y(self, x, z, y, reach=None, depth=None):
        self.calls.append((x, z, y, reach, depth))
        return self._ground_fn(x, z, y)


class _FakeMap:
    def __init__(self, mesh=None, to_game=None):
        self.mesh = mesh
        if to_game is not None:
            self.to_game = to_game

    @staticmethod
    def identity_to_game(pt):
        # brain (x, y, z_up) -> game (x, y_up, z)
        return (pt[0], pt[2], pt[1])


class AimFloorTests(unittest.TestCase):
    def setUp(self):
        self.old_switches = switches._values
        switches._values = dict(switches.DEFAULTS, aim_floor=True)

    def tearDown(self):
        switches._values = self.old_switches

    def test_ok_true_without_mesh_or_to_game_or_switch_off(self):
        self.assertTrue(aim_floor.ok(types.SimpleNamespace(), (0, 0, 0), (30, 0, 0)))
        self.assertTrue(aim_floor.ok(_FakeMap(mesh=None, to_game=_FakeMap.identity_to_game), (0, 0, 0), (30, 0, 0)))
        mesh = _FakeMesh(lambda x, z, y: None)
        # Missing to_game
        self.assertTrue(aim_floor.ok(_FakeMap(mesh=mesh, to_game=None), (0, 0, 0), (30, 0, 0)))
        self.assertEqual(mesh.calls, [])
        # Switch off
        switches._values["aim_floor"] = False
        self.assertTrue(aim_floor.ok(_FakeMap(mesh=mesh, to_game=_FakeMap.identity_to_game), (0, 0, 0), (30, 0, 0)))
        self.assertEqual(mesh.calls, [])

    def test_ok_short_segment_skips_mesh_sampling(self):
        mesh = _FakeMesh(lambda x, z, y: None)
        m = _FakeMap(mesh=mesh, to_game=_FakeMap.identity_to_game)
        self.assertTrue(aim_floor.ok(m, (0.0, 0.0, 0.0), (2.5, 0.0, 0.0)))
        self.assertEqual(mesh.calls, [])

    def test_ok_samples_along_segment_and_detects_drop(self):
        mesh = _FakeMesh(lambda x, z, y: 0.0 if x < 10.0 else None)
        m = _FakeMap(mesh=mesh, to_game=_FakeMap.identity_to_game)
        self.assertTrue(aim_floor.ok(m, (0.0, 0.0, 0.0), (9.0, 0.0, 0.0)))
        self.assertEqual(len(mesh.calls), 3)
        # Check reach and depth passed to ground_y
        for _, _, _, reach, depth in mesh.calls:
            self.assertEqual(reach, aim_floor.STEP)
            self.assertEqual(depth, 2.0 * aim_floor.STEP)

        mesh.calls.clear()
        self.assertFalse(aim_floor.ok(m, (0.0, 0.0, 0.0), (15.0, 0.0, 0.0)))

    def test_ok_returns_true_on_exception(self):
        def boom(x, z, y):
            raise RuntimeError("mesh error")

        m = _FakeMap(mesh=_FakeMesh(boom), to_game=_FakeMap.identity_to_game)
        self.assertTrue(aim_floor.ok(m, (0.0, 0.0, 0.0), (12.0, 0.0, 0.0)))

    def test_keep_reverts_nudged_waypoint_that_loses_floor(self):
        # Floor exists for z <= 5.0 (game z = brain y)
        mesh = _FakeMesh(lambda x, z, y: 0.0 if z <= 5.0 else None)
        m = _FakeMap(mesh=mesh, to_game=_FakeMap.identity_to_game)
        p0, p1, p2 = (0.0, 2.0, 0.0), (12.0, 2.0, 0.0), (24.0, 2.0, 0.0)
        nudged_mid = (12.0, 8.0, 0.0)
        path = [p0, p1, p2]
        nudged = [p0, nudged_mid, p2]
        out = aim_floor.keep(m, path, nudged)
        self.assertEqual(out, [p0, p1, p2])
        # Original nudged list is not mutated
        self.assertEqual(nudged[1], nudged_mid)

    def test_keep_preserves_safe_nudge_and_handles_edge_cases(self):
        mesh = _FakeMesh(lambda x, z, y: 0.0 if z <= 5.0 else None)
        m = _FakeMap(mesh=mesh, to_game=_FakeMap.identity_to_game)
        p0, p1, p2 = (0.0, 2.0, 0.0), (12.0, 2.0, 0.0), (24.0, 2.0, 0.0)
        safe_mid = (12.0, 4.0, 0.0)
        self.assertEqual(aim_floor.keep(m, [p0, p1, p2], [p0, safe_mid, p2]), [p0, safe_mid, p2])

        # Length mismatch or switch off or no mesh returns nudged as-is
        bad = [p0, (12.0, 9.0, 0.0), p2]
        self.assertIs(aim_floor.keep(m, [p0, p1], bad), bad)
        switches._values["aim_floor"] = False
        self.assertIs(aim_floor.keep(m, [p0, p1, p2], bad), bad)
        switches._values["aim_floor"] = True
        self.assertIs(aim_floor.keep(_FakeMap(mesh=None), [p0, p1, p2], bad), bad)

    def test_keep_does_not_revert_if_original_leg_also_lacks_floor(self):
        mesh = _FakeMesh(lambda x, z, y: None)
        m = _FakeMap(mesh=mesh, to_game=_FakeMap.identity_to_game)
        p0, p1 = (0.0, 0.0, 0.0), (12.0, 0.0, 0.0)
        moved = (12.0, 4.0, 0.0)
        self.assertEqual(aim_floor.keep(m, [p0, p1], [p0, moved]), [p0, moved])


class _FakeTrigger:
    def __init__(self, auto=False, cls="rifle", far_dist=80.0, seed=1, mag=30):
        self.auto = auto
        self.cls = cls
        self._far_dist = far_dist
        self.rng = random.Random(seed)
        self.not_before = 0.0
        self.mag = mag
        self.burst_left = 0
        self.burst_n = 0
        self.chain_gaps = True
        self.hold = True
        self.pause_until = 999.0

    def far(self, dist_m):
        return dist_m > self._far_dist


class GunHandlingTests(unittest.TestCase):
    def setUp(self):
        self.old_switches = switches._values
        switches._values = dict(switches.DEFAULTS, gun_handling=True)

    def tearDown(self):
        switches._values = self.old_switches

    def test_on_follows_switch(self):
        self.assertTrue(gun_handling.on())
        switches._values["gun_handling"] = False
        self.assertFalse(gun_handling.on())

    def test_pace_returns_beat_only_for_non_auto_eligible_in_range(self):
        tr = _FakeTrigger(auto=False, cls="rifle", far_dist=80.0, seed=42)
        before_state = tr.rng.getstate()
        dt = gun_handling.pace(tr, 45.0)
        self.assertGreaterEqual(dt, gun_handling.LONG_BEAT_S[0])
        self.assertLessEqual(dt, gun_handling.LONG_BEAT_S[1])
        # Own RNG does not consume trigger.rng
        self.assertEqual(tr.rng.getstate(), before_state)

        # Boundary: at or below TAP_M, or far(dist_m) is True
        self.assertEqual(gun_handling.pace(tr, gun_handling.TAP_M), 0.0)
        self.assertEqual(gun_handling.pace(tr, 10.0), 0.0)
        self.assertEqual(gun_handling.pace(tr, 85.0), 0.0)

        # Auto guns and excluded classes return 0.0
        self.assertEqual(gun_handling.pace(_FakeTrigger(auto=True, cls="rifle"), 45.0), 0.0)
        for cls in ("sniper", "shotgun", "crossbow"):
            self.assertEqual(gun_handling.pace(_FakeTrigger(auto=False, cls=cls), 45.0), 0.0)

        # Switch off returns 0.0
        switches._values["gun_handling"] = False
        self.assertEqual(gun_handling.pace(tr, 45.0), 0.0)

    def test_quick_scope_holds_first_shot_for_new_close_target_on_bolt_sniper(self):
        tr = _FakeTrigger(auto=False, cls="sniper", seed=7)
        bot = types.SimpleNamespace(
            spotted=101,
            trigger=tr,
            gun="sniper",
            rng=random.Random(7),
            aim_distance=lambda: 15.0,
        )
        before_state = bot.rng.getstate()
        gun_handling.quick_scope(bot, 10.0)
        self.assertGreaterEqual(tr.not_before, 10.0 + gun_handling.QUICK_SETTLE_S[0])
        self.assertLessEqual(tr.not_before, 10.0 + gun_handling.QUICK_SETTLE_S[1])
        self.assertEqual(bot.rng.getstate(), before_state)

        # Same spotted target on a later pass does not extend not_before
        first_nb = tr.not_before
        gun_handling.quick_scope(bot, 20.0)
        self.assertEqual(tr.not_before, first_nb)

        # Losing sight and re-spotting the same target triggers again
        bot.spotted = None
        gun_handling.quick_scope(bot, 21.0)
        self.assertEqual(tr.not_before, first_nb)
        bot.spotted = 101
        gun_handling.quick_scope(bot, 22.0)
        self.assertGreaterEqual(tr.not_before, 22.0 + gun_handling.QUICK_SETTLE_S[0])

    def test_quick_scope_guards_and_max_behavior(self):
        # Existing larger not_before is preserved
        tr = _FakeTrigger(auto=False, cls="sniper")
        tr.not_before = 50.0
        bot = types.SimpleNamespace(
            spotted=5, trigger=tr, gun="sniper", rng=random.Random(3), aim_distance=lambda: 22.0
        )
        gun_handling.quick_scope(bot, 10.0)
        self.assertEqual(tr.not_before, 50.0)

        # Beyond QUICK_M does not set not_before
        tr2 = _FakeTrigger(auto=False, cls="sniper")
        bot2 = types.SimpleNamespace(
            spotted=5, trigger=tr2, gun="sniper", rng=random.Random(3), aim_distance=lambda: 25.0
        )
        gun_handling.quick_scope(bot2, 10.0)
        self.assertEqual(tr2.not_before, 0.0)

        # Auto sniper, non-sniper, or switch off do nothing
        for gun, auto, sw in (("sniper", True, True), ("rifle", False, True), ("sniper", False, False)):
            switches._values["gun_handling"] = sw
            t = _FakeTrigger(auto=auto, cls=gun)
            b = types.SimpleNamespace(
                spotted=9, trigger=t, gun=gun, rng=random.Random(3), aim_distance=lambda: 10.0
            )
            gun_handling.quick_scope(b, 10.0)
            self.assertEqual(t.not_before, 0.0)


def _make_bot(seed=1, auto=True, alive=True, last_hit_t=None, last_hit=None, remotes=None,
              pos=(0.0, 0.0, 0.0), yaw=0.0, mag=30, brain=None, reset_t=0.0, life_t0=0.0, live_fn=None):
    return types.SimpleNamespace(
        rng=random.Random(seed),
        trigger=_FakeTrigger(auto=auto, mag=mag),
        alive=alive,
        last_hit_t=last_hit_t,
        last_hit=last_hit,
        remotes=remotes or {},
        pos=pos,
        yaw=yaw,
        vec=lambda x, y, z: types.SimpleNamespace(x=x, y=y, z=z),
        brain=brain,
        reset_t=reset_t,
        life_t0=life_t0,
        live=live_fn,
    )


def _make_ctx(now=10.0, last_hit_time=9.9, carrying=False, last_alive=True, late_round=False,
              snap=object(), caution=0.5, seed=1):
    return types.SimpleNamespace(
        now=now,
        snap=snap,
        me=types.SimpleNamespace(carrying=carrying),
        perception=types.SimpleNamespace(last_hit_time=last_hit_time),
        persona=types.SimpleNamespace(caution=caution),
        rng=random.Random(seed),
        last_alive=lambda: last_alive,
        late_round=lambda: late_round,
    )


class NerveTests(unittest.TestCase):
    def setUp(self):
        self.old_switches = switches._values
        switches._values = dict(switches.DEFAULTS, nerve=True)

    def tearDown(self):
        switches._values = self.old_switches

    def test_switch_off_disables_all_effects(self):
        switches._values["nerve"] = False
        bot = _make_bot(last_hit_t=5.0)
        self.assertFalse(nerve.on())
        self.assertFalse(nerve.tick(bot, 5.1))
        self.assertFalse(nerve.jumpy(bot, 5.1))
        self.assertEqual(nerve.swing(bot, 5.1), 0.0)
        self.assertEqual(nerve.round_off(bot, 5.1), (0.0, 0.0))
        self.assertEqual(nerve.stance(bot, 5.1, "stand", False), "stand")
        ctx = _make_ctx()
        self.assertFalse(nerve.alone(ctx))
        self.assertFalse(nerve.breaks(ctx))

    def test_tick_starts_jumpy_swing_decays_and_death_clears(self):
        shooter = types.SimpleNamespace(x=0.0, y=10.0, z=0.0)  # +pi/2 from yaw=0 -> side +1
        bot = _make_bot(seed=2, last_hit_t=10.0, last_hit=(7,), remotes={7: shooter}, pos=(0.0, 0.0, 0.0), yaw=0.0)
        nerve.tick(bot, 10.0)
        self.assertTrue(nerve.jumpy(bot, 10.0))
        s0 = nerve.swing(bot, 10.0)
        self.assertGreater(s0, 0.0)
        self.assertGreaterEqual(math.degrees(s0), nerve.SWING_DEG[0])
        self.assertLessEqual(math.degrees(s0), nerve.SWING_DEG[1])
        s1 = nerve.swing(bot, 10.0 + nerve.SWING_TAU_S)
        self.assertAlmostEqual(s1, s0 * math.exp(-1.0), places=6)

        # Shooter on the right (-pi/2) swings negative
        shooter_r = types.SimpleNamespace(x=0.0, y=-10.0, z=0.0)
        bot_r = _make_bot(seed=2, last_hit_t=10.0, last_hit=(8,), remotes={8: shooter_r}, pos=(0.0, 0.0, 0.0), yaw=0.0)
        nerve.tick(bot_r, 10.0)
        self.assertLess(nerve.swing(bot_r, 10.0), 0.0)

        # After jumpy window ends, jumpy/swing/round_off return calm values
        until = bot._nerve["until"]
        self.assertFalse(nerve.jumpy(bot, until))
        self.assertEqual(nerve.swing(bot, until), 0.0)
        self.assertEqual(nerve.round_off(bot, until), (0.0, 0.0))

        # Death clears jumpy immediately
        bot.last_hit_t = 20.0
        nerve.tick(bot, 20.0)
        self.assertTrue(nerve.jumpy(bot, 20.1))
        bot.alive = False
        self.assertFalse(nerve.tick(bot, 20.2))
        self.assertFalse(nerve.jumpy(bot, 20.2))

    def test_tick_spray_holds_trigger_and_stops_on_expiry_or_empty_mag(self):
        # Find a seed that triggers a spray
        spray_bot = None
        for seed in range(50):
            b = _make_bot(seed=seed, auto=True, last_hit_t=10.0, mag=20)
            nerve.tick(b, 10.0)
            if b._nerve["spray"] is not None:
                spray_bot = b
                break
        self.assertIsNotNone(spray_bot)
        t_start, t_end, _ = spray_bot._nerve["spray"]

        # Before attention delay: not spraying yet
        self.assertFalse(nerve.tick(spray_bot, t_start - 0.01))
        # Inside spray window: holds trigger and fills burst_left from mag
        self.assertTrue(nerve.tick(spray_bot, t_start + 0.01))
        self.assertEqual(spray_bot.trigger.burst_left, 20)
        self.assertEqual(spray_bot.trigger.burst_n, 20)
        self.assertFalse(spray_bot.trigger.chain_gaps)
        self.assertFalse(spray_bot.trigger.hold)
        self.assertLessEqual(spray_bot.trigger.pause_until, t_start + 0.01)

        # After spray expires: clears spray and burst_left
        self.assertFalse(nerve.tick(spray_bot, t_end))
        self.assertIsNone(spray_bot._nerve["spray"])
        self.assertEqual(spray_bot.trigger.burst_left, 0)

        # Empty mag also ends an active spray
        b2 = _make_bot(seed=seed, auto=True, last_hit_t=10.0, mag=0)
        nerve.tick(b2, 10.0)
        t_start2 = b2._nerve["spray"][0]
        self.assertFalse(nerve.tick(b2, t_start2 + 0.01))
        self.assertIsNone(b2._nerve["spray"])

    def test_round_off_is_wider_during_spray(self):
        bot = _make_bot(seed=5, last_hit_t=10.0)
        nerve.tick(bot, 10.0)
        # Force known non-spray then spray window
        bot._nerve["until"] = 20.0
        bot._nerve["spray"] = None
        calm_samples = [nerve.round_off(bot, 10.5)[0] for _ in range(200)]
        calm_rms = math.sqrt(sum(v * v for v in calm_samples) / len(calm_samples))

        bot._nerve["spray"] = (11.0, 15.0, math.radians(10.0))
        spray_samples = [nerve.round_off(bot, 12.0)[0] for _ in range(200)]
        spray_rms = math.sqrt(sum(v * v for v in spray_samples) / len(spray_samples))
        self.assertGreater(spray_rms, calm_rms * 3.0)

    def test_stance_duck_and_lone_crouch_spells(self):
        ctx = _make_ctx(carrying=False, last_alive=True, late_round=False)
        bot = _make_bot(seed=11, brain=ctx, reset_t=0.0, life_t0=0.0, live_fn=lambda: True)
        # Non-stand stances are passed through untouched
        self.assertEqual(nerve.stance(bot, 10.0, "prone", False), "prone")

        # Active duck window forces crouch even while fighting
        bot._nerve = {"hit_t": 9.0, "until": 12.0, "t0": 9.0, "swing": 0.0,
                      "spray": None, "duck": (9.5, 10.5), "lone": None}
        self.assertEqual(nerve.stance(bot, 10.0, "stand", True), "crouch")

        # After duck ends, lone survivor alternates crouch and stand when not fighting
        st1 = nerve.stance(bot, 11.0, "stand", False)
        self.assertEqual(st1, "crouch")
        end_crouch = bot._nerve["lone"][1]
        self.assertGreaterEqual(end_crouch - 11.0, nerve.LONE_CROUCH_S[0])
        self.assertLessEqual(end_crouch - 11.0, nerve.LONE_CROUCH_S[1])

        st2 = nerve.stance(bot, end_crouch + 0.01, "stand", False)
        self.assertEqual(st2, "stand")

        # Entering a fight clears lone spell and keeps stand
        self.assertEqual(nerve.stance(bot, end_crouch + 0.02, "stand", True), "stand")
        self.assertIsNone(bot._nerve["lone"])

    def test_lone_and_alone_guards(self):
        ctx = _make_ctx(carrying=False, last_alive=True, late_round=False)
        self.assertTrue(nerve.alone(ctx))
        self.assertFalse(nerve.alone(None))
        self.assertFalse(nerve.alone(_make_ctx(snap=None)))
        self.assertFalse(nerve.alone(_make_ctx(last_alive=False)))
        self.assertFalse(nerve.alone(_make_ctx(carrying=True)))
        self.assertFalse(nerve.alone(_make_ctx(late_round=True)))

        # lone() respects settle window, alive, live(), and brain
        bot = _make_bot(brain=ctx, reset_t=0.0, life_t0=0.0, live_fn=lambda: True)
        self.assertFalse(nerve.lone(bot, 2.0))  # within LONE_SETTLE_S
        self.assertTrue(nerve.lone(bot, 6.0))
        bot.alive = False
        self.assertFalse(nerve.lone(bot, 6.0))
        bot.alive = True
        bot.live = lambda: False
        self.assertFalse(nerve.lone(bot, 6.0))
        bot.live = lambda: True
        bot.brain = None
        self.assertFalse(nerve.lone(bot, 6.0))

    def test_breaks_once_per_fresh_hit_and_skips_carrier_or_stale(self):
        # Stale hit (> 0.5 s old)
        self.assertFalse(nerve.breaks(_make_ctx(now=10.0, last_hit_time=9.0)))
        # Carrier never breaks
        self.assertFalse(nerve.breaks(_make_ctx(now=10.0, last_hit_time=9.9, carrying=True)))

        # Across seeds, fresh hit triggers breaks at least once, and never twice for the same hit time
        triggered = 0
        for seed in range(60):
            ctx = _make_ctx(now=10.0, last_hit_time=9.9, caution=1.0, seed=seed)
            if nerve.breaks(ctx):
                triggered += 1
                self.assertFalse(nerve.breaks(ctx))
        self.assertGreater(triggered, 0)
        self.assertLess(triggered, 60)


if __name__ == "__main__":
    unittest.main()

"""Weapon handling by gun and range (switch gun_handling, FTB432).

Player request, 2026-11-19: fire mode and trigger work that fit the gun and the range. What the
bots already did (left as it is):

  - automatic guns: bursts by range, the player's long pulls close in, taps past 30 m, single
    shots past the gun's effective range (runner\\firing.py, fightfeel burst_discipline,
    fire_mix, human_pulls, steady_fire, cqc_hold);
  - burst-mode guns: the game's default burst, chained in range, mostly one burst past 30 m,
    half of the burst-and-auto guns switched to auto (human_pulls);
  - sniper rifles: their own pace (sniper_pace), a held still scope at range (steady_scope,
    sniper_hold);
  - shotguns: a round each pump plus a 1-3 s beat, never faster than the gun cycles (SPAS-15
    0.4 s, Super 90 and MAG-7 0.7 s). A quicker pump would mean more Hits a second: left alone.
  - pistols: FTB2 has none (the secondaries are SMGs, shotguns and crossbows): nothing to pace.

The gaps filled here, both only ever slower:

  - single-shot and burst-mode guns past TAP_M and still in effective range are paced: a beat
    of LONG_BEAT_S more after each pull (taps, the next one once the sights are back on him);
  - a single-shot sniper rifle with an enemy inside QUICK_M quick-scopes: the first round on a
    new man waits for the scope to come up and a short settle (QUICK_SETTLE_S from the
    sighting). Never sooner than before, and the aim is the same (the steady-scope bonus still
    needs its full settle).

Hooks: runner\\firing.py Trigger.want_shot (pace), net\\runner\\bot_runner.py act() (quick_scope).
"""
from . import mistakes, switches

TAP_M = 30.0                 # as runner\firing.py TAP_M
LONG_BEAT_S = (0.15, 0.45)
QUICK_M = 22.0               # under this the brain does not scope a sniper rifle (states\engage.py)
QUICK_SETTLE_S = (0.40, 0.70)


def on():
    return switches.on("gun_handling")


def pace(trigger, dist_m):
    """Seconds added to the pause after a pull of a single-shot or burst-mode gun at long range."""
    if not on() or trigger.auto or trigger.cls in ("sniper", "shotgun", "crossbow"):
        return 0.0
    if dist_m <= TAP_M or trigger.far(dist_m):
        return 0.0                           # close in as before; past effective range already slowed
    r = mistakes.own_rng(trigger, trigger.rng, "gun-pace")
    return r.uniform(*LONG_BEAT_S)


def quick_scope(bot, now):
    """Once a pass: a new man inside QUICK_M for a single-shot sniper rifle holds its first round
    until the scope is up and settled."""
    if not on():
        return
    sp = getattr(bot, "spotted", None)
    seen = bot.__dict__.get("_quick_seen")
    if sp == seen:
        return
    bot._quick_seen = sp
    tr = getattr(bot, "trigger", None)
    if sp is None or tr is None or getattr(bot, "gun", None) != "sniper" or tr.auto:
        return
    if bot.aim_distance() > QUICK_M:
        return
    r = mistakes.own_rng(bot, bot.rng, "gun-quick")
    tr.not_before = max(tr.not_before, now + r.uniform(*QUICK_SETTLE_S))

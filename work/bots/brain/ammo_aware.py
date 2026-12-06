"""FTB457 ammo_aware: a bot that is running out of rounds plays it safer, as players did.

FTB390 (ammo_count) gives every gun the game's own magazines and tells the brain the real spare
rounds of the gun in hand. With this on, a bot whose gun in hand is down to its last magazine
and a half (LOW_MAGS, loaded and carried together):

* walks fewer long pushes and flanks and goes back toward the team instead (hunt options);
* does not open a fight at range: past OPEN_M it holds its fire on a target it has not traded
  with yet (no shot of ours, no hit on us in this fight) and does not press in from afar; once
  the fight is on, it fights as before;
* in the runner (runner/bot_runner.maybe_switch), with the primary on its last few rounds and
  nothing carried, an enemy in sight inside SWAP_M brings the secondary out at once instead of
  emptying the primary first (swap_early).

Nothing here aims, shoots or reacts faster: it only holds fire, walks elsewhere or draws the
other gun. No random draws. Picking up a dead player's gun is not part of it: the game's
pickup messages (app 11-14, Wep PU / Wep Ammo PU / PU May I / PU OK) are listed but not decoded
(docs/net-interface.md, work/re/notes/mp-crosscheck-notes.md), so a network player cannot ask
for one and nothing is faked.
"""
from . import switches

LOW_MAGS = 1.5        # loaded + carried at or under this many magazines is low
ENDLESS = 240         # the spare the runner reports without ammo_count: never low
OPEN_M = 35.0         # a low bot does not open a fight past this
PUSH_KEEP = 0.35      # push and flank weights x this when low
HEAT_KEEP = 0.6
GROUP_BOOST = 2.5
GROUP_BASE = 1.2      # weight of a 'group' option added when the table had none
SWAP_M = 25.0         # runner: an enemy inside this, the primary nearly dry: the secondary now
SWAP_ROUNDS = 0.2     # ... "nearly dry": this share of a magazine left, at least 3 rounds


def _on():
    return switches.on("ammo_aware")


def low(weapon):
    """The gun in hand is on its last magazine and a half (False without a real count)."""
    if weapon is None or weapon.ammo_reserve >= ENDLESS:
        return False
    size = max(1, int(weapon.mag_size or 1))
    return weapon.ammo_in_mag + weapon.ammo_reserve <= LOW_MAGS * size


def is_low(ctx):
    me = getattr(ctx, 'me', None)
    return _on() and me is not None and me.alive and low(me.weapon)


def hunt_options(ctx, options):
    """Fewer long pushes and flanks, more time back with the team, while low."""
    if not is_low(ctx):
        return options
    out, grouped = [], False
    laned = getattr(ctx, 'route', None) is not None      # a bot on a lane: the lane keeps its spread
    for w, kind, point in options:
        if kind in ('push', 'flank'):
            w *= PUSH_KEEP
        elif kind == 'heat':
            w *= HEAT_KEEP
        elif kind == 'group' and not laned:
            w *= GROUP_BOOST
            grouped = True
        out.append((w, kind, point))
    if not grouped and not laned:
        mate = ctx.nearest_teammate()
        if mate is not None:
            out.append((GROUP_BASE * GROUP_BOOST, 'group', mate.pos))   # no draw: the brain's stream stays
    return out


def engage(ctx, state, want, dist):
    """In the fight state, after its fire choice: a low bot does not open a fight at range. Once
    it is on (a hit on us, or the target inside OPEN_M), this target is fought as before."""
    if not is_low(ctx) or getattr(state, 'ammo_opened', None) == state.target_id:
        return
    if dist <= OPEN_M or ctx.now - ctx.perception.last_hit_time < 3.0:
        state.ammo_opened = state.target_id
        return
    want.fire = False                           # saving the last rounds: let him come or pass
    want.alt_fire = False
    state.push = False
    want.note = 'saving ammo'


def swap_early(bot):
    """Runner side: the primary is on its last rounds with nothing carried and an enemy in sight
    close by, the secondary loaded: draw it now."""
    if not _on() or getattr(bot, "slot", None) != "primary" or "secondary" not in bot.guns:
        return False
    if getattr(bot, "spotted", None) is None or bot.target_distance() >= SWAP_M:
        return False
    prim, seco = bot.guns["primary"][3], bot.guns["secondary"][3]
    if prim.spare is None or prim.spare > 0 or prim.reload_until or seco.mag <= 0:
        return False
    return 0 < prim.mag <= max(3, int(prim.mag_size * SWAP_ROUNDS))

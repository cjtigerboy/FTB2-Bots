"""FTB530 slope_body (switch): the height a bot sends keeps its drawn feet on or just over the
floor on slopes and ramps, between position updates too.

Player report (2026-11-20): R lock-on fails against bots on slopes and ramps on every map. The
host draws a remote soldier at the last height it was sent while its x, z move on between
updates, and the lock pick only takes a soldier its own sensing has seen (PRX trace,
protocol-research/lock-on/notes.md). Before this switch, measured over the collision mesh of
all twelve maps with a bot running straight up and down slopes (host drawing the true x, z and
the last sent y each frame): the drawn feet were under the floor in about 30 % of frames and
more than 10 cm under in about 6 %. Three causes, each fixed here:
- the height went out only when it changed by more than 1 unit, so uphill the body sank up to
  10 cm into the slope before the next one (now 0.3 with every position update);
- ground_y's floor is read once per 2-unit cell at whatever spot first asked, up to about 1.6
  units off on a 30 degree slope (here the floor is read at the exact spot);
- between updates the host moves the body on at the old height (here the height is the higher
  of the floor under the bot and the floor at three points along where it will go before the
  next update, plus a 0.3 skin).
Same measure after: under the floor in 2.5-7.5 % of frames, more than 10 cm under in 0.1-2.2 %.
"""

import math

LEAD_S = 0.2       # one position update gap (0.12-0.13 s) plus two frames
SKIN = 0.3         # units over the floor
Y_RESEND = 0.3     # a height change this big goes out with a position update
AHEAD_MAX = 1.5    # the floor ahead lifts the body at most this much over the slope (a step ahead)
SLOPE_MAX = 0.6    # rise per unit run read as walkable slope ahead (about 31 degrees); steeper is a wall
LEAD_STEPS = (0.34, 0.67, 1.0)   # points along the lead read for the highest floor
NEAR = 1.5         # the floor read is the surface within this of the base height
MAX_SPEED = 60.0   # units a second; faster readings (spawns, slides) give no lead


def _skip(mesh):
    s = getattr(mesh, "_dry_skip", None)
    if s is None:
        s = mesh._dry_skip = [((m >> 8) & 0xFF) == 0x3C for m in mesh.mat]
    return s


def floor_near(mesh, x, z, base, near=NEAR):
    """The collision surface at exactly (x, z) nearest the height base, within near, or None."""
    if mesh is None or not hasattr(mesh, "_cast"):
        return None
    skip = _skip(mesh)
    top, low = base + near, base - near
    best, at = None, top
    for _ in range(4):
        r = mesh._cast((x, at, z), (x, low, z), False, skip)
        if r is None or r[1] < 0 or not 0.0 <= r[0] <= 1.0:
            break
        fy = at - (at - low) * r[0]
        if best is None or abs(fy - base) < abs(best - base):
            best = fy
        at = fy - 0.05
        if at <= low:
            break
    return best


def body_y(state, mesh, x, y, z, now, base=None):
    """The height to send for a live bot at (x, y, z) at time now. state is a dict the caller
    keeps per bot (last place and time, for the lead). base is the height the older rules chose
    (ground_snap); the floor is read near it."""
    base = y if base is None else base
    px, pz, pt = state.get("x"), state.get("z"), state.get("t")
    state["x"], state["z"], state["t"] = x, z, now
    here = floor_near(mesh, x, z, base)
    if here is None:
        return base
    out = here
    if px is not None and 0.01 <= now - pt <= 0.5:
        vx, vz = (x - px) / (now - pt), (z - pz) / (now - pt)
        sp = math.hypot(vx, vz)
        if 1.0 <= sp <= MAX_SPEED:
            last, gone = here, 0.0
            for k in LEAD_STEPS:               # bumpy ground: the highest point along the way
                d = sp * LEAD_S * k
                ahead = floor_near(mesh, x + vx * LEAD_S * k, z + vz * LEAD_S * k, last,
                                   AHEAD_MAX + SLOPE_MAX * (d - gone))
                if ahead is None:
                    break                      # a wall or a drop ahead: no lead past it
                last, gone = ahead, d
                if ahead > out:
                    out = ahead
    return out + SKIN


def resend_at(position_going_out):
    """The height change that sends a new height: small with a position update, else the old 1 unit."""
    return Y_RESEND if position_going_out else 1.0

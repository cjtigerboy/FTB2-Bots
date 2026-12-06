"""Climbs, ladders and ledge drops for the runner (switch climb_moves, FTB146).

The game's own AI grid marks the places a soldier climbs: cell kind 6 ("climb") sits on the edge
of every ledge of 1.2 to 2.65 m (dynamics.rdr: low_climb_height 1.3, med 2.15, high 2.65 m), and
the floor links join two grids at one spot with a ladder when their heights differ by 2 m or more
(the campaign path follower at 0x089FE808 starts a climb there). A player crosses them with the
CLIMB action. The nav has always planned routes over these edges, but the runner's step rule
(runner/levels.py: 1.2 m) refused them, so a bot walked into the ledge and hung there (offline
route check: 733 of 960 routes walkable, 37 of 80 on Cutoff).

Here the runner does what the action does: at such an edge, when the bot's own path goes to the
other level, it stops, rises or drops over a timed move and walks on. Nothing else moves the bot
while that runs: sticks are neutral, it does not fire, and the stuck watchdog is not counting.

Two hooks in bot_runner.integrate: advance() first on every pass, begin() when a step is blocked.

With sweep_steps on the step rule follows the collision mesh, which knows two things the grid does
not (sp-nav-2): the real height of a ledge the grid smooths into a ramp of small steps, often with
a parapet on its edge (Frosty's Revenge, the platform at (343, 1208): ground 15, parapet top 30,
platform 22), and windows (Cutoff, the wall at x = 685 to 695: sill 1.0 to 1.5 m). over() reads
both from the mesh: a ledge or parapet only on the game's climb cells, a window only where the
grid has a way through and the wall stands on both sides of the opening, so crates are never
vaulted.
"""
import math

from . import climb_hold as HOLD

UNITS = 10.0            # game units per metre
STEP = 6.5              # dynamics.rdr step_height: below this the step rule already walks it
CLIMB_MAX = 27.5        # high_climb_height 26.5 plus one height step of the grid
CLIMB_KIND = 6          # the game's "climb" cell kind
LADDER_MIN = 12.0       # a vertical floor link this far apart is a ladder for the runner
LADDER_MAX = 90.0
DROP_MAX = 30.0         # the nav's one way step down off a ledge (navmap.MAX_DROP)
TALL_DROP = 35.0        # a marked ledge taller than a climb is dropped down, to this height
GRAVITY = 235.0         # dynamics.rdr gravity, units / s2
LADDER_REACH = 7.0      # units from the link cell's centre to start a ladder
LADDER_CHECK_S = 0.2
LEDGE_REACH = 5.0       # FTB230: on the link's cell, or on the cell under or over its far end

# seconds for a move of h units with climb_states off (estimates from before a real client's
# climb was captured; ladders still use theirs)
def climb_seconds(h, up=True):
    t = 0.7 + h / 20.0                  # 1.3 m: 1.35 s, 2.65 m: 2.0 s
    return t if up else t * 0.8


def ladder_seconds(h):
    return 0.6 + h / 15.0               # 6 m: 4.6 s


def drop_seconds(h):
    return 0.15 + math.sqrt(2.0 * h / GRAVITY)


def _on():
    try:
        from brain import switches
        return switches.on("climb_moves")
    except ImportError:
        return True


# FTB224 (switch climb_states): the body states and the timing of a real client's moves, from a
# player's own soldier in five rooms (player report, 2026-11-16). docs/net-interface.md section 6.
CLIMB_STATE = 22        # field 36 state of a climb or vault; arg = how far the ledge is over a low climb
FALL_STATE = 13         # sent when the feet leave the edge
LAND_STATE = 14         # a hard landing, arg 2; the stance comes back half a second later
LOW_CLIMB = 13.4        # crest height (units) where the climb arg leaves 0
ARG_PER_UNIT = 30.0     # 255 over the 8.5 units between the low and the medium climb
CLIMB_END_S = 1.2       # start record to end record of a climb of 1.34 m or more
LOW_END_S = 0.43        # a lower ledge: one record, the stance back at 0.63 s
VAULT_END_S = 0.68      # over a low parapet and down the other side
VAULT_CREST = 14.5
STANCE_AFTER_S = 0.2    # end of the move to the stance record
STEP_OFF_S = 0.1        # edge to free fall
HARD_LANDING = 27.5     # falls of 1.8 m had no landing state, falls of 3.7 m had one
LANDING_S = 0.5


def _states_on():
    try:
        from brain import switches
        return switches.on("climb_states")
    except ImportError:
        return False


def climb_arg(crest):
    """Arg byte of the climb record for a crest of this many units over the feet."""
    if crest < LOW_CLIMB:
        return 0
    return max(1, min(255, int(round((crest - LOW_CLIMB) * ARG_PER_UNIT))))


def wire_plan(kind, y0, y1, top=None):
    """What a real client does over this move, or None for a move without captured states (a
    ladder). Returns a dict: 'recs' [(seconds, state, arg, bump)], 'yk' [(seconds, height)],
    'across' (from s, to s) for the way over the ground, 'seconds' until the stance record."""
    if kind == "ladder":
        return None
    crest = max(y1, top if top is not None else y1) - y0
    if crest <= STEP:                              # down: off the edge and a free fall
        h = max(0.0, y0 - y1)
        if h <= STEP:
            return None                            # a link on one level: nothing a client shows
        land = STEP_OFF_S + math.sqrt(2.0 * h / GRAVITY)
        yk = [(STEP_OFF_S, y0)]
        for i in range(1, 7):
            t = (land - STEP_OFF_S) * i / 6.0
            yk.append((STEP_OFF_S + t, y1 if i == 6 else y0 - 0.5 * GRAVITY * t * t))
        recs = [(0.0, FALL_STATE, 0, True)]
        seconds = land
        if h >= HARD_LANDING:
            recs.append((land, LAND_STATE, 2, True))
            seconds = land + LANDING_S
        return {"recs": recs, "yk": yk, "across": (0.0, land), "seconds": seconds}
    arg = climb_arg(crest)
    vault = top is not None and top > y1 + 3.0
    if arg == 0:
        end = LOW_END_S
        rise = [(0.1, 0.0), (0.25, 0.4 * crest), (end, crest)]
        recs = [(0.0, CLIMB_STATE, 0, True)]
    else:
        end = VAULT_END_S if vault and crest <= VAULT_CREST else CLIMB_END_S
        k = end / CLIMB_END_S
        rise = [(0.2 * k, 0.0), (0.3 * k, 3.5), (0.55 * k, max(3.5, crest - 6.8)), (0.85 * k, crest - 3.5),
                (1.08 * k, crest)]
        recs = [(0.0, CLIMB_STATE, arg, True), (end, CLIMB_STATE, 0, False)]
    if kind == "window":
        end += 0.3                                 # through the opening (no capture of a window yet)
        recs = recs[:1] + [(end, s, a, b) for _, s, a, b in recs[1:]]
    seconds = end + STANCE_AFTER_S
    if top is not None and top > y1 + 1.0:         # up to the crest, across at that height, down
        whole = seconds - 0.05
        f = 0.45 * whole / rise[-1][0]
        yk = [(t * f, y0 + dy) for t, dy in rise] + [(0.8 * whole, top), (whole, y1)]
        across = (0.45 * whole, 0.8 * whole)
    else:
        yk = [(t, y0 + dy) for t, dy in rise]
        across = (rise[-2][0], seconds - 0.05)
    return {"recs": recs, "yk": yk, "across": across, "seconds": seconds}


def holds_record(bot):
    """A move with states is running: the stance record waits for its end."""
    c = getattr(bot, "climb", None)
    return c is not None and c.get("recs") is not None


def _path_levels(bot, count=3):
    """Heights (game units) and brain points of the next waypoints the bot's own path goes to."""
    nav = getattr(getattr(bot, "brain", None), "nav", None)
    path = getattr(nav, "path", None)
    if not path:
        return []
    i = getattr(nav, "index", 0)
    return [(p.z * UNITS, p) for p in path[i:i + count]]


def _wants_level(bot, y_from, y_to):
    """The bot's path goes to the level y_to rather than staying on y_from."""
    for wy, _ in _path_levels(bot):
        if abs(wy - y_to) + 3.0 < abs(wy - y_from):
            return True
        if abs(wy - y_from) + 3.0 < abs(wy - y_to):
            return False                 # the next thing on the path is on our own level
    return False


def edge(nav, x, y, z, nx, nz):
    """The climb or drop a blocked step from (x, y, z) toward (nx, nz) runs into, or None.
    Returns (kind, node, (bx, by, bz)): kind 'climb' (a marked ledge, up or down) or 'drop'
    (an unmarked step down the nav allows one way, or a marked ledge taller than a climb)."""
    a = nav.node_at(x, y, z)
    b = nav.node_at(nx, y, nz)
    if a is None or b is None or a == b:
        return None
    pa, pb = nav.pos(a), nav.pos(b)
    if abs(pa[1] - y) > 12.0:
        return None                      # not standing on a's floor (under a deck, mid air)
    if abs(pa[0] - pb[0]) > 10.5 or abs(pa[2] - pb[2]) > 10.5:
        return None                      # not the next cell
    h = pb[1] - y
    if STEP < abs(h) <= CLIMB_MAX and CLIMB_KIND in (nav.kind(a), nav.kind(b)):
        return ("climb", b, pb)
    if -DROP_MAX <= h < -STEP and any(n == b for n, _ in nav.neighbors(a)):
        return ("drop", b, pb)
    if -TALL_DROP <= h < -CLIMB_MAX and CLIMB_KIND in (nav.kind(a), nav.kind(b)) \
            and any(n == b for n, _ in nav.neighbors(a)):
        return ("drop", b, pb)           # a marked ledge too tall to climb (Bad Habit, 3.2 m): down only
    return None


def ladder(nav, x, y, z):
    """Vertical floor links of the cell the bot stands on: [(node, (bx, by, bz))]."""
    a = nav.node_at(x, y, z)
    if a is None:
        return []
    pa = nav.pos(a)
    if abs(pa[1] - y) > STEP or math.hypot(pa[0] - x, pa[2] - z) > LADDER_REACH:
        return []
    out = []
    for b, dy, vert in nav.links.get(a, ()):
        if vert and LADDER_MIN <= abs(dy) <= LADDER_MAX:
            out.append((b, nav.pos(b)))
    return out


def _links_on():
    try:
        from brain import switches
        return switches.on("link_climbs")
    except ImportError:
        return True


def ledge_links(nav, x, y, z):
    """FTB230 (switch link_climbs). Links of the cell the bot stands on that are a ledge onto
    another grid: [(node, (bx, by, bz))]. Not a ladder, more than a step and no more than a
    climb apart, and the step rule would not carry the body there: its floor at the far end, at
    the bot's own height, is not the far cell's (the far cell lies over or under ground of the
    bot's own level, and the body keeps its level). Thin Ice, the house: the sloped roof on the
    SEAL side starts 1.1 m over the ground at (1174, 1152) and (1244, 1152), with the ground
    carrying on under it; the game's data joins ground and roof edge there with a link."""
    a = nav.node_at(x, y, z)
    if a is None:
        return []
    pa = nav.pos(a)
    if abs(pa[1] - y) > STEP or math.hypot(pa[0] - x, pa[2] - z) > LADDER_REACH:
        return []
    out = []
    for b, dy, vert in nav.links.get(a, ()):
        if vert or not (STEP < abs(dy) <= CLIMB_MAX):
            continue
        pb = nav.pos(b)
        try:
            from . import levels as LEVELS
            h = LEVELS.floor_at(nav, pb[0], y, pb[2])
        except Exception:
            h = None
        if h is not None and abs(h - pb[1]) <= 3.0:
            continue                     # a plain step: the step rule walks it (a stair's first tread)
        out.append((b, pb))
    return out


def _ledges(nav):
    """Every ledge link of the nav as [(pa, pb)], worked out once per nav object (links.apply
    clears it: the floors and the hand-made links are in by then)."""
    got = getattr(nav, "_ledge_links", None)
    if got is None:
        got = []
        for a in list(getattr(nav, "links", None) or ()):
            pa = nav.pos(a)
            got.extend((pa, pb) for _, pb in ledge_links(nav, pa[0], pa[1], pa[2]))
        try:
            nav._ledge_links = got
        except AttributeError:
            pass
    return got


def _try_ledge(bot, now):
    """Onto the far end of a ledge link when the bot's path goes on to its level. Looked at on
    every pass (a list of three on Thin Ice, empty elsewhere). The bot is on the link's cell, or
    has walked on at its own level to where the far cell is (under the roof's edge). The
    follower has both ends of the link behind it by the time the body is there when they share
    one x, z: what tells is the level the path goes on to."""
    x, y, z = bot.pos
    for pa, pb in _ledges(bot.nav):
        if abs(pa[1] - y) > STEP:
            continue
        if max(abs(pa[0] - x), abs(pa[2] - z)) > LEDGE_REACH and max(abs(pb[0] - x), abs(pb[2] - z)) > LEDGE_REACH:
            continue
        if _wants_level(bot, y, pb[1]) and not HOLD.holds(bot, now, (x, y, z), pb):
            _start(bot, now, "climb", pb, climb_seconds(abs(pb[1] - y), up=pb[1] > y))
            return True
    return False


def made_links(nav, x, y, z):
    """FTB230. Hand-made links (runner/links.py) of the cell the bot stands on:
    [(node, (bx, by, bz), kind, top)]."""
    moves = getattr(nav, "_link_moves", None)
    if not moves:
        return []
    a = nav.node_at(x, y, z)
    if a is None:
        return []
    pa = nav.pos(a)
    if abs(pa[1] - y) > STEP or math.hypot(pa[0] - x, pa[2] - z) > LADDER_REACH:
        return []
    return [(b, nav.pos(b)) + moves[(a, b)] for b, _, _ in nav.links.get(a, ()) if (a, b) in moves]


def _try_made_link(bot, now):
    """Through a hand-made link when the bot's path goes on beyond its far end. Looked at on
    every pass (only navs with such links get here): the body is on the link's cell for a
    quarter of a second at a run. FTB232: an entry that names the place it is crossed at
    ("through") is crossed on the line through that place along the two cells' axis: the body
    moves in front of the opening while it rises, goes straight through and lands on that line."""
    x, y, z = bot.pos
    for b, pb, kind, top in made_links(bot.nav, x, y, z):
        d = math.hypot(pb[0] - x, pb[2] - z)
        if d < 1e-6 or not _path_ahead(bot, x, z, (pb[0] - x) / d, (pb[2] - z) / d, d) \
                or HOLD.holds(bot, now, (x, y, z), pb):
            continue
        crest = max(y, pb[1]) if top is None else top
        seconds = climb_seconds(max(crest - y, 0.0), up=True) + (0.3 if kind == "window" else 0.0)
        line = _through(bot.nav, x, y, z, b, pb)
        _start(bot, now, kind, pb if line is None else line[1], seconds, top=top,
               via=None if line is None else line[0])
        return True
    return False


def _through(nav, x, y, z, b, pb):
    """FTB232. For a link crossed at a named place: ((x, z) in front of the opening on the
    body's side, the landing on the far side), both on the line through the place along the
    axis of the link's two cells. None for a link without one."""
    got = getattr(nav, "_link_through", None)
    if not got:
        return None
    a = nav.node_at(x, y, z)
    via = got.get((a, b))
    if via is None:
        return None
    pa = nav.pos(a)
    ux, uz = pb[0] - pa[0], pb[2] - pa[2]
    n = math.hypot(ux, uz)
    if n < 1e-6:
        return None
    ux, uz = ux / n, uz / n
    here = (x - via[0]) * ux + (z - via[1]) * uz
    far = (pb[0] - via[0]) * ux + (pb[2] - via[1]) * uz
    return ((via[0] + ux * here, via[1] + uz * here), (via[0] + ux * far, pb[1], via[1] + uz * far))


SAMPLE = 2.5            # units between mesh samples along the move
REACH = 24.0            # how far ahead a landing is looked for
BODY = 7.0              # a line this far over the ground must be free to stand or pass
WINDOW_SILLS = (9.0, 11.0, 13.0, 15.0, 17.0, 19.0, 21.5)   # up to the game's medium climb
WINDOW_ROOM = 6.0       # free height wanted over the sill
WINDOW_WIDE = 8.0       # an opening narrower than this is not one a soldier fits
SPHERE = 5.0            # dynamics.rdr movement_sphere_radius
OVER_CHECK_S = 0.3      # the mesh is read at most this often for one bot


def _mesh_on():
    try:
        from brain import switches
        return switches.on("sweep_steps") and switches.on("mesh_steps")
    except ImportError:
        return False


def _shore_on():
    try:
        from brain import switches
        return switches.on("shore_climbs")
    except ImportError:
        return False


def _top(mesh, x, z, g):
    """Highest mesh surface at (x, z) up to a high climb over g, or None (a wall, or nothing)."""
    try:
        return mesh.ground_y(x, z, g, reach=CLIMB_MAX + 1.0, depth=CLIMB_MAX + 1.0 + DROP_MAX)
    except Exception:
        return None


def _free(mesh, a, b):
    try:
        return mesh.visible(a, b, fences_block=True)
    except Exception:
        return False


def _node_near(nav, x, y, z):
    """A walkable cell at (x, z) whose grid height is within a step rule's reach of y."""
    n = nav.node_at(x, y, z)
    return n if n is not None and abs(nav.pos(n)[1] - y) <= 12.0 else None


def _path_ahead(bot, x, z, ux, uz, far):
    """One of the next waypoints of the bot's own path lies beyond the landing, along the move."""
    for _, p in _path_levels(bot):
        wx, wz = p.x * UNITS - x, p.y * UNITS - z
        along = wx * ux + wz * uz
        if along >= far - 4.0 and abs(wx * uz - wz * ux) <= max(15.0, along * 0.6):
            return True
    return False


def over(bot, nx, nz):
    """What the collision mesh has in the way of a refused step toward (nx, nz), when it is
    something a soldier climbs: ('climb', landing, crest y) for a ledge or parapet on the game's
    climb cells, ('window', landing, sill y) for a window. None for anything else."""
    mesh = getattr(getattr(bot, "world", None), "mesh", None)
    nav = getattr(bot, "nav", None)
    if mesh is None or nav is None:
        return None
    x, y, z = bot.pos
    d = math.hypot(nx - x, nz - z)
    if d < 1e-6:
        return None
    ux, uz = (nx - x) / d, (nz - z) / d
    try:
        g = mesh.ground_y(x, z, y, reach=STEP * 2.0, depth=STEP * 2.0 + DROP_MAX)
    except Exception:
        g = None
    if g is None or abs(g - y) > STEP * 2.0:
        return None
    here = nav.node_at(x, y, z)
    # the mesh profile ahead: surface heights every SAMPLE units
    tops = []
    k = 1
    while k * SAMPLE <= REACH:
        t = k * SAMPLE
        tops.append((t, _top(mesh, x + ux * t, z + uz * t, g)))
        k += 1
    # 1. a ledge or a parapet: every sample up to the landing has a top within a climb
    crest, marked = g, here is not None and nav.kind(here) == CLIMB_KIND
    if not marked and _shore_on():
        # FTB228: out of the water. The grid joins a water cell and the shore over rises of up
        # to 1.1 m without a climb mark (Getaway 98 such steps, Rockslide 36, Silent Canyon 7),
        # the planner uses them, and a player climbs out there (player report, 2026-11-16: his
        # own soldier out of Getaway's sea with the climb state).
        try:
            marked = bool(mesh.in_water(x, g, z))
        except Exception:
            marked = False
    for i, (t, top) in enumerate(tops):
        if top is None:
            break                                # a wall taller than a climb (or a hole)
        px, pz = x + ux * t, z + uz * t
        cell = _node_near(nav, px, top, pz)
        if cell is not None and nav.kind(cell) == CLIMB_KIND:
            marked = True
        if top - g > CLIMB_MAX:
            break
        crest = max(crest, top)
        if t < 6.0 or i + 1 >= len(tops) or tops[i + 1][1] is None:
            continue
        flat = abs(tops[i + 1][1] - top) <= 2.0
        if not flat or cell is None or not (-DROP_MAX <= top - g <= CLIMB_MAX):
            continue
        if crest - g <= STEP and abs(top - g) <= STEP:
            if t > 10.0:
                break                            # level floor ahead: whatever blocked the step is not a ledge
            continue
        if not marked:
            break                                # the game marks no climb here (a crate, a kerb)
        lift = max(crest, top) + BODY
        if _free(mesh, (x, lift, z), (px, lift, pz)) and _free(mesh, (px, top + BODY, pz), (px, lift + 0.1, pz)):
            return ("climb", (px, top, pz), crest)
        break
    # 2. a window: closed at body height, open over a sill in a gap with the wall on both sides
    try:
        hit = mesh.first_hit((x, g + BODY, z), (x + ux * REACH, g + BODY, z + uz * REACH))
    except Exception:
        hit = None
    if hit is None:
        return None
    wall = hit[0] * REACH                        # units from the bot to the wall
    if wall > 10.0:
        return None
    sx, sz = -uz, ux                             # to the side

    def gap(off, h):
        a = (x + sx * off, h, z + sz * off)
        b = (a[0] + ux * REACH, h, a[2] + uz * REACH)
        return _free(mesh, a, b) and _free(mesh, (a[0], h + WINDOW_ROOM, a[2]), (b[0], h + WINDOW_ROOM, b[2]))

    offs = [o * 2.0 for o in range(-7, 8)]
    for sill in WINDOW_SILLS:
        h = g + sill
        near = [o for o in (0.0, -2.0, 2.0, -4.0, 4.0) if gap(o, h)]
        if not near:
            continue
        lo = hi = near[0]
        while lo > offs[0] and gap(lo - 2.0, h):
            lo -= 2.0
        while hi < offs[-1] and gap(hi + 2.0, h):
            hi += 2.0
        if lo <= offs[0] or hi >= offs[-1]:
            return None                          # open beside it: a crate or a low wall, not a window
        if hi - lo + 2.0 < WINDOW_WIDE:
            return None
        c = (lo + hi) / 2.0                      # through the middle of the opening
        cx, cz = x + sx * c, z + sz * c
        t = wall + SPHERE
        while t <= REACH:
            px, pz = cx + ux * t, cz + uz * t
            try:
                fy = mesh.ground_y(px, pz, g, reach=STEP, depth=STEP + DROP_MAX)
            except Exception:
                fy = None
            if fy is not None and _node_near(nav, px, fy, pz) is not None \
                    and _free(mesh, (px, fy + BODY, pz), (px + ux * SAMPLE, fy + BODY, pz + uz * SAMPLE)) \
                    and _free(mesh, (px, fy + BODY, pz), (px, h + 1.0, pz)):
                return ("window", (px, fy, pz), h)
            t += SAMPLE
        return None
    return None


def _start(bot, now, kind, target, seconds, top=None, via=None):
    x, y, z = bot.pos
    if kind != "ladder":
        from . import free_landing
        target = free_landing.fix(bot, target)   # FTB300: a landing the body can step on from
    plan = wire_plan(kind, y, target[1], top) if _states_on() else None
    if plan is not None:
        seconds = plan["seconds"]
    bot.climb = {"kind": kind, "t0": now, "t1": now + seconds, "from": (x, y, z), "to": target,
                 "at": (x, y, z)}
    if top is not None and top > max(y, target[1]) + 1.0:
        bot.climb["top"] = top                   # up to the crest or sill, across, down
    if via is not None:
        bot.climb["via"] = via
    if plan is not None:
        bot.climb.update(recs=list(plan["recs"]), yk=plan["yk"], across=plan["across"])
    HOLD.started(bot, now, (x, y, z), target, seconds)   # FTB321: the move back over it waits
    bot.stick = (0, 0)
    bot.speed = 0.0
    try:
        bot.stat("climb_" + kind)
        bot.link.note("%s %s %.1f m in %.1f s at (%.0f, %.0f, %.0f)" % (
            kind, "up" if target[1] > y else "down", abs(target[1] - y) / UNITS, seconds, x, y, z))
    except Exception:
        pass


def begin(bot, now, nx, nz):
    """A step toward (nx, nz) was blocked. Starts a climb or a drop when the cell ahead is one
    and the bot's path goes to that level. True when a move was started."""
    if not _on() or getattr(bot, "climb", None) is not None:
        return False
    x, y, z = bot.pos
    try:
        e = edge(bot.nav, x, y, z, nx, nz)
    except (AttributeError, TypeError, IndexError):
        return False                     # a nav without kinds or links (test doubles)
    if e is None or not _wants_level(bot, y, e[2][1]):
        from . import edge_air
        if e is None and edge_air.begin(bot, now, nx, nz):
            return True                          # FTB320: a drop off an edge inside one cell
        return _mesh_on() and _begin_over(bot, now, nx, nz)   # what the grid cannot show
    kind, _, pb = e
    if HOLD.holds(bot, now, (x, y, z), pb):
        return False                     # FTB321 climb_hold: back over the edge just crossed
    h = abs(pb[1] - y)
    tx, tz = pb[0], pb[2]                 # the other cell's centre: always a place to stand
    if kind == "drop":
        seconds = drop_seconds(h)
    else:
        seconds = climb_seconds(h, up=pb[1] > y)
    _start(bot, now, kind, (tx, pb[1], tz), seconds)
    return True


def _begin_over(bot, now, nx, nz):
    """sweep_steps: a ledge, parapet or window the mesh has in the way and the bot's path crosses."""
    x, y, z = bot.pos
    d = math.hypot(nx - x, nz - z)
    if d < 1e-6 or now < getattr(bot, "over_check", 0.0):
        return False
    ux, uz = (nx - x) / d, (nz - z) / d
    if not _path_ahead(bot, x, z, ux, uz, 8.0):
        return False                             # the path does not go on this way: no mesh work
    bot.over_check = now + OVER_CHECK_S
    try:
        m = over(bot, nx, nz)
    except (AttributeError, TypeError, IndexError):
        return False
    if m is None:
        return False
    kind, land, top = m
    if not _path_ahead(bot, x, z, ux, uz, math.hypot(land[0] - x, land[2] - z)):
        return False
    if HOLD.over_refuses(bot, y, land[1], _path_levels(bot)) or HOLD.holds(bot, now, (x, y, z), land):
        return False                             # FTB321: the path stays on our level, or the move goes back
    rise = max(top, land[1]) - y
    seconds = climb_seconds(max(rise, 0.0), up=True) if rise > STEP else drop_seconds(max(0.0, y - land[1]))
    if kind == "window":
        seconds += 0.3                           # through the opening
    _start(bot, now, kind, land, seconds, top=top)
    return True


def _try_ladder(bot, now):
    if now < getattr(bot, "ladder_check", 0.0):
        return False
    bot.ladder_check = now + LADDER_CHECK_S
    x, y, z = bot.pos
    levels = _path_levels(bot, 2)
    if not levels:
        return False
    for _, pb in ladder(bot.nav, x, y, z):
        for wy, p in levels:
            if abs(wy - pb[1]) <= 6.0 and math.hypot(p.x * UNITS - pb[0], p.y * UNITS - pb[2]) <= 12.0 \
                    and abs(wy - y) > 6.0 and not HOLD.holds(bot, now, (x, y, z), pb):
                _start(bot, now, "ladder", pb, ladder_seconds(abs(pb[1] - y)))
                return True
    return False


def place(c, now):
    """Position along a move at time now: the height first going up (then the step onto the
    ledge), the step off first going down (then the height)."""
    (x0, y0, z0), (x1, y1, z1) = c["from"], c["to"]
    yk = c.get("yk")
    if yk is not None:                           # FTB224: heights and timing as a real client's
        s = max(0.0, now - c["t0"])
        if s >= c["t1"] - c["t0"]:
            return (x1, y1, z1)
        yy = yk[0][1] if s <= yk[0][0] else yk[-1][1]
        for (ta, ya), (tb, yb) in zip(yk, yk[1:]):
            if ta <= s <= tb:
                yy = ya + (yb - ya) * (s - ta) / max(1e-6, tb - ta)
                break
        if s < yk[0][0]:
            yy = y0
        if y1 < y0 and "top" not in c:
            yy = max(yy, y1)
        h0, h1 = c["across"]
        kh = min(1.0, max(0.0, (s - h0) / max(1e-6, h1 - h0)))
        via = c.get("via")
        if via is not None:                      # in front of the opening while rising, then straight through
            ka = min(1.0, s / max(0.05, h0))
            ax, az = x0 + (via[0] - x0) * ka, z0 + (via[1] - z0) * ka
            return (ax + (x1 - ax) * kh, yy, az + (z1 - az) * kh)
        return (x0 + (x1 - x0) * kh, yy, z0 + (z1 - z0) * kh)
    span = max(1e-6, c["t1"] - c["t0"])
    t = min(1.0, max(0.0, (now - c["t0"]) / span))
    top = c.get("top")
    if top is not None:                          # over a parapet or a sill: up, across, down
        kh = min(1.0, max(0.0, (t - 0.4) / 0.45))
        if t < 0.5:
            yy = y0 + (top - y0) * min(1.0, t / 0.45)
        elif t < 0.8:
            yy = top
        else:
            yy = top + (y1 - top) * (t - 0.8) / 0.2
        via = c.get("via")
        if via is not None:                      # FTB232: in front of the opening while rising, then straight through
            ka = min(1.0, t / 0.4)
            kh = min(1.0, max(0.0, (t - 0.45) / 0.35))       # across while the body is up at the sill
            ax, az = x0 + (via[0] - x0) * ka, z0 + (via[1] - z0) * ka
            return (ax + (x1 - ax) * kh, yy, az + (z1 - az) * kh)
        return (x0 + (x1 - x0) * kh, yy, z0 + (z1 - z0) * kh)
    if c["kind"] == "ladder":
        fh, fv = (0.9, 1.0), (0.0, 0.9)          # up or down the ladder, then onto the floor
    elif y1 > y0:
        fh, fv = (0.7, 1.0), (0.0, 0.75)
    else:
        fh, fv = (0.0, 0.3), (0.25, 1.0)
    kh = min(1.0, max(0.0, (t - fh[0]) / (fh[1] - fh[0])))
    kv = min(1.0, max(0.0, (t - fv[0]) / (fv[1] - fv[0])))
    return (x0 + (x1 - x0) * kh, y0 + (y1 - y0) * kv, z0 + (z1 - z0) * kh)


def advance(bot, now, dt):
    """Runs on every integrate pass. True while a move owns the bot's position."""
    c = getattr(bot, "climb", None)
    if c is None:
        if not _on() or not getattr(bot, "alive", True):
            return False
        nav = getattr(bot, "nav", None)
        if not getattr(nav, "links", None):
            return False
        from . import link_back
        if link_back.holds(bot, now):
            return False                             # FTB342: the follower looks at the landing first
        started = False
        if _links_on():                              # FTB230: a hand-made link, a ledge at a link
            started = (bool(getattr(nav, "_link_moves", None)) and _try_made_link(bot, now)) \
                or _try_ledge(bot, now)
        if not started and not _try_ladder(bot, now):
            return False
        c = bot.climb
    at = c["at"]
    if not getattr(bot, "alive", True) or math.hypot(bot.pos[0] - at[0], bot.pos[2] - at[2]) > 1.0 \
            or abs(bot.pos[1] - at[1]) > 1.0:
        bot.climb = None                 # died, respawned or was placed elsewhere: the move is off
        _stance_again(bot, c)
        return False
    bot.stick = (0, 0)
    bot.speed = 0.0
    bot.turn_rate = 0.0
    bot.wants_fire = False               # hands on the ledge
    bot.raised = False
    bot.stuck_mark = None                # a climb is not being stuck
    mv = getattr(bot, "move", None)
    if mv is not None:
        bot.move = type(mv)(0.0, 0.0, 0.0)
    _send_due(bot, c, now)
    p = place(c, now)
    bot.pos = p
    c["at"] = p
    if now >= c["t1"]:
        bot.pos = c["to"]
        bot.climb = None
        _stance_again(bot, c)
        from . import link_back
        link_back.ended(bot, now)                # FTB342
    return True


def _send_due(bot, c, now):
    """FTB224: the move's body state records, each at its time. The end record of a climb goes
    with the counter of its start record; when another record went out in between (a hit
    reaction), it is left out."""
    recs = c.get("recs")
    send = getattr(bot, "body_record", None)
    while recs and now - c["t0"] >= recs[0][0]:
        _, state, arg, bump = recs.pop(0)
        if send is None:
            continue
        counter = getattr(getattr(bot, "rec", None), "counter", None)
        if not bump and counter != c.get("counter"):
            continue
        send(state, arg, bump)
        c["counter"] = getattr(getattr(bot, "rec", None), "counter", None)


def _stance_again(bot, c):
    """After a move with states the stance record goes out again (a real client: 0.2 s after
    the end of a climb, at the landing of a fall, 0.5 s after a hard landing)."""
    sent = getattr(bot, "sent", None)
    if c.get("recs") is not None and isinstance(sent, dict):
        sent["stance"] = None

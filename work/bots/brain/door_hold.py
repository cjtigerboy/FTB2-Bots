"""FTB458 door_hold: holding a doorway, a stair or a narrow choke the enemy has used this match.

Players in a 2013 lobby learned where the other side came through and sat a few metres back from
that door, crouched, gun on it, for a while, then moved on. With this on:

* the brain remembers where enemies were seen or heard this match (observe; noticed contacts and
  fresh noises, 4 m apart, at most MEMORY places);
* near such a place it looks for a choke in the nav data: the hops between grids (doorways, stair
  heads, ladder ends: nav link_points), the hand-made window links (nav/data/links.json, kind
  window), stair and steep cells (kinds 6, 7) and narrow passages (a walkable cell with walls on
  both sides within NARROW_CELLS along one axis and open along the other);
* the hold spot is BACK_M back from the choke on the bot's side, with a clear line to it and a
  clear ring: the cell and its eight neighbours walkable on the nav and not filled by the
  collision mesh at knee or hip height, stairs excepted from the knee test as everywhere;
* the hunt state gets it as one more destination ('door'); on arrival the hold is crouched,
  faces the choke and lasts HOLD_S (campers and snipers CAMPER_S), inside the 15-40 s rule;
  then the bot peels off and this choke is left alone by it for a while (COOL_S); one bot of a
  process per choke at a time;
* never the last bot alive (no option, and a door hold ends when the bot becomes the last one),
  not late in a round, and the hold rules of the state (roles, lanes) still say no as before.

Draws come from a generator of its own (fightfeel.own_rng(ctx.rng, "door_hold")).
Hooks: brain.tick (observe), hunt._pick_destination (option), hunt.update (arrival),
hold.enter (shape) and hold.update (leave).
"""
import json
import math
import os

from . import fightfeel, switches
from .interface import Vec3

MEMORY = 24
SEEN_GAP_M = 4.0
OBSERVE_S = 0.5
NEAR_CONTACT_M = 8.0      # a choke counts as used when an enemy was seen or heard this close
SCAN_M = 8                # cells scanned around a contact for stairs and narrow passages
NARROW_CELLS = 2          # walls on both sides within this many cells: a narrow passage
BACK_M = (3.0, 7.0)
HOLD_S = (15.0, 25.0)
CAMPER_S = (25.0, 40.0)
CAMPERS = ('camper', 'sniper')
COOL_S = 60.0             # this bot does not pick a door hold again for this long ...
CHOKE_COOL_S = 120.0      # ... nor the same choke
MAX_TRAVEL_M = 70.0
STAIR_KINDS = (6, 7)
_HERE = os.path.dirname(os.path.abspath(__file__))
_taken = {}               # (map key, choke tile) -> until: one holder per choke in a process
_windows = None


def _on():
    return switches.on("door_hold")


class _Memory:
    def __init__(self, ctx):
        self.rng = fightfeel.own_rng(ctx.rng, "door_hold")
        self.world = ctx.map
        self.places = []          # (Vec3, time)
        self.next_obs = 0.0
        self.cool_until = -1.0
        self.used = {}            # choke tile -> until
        self.chokes = {}          # contact tile -> [Vec3]
        self.pending = None       # (spot, choke, tile) while walking to a door hold
        self.holding = None


def memory(ctx):
    m = getattr(ctx, 'door_memory', None)
    if m is None or m.world is not ctx.map:
        m = ctx.door_memory = _Memory(ctx)
    return m


def _tile(p, size=4.0):
    return (int(math.floor(p.x / size)), int(math.floor(p.y / size)), int(round(p.z / 2.5)))


# ------------------------------------------------------------------ memory
def observe(ctx):
    if not _on() or ctx.me is None or not ctx.me.alive:
        return
    m = memory(ctx)
    if ctx.now < m.next_obs:
        return
    m.next_obs = ctx.now + OBSERVE_S
    per = ctx.perception
    seen = [c.pos for c in per.visible_enemies()]
    seen += [s.pos for s in per.suspects if ctx.now - s.time < 1.0]
    for p in seen:
        for i, (q, _t) in enumerate(m.places):
            if q.dist2d(p) < SEEN_GAP_M:
                m.places[i] = (q, ctx.now)
                break
        else:
            m.places.append((p, ctx.now))
            if len(m.places) > MEMORY:
                m.places.sort(key=lambda e: e[1])
                del m.places[0]


# ------------------------------------------------------------------ map
def _nav(ctx):
    return getattr(ctx.map, 'nav', None)


def _map_key(ctx):
    nav = _nav(ctx)
    return getattr(nav, 'map_id', None) or id(ctx.map)


def _window_points(ctx):
    global _windows
    if _windows is None:
        _windows = {}
        try:
            with open(os.path.join(_HERE, '..', '..', 'nav', 'data', 'links.json'), encoding='utf-8') as fh:
                raw = json.load(fh).get('maps', {})
        except (OSError, ValueError):
            raw = {}
        if not raw:
            try:
                with open(os.path.join(_HERE, '..', 'nav', 'data', 'links.json'), encoding='utf-8') as fh:
                    raw = json.load(fh).get('maps', {})
            except (OSError, ValueError):
                raw = {}
        for key, entry in raw.items():
            pts = []
            for e in entry.get('links', []) if isinstance(entry, dict) else []:
                if e.get('kind', 'window') == 'window' and e.get('from') and e.get('to'):
                    a, b = e['from'], e['to']
                    pts.append(tuple((a[k] + b[k]) / 2.0 for k in range(3)))
            _windows[key] = pts
    return _windows.get(_map_key(ctx), [])


def _links(ctx):
    nav = _nav(ctx)
    cache = getattr(ctx.map, '_door_links', None)
    if cache is None:
        pts = []
        try:
            pts = list(nav.link_points()) if nav is not None else []
        except Exception:
            pts = []
        pts += _window_points(ctx)
        cache = []
        for g in pts:
            try:
                cache.append(ctx.map.from_game(g))
            except Exception:
                pass
        try:
            ctx.map._door_links = cache
        except Exception:
            pass
    return cache


def _walk(g, lx, lz):
    return g.inside(lx, lz) and bool(g.walk[lz * g.width + lx])


def _narrow(g, lx, lz):
    """Walls on both sides within NARROW_CELLS along one axis, open along the other."""
    for (ax, az), (px, pz) in (((1, 0), (0, 1)), ((0, 1), (1, 0))):
        if not (_walk(g, lx + ax, lz + az) and _walk(g, lx - ax, lz - az)):
            continue
        shut = 0
        for s in (1, -1):
            if any(not _walk(g, lx + s * k * px, lz + s * k * pz) for k in range(1, NARROW_CELLS + 1)):
                shut += 1
        if shut == 2:
            return True
    return False


def _scan(ctx, centre):
    """Stair and narrow cells near a contact, one per 3 m tile."""
    nav = _nav(ctx)
    if nav is None or not hasattr(nav, 'grids'):
        return []
    try:
        gx, gy, gz = ctx.map.to_game(centre)
        node = nav.node_at(gx, gy, gz)
        if node is None:
            return []
        g, cx, cz = nav._split(node)
    except Exception:
        return []
    out, tiles = [], set()
    for dz in range(-SCAN_M, SCAN_M + 1):
        for dx in range(-SCAN_M, SCAN_M + 1):
            lx, lz = cx + dx, cz + dz
            if not _walk(g, lx, lz):
                continue
            o = lz * g.width + lx
            if abs(g.h[o] - gy) > 30.0:
                continue
            if not (g.kind[o] in STAIR_KINDS or _narrow(g, lx, lz)):
                continue
            t = (dx // 3, dz // 3)
            if t in tiles:
                continue
            tiles.add(t)
            try:
                out.append(ctx.map.from_game((g.x_min + (lx + g.ix0 + 0.5) * g.cell, g.h[o],
                                              g.z_min + (lz + g.iz0 + 0.5) * g.cell)))
            except Exception:
                pass
    return out


def chokes_near(ctx, place):
    m = memory(ctx)
    key = _tile(place, 8.0)
    got = m.chokes.get(key)
    if got is None:
        got = [p for p in _links(ctx) if p.dist2d(place) <= NEAR_CONTACT_M and abs(p.z - place.z) < 4.0]
        got += _scan(ctx, place)
        m.chokes[key] = got
    return got


# ------------------------------------------------------------------ spot
KNEE = 6.0                # units over the floor: crates, barrels and low walls (as runner levels.KNEE)
HIP = 11.0


def _cell_filled(mesh, x, y, z):
    """The collision mesh has something at knee or hip height across the 1 m cell centred on
    x, z (two crossing rays at each height; the runner's knee test, asked here without its
    process-wide cache so the runner's own answers stay as they are)."""
    r = 4.5
    for h in (y + KNEE, y + HIP):
        if not (mesh.visible((x - r, h, z), (x + r, h, z)) and mesh.visible((x, h, z - r), (x, h, z + r))):
            return True
    return False


def ring_clear(ctx, spot):
    """The spot's cell and its eight neighbours: walkable and not filled by the collision mesh
    (stair cells are left out of the knee test, as everywhere)."""
    nav = _nav(ctx)
    if nav is None:
        return True
    try:
        gx, gy, gz = ctx.map.to_game(spot)
        mesh = getattr(ctx.map, 'mesh', None)
        for dx in (-10.0, 0.0, 10.0):
            for dz in (-10.0, 0.0, 10.0):
                n = nav.node_at(gx + dx, gy, gz + dz)
                if n is None:
                    return False
                x, y, z = nav.pos(n)
                if abs(y - gy) > 12.0:
                    return False
                if mesh is not None and nav.kind(n) not in STAIR_KINDS and _cell_filled(mesh, x, y, z):
                    return False
    except Exception:
        return False
    return True


def _spot_for(ctx, choke, rng):
    me = ctx.me
    base = me.pos.yaw_to(choke) + math.pi          # back toward the bot's side
    for _ in range(8):
        ang = base + rng.uniform(-0.9, 0.9)
        r = rng.uniform(*BACK_M)
        cand = Vec3(choke.x + math.cos(ang) * r, choke.y + math.sin(ang) * r, choke.z)
        spot = ctx.map.nearest_walkable(cand)
        if spot is None or spot.dist2d(choke) < BACK_M[0] - 0.5 or spot.dist2d(choke) > BACK_M[1] + 1.5:
            continue
        if abs(spot.z - choke.z) > 3.0:
            continue
        eye = Vec3(spot.x, spot.y, spot.z + 1.0)
        if not ctx.map.line_of_sight(eye, Vec3(choke.x, choke.y, choke.z + 1.0)):
            continue
        if ring_clear(ctx, spot):
            return spot
    return None


# ------------------------------------------------------------------ hunt side
def _on_lane(ctx, spot):
    """A bot with a lane (brain/lanes.py) holds doors in its own corridor only, where the hold
    state lets it sit (lanes.off_lane); the hunt state takes the spot as it is."""
    route = getattr(ctx, 'route', None)
    if route is None:
        return True
    from . import lanes
    try:
        return lanes._lane_distance(route, spot) <= lanes.CORRIDOR_M - 2.0
    except Exception:
        return False


def option(ctx, p):
    """(weight, 'door', spot) for the hunt state's table, or None."""
    if not _on() or ctx.late_round() or ctx.last_alive():
        return None
    m = memory(ctx)
    now = ctx.now
    if now < m.cool_until or not m.places:
        return None
    rng = m.rng
    places = [q for q, _t in m.places if q.dist2d(ctx.me.pos) < MAX_TRAVEL_M]
    if not places:
        return None
    key = _map_key(ctx)
    for place in rng.sample(places, min(3, len(places))):
        cands = [c for c in chokes_near(ctx, place)
                 if m.used.get(_tile(c), -1.0) < now and _taken.get((key, _tile(c)), -1.0) < now]
        if not cands:
            continue
        choke = rng.choice(cands)
        spot = _spot_for(ctx, choke, rng)
        if spot is not None and not _on_lane(ctx, spot):
            spot = None                                          # another lane's door
        if spot is None:
            m.used[_tile(choke)] = now + CHOKE_COOL_S / 2.0    # no good spot there: leave it a while
            continue
        m.pending = (spot, choke, _tile(choke))
        return (1.5 + 2.0 * p.patience, 'door', spot)
    m.cool_until = now + 10.0                                   # nothing near: look again later
    return None


def arrived(ctx, hunt):
    """The hunt state reached its door spot: hold it (True) unless the rules say no."""
    m = memory(ctx)
    if m.pending is None or hunt.dest is None or not ctx.nav.arrived(ctx.me.pos, 2.0):
        return False
    if hunt.dest.dist2d(m.pending[0]) > 2.5:     # the bot's lane moved the goal: not this door
        m.pending = None
        return False
    if ctx.late_round() or ctx.last_alive():
        m.pending = None
        return False
    m.holding = m.pending
    m.pending = None
    return True


def shape_hold(ctx, hold):
    """HoldState.enter on a door spot: crouched, facing the choke, HOLD_S long."""
    m = memory(ctx)
    h = m.holding
    hold.door = False
    if h is None:
        return False
    spot, choke, tile = h
    now = ctx.now
    if ctx.me.pos.dist2d(spot) > 2.5 or hold.until <= now:
        m.holding = None                 # the state's own rules said no hold here (late, lanes, roles)
        return False
    lo, hi = CAMPER_S if ctx.persona.key in CAMPERS else HOLD_S
    hold.until = now + m.rng.uniform(lo, hi)
    hold.spot = spot
    hold.face = ctx.me.pos.yaw_to(choke)
    from .interface import Stance
    hold.stance = Stance.CROUCH
    m.cool_until = hold.until + COOL_S
    m.used[tile] = hold.until + CHOKE_COOL_S
    _taken[(_map_key(ctx), tile)] = hold.until
    hold.door = True
    return True


def should_leave(ctx, hold):
    """A door hold ends at once when the bot becomes the last one alive."""
    if not getattr(hold, 'door', False):
        return False
    if ctx.last_alive() or ctx.late_round():
        hold.door = False
        memory(ctx).holding = None
        return True
    if ctx.now >= hold.until:
        hold.door = False
        memory(ctx).holding = None
    return False

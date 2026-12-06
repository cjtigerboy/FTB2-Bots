"""Demolition objective play for one bot: pick up, carry, plant, defuse, drop.

The runner owns one ``Demolition`` per bot. It feeds it the host's BombState (class 5) updates
and the bot's own position, asks ``goal(now, pos, soldiers)`` what the bot should be doing, and
sends what ``messages(now)`` returns. Nothing here touches the link or the soldier fields; the
runner turns a Goal into movement and the outputs into wire messages (hook lines at the end of
this docstring).

Wire facts (capture play-20261116-022802, the real client soldier 102, a Mercenary):
- Bomb is app message 24 (DME kind 2, id 24 = registration order), 16 bytes, reliable, block
  flags 4, client to host: ``f32 x, y, z; u16 sender seal object; u8 request; u8 0``.
  Pickup at 602.23 s: ``00000000 00000000 00000000 6600 02 00`` (position zero), answered
  30 ms later by BombState state=2 holder=102. Plant at 633.10 s:
  ``31c9aa43 000888c1 f707d443 6600 03 00`` = (341.572, -17.004, 424.062), the soldier's own
  position; answered by BombState pos=(341.572, -17.004, 424.062) state=3. Same again at
  821.23 (pickup) and 762.72 (plant at (322.489, -17.004, 425.885)). net-interface 2f's
  "u16 holder obj, u16 state" is the same bytes read with the request and pad as one u16.
- Plant sequence as the real client sent it: arrive and stand still (sticks zero) 5.0-5.6 s
  with NO body state record during the hold (record counter 1 -> 2 across the whole hold), then
  the plant request, then the body record [39, 0, n] 10-20 ms after the host's state 3, plus
  its own round score (field 14) +2; 2.5-2.6 s later the stance record again. So the record 39
  is the use animation after the plant, not a progress indicator. ``record_during_hold=True``
  sends [39, 0] at the start of the hold instead (the cross-check reading), for a live test.
- Pickup: the real client asked while running at the bomb from 33-35 units by its last sent
  position (positions lag up to about 0.1 s at 55 units/s). The bots ask inside PICKUP_RANGE
  (15, the item pickup range), which is always inside what the real client used.
- Fuse: state 3 -> 5 after 30.8 s (client), 30.0 s and 35.4 s (host captures). FUSE = 30.
- Defuse and drop: not captured. Defuse = 5.0 s standing within 25 units of the bomb, then
  request 4 with the bomb's own position (the handler needs state 3; sending the bomb's
  position keeps it where it lies whatever the handler does with it), then the record [39, 0]
  as after a plant. Drop = request 1 with the soldier's position, sent at death.

Who attacks: both teams. Demolition has one bomb in the middle (nav point StartBomb, the
BombObject's spawn (146.74, -16.9, -21.07) in every capture) and each team plants at the other
team's base. Evidence: Clayton's SEAL soldier (mask 0x40000001) carried it and planted at
(255.1, -9.0, -487.4) and (270.0, -9.0, -489.6), next to the Mercenary spawns (nav side 1,
z about -484, terrorist_tent); the Mercenary client 102 (0x80000100) planted at (341.6, -17.0,
424.1) and (322.5, -17.0, 425.9), next to the SEAL spawns (nav side 0, z about +398,
seal_tent). So a bot's own base is nav side 0 for SEALs and 1 for Mercenaries (the runner's
pick_spawn rule), it plants at the other side's base and defends its own; a planted bomb
belongs to the base it lies nearest to. The base's plant spots are the captured plant
positions where known (Silent Canyon), else the base tent's MPBOMB node from the nav data
(mp-actions.json: MPBOMB at terrorist_tent / seal_tent, range 15, elevation 15). The captured
spots lie 22-78 units from the tent nodes, so the node alone is only a fallback.

Roles (per bot, drawn each round from a seeded rng and the persona's aggression and
objective_focus): carrier (goes for the bomb), escort (stays with the bomb or its carrier,
guards a planted bomb), defend (holds a cover spot near the own base, defuses), hunt (no
objective goal, the brain hunts; still grabs a bomb lying close by and defuses when close).
Whoever ends up holding the bomb carries it to a plant spot, whatever the role.

Hooks for HuntBot (runner/bot_runner.py):
  __init__:     self.demo = Demolition.for_bot(None, self.team_mask, nav, identity.persona, rng)
  spawn:        self.demo.set_seal(seal)
  on_message:   Bomb app -> demo.on_bomb_message(m.body, now); BombState FieldUpdate /
                ObjectUpdate (cls 5) -> demo.on_bomb_state(d.fields, now, full=ObjectUpdate)
  new_round:    demo.new_round(now)
  walk/decide:  g = demo.goal(now, self.pos, self.remotes); steer by g; then send
                demo.messages(now, record_free=self.record_free(now))
  take_hit:     demo.on_hit(now)
  die:          send demo.on_death(self.pos, now) before the death fields
"""

import json
import math
import random
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from ftb2proto.messages import build_dme

# --- wire -----------------------------------------------------------------------------------
BOMB_APP_ID = 24            # captured: client 102's pickup and plant requests
BOMB_BFLAGS = 4             # app messages ride block flags 4 (capture)
BOMB_FORMAT = "<fffHBB"     # x, y, z, sender seal object, request, pad
BOMB_SIZE = 16

REQ_DROP, REQ_PICKUP, REQ_PLANT, REQ_DEFUSE, REQ_MOVE = 1, 2, 3, 4, 6
GROUND, CARRIED, PLANTED, DEFUSED, EXPLODED = 1, 2, 3, 4, 5
BOMB_ITEM = 154             # field 31 = 154 on a death: killed by the bomb
USE_STATE = 39              # body state record "use" (plant / defuse animation)
USE_ARG = 0                 # both captured plants sent [39, 0, n]

SEAL_MASK = 0x40000001
MERC_MASK = 0x80000100

# --- rules and timings (game units: 10 per metre; y is up) --------------------------------------
PICKUP_RANGE = 15.0         # item pickup range (dynamics.rdr)
PICKUP_ELEV = 15.0
PLANT_RANGE = 15.0          # MPBOMB action point range and elevation
PLANT_ELEV = 15.0
DEFUSE_RANGE = 25.0         # bomb defuse range sideways and up/down
DEFUSE_ELEV = 25.0
PLANT_TIME = 5.0
DEFUSE_TIME = 5.0
FUSE = 30.0                 # host-timed, from the plant
FUSE_MARGIN = 0.3           # the request must reach the host before the fuse ends
USE_ANIM = 2.5              # the stance record followed the [39] record 2.5-2.6 s later
ARRIVE = 4.0                # stop this close to the chosen spot before starting a hold
STUCK_TIME = 2.0            # inside range but no closer for this long: start the hold anyway
HOLD_DRIFT = 3.0            # moving further than this from where the hold began aborts it
HIT_COOLDOWN = 1.0          # after a hit the hold restarts no sooner than this
REQUEST_RETRY = 1.5         # resend an unanswered request after this long
REFUSED_PER_SPOT = 2        # unanswered plants at one spot before it counts as bad for the match
RUN_SPEED = 58.0            # units/s, measured forward run
PATH_FACTOR = 1.3           # straight line to path length, when no path function is given
NEAR_BOMB = 150.0           # any role grabs a lying bomb this close (15 m)
HUNTER_DEFUSE = 300.0       # a hunter defuses only from this close
ETA_KEEP_S = 2.0            # FTB248: a path length to the bomb is kept this long (it was searched for on every step)
ETA_STAGGER_S = 0.08        # ... and the bots of a team take their first search this far apart, by soldier number
ESCORT_RADIUS = 60.0        # escorts keep within this of the bomb or its carrier
GUARD_RADIUS = 80.0         # guards of a planted bomb
DEFEND_RADIUS = 25.0
# Holding a spot is time-limited (live run-20261116-062549: defenders and escorts held all
# round, the brain lost its paths and the match stalled at 0.6 kills a minute): defenders hold
# their post for the first 25-45 s of a round, escorts cover a lying bomb for the first 30 s;
# after that they play normally unless the bomb needs them (carrier, planted at our base).
DEFEND_SECONDS = (25.0, 45.0)
ESCORT_SECONDS = 30.0
BLAST_SAFE = 250.0          # assumed safe distance from the bomb (blast radius not traced)
LEAVE_AT = 6.0              # guards leave the bomb when this little fuse is left

ROLES = ("carrier", "escort", "defend", "hunt")

WORK = Path(__file__).resolve().parents[3]
TACTICAL = WORK / "sp" / "data" / "tactical.json"

# Plant positions the host accepted in the captures, per map and base side (0 SEAL base end,
# 1 Mercenary base end, the nav spawn sides).
CAPTURED_PLANTS = {
    "poppy-field": {
        0: [(341.572, -17.004, 424.062), (322.489, -17.004, 425.885)],    # Mercenary client 102
        1: [(255.067, -8.965, -487.376), (270.046, -8.965, -489.562)],    # Clayton's SEAL (host)
    },
}


# --- message helpers ------------------------------------------------------------------------
def bomb_payload(pos, obj, request):
    """The 16-byte Bomb request body."""
    x, y, z = pos if pos is not None else (0.0, 0.0, 0.0)
    return struct.pack(BOMB_FORMAT, float(x), float(y), float(z), obj & 0xFFFF, request & 0xFF, 0)


def bomb_message(pos, obj, request):
    """The whole DME block payload ([len][0x50][kind 2][id 24] + body), as build_dme makes it."""
    return build_dme(2, BOMB_APP_ID, bomb_payload(pos, obj, request))


@dataclass
class BombRequest:
    pos: Tuple[float, float, float]
    obj: int
    request: int
    pad: int = 0


def parse_bomb_payload(body):
    if len(body) < BOMB_SIZE:
        return None
    x, y, z, obj, req, pad = struct.unpack_from(BOMB_FORMAT, body, 0)
    return BombRequest((x, y, z), obj, req, pad)


def send_host_only(link, data, bflags=BOMB_BFLAGS):
    """Bomb requests go to the host only (Link.send_reliable would copy app messages to every
    peer). Uses the link's host channel directly, with the same reliable bookkeeping."""
    link.send_host([data], bflags)


def side_of_mask(mask):
    mask &= 0xFFFFFFFF
    if mask == SEAL_MASK:
        return 0
    if mask == MERC_MASK:
        return 1
    raise ValueError("unknown team mask %#x" % mask)


def hdist(a, b):
    return math.hypot(a[0] - b[0], a[2] - b[2])


def in_range(a, b, flat, elev):
    return hdist(a, b) <= flat and abs(a[1] - b[1]) <= elev


# --- map data -------------------------------------------------------------------------------
@dataclass
class Sites:
    """Where things are for Demolition on one map (game units)."""
    map_id: str
    start: Tuple[float, float, float]
    spots: Dict[int, List[Tuple[float, float, float]]]        # plant spots of each base side
    cover: Dict[int, List[Tuple[float, float, float]]] = field(default_factory=dict)
    tents: Dict[int, Tuple[float, float, float]] = field(default_factory=dict)
    source: str = ""
    # plant_at_target (FTB179): the sides whose spots are stand points at the target structure,
    # and for each such spot the point of the structure the planter faces (x, z)
    at_target: set = field(default_factory=set)
    faces: Dict[Tuple[float, float, float], Tuple[float, float]] = field(default_factory=dict)

    def plant_range(self, side):
        """How near its spot a carrier starts the plant (game units)."""
        return TARGET_PLANT_RANGE if side in self.at_target else PLANT_RANGE

    def face_of(self, spot):
        return self.faces.get(tuple(spot)) if spot is not None else None

    def reach(self, side):
        """site_reach: how far from the side's tent node a plant request is sent (game units)."""
        if side in self.at_target:
            return None                              # at the target only, never from the open
        got = ACCEPTED_PLANT_DIST.get(self.map_id, {}).get(side)
        # FTB162: never farther out than this site has ever accepted (Silent Canyon side 1: 27
        # units, inside the edge ring); a site with no accepted plant yet has no reach rule
        return got if got else None

    def proven(self, side):
        """Accepted plant positions of this site (nearest tent), FTB162."""
        tent = (self.tents or {}).get(side)
        if tent is None or side in self.at_target:
            return []
        out = []
        for p in PROVEN_PLANTS.get(self.map_id, []):
            near = min(self.tents, key=lambda s: hdist(p, self.tents[s]))
            if near == side:
                out.append(tuple(p))
        return out

    def centre(self, side):
        pts = self.spots[side]
        return tuple(sum(p[k] for p in pts) / len(pts) for k in range(3))

    def base_of(self, pos):
        """The base side a position (a planted bomb) belongs to: the nearer base."""
        return min((0, 1), key=lambda s: hdist(pos, self.centre(s)))

    @classmethod
    def from_nav(cls, nav, tactical_path=TACTICAL):
        """Tents and StartBomb from nav.points("DEM"), each tent given to the side whose spawns
        are nearest; plant spots from CAPTURED_PLANTS else the tent node; cover cells from
        tactical.json (read only)."""
        map_id = getattr(nav, "map_id", "")
        pts = nav.points("DEM")
        start = next(((p["x"], p["y"], p["z"]) for p in pts if p["name"] == "StartBomb"), None)
        centroids = {}
        for side in (0, 1):
            sp = nav.spawns("DEM", side=side)
            if sp:
                centroids[side] = (sum(s["x"] for s in sp) / len(sp), 0.0, sum(s["z"] for s in sp) / len(sp))
        tents, names = {}, {}
        for p in pts:
            if "tent" not in p["name"].lower() or not centroids:
                continue
            pos = (p["x"], p["y"], p["z"])
            side = min(centroids, key=lambda s: hdist(pos, centroids[s]))
            tents[side], names[side] = pos, p["name"]
        if map_id in CAPTURED_PLANTS:
            spots = {s: list(v) for s, v in CAPTURED_PLANTS[map_id].items()}
            source = "captured plants"
        else:
            # beside the tent, not on its node: the node is inside the tent model and planters
            # ended up in it (Clayton, 2026-11-16). On Silent Canyon real players planted about
            # 7 m from the node. Walkable ring points with room around them first; the node
            # itself stays the last candidate (a refused plant moves on: _plant_refused)
            try:
                from runner.sight import load_mesh
                mesh = load_mesh(map_id) if map_id else None
            except Exception:
                mesh = None
            spots = {s: (edge_spots(nav, t, mesh=mesh) if _on("plant_edge") else []) + [t] for s, t in tents.items()}
            if _on("site_reach") and mesh is not None:
                from runner import levels
                for s, t in tents.items():
                    # the node is a stand point only if a body can stand there (FTB160: Market Day's
                    # MERC tent node sits in a crate pocket) or nothing else exists
                    if len(spots[s]) > 1 and (levels.cluttered(mesh, *t) or levels.mesh_blocked(mesh, *t)):
                        spots[s] = [p for p in spots[s] if p != t]
            source = "beside the nav tent nodes"
        cover = {0: [], 1: []}
        try:
            with open(tactical_path, encoding="utf-8") as fh:
                tac = json.load(fh)["maps"].get(map_id, {}).get("DEM", {})
            for o in tac.get("objectives", ()):
                for side, name in names.items():
                    if o.get("name") == name:
                        cover[side] = [tuple(c) for c in o.get("cover", ())]
        except (OSError, ValueError, KeyError):
            pass
        sites = cls(map_id, start, spots, cover, tents, source)
        try:
            from runner.sight import load_mesh
            sites.mesh = load_mesh(map_id) if map_id else None   # site_reach: floor checks
        except Exception:
            sites.mesh = None
        if _on("plant_at_target") and sites.mesh is not None:
            from runner import targets
            for s, t in tents.items():
                got = targets.target_spots(nav, sites.mesh, t, start)
                if got:
                    spots[s] = [p for p, _ in got]
                    sites.faces.update({tuple(p): f for p, f in got})
                    sites.at_target.add(s)
            if sites.at_target:
                sites.source = "at the target structure (sides %s); %s" % (sorted(sites.at_target), source)
        if sites.start is None and 0 in spots and 1 in spots:
            a, b = sites.centre(0), sites.centre(1)
            sites.start = tuple((a[k] + b[k]) / 2 for k in range(3))
        return sites


# --- goals and outputs ----------------------------------------------------------------------
@dataclass
class Goal:
    """What the bot should do now.

    kind: "none"   no objective goal, the brain plays as usual
          "move"   go to point; done once within radius (pickup, carry, chase a carrier)
          "hold"   stay within radius of point (defend, escort, guard); fight from there
          "plant" / "defuse"  stand still where you are, no firing; remaining = hold seconds
          "use"    stand still through the use animation after a plant or defuse
          "avoid"  get away from the bomb, to point
    busy: True while the bot must not move or shoot (plant, defuse, use).
    """
    kind: str = "none"
    point: Optional[Tuple[float, float, float]] = None
    radius: float = 0.0
    remaining: float = 0.0
    role: str = "hunt"
    reason: str = ""
    busy: bool = False
    face: Optional[Tuple[float, float]] = None   # (x, z) to look at while busy (the target's crates)


@dataclass
class Out:
    """One thing to send.

    kind "bomb":   data = the DME block (bomb_message), send reliable to the host only with
                   bflags (send_host_only)
    kind "record": body state record: send field 36 = Record.make(state, arg)
    kind "stance": the use animation is over: send the stance record again
    kind "score":  add points to the own round score and send the score fields
    kind "note":   text for the bot's log only (nothing on the wire)
    """
    kind: str
    data: bytes = b""
    bflags: int = BOMB_BFLAGS
    host_only: bool = True
    request: int = 0
    state: int = 0
    arg: int = 0
    points: int = 0
    text: str = ""


# site_reach (FTB160): how far from a site's tent node the host has ACCEPTED plants (game units,
# planter's feet to the node, at the accepted request), per map and base side. Measured from every
# accepted plant we have: Silent Canyon (poppy-field) side 0: 73-88 (captured 341/424, 322/426;
# rig run 1 333/427, rig 142331 323/427 and 333/427), side 1: 20-27 (captured; rig 255/-489);
# Market Day (morocco-market) both sides 51-53 (rig 140417 and Clayton's session 14:57). No plant
# has been refused anywhere, so these are lower bounds of the real reach, not its edge: the site
# behaves as an area around the node, not the 25-unit action point of the single-player data.
# The reach used is 80 % of the largest accepted distance per side; a map without measurements
# uses REACH_DEFAULT (80 % of the smallest per-map maximum, Market Day's 53).
ACCEPTED_PLANT_DIST = {
    "poppy-field": {0: 88.0, 1: 27.0},
    "morocco-market": {0: 53.0, 1: 53.0},
}
# FTB162: every position where the host ACCEPTED a plant (rig runs and Clayton's sessions); each
# is given to its nearest tent at load and becomes the carrier's first choice. Adding to this list
# is a reviewed step from the run cards ("plant accepted at" notes).
PROVEN_PLANTS = {
    "poppy-field": [(341.572, -17.004, 424.062), (322.489, -17.004, 425.885), (333.0, -17.0, 427.0),
                    (323.0, -17.0, 427.0), (255.067, -8.965, -487.376), (270.046, -8.965, -489.562),
                    (255.0, -9.0, -489.0)],
    "morocco-market": [(1244.0, 32.0, 179.0), (738.0, 46.0, 1425.0), (752.0, 46.0, 1385.0),
                       (753.0, 46.0, 1388.0)],
}
TARGET_PLANT_RANGE = 8.0       # plant_at_target: a carrier plants only this near its stand point at the crates
TARGET_ARRIVE_M = 0.4          # ... the brain's walk to it ends this near (metres)
TARGET_AT = 2.5                # plant_snug (FTB212): ... and the plant starts this near it (units), or after STUCK_TIME without progress
DEFUSE_AT_M = 0.4              # plant_snug: the defuser's walk ends at the bomb's own place (metres), where its planter stood
TARGET_PICK = 150.0            # ... and takes one of the stand points nearest to it from this far out
PLACES_PER_CARRY = 3           # at most this many places tried per carry, then hold at the best one
REACH_SHARE = 0.8
REACH_DEFAULT = 0.8 * 53.0
SETTLE_M = 8.0                 # a carrier within this of the site node ...
SETTLE_S = 5.0                 # ... for this long without planting: plant here if inside reach, else the nearest edge spot
EDGE_RINGS = (50.0, 70.0)     # units from the tent node (Silent Canyon's real plants: about 70)
EDGE_CLEAR = 1                # metres of nav clearance a plant stand point needs


def edge_spots(nav, tent, keep=2, mesh=None):
    """Walkable points around a tent node on its floor, with room around them, nearest ring
    first; at most `keep`."""
    out = []
    x, y, z = tent
    for r in EDGE_RINGS:
        for k in range(8):
            a = k * math.pi / 4.0
            px, pz = x + math.cos(a) * r, z + math.sin(a) * r
            try:
                if not nav.is_walkable(px, y, pz):
                    continue
                h = nav.height_at(px, pz, y)
                n = nav.node_at(px, h, pz)
                if h is None or abs(h - y) > 15.0 or n is None or nav.clearance(n) < EDGE_CLEAR:
                    continue
                if mesh is not None:
                    from runner import levels
                    if levels.cluttered(mesh, px, h, pz, nav):
                        continue                 # crates the nav grid does not have
            except Exception:
                continue
            out.append((px, h, pz))
            if len(out) >= keep:
                return out
    return out


def _on(name):
    try:
        from brain import switches
        return switches.on(name)
    except ImportError:
        return True


def pick_role(rng, persona):
    """Weighted draw from the persona: objective players carry, aggressive killers hunt,
    patient ones defend. Never everyone on the bomb."""
    agg = float(getattr(persona, "aggression", 0.5))
    foc = float(getattr(persona, "objective_focus", 0.5))
    pat = float(getattr(persona, "patience", 0.3))
    w = {
        "carrier": 0.15 + 1.6 * foc * foc * (0.5 + 0.5 * agg),
        "escort": 0.15 + 0.6 * foc * (1.0 - 0.4 * agg),
        "defend": 0.1 + 0.6 * (1.0 - agg) * (0.3 + 0.5 * foc + 0.5 * pat),
        "hunt": 0.15 + 1.4 * agg * (1.0 - foc),
    }
    return rng.choices(ROLES, weights=[w[r] for r in ROLES])[0]


class Demolition:
    def __init__(self, seal, team_mask, sites, persona=None, rng=None, path_len=None,
                 record_during_hold=False):
        self.seal = seal
        self.mask = team_mask & 0xFFFFFFFF
        self.side = side_of_mask(self.mask)          # own base side
        self.sites = sites
        self.persona = persona
        self.rng = rng or random.Random()
        self.path_len = path_len                     # callable(a, b) -> units, or None
        self.record_during_hold = record_during_hold
        # bomb as the host last said
        self.state = None
        self.pos = sites.start
        self.holder = 0
        self.defuser = 0
        self.plant_t = None
        self.requests_seen = []                      # Bomb requests received (host side only)
        self.outbox = []
        self.new_round(0.0)

    @classmethod
    def for_bot(cls, seal, team_mask, nav, persona, rng, **kw):
        """Sites from the nav map and a private rng seeded from the bot's."""
        def path_len(a, b):
            p = nav.find_path(a, b)
            return nav.path_length(p) if p else None
        return cls(seal, team_mask, Sites.from_nav(nav), persona,
                   random.Random(rng.getrandbits(32)), path_len, **kw)

    def set_seal(self, seal):
        self.seal = seal

    # -- round ----------------------------------------------------------------------------
    def new_round(self, now):
        """A new round: the bot is alive, the action state is cleared, the role re-drawn."""
        self.alive = True
        self.role = pick_role(self.rng, self.persona)
        self.round_t0 = now
        self.defend_for = self.rng.uniform(*DEFEND_SECONDS)
        spots = self.sites.spots.get(1 - self.side) or [self.sites.start]
        bad = getattr(self, "bad_spots", set())      # refused earlier this match (_plant_refused)
        good = [s for s in spots if tuple(s) not in bad]
        node = (getattr(self.sites, "tents", {}) or {}).get(1 - self.side)
        if _on("site_reach") and node is not None and len([s for s in good if tuple(s) != tuple(node)]) > 0:
            good = [s for s in good if tuple(s) != tuple(node)]   # the node only as the last resort
        if _on("site_reach") and hasattr(self.sites, "proven"):
            proven = [p for p in self.sites.proven(1 - self.side) if p not in bad]
            if proven:
                good = proven                        # accepted before: the first choice (FTB162)
        self.places = []                             # places tried this carry
        self.__dict__.pop("settle_t", None)
        self.near_pick = False
        if good:
            self.spot = self.rng.choice(good)        # where this bot plants this round
        elif not getattr(self, "no_plant", False) and self.__dict__.get("spot") is None:
            self.spot = self.rng.choice(spots)
        cover = self.sites.cover.get(self.side) or []
        centre = self.sites.centre(self.side) if self.sites.spots.get(self.side) else self.sites.start
        near = [c for c in cover if hdist(c, centre) <= 150.0] or cover
        self.post = self.rng.choice(near) if near else centre     # defender's post
        self.action = None                           # "plant" | "defuse" | "use"
        self.hold_t0 = None
        self.hold_pos = None
        self.cool_until = -1.0
        self.pending = None                          # (request, time sent, tries)
        self.use_until = None
        self.best = None                             # (distance, time) progress toward the spot
        self.planted_by_me = False
        self.last_goal = Goal(role=self.role)
        self.outbox = []                             # nothing from the last round carries over (a use record 39 after the reset left a bot in the plant pose)

    def set_live(self, live, now=None):
        """live_requests (FTB177): the runner says whether the round is in play (GameState phase
        3). Round over (4), match over (6, 7), lobby (1) and loading (2) are not: the host takes
        no plant, defuse or pickup then, so a countdown in progress is dropped and nothing is
        asked until the next round is live (cloud runs 012633 Getaway and 015213 Rockslide: 27
        plant requests sent after the round or the match had ended, none answered)."""
        live = bool(live)
        if live == getattr(self, "live", True):
            return
        self.live = live
        if not live and _on("live_requests"):
            if self.action in ("plant", "defuse") or self.pending is not None:
                self.outbox.append(Out("note", host_only=False, text="round not in play: %s dropped" % (
                    self.action or "request")))
            self._stop_action()
            self.pending = None

    # -- inputs ---------------------------------------------------------------------------
    def on_bomb_state(self, fields, now, full=False):
        """BombState (class 5) fields as (index, value) pairs or a dict: 0 pos, 1 state,
        2 holder, 3 defuser. full=True for an ObjectUpdate (a new bomb: all fields)."""
        f = dict(fields)
        old = self.state
        if full:
            self.plant_t = None
        if 0 in f:
            self.pos = tuple(f[0])
        if 2 in f:
            self.holder = f[2]
        if 3 in f:
            self.defuser = f[3]
        if 1 in f:
            self.state = f[1]
        if self.state == PLANTED and (old != PLANTED or self.plant_t is None):
            self.plant_t = now                       # the host starts the fuse at the plant
        elif self.state in (GROUND, CARRIED):
            self.plant_t = None
        p = self.pending
        if p is not None:
            req = p[0]
            if req == REQ_PICKUP and self.state == CARRIED:
                self.pending = None                  # ours or someone else's: either way done
            elif req == REQ_PLANT and self.state == PLANTED:
                self.pending = None
                self.planted_by_me = True
                node = (getattr(self.sites, "tents", {}) or {}).get(1 - self.side)
                at = self.pos or (0.0, 0.0, 0.0)
                self.outbox.append(Out("note", host_only=False, text="plant accepted at (%.0f, %.0f, %.0f), %.0f units from the node" % (
                    at[0], at[1], at[2], hdist(at, node) if node else -1.0)))
                self._use_done(now, points=2)        # captured: [39, 0] and score +2
            elif req == REQ_DEFUSE and self.state == DEFUSED:
                self.pending = None
                self._use_done(now, points=0)        # defuse score not captured
            elif req in (REQ_PLANT, REQ_DEFUSE) and self.state in (EXPLODED, DEFUSED, GROUND):
                self.pending = None
                self._stop_action()

    def on_bomb_message(self, body, now):
        """A Bomb request arrived (only a host receives these). Kept for logs and tests."""
        r = parse_bomb_payload(body)
        if r is not None:
            self.requests_seen.append((now, r))
        return r

    def on_hit(self, now):
        """A hit interrupts a plant or defuse countdown (it restarts from zero)."""
        if self.action in ("plant", "defuse") and self.pending is None:
            self._stop_action()
            self.cool_until = now + HIT_COOLDOWN

    def on_death(self, pos, now):
        """The bot died. A carrier drops the bomb where it fell (request 1). Returns the
        outputs to send now (not queued)."""
        self.alive = False
        out = []
        if self.carrying and pos is not None:
            out.append(Out("bomb", bomb_message(pos, self.seal, REQ_DROP), request=REQ_DROP))
        self._stop_action()
        self.pending = None
        return out

    # -- state ----------------------------------------------------------------------------
    @property
    def carrying(self):
        return self.state == CARRIED and self.seal is not None and self.holder == self.seal

    def bomb_where(self, soldiers=None, me=None):
        """The bomb's position now: its own field, or its carrier's position."""
        if self.state == CARRIED:
            if self.carrying and me is not None:
                return tuple(me)
            r = (soldiers or {}).get(self.holder)
            if r is not None and getattr(r, "seen", True):
                return (r.x, r.y, r.z)
        return self.pos

    def holder_team(self, soldiers):
        """'own', 'enemy' or None (unknown) for the soldier carrying the bomb."""
        if self.state != CARRIED:
            return None
        if self.carrying:
            return "own"
        r = (soldiers or {}).get(self.holder)
        mask = getattr(r, "team_mask", 0) & 0xFFFFFFFF if r is not None else 0
        if mask in (SEAL_MASK, MERC_MASK):
            return "own" if mask == self.mask else "enemy"
        return None

    def fuse_left(self, now):
        if self.state != PLANTED or self.plant_t is None:
            return None
        return FUSE - (now - self.plant_t)

    def eta(self, pos, point, within=0.0, now=None):
        """Seconds to run from pos to within `within` of point.

        FTB248 (switch eta_keep): with now given, the path length is searched for at most every
        ETA_KEEP_S and in between the kept length is moved by the change of the straight
        distance. The fuse rule asked on every step of every defender while a bomb lay at their
        base, one whole path search each time: the fleet stood still for most of the fuse
        (rig card, Tripwire: loop passes of 96 to 171 ms for the 20 s after a plant). The first
        search of each bot comes up to half a second after the first question, by its soldier
        number, with the straight-line guess until then, so a team does not search in one pass."""
        d = None
        if self.path_len is not None:
            if now is None or not _on("eta_keep"):
                try:
                    d = self.path_len(pos, point)
                except Exception:
                    d = None
            else:
                d = self._kept_length(pos, point, now)
        if d is None:
            d = hdist(pos, point) * PATH_FACTOR
        return max(0.0, d - within) / RUN_SPEED

    def _kept_length(self, pos, point, now):
        k = getattr(self, "_eta_kept", None)
        if k is None or hdist(k["point"], point) > 1.0 or not 0.0 <= now - k["asked"] < 60.0:
            lag = (int(self.seal or 0) // 100) % 8 * ETA_STAGGER_S
            k = self._eta_kept = {"point": tuple(point), "asked": now, "due": now + lag, "d": None, "line": 0.0}
        if now >= k["due"]:
            try:
                k["d"] = self.path_len(pos, point)
            except Exception:
                k["d"] = None
            k["line"] = hdist(pos, point)
            k["due"] = now + ETA_KEEP_S
            k["asked"] = now
        if k["d"] is None:
            return None
        return max(0.0, k["d"] + hdist(pos, point) - k["line"])

    def can_defuse(self, now, pos):
        """The fuse rule: reach the bomb and finish the 5 s defuse before the fuse ends (a
        defender must be at the bomb with 5 s left)."""
        left = self.fuse_left(now)
        if left is None:
            return False
        if self.action == "defuse" and self.hold_t0 is not None:
            need = DEFUSE_TIME - (now - self.hold_t0)
        else:
            travel = 0.0 if in_range(pos, self.pos, DEFUSE_RANGE, DEFUSE_ELEV) else self.eta(pos, self.pos, DEFUSE_RANGE * 0.5, now=now)
            need = travel + DEFUSE_TIME
        return need + FUSE_MARGIN <= left

    # -- decisions ------------------------------------------------------------------------
    def goal(self, now, pos=None, soldiers=None):
        """What to do now. pos = the bot's (x, y, z); soldiers = obj -> object with x, y, z,
        team_mask (the runner's Remote). Also advances plant / defuse / pickup and queues the
        requests for messages()."""
        if pos is None:
            return self.last_goal
        g = self._decide(now, tuple(pos), soldiers or {})
        g.role = self.role
        self.last_goal = g
        return g

    def _decide(self, now, me, soldiers):
        if self.seal is None:
            return Goal(reason="no soldier yet")
        if not getattr(self, "live", True) and _on("live_requests"):
            if self.action == "use" and self.alive:
                return self._use_goal(now)             # the pose after an accepted plant ends as usual
            return Goal(reason="round not in play")
        if not self.alive or self.state in (None, DEFUSED, EXPLODED):
            if self.action == "use" and self.alive:
                return self._use_goal(now)
            self._stop_action()
            return Goal(reason="no live bomb")
        if self.action == "use":
            return self._use_goal(now)
        if self.carrying:
            return self._carry(now, me)
        if self.action == "plant":
            self._stop_action()                      # lost the bomb mid-plant
        if self.state == GROUND:
            return self._ground(now, me)
        if self.state == CARRIED:
            return self._carried(now, me, soldiers)
        if self.state == PLANTED:
            return self._planted(now, me)
        return Goal(reason="bomb state %s" % self.state)

    def _ground(self, now, me):
        bomb = self.pos
        d = hdist(me, bomb)
        if self.pending and self.pending[0] == REQ_PICKUP:
            if now - self.pending[1] < REQUEST_RETRY:
                return Goal("move", bomb, 0.0, reason="pickup asked")
            self.pending = None
        wants = self.role == "carrier" or d <= NEAR_BOMB
        if wants and in_range(me, bomb, PICKUP_RANGE, PICKUP_ELEV):
            self._request(now, REQ_PICKUP, None)
            return Goal("move", bomb, 0.0, reason="pickup asked")
        if wants:
            return Goal("move", bomb, 0.0, reason="go for the bomb")
        if self.role == "escort" and self.early(now, ESCORT_SECONDS):
            return Goal("hold", bomb, ESCORT_RADIUS, reason="cover the bomb")
        if self.role == "defend" and self.early(now, self.defend_for):
            return Goal("hold", self.post, DEFEND_RADIUS, reason="defend own base")
        return Goal(reason="hunt")

    def _carried(self, now, me, soldiers):
        side = self.holder_team(soldiers)
        where = self.bomb_where(soldiers)
        if self.role == "defend" and self.early(now, self.defend_for):
            return Goal("hold", self.post, DEFEND_RADIUS, reason="defend own base")
        if side == "own" and self.role in ("escort", "carrier"):
            return Goal("hold", where, ESCORT_RADIUS, reason="escort the carrier")
        if side == "enemy" and self.role in ("escort", "carrier"):
            return Goal("move", where, 0.0, reason="hunt the carrier")
        return Goal(reason="hunt")

    def early(self, now, seconds):
        """Still in the first `seconds` of the round."""
        return now - getattr(self, "round_t0", now) < seconds

    def _carry(self, now, me):
        spot = self.spot
        if self.action == "plant":
            return self._hold(now, me, "plant")
        if now < self.cool_until:
            return Goal("move", spot, ARRIVE, reason="carry (hit, wait)")
        base = 1 - self.side
        if base in getattr(self.sites, "at_target", ()) and not self.__dict__.get("near_pick"):
            node = self.sites.tents.get(base)
            if node is not None and hdist(me, node) <= TARGET_PICK:
                # the nearest faces of the structure from where it comes; which of the three by the
                # soldier's number, so two carriers in a match do not use the same point
                bad = getattr(self, "bad_spots", set())
                near = sorted((tuple(s) for s in self.sites.spots.get(base, []) if tuple(s) not in bad),
                              key=lambda s: hdist(me, s))[:3]
                if near:
                    spot = self.spot = near[(self.seal or 0) % len(near)]
                    self.best = None
                self.near_pick = True
        d = hdist(me, spot)
        if self.best is None or d < self.best[0] - 0.5:
            self.best = (d, now)
        close = in_range(me, spot, self.sites.plant_range(base) if hasattr(self.sites, "plant_range") else PLANT_RANGE, PLANT_ELEV)
        # plant_snug: at the crates the walk is finished first (the plant began 6 to 7 units short)
        snug = _on("plant_snug") and base in getattr(self.sites, "at_target", ())
        if close and (d <= (TARGET_AT if snug else ARRIVE) or now - self.best[1] >= STUCK_TIME):
            self._start("plant", now, me)
            return self._hold(now, me, "plant")
        if _on("site_reach"):
            g = self._site_reach(now, me)
            if g is not None:
                return g
        return Goal("move", spot, ARRIVE, reason="carry to plant spot")

    def _site_reach(self, now, me):
        """site_reach (FTB160): the plant decides, not a perfect stand point. Inside the site's
        measured reach with the feet on clear floor, the request goes out from where the carrier
        stands; a carrier within SETTLE_M of the node for SETTLE_S that is not inside it takes
        the nearest edge spot by distance (the node only if a body can stand on it)."""
        base = 1 - self.side
        tents = getattr(self.sites, "tents", {}) or {}
        node = tents.get(base)
        if node is None:
            return None
        dn = hdist(me, node)
        bad = getattr(self, "bad_spots", set())
        # the node is listed only when a body can stand on it (Sites.from_nav), so any listed spot counts
        near = self.sites.plant_range(base) if hasattr(self.sites, "plant_range") else PLANT_RANGE
        if _on("plant_snug") and base in getattr(self.sites, "at_target", ()):
            near = TARGET_AT                         # on the stand point itself, not a step from it
        at_spot = next((tuple(s) for s in (self.sites.spots.get(base) or []) if tuple(s) not in bad
                        and in_range(me, s, near, PLANT_ELEV)), None)
        if at_spot is not None:
            self.spot = at_spot                      # standing on another checked spot: plant there
            self._start("plant", now, me)
            return self._hold(now, me, "plant")
        reach = self.sites.reach(base)
        if reach is not None and in_range(me, node, reach, PLANT_ELEV * 2) and self._clear_floor(me):
            self.spot = tuple(me)                    # the plant spot is where it stands
            self._start("plant", now, me)
            return self._hold(now, me, "plant")
        if dn <= SETTLE_M * 10.0:
            t0 = self.__dict__.setdefault("settle_t", now)
            if now - t0 >= SETTLE_S:
                bad = getattr(self, "bad_spots", set())
                cands = [p for p in self.sites.proven(base) if p not in bad] or \
                    [tuple(s) for s in (self.sites.spots.get(base) or []) if tuple(s) not in bad]
                if cands:
                    best = min(cands, key=lambda s: hdist(me, s))
                    if tuple(self.spot or ()) != best:
                        self.spot = best
                        self.best = None
                        self.outbox.append(Out("note", host_only=False, text="plant: %.0f s at the site, not inside reach; nearest spot (%.0f, %.0f, %.0f)" % (
                            now - t0, best[0], best[1], best[2])))
                    self.settle_t = now
        else:
            self.__dict__.pop("settle_t", None)
        return None

    def _clear_floor(self, me):
        mesh = getattr(self.sites, "mesh", None)
        if mesh is None:
            return True
        try:
            from runner import levels
            return not levels.cluttered(mesh, *me)
        except Exception:
            return True

    def _planted(self, now, me):
        bomb = self.pos
        left = self.fuse_left(now)
        mine = self.sites.base_of(bomb) == self.side     # planted at our base: defuse it
        d = hdist(me, bomb)
        if mine:
            if self.action == "defuse":
                if self.can_defuse(now, me):
                    return self._hold(now, me, "defuse")
                self._stop_action()
            go = self.role in ("carrier", "escort", "defend") or d <= HUNTER_DEFUSE
            if go and now >= self.cool_until and self.can_defuse(now, me):
                if in_range(me, bomb, DEFUSE_RANGE, DEFUSE_ELEV):
                    # plant_snug: under the brain the defuse starts at the bomb's own place
                    # (its walk ends there), or where the bot stands once it has tried to get
                    # nearer for STUCK_TIME; time spent fighting beside the bomb is not trying
                    # (a defender who had fought 1.5 m from it defused from inside the crates)
                    trying = getattr(self, "brain_defusing", None)
                    if d > ARRIVE * 2 and _on("plant_snug") and trying is False:
                        self.best = None
                    elif d <= ARRIVE * 2 or self._stuck(now, d):
                        self._start("defuse", now, me)
                        return self._hold(now, me, "defuse")
                return Goal("move", bomb, ARRIVE * 2, remaining=left, reason="run to defuse")
            if go and now < self.cool_until and self.can_defuse(now, me):
                return Goal("move", bomb, ARRIVE * 2, remaining=left, reason="defuse (hit, wait)")
            if d < BLAST_SAFE:
                return self._avoid(me, bomb, left, "cannot defuse in time")
            return Goal(reason="bomb will blow")
        # our team's bomb: guard it, leave before it blows
        if left is not None and left <= LEAVE_AT and d < BLAST_SAFE:
            return self._avoid(me, bomb, left, "clear the blast")
        if self.role in ("carrier", "escort") or self.planted_by_me:
            return Goal("hold", bomb, GUARD_RADIUS, remaining=left or 0.0, reason="guard the bomb")
        if self.role == "defend":
            return Goal("hold", self.post, DEFEND_RADIUS, reason="defend own base")
        return Goal(reason="hunt")

    def _stuck(self, now, d):
        if self.best is None or d < self.best[0] - 0.5:
            self.best = (d, now)
        return now - self.best[1] >= STUCK_TIME

    def _avoid(self, me, bomb, left, why):
        dx, dz = me[0] - bomb[0], me[2] - bomb[2]
        n = math.hypot(dx, dz)
        if n < 1e-3:
            dx, dz, n = 1.0, 0.0, 1.0
        k = (BLAST_SAFE + 50.0) / n
        return Goal("avoid", (bomb[0] + dx * k, me[1], bomb[2] + dz * k), BLAST_SAFE,
                    remaining=left or 0.0, reason=why)

    # -- plant / defuse hold ----------------------------------------------------------------
    def _start(self, kind, now, me):
        self.action = kind
        self.hold_t0 = now
        self.hold_pos = me
        if kind == "plant" and (1 - self.side) in getattr(self.sites, "at_target", ()) and self.spot is not None:
            self.outbox.append(Out("note", host_only=False, text="plant hold at (%.0f, %.0f, %.0f), %.0f units from its stand point at the target" % (
                me[0], me[1], me[2], hdist(me, self.spot))))
        if self.record_during_hold:
            self.outbox.append(Out("record", host_only=False, state=USE_STATE, arg=USE_ARG))

    def _stop_action(self):
        if self.action in ("plant", "defuse"):
            self.action = None
        self.hold_t0 = None
        self.hold_pos = None
        self.best = None

    def _hold(self, now, me, kind):
        target = self.spot if kind == "plant" else self.pos
        flat, elev = (PLANT_RANGE, PLANT_ELEV) if kind == "plant" else (DEFUSE_RANGE, DEFUSE_ELEV)
        if hdist(me, self.hold_pos) > HOLD_DRIFT or not in_range(me, target, flat, elev):
            self._stop_action()                      # moved away: the countdown is lost
            return Goal("move", target, ARRIVE, reason="%s interrupted (moved)" % kind)
        need = PLANT_TIME if kind == "plant" else DEFUSE_TIME
        done = now - self.hold_t0
        if self.pending is not None:
            req, t, tries = self.pending
            if now - t >= REQUEST_RETRY:
                if tries >= 3:
                    self.pending = None
                    self._stop_action()
                    if kind == "plant" and _on("refused_plant"):
                        self._plant_refused(me)
                    return Goal("move", self.spot or target, ARRIVE, reason="%s not answered" % kind)
                self._send_request(now, req, tries + 1, me)
        elif done >= need:
            self._send_request(now, REQ_PLANT if kind == "plant" else REQ_DEFUSE, 1, me)
        face = self.sites.face_of(self.spot) if kind == "plant" and hasattr(self.sites, "face_of") else None
        return Goal(kind, me, 0.0, remaining=max(0.0, need - done), busy=True,
                    reason="%s %.1f s" % (kind, max(0.0, need - done)), face=face)

    def _plant_refused(self, me):
        """The host did not take our plant here (out of its range, or not a plant spot): after
        REFUSED_PER_SPOT tries at one spot it is bad for the match and the next candidate is used
        (the other spots of that base, then the tent node itself); with none left the carrier
        keeps the bomb and plays the round as a fighter. Every refusal is logged with where."""
        spot = tuple(self.spot) if self.spot else None
        refused = self.__dict__.setdefault("refused", {})
        refused[spot] = refused.get(spot, 0) + 1
        self.outbox.append(Out("note", host_only=False, text="plant not answered at (%.1f, %.1f, %.1f), spot %s, %d time(s)" % (
            me[0], me[1], me[2], "(%.1f, %.1f, %.1f)" % spot if spot else "none", refused[spot])))
        if refused[spot] < REFUSED_PER_SPOT:
            return
        places = self.__dict__.setdefault("places", [])
        if spot not in places:
            places.append(spot)
        if _on("site_reach") and len(places) >= PLACES_PER_CARRY:
            # no tour of the site: hold at the first place tried and keep requesting there
            self.spot = places[0]
            self.refused[spot] = 0
            self.outbox.append(Out("note", host_only=False, text="plant: %d places tried, holding at %s and asking again" % (
                len(places), (places[0],))))
            return
        bad = self.__dict__.setdefault("bad_spots", set())
        bad.add(spot)
        if _on("site_reach") and hasattr(self.sites, "proven"):
            base = 1 - self.side
            proven = [p for p in self.sites.proven(base) if p not in bad]
            if proven:
                self.spot = min(proven, key=lambda p: hdist(me, p))
                self.outbox.append(Out("note", host_only=False, text="plant spot %s marked bad; nearest accepted spot %s" % (
                    spot, (self.spot,))))
                return
        base = 1 - self.side
        cands = [tuple(s) for s in (self.sites.spots.get(base) or [])]
        tent = self.sites.tents.get(base) if hasattr(self.sites, "tents") else None
        if tent:
            cands.append(tuple(tent))
        left = [c for c in cands if c not in bad]
        self.spot = left[0] if left else None
        self.no_plant = not left
        self.outbox.append(Out("note", host_only=False, text="plant spot %s marked bad; %s" % (
            spot, "next %s" % (self.spot,) if left else "no spot left: carrying the bomb as a fighter")))

    def _send_request(self, now, req, tries, me):
        pos = me if req == REQ_PLANT else self.pos   # plant at own position; defuse at the bomb
        self.outbox.append(Out("bomb", bomb_message(pos, self.seal, req), request=req))
        if req == REQ_PLANT:
            node = (getattr(self.sites, "tents", {}) or {}).get(1 - self.side)
            self.outbox.append(Out("note", host_only=False, text="plant request %d at (%.0f, %.0f, %.0f), %.0f units from the node" % (
                tries, me[0], me[1], me[2], hdist(me, node) if node else -1.0)))
        self.pending = (req, now, tries)

    def _request(self, now, req, pos):
        if self.pending is not None and self.pending[0] == req and now - self.pending[1] < REQUEST_RETRY:
            return
        self.outbox.append(Out("bomb", bomb_message(pos, self.seal, req), request=req))
        self.pending = (req, now, 1)

    def _use_done(self, now, points):
        """Host confirmed our plant or defuse: the use record, the score, then the stance."""
        self._stop_action()
        self.action = "use"
        self.use_until = now + USE_ANIM
        if not self.record_during_hold:
            self.outbox.append(Out("record", host_only=False, state=USE_STATE, arg=USE_ARG))
        if points:
            self.outbox.append(Out("score", host_only=False, points=points))

    def _use_goal(self, now):
        if self.use_until is not None and now >= self.use_until:
            self.action = None
            self.use_until = None
            self.outbox.append(Out("stance", host_only=False))
            return Goal(reason="use animation over")
        return Goal("use", None, 0.0, remaining=max(0.0, (self.use_until or now) - now), busy=True,
                    reason="use animation")

    # -- driven by the brain (FTB084) -------------------------------------------------------
    def brain_objectives(self, vec, team_of_side):
        """The match's objectives in the brain's terms (brain.objectives plans who does what and
        its own path follower walks there): the bomb to pick up, each base's plant spot to
        deliver to (for the other side), a planted bomb to disarm (for its base's side) and each
        base to defend. vec(x, y, z) turns game units into brain points; team_of_side(side)
        gives the brain Team of a base side."""
        from brain.interface import Objective, ObjectiveKind
        out = []
        if self.state in (GROUND, CARRIED) and self.pos is not None:
            carrier = self.holder if self.state == CARRIED else None
            out.append(Objective("bomb", ObjectiveKind.PICKUP, vec(*self.pos), team_of_side(None),
                                 "carried" if carrier else "idle", carrier, PICKUP_RANGE / 10.0))
            for side in (0, 1):
                if side != self.side and getattr(self, "no_plant", False):
                    continue                         # every spot at that base refused: fight instead
                spot = self.spot if side != self.side and self.spot else self.sites.centre(side)
                # at the target structure the walk ends on the stand point, not a metre short of it
                near = TARGET_ARRIVE_M if side in getattr(self.sites, "at_target", ()) else 1.0
                out.append(Objective("site_%d" % side, ObjectiveKind.DELIVER, vec(*spot), team_of_side(side),
                                     "idle", None, near, for_team=team_of_side(1 - side)))
        elif self.state == PLANTED and self.pos is not None:
            base = self.sites.base_of(self.pos)
            # plant_snug: the walk ends where the planter stood. With the whole defuse range as
            # the radius the defuser stopped 1.5 m short on a straight line, in the crates
            out.append(Objective("planted", ObjectiveKind.DISARM, vec(*self.pos), team_of_side(base), "planted",
                                 None, DEFUSE_AT_M if _on("plant_snug") else DEFUSE_RANGE / 10.0,
                                 for_team=team_of_side(base)))
        for side in (0, 1):
            out.append(Objective("guard_%d" % side, ObjectiveKind.DEFEND, vec(*self.sites.centre(side)),
                                 team_of_side(side), "idle", None, DEFEND_RADIUS / 10.0, for_team=team_of_side(side)))
        return out

    def act(self, now, pos=None, soldiers=None, interact=False, defusing=False):
        """Only the parts that need the wire: pickup requests when the brain has walked the bot
        onto a lying bomb, the 5 s plant when the carrier is at the spot, the 5 s defuse when the
        brain interacts at our base's planted bomb, the use animation. Movement stays the
        brain's. Returns a Goal that is busy while the bot must stand still."""
        self.brain_defusing = bool(interact or defusing)
        g = self.goal(now, pos, soldiers)
        if g.busy:
            return g
        if self.state == PLANTED and self.pos is not None and pos is not None and self.action is None \
                and self.sites.base_of(self.pos) == self.side and interact \
                and in_range(pos, self.pos, DEFUSE_RANGE, DEFUSE_ELEV) and self.can_defuse(now, pos) \
                and now >= self.cool_until:
            self._start("defuse", now, pos)
            g = self._hold(now, pos, "defuse")
            self.last_goal = g
            return g
        return Goal(role=self.role, reason=g.reason)

    # -- outputs --------------------------------------------------------------------------
    def messages(self, now, record_free=True):
        """Outputs due now, oldest first. A body record waits while record_free is False (one
        record per 100 ms); everything behind it waits with it, so the order is kept."""
        out = []
        quiet = not getattr(self, "live", True) and _on("live_requests")
        while self.outbox:
            o = self.outbox[0]
            if o.kind == "record" and not record_free:
                break
            self.outbox.pop(0)
            if quiet and o.kind == "bomb":
                continue                             # asked in the tick the round ended: not sent
            out.append(o)
            if o.kind == "record":
                record_free = False
        return out


class Steer:
    """Next direction along the nav path to a goal point (game units). direction() returns a
    unit (dx, dz) on the ground, or None when within `radius` of the point."""

    def __init__(self, nav, repath=2.0, reach=8.0):
        self.nav = nav
        self.repath = repath
        self.reach = reach
        self.path = None
        self.target = None
        self.t = -99.0

    def direction(self, pos, point, now, radius=0.0):
        if point is None or hdist(pos, point) <= max(radius, 1.0):
            return None
        if (self.path is None or now - self.t >= self.repath or self.target is None
                or hdist(self.target, point) > 20.0):
            try:
                self.path = list(self.nav.find_path(tuple(pos), tuple(point)) or [])
            except Exception:
                self.path = []
            self.target = tuple(point)
            self.t = now
        while self.path and hdist(pos, self.path[0]) <= self.reach and len(self.path) > 1:
            self.path.pop(0)
        nxt = self.path[0] if self.path else point
        dx, dz = nxt[0] - pos[0], nxt[2] - pos[2]
        n = math.hypot(dx, dz)
        if n < 1e-6:
            dx, dz = point[0] - pos[0], point[2] - pos[2]
            n = math.hypot(dx, dz) or 1.0
        return dx / n, dz / n

"""The brain's contract with the rest of the bot.

Input each tick:  Snapshot  (what this bot can know about the world)
Output each tick: Intent    (what this bot wants its body to do)
Map questions:    MapQuery  (pathfinding and line of sight, from the nav side)

Nothing in here knows about packets. The net side fills a Snapshot from
decoded game state and turns the Intent into whatever the game expects.

Conventions (the adapters convert to and from the game's own):
  distance  metres
  axes      x east, y north, z up
  yaw       radians, 0 = facing +x, counter-clockwise positive, range (-pi, pi]
  pitch     radians, 0 = level, positive = up
  time      seconds on one steady clock for the whole match
"""
from dataclasses import dataclass, field
from enum import Enum
import math
from typing import Dict, List, NamedTuple, Optional, Protocol, runtime_checkable


class Vec3(NamedTuple):
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0

    def __add__(self, o):  # type: ignore[override]
        return Vec3(self.x + o[0], self.y + o[1], self.z + o[2])

    def __sub__(self, o):
        return Vec3(self.x - o[0], self.y - o[1], self.z - o[2])

    def scale(self, k):
        return Vec3(self.x * k, self.y * k, self.z * k)

    def length(self):
        return math.sqrt(self.x * self.x + self.y * self.y + self.z * self.z)

    def length2d(self):
        return math.hypot(self.x, self.y)

    def dist(self, o):
        return (self - o).length()

    def dist2d(self, o):
        return math.hypot(self.x - o[0], self.y - o[1])

    def flat(self):
        return Vec3(self.x, self.y, 0.0)

    def normalized(self):
        n = self.length()
        return Vec3(self.x / n, self.y / n, self.z / n) if n > 1e-9 else Vec3()

    def yaw_to(self, o):
        """Yaw that looks from this point toward `o`."""
        return math.atan2(o[1] - self.y, o[0] - self.x)

    def pitch_to(self, o):
        return math.atan2(o[2] - self.z, max(1e-6, math.hypot(o[0] - self.x, o[1] - self.y)))


def wrap_angle(a):
    """Wrap an angle to (-pi, pi]."""
    a = (a + math.pi) % (2.0 * math.pi) - math.pi
    return a + 2.0 * math.pi if a <= -math.pi else a


def yaw_vector(yaw):
    return Vec3(math.cos(yaw), math.sin(yaw), 0.0)


class Team(str, Enum):
    SEAL = 'seal'
    MERC = 'terr'      # the game's files call the Mercenary side "terr"
    NONE = 'none'      # free for all


class Stance(str, Enum):
    STAND = 'stand'
    CROUCH = 'crouch'
    PRONE = 'prone'


class Slot(str, Enum):
    PRIMARY = 'primary'
    SECONDARY = 'secondary'
    EQUIP1 = 'equip1'
    EQUIP2 = 'equip2'
    EQUIP3 = 'equip3'


class GameMode(str, Enum):
    """Values are the game_type strings found in the mission files."""
    SUPPRESSION = 'SUPPRESSION'
    DEMOLITION = 'DEMOLITION'
    EXTRACTION = 'EXTRACTION'
    FREE_FOR_ALL = 'FREEFORALL'
    INTEL_GRAB = 'CAPTURETHEFLAG'
    FREEZE_TAG = 'FREEZETAG'
    TARGET = 'TARGET'
    CONTROL = 'CONTROL'


class RoundPhase(str, Enum):
    WARMUP = 'warmup'     # in the match but the round has not started (no shooting)
    LIVE = 'live'
    OVER = 'over'


# The runner pushes no stick for a brain move shorter than this (0..1): an "ease off" under it is a
# full stop on the wire (run 1, FTB131), so the brain never eases below it.
STICK_DEADZONE = 0.3


class ObjectiveKind(str, Enum):
    PICKUP = 'pickup'            # bomb, intel, target: walk onto it or interact to carry
    DELIVER = 'deliver'          # where the carrier takes the pickup (plant site, home base)
    DISARM = 'disarm'            # something planted that the owner must interact with to stop
    CONTROL_POINT = 'control'    # hold interact / stand close to take it for your team
    HOSTAGE = 'hostage'          # interact to make it follow, then walk it to an EXTRACT
    EXTRACT = 'extract'          # zone the escorting side must reach
    REVIVE = 'revive'            # downed or frozen teammate: interact to bring back
    DEFEND = 'defend'            # a spot this team should keep covered


class EventKind(str, Enum):
    SHOT_HEARD = 'shot_heard'        # pos = where it came from (as well as the game tells)
    DAMAGE_TAKEN = 'damage_taken'    # source_id / pos of the shooter if known
    KILLED = 'killed'                # this bot died; source_id = killer, info = weapon name if known
    KILL = 'kill'                    # this bot got a kill; source_id = victim
    TEAMMATE_DOWN = 'teammate_down'  # pos = where a teammate died
    SPAWNED = 'spawned'
    OBJECTIVE = 'objective'          # something changed on an objective (obj_id in `info`)


@dataclass
class WeaponState:
    slot: Slot
    item: str                    # internal name from the catalog, e.g. "M4A1"
    ammo_in_mag: int = 0
    ammo_reserve: int = 0
    mag_size: int = 30
    attachments: List[str] = field(default_factory=list)


@dataclass
class SelfState:
    player_id: int
    team: Team
    alive: bool
    pos: Vec3
    vel: Vec3 = Vec3()
    yaw: float = 0.0
    pitch: float = 0.0
    stance: Stance = Stance.STAND
    health: float = 1.0          # 0..1
    current_slot: Slot = Slot.PRIMARY
    weapons: Dict[Slot, WeaponState] = field(default_factory=dict)
    reloading: bool = False
    carrying: Optional[str] = None   # obj_id of a carried objective item
    medkits: int = 0                 # FTB401: medkit uses left (equipment item 214)

    @property
    def weapon(self) -> Optional[WeaponState]:
        return self.weapons.get(self.current_slot)

    def eye(self) -> Vec3:
        return Vec3(self.pos.x, self.pos.y, self.pos.z + EYE_HEIGHT[self.stance])


@dataclass
class PlayerView:
    """Another player as this bot's client sees them."""
    player_id: int
    team: Team
    alive: bool
    pos: Vec3
    vel: Vec3 = Vec3()
    yaw: float = 0.0
    stance: Stance = Stance.STAND
    firing: bool = False
    name: str = ''
    # True/False if the adapter already knows whether there is a clear line
    # from this bot to them; None lets the brain ask MapQuery itself.
    visible: Optional[bool] = None

    def eye(self) -> Vec3:
        return Vec3(self.pos.x, self.pos.y, self.pos.z + EYE_HEIGHT[self.stance])


@dataclass
class Objective:
    obj_id: str
    kind: ObjectiveKind
    pos: Vec3
    owner: Team = Team.NONE      # team that holds/defends it; NONE = up for grabs
    state: str = 'idle'          # idle | carried | planted | captured | done
    carrier: Optional[int] = None
    radius: float = 2.0          # how close counts as "there"
    for_team: Team = Team.NONE   # team that is meant to act on it; NONE = anyone


@dataclass
class Event:
    kind: EventKind
    time: float
    pos: Optional[Vec3] = None
    source_id: Optional[int] = None
    info: str = ''


@dataclass
class MatchState:
    mode: GameMode = GameMode.SUPPRESSION
    phase: RoundPhase = RoundPhase.LIVE
    time_left: float = 0.0
    respawn: bool = True
    objectives: List[Objective] = field(default_factory=list)
    scores: Dict[str, int] = field(default_factory=dict)
    winner: Optional[Team] = None    # set while phase is OVER, if the game says who won


@dataclass
class Snapshot:
    time: float
    me: SelfState
    players: List[PlayerView] = field(default_factory=list)   # everyone except me
    match: MatchState = field(default_factory=MatchState)
    events: List[Event] = field(default_factory=list)         # new since the last tick


@dataclass
class Intent:
    """What the bot wants to do this tick."""
    # World-space direction on the ground. Length 0..1 is the share of top
    # speed for the stance (1 = full tilt on the analog nub).
    move: Vec3 = Vec3()
    yaw: float = 0.0             # where to face (absolute)
    pitch: float = 0.0
    stance: Stance = Stance.STAND
    fire: bool = False           # trigger held this tick
    alt_fire: bool = False       # underbarrel launcher / attachment trigger
    aim: bool = False            # scope / zoom in
    lock_target: Optional[int] = None   # player the bot is locked on to, if any
    reload: bool = False
    switch_to: Optional[Slot] = None    # change weapon or ready a piece of equipment
    interact: bool = False       # action button held: plant, defuse, pick up, revive
    heal: bool = False           # FTB401: use the medkit (the runner plays it out)
    taunt: bool = False          # press the in-game taunt this tick
    chat: Optional[str] = None   # a finished line of typed chat to send this tick
    chat_team: bool = False      # True = team only
    quiet: str = ''              # FTB426 footsteps: 'walk' or 'crouch' when the bot keeps its steps quiet
    # for logs and debug overlays only
    state: str = ''
    note: str = ''


EYE_HEIGHT = {Stance.STAND: 1.6, Stance.CROUCH: 1.05, Stance.PRONE: 0.35}


@runtime_checkable
class MapQuery(Protocol):
    """What the brain needs from the map. The nav side supplies the real one."""

    def line_of_sight(self, a: Vec3, b: Vec3) -> bool:
        """True if nothing solid blocks the straight line from a to b."""

    def find_path(self, start: Vec3, goal: Vec3) -> Optional[List[Vec3]]:
        """Walkable points from start to goal (goal last), or None if unreachable."""

    def nearest_walkable(self, p: Vec3) -> Vec3:
        """Closest point a player can stand on."""

    def random_point(self, rng, near: Optional[Vec3] = None, radius: Optional[float] = None) -> Vec3:
        """A random walkable point, optionally within `radius` of `near`."""

    def spawn_points(self, team: Team) -> List[Vec3]:
        """Where `team` spawns (empty list if unknown)."""

    def points_of_interest(self) -> List[Vec3]:
        """Places worth watching or holding: chokepoints, overlooks (may be empty)."""


class Brain(Protocol):
    """Anything that can drive a bot."""

    def tick(self, snap: Snapshot) -> Intent:
        """Called once per update with fresh state; returns this tick's intent."""

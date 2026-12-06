"""Getting a MapQuery for a real game map.

The navigation side ships navmap.py and brain_map.py (see docs\\nav-interface.md).
This finds that folder relative to the brain package, so it works both in the
project tree and in the packaged folder, and hands back a BrainMap that speaks
the brain's metres / z-up convention.

    from brain.worldmap import load_map
    world = load_map('DAM_MP', 'DEMOLITION')      # folder name, map id or map code all work

OpenField is a no-walls stand-in for tests and for running before nav data exists.
"""
import math
import os
import sys
from typing import List, Optional

from .interface import Team, Vec3

_HERE = os.path.dirname(os.path.abspath(__file__))
# Where the nav code may sit, relative to this package: next to it (packaged) or in work\nav (project tree).
_NAV_CANDIDATES = [
    os.path.join(_HERE, '..', 'nav'),
    os.path.join(_HERE, '..', '..', 'nav'),
]
_MODE_KEYS = {
    'SUPPRESSION': 'SUP', 'DEMOLITION': 'DEM', 'EXTRACTION': 'EXT', 'FREEFORALL': 'FFA',
    'CAPTURETHEFLAG': 'INT', 'FREEZETAG': 'TAG', 'TARGET': 'TAR', 'CONTROL': 'TOW',
}


def nav_folder() -> Optional[str]:
    for path in _NAV_CANDIDATES:
        path = os.path.abspath(path)
        if os.path.isfile(os.path.join(path, 'navmap.py')) and os.path.isfile(os.path.join(path, 'brain_map.py')):
            return path
    return None


def mode_key(mode) -> str:
    """'DEMOLITION', GameMode.DEMOLITION or 'DEM' -> 'DEM'."""
    value = str(getattr(mode, 'value', mode))
    return _MODE_KEYS.get(value, value)


def load_map(map_name: str, mode='FFA'):
    """A MapQuery for one of the 12 multiplayer maps in the given mode."""
    folder = nav_folder()
    if folder is None:
        raise FileNotFoundError('navigation code not found next to the brain package (looked in %s)'
                                % ', '.join(os.path.abspath(p) for p in _NAV_CANDIDATES))
    if folder not in sys.path:
        sys.path.insert(0, folder)
    from navmap import NavMap          # noqa: E402  (provided by the nav side)
    from brain_map import BrainMap     # noqa: E402
    return SafeMap(BrainMap(NavMap.load(map_name), mode=mode_key(mode), vec3=Vec3))


_NAV_ERRORS = (TypeError, ValueError, IndexError, KeyError, ZeroDivisionError, OverflowError)
CLEAR_M = 2       # metres of nav clearance a picked point needs (body radius 0.42 m plus margin)
CLEAR_TRIES = 10


def _finite(p) -> bool:
    try:
        return p is not None and all(math.isfinite(float(c)) for c in (p[0], p[1], p[2]))
    except (TypeError, ValueError, IndexError):
        return False


class SafeMap:
    """The nav side's BrainMap with every position from outside checked.

    Live (run-20261116-090656, Bad Habit -> Silent Canyon at 09:15:55): a teammate's position
    from the old map had no node on the new one, the nav returned None and random_point passed
    it on (TypeError in navmap._split every tick in six bots). Points that are None, NaN or off
    the map fall back to something valid instead: random_point without the 'near', the point
    itself for nearest_walkable, no sight, no path. Everything else passes through."""

    def __init__(self, inner):
        self._m = inner

    def __getattr__(self, name):
        return getattr(self._m, name)

    def clearance(self, p):
        """Metres from p to the nearest wall cell (nav clearance, capped at 15), or None."""
        try:
            g = self._m.to_game(p)
            n = self._m.nav.nearest_node(g[0], g[1], g[2])
            return None if n is None else self._m.nav.clearance(n)
        except (AttributeError,) + _NAV_ERRORS:
            return None

    def random_point(self, rng, near=None, radius=None, clear=CLEAR_M):
        """A random walkable point (near a point when given) with body clearance from walls:
        holds, guard posts and travel goals were picked on cells against walls and corners, and
        the soldier model stood half inside the wall (Clayton, 2026-11-16)."""
        from . import switches
        if not switches.on("wall_clearance"):
            return self._pick(rng, near, radius)
        best = None
        for _ in range(CLEAR_TRIES):
            p = self._pick(rng, near, radius)
            c = self.clearance(p)
            if c is None or c >= clear:
                return p
            if best is None or c > best[0]:
                best = (c, p)
        return best[1] if best else self._pick(rng, near, radius)

    def _pick(self, rng, near, radius):
        if near is not None and radius is not None and _finite(near):
            try:
                return self._m.random_point(rng, near=near, radius=radius)
            except _NAV_ERRORS:
                pass
        return self._m.random_point(rng)

    def nearest_walkable(self, p):
        if not _finite(p):
            return self._m.random_point(None)
        try:
            return self._m.nearest_walkable(p)
        except _NAV_ERRORS:
            return p

    def line_of_sight(self, a, b):
        if not (_finite(a) and _finite(b)):
            return False
        try:
            return self._m.line_of_sight(a, b)
        except _NAV_ERRORS:
            return False

    def find_path(self, start, goal):
        if not (_finite(start) and _finite(goal)):
            return None
        try:
            return self._m.find_path(start, goal)
        except _NAV_ERRORS:
            return None


class OpenField:
    """A flat empty rectangle: everything is walkable and visible."""

    def __init__(self, width: float = 100.0, depth: float = 100.0):
        self.width, self.depth = width, depth

    def _clamp(self, p) -> Vec3:
        return Vec3(max(0.0, min(self.width, p[0])), max(0.0, min(self.depth, p[1])), 0.0)

    def line_of_sight(self, a: Vec3, b: Vec3) -> bool:
        return True

    def find_path(self, start: Vec3, goal: Vec3) -> Optional[List[Vec3]]:
        return [self._clamp(goal)]

    def nearest_walkable(self, p: Vec3) -> Vec3:
        return self._clamp(p)

    def random_point(self, rng, near: Optional[Vec3] = None, radius: Optional[float] = None) -> Vec3:
        if near is not None and radius is not None:
            ang, r = rng.uniform(0.0, 2.0 * math.pi), radius * math.sqrt(rng.random())
            return self._clamp((near[0] + math.cos(ang) * r, near[1] + math.sin(ang) * r, 0.0))
        return Vec3(rng.uniform(0.0, self.width), rng.uniform(0.0, self.depth), 0.0)

    def spawn_points(self, team: Team) -> List[Vec3]:
        if team == Team.SEAL:
            return [Vec3(5.0, self.depth / 2.0, 0.0)]
        if team == Team.MERC:
            return [Vec3(self.width - 5.0, self.depth / 2.0, 0.0)]
        return []

    def points_of_interest(self) -> List[Vec3]:
        return [Vec3(self.width / 2.0, self.depth / 2.0, 0.0)]

"""FTB372 test_patrol (switch, OFF; rig tests only): named bots walk back and forth between two
points the test gives, never fire or lock, so a parked rig host can watch them (the plugins
thread's lock-on read on Tripwire and Bad Habit ramps needed targets that walk into its view).

The file named by FTB2_TEST_PATROL is JSON:
    {"map_id": 4, "bots": ["name", ...], "points": [[x, y, z], [x, y, z]], "arrive_u": 15}
with points in game units (as the plugin's pos readout gives them). A bot not named, another map
or no file: nothing changes."""
import json
import math
import os

from brain.interface import Intent, Vec3

_cache = {"path": None, "mtime": None, "data": None}


def plan():
    path = os.environ.get("FTB2_TEST_PATROL")
    if not path or not os.path.isfile(path):
        return None
    m = os.path.getmtime(path)
    if _cache["path"] != path or _cache["mtime"] != m:
        try:
            with open(path, encoding="utf-8") as f:
                _cache.update(path=path, mtime=m, data=json.load(f))
        except (OSError, ValueError):
            _cache.update(path=path, mtime=m, data=None)
    return _cache["data"]


def intent(bot, map_id):
    """The patrol Intent for this bot, or None when it is not patrolling."""
    p = plan()
    if not p or p.get("map_id") != map_id or bot.ident.name not in p.get("bots", ()):
        return None
    pts = p.get("points") or []
    if len(pts) < 2:
        return None
    i = getattr(bot, "patrol_i", 0) % len(pts)
    x, y, z = bot.pos
    tx, ty, tz = pts[i]
    if math.hypot(tx - x, tz - z) < float(p.get("arrive_u", 15)):
        i = (i + 1) % len(pts)
        bot.patrol_i = i
        tx, ty, tz = pts[i]
    me, to = bot.vec(x, y, z), bot.vec(tx, ty, tz)
    d = (to - me).flat().normalized()
    return Intent(move=Vec3(d.x, d.y, 0.0), yaw=me.yaw_to(to), fire=False)

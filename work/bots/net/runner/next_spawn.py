"""Where the player's game will put him next (FTB368, switch host_next_spawn; with FTB364).

FTB364 (spawn_rotate, the plugin host) moves the player's own spawn to another base record every
round and writes the next spot of both spawn sets to <package>/logs/plugin/next-spawn.json a round
ahead: {"t", "map", "spots": [{"set", "cell", "facing", "x", "z"}]} in game units. The bots pick
their spawns at the same reset as his game places him, so where he was seen is known too late (rig,
run-20261118-192757: 4 of 9 placements had a bot within 12 units of him, once on his exact spot).
spots() gives those spots for a bot's free_spawn to keep clear of: set 0 at a round start, set 1
at a Classic respawn, both kept clear. The file is read again only when it changes; one for
another map, or older than MAX_AGE_S, counts for nothing.
"""
import json
import os
import time
from pathlib import Path

NAME = Path("logs") / "plugin" / "next-spawn.json"
MAX_AGE_S = 900.0

_cache = {"path": None, "mtime": None, "data": None}


def path(bots_dir):
    """FTB2_NEXT_SPAWN, else logs/plugin/next-spawn.json in the first folder above the bots that
    has a logs folder (the package root), else beside the bots' parent."""
    env = os.environ.get("FTB2_NEXT_SPAWN")
    if env:
        return Path(env)
    here = Path(bots_dir).resolve()
    for p in [here] + list(here.parents)[:3]:
        if (p / "logs").is_dir():
            return p / NAME
    return here.parent / NAME


def _load(p):
    try:
        st = os.stat(p)
    except OSError:
        return None
    if _cache["path"] == p and _cache["mtime"] == st.st_mtime:
        return _cache["data"]
    try:
        data = json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if data is not None:
        data["_mtime"] = st.st_mtime
    _cache.update(path=p, mtime=st.st_mtime, data=data)
    return data


def spots(bots_dir, map_id, now=None):
    """[(x, y, z)] the player's game will put him on next, for this map; [] if none known."""
    try:
        from brain import switches
        if not switches.on("host_next_spawn"):
            return []
    except ImportError:
        return []
    data = _load(path(bots_dir))
    if not data or (map_id and data.get("map") and data.get("map") != map_id):
        return []
    if (now if now is not None else time.time()) - data.get("_mtime", 0) > MAX_AGE_S:
        return []
    out = []
    for s in data.get("spots") or ():
        x, z = s.get("x"), s.get("z")
        if isinstance(x, (int, float)) and isinstance(z, (int, float)):
            out.append((float(x), 0.0, float(z)))
    return out

"""Whether the player's game draws clan tags without its own "[" (FTB385, switch tag_full_color).

The game draws a clan tag as "[%s]" (lobby) or "[%s] %s" (scoreboard), so the "[" comes before
any color code inside the tag and stays white. The plugin host's name feature (plugin/names.py)
changes those few format strings in the player's game memory to "%s]" / "%s] %s" and says so in
<package>/logs/plugin/tag-format.json, rewritten every few seconds while it holds. Then every tag
in the room must bring its own "[" (after its color code, so the whole tag is colored):
name_colors.open_tag(). While the file is missing or stale the bots send tags as before.
"""
import json
import os
import time
from pathlib import Path

NAME = Path("logs") / "plugin" / "tag-format.json"
MAX_AGE_S = 30.0


def path(bots_dir):
    """FTB2_TAG_FORMAT, else logs/plugin/tag-format.json in the first folder above the bots that
    has a logs folder (the package root), else beside the bots' parent (as runner/next_spawn.py)."""
    env = os.environ.get("FTB2_TAG_FORMAT")
    if env:
        return Path(env)
    here = Path(bots_dir).resolve()
    for p in [here] + list(here.parents)[:3]:
        if (p / "logs").is_dir():
            return p / NAME
    return here.parent / NAME


def patched(bots_dir, now=None):
    """True while the player's game draws tags without its own "["."""
    p = path(bots_dir)
    try:
        if (now if now is not None else time.time()) - os.stat(p).st_mtime > MAX_AGE_S:
            return False
        return bool(json.loads(Path(p).read_text(encoding="utf-8")).get("open"))
    except (OSError, ValueError, AttributeError):
        return False


def say(root, open_, now=None):
    """The plugin side: write the file (atomically) under <root>/logs/plugin."""
    p = Path(root) / NAME
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"t": now if now is not None else time.time(), "open": bool(open_)}), encoding="utf-8")
    os.replace(tmp, p)

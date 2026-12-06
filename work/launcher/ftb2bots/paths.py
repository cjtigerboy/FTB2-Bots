"""Where the package lives. Everything is relative to the folder that holds Play FTB2.exe:

    <root>\\app\\launcher\\ftb2bots\\   this code
    <root>\\app\\bots\\, app\\nav\\, app\\sp\\   bot library, brain, manager, map data
    <root>\\runtime\\, ppsspp\\, iso\\, logs\\, settings.json

No absolute path is stored anywhere; moving or copying the folder is all it takes.
"""

import os
import sys
from pathlib import Path


def find_root():
    """The package folder: FTB2_BOTS_ROOT if set (tests), else three levels above this file
    (<root>\\app\\launcher\\ftb2bots)."""
    env = os.environ.get("FTB2_BOTS_ROOT")
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parents[3]


def add_code_paths(root):
    """Make the bot library importable the way it is laid out in the project tree
    (app = work: bots\\net, bots, nav)."""
    app = root / "app"
    for p in (app / "nav", app / "bots", app / "bots" / "net"):
        text = str(p)
        if text not in sys.path:
            sys.path.insert(0, text)

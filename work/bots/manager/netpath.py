"""Make the net package (work/bots/net), the brain (work/bots) and nav (work/nav) importable."""

import sys
from pathlib import Path

BOTS = Path(__file__).resolve().parents[1]
NET = BOTS / "net"
NAV = BOTS.parent / "nav"
for p in (str(NET), str(BOTS), str(NAV)):
    if p not in sys.path:
        sys.path.insert(0, p)

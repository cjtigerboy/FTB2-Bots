"""List every chunk in the game's ZDB files (tag histogram and per-file directory)."""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "nav", "tools"))
from zdb import Zdb


def main(root, only=None):
    tags = Counter()
    for d, _, files in os.walk(root):
        for f in sorted(files):
            if not f.upper().endswith(".ZDB"):
                continue
            p = os.path.join(d, f)
            rel = os.path.relpath(p, root)
            if only and only.lower() not in rel.lower():
                continue
            z = Zdb(p)
            print("%s  count=%d" % (rel, z.count))
            for e in z.entries:
                tags[e.tag] += 1
                print("  %-4s kind=%3d size=%8d  %s" % (e.tag, e.kind, e.size, e.name))
    print("TAGS", sorted(tags.items(), key=lambda t: -t[1]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)

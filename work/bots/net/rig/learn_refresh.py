"""Refresh the learned doubtful spots after a new master's cards (FTB286, switch learned_cost).

    python rig/learn_refresh.py <runs root, sessions root or run dir>... [--data DIR] [--report FILE] [--dry] [--quiet]

Learns from every run folder found (rig/learn_cells.py, recency by build), compares with the
files now in brain/data/learned/, writes the new files (not with --dry) and a short report:
per map the runs and builds, then the cells added, dropped (fixed, faded, busy) and changed,
each with its game position (cell centre), weight and bad runs. Exit status 0 always; the
report says when nothing changed.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import learn_cells as L  # noqa: E402

DATA = os.path.normpath(os.path.join(HERE, "..", "..", "brain", "data", "learned"))


def run_dirs(paths, depth=2):
    """Run folders (with stats.json) at or under the given paths, up to depth levels down: a
    runs root (rig runs) or a sessions root (the player's sessions: session-*/run-*)."""
    out = []
    for p in paths:
        if os.path.isfile(os.path.join(p, "stats.json")):
            out.append(p)
        elif depth > 0 and os.path.isdir(p):
            out += run_dirs([os.path.join(p, n) for n in sorted(os.listdir(p))], depth - 1)
    return out


def load_old(data_dir):
    old = {}
    if not os.path.isdir(data_dir):
        return old
    for name in sorted(os.listdir(data_dir)):
        if name.endswith(".json"):
            try:
                with open(os.path.join(data_dir, name)) as f:
                    old[name[:-5]] = json.load(f).get("weights", {})
            except (OSError, ValueError):
                old[name[:-5]] = {}
    return old


def centre(key):
    cx, cz = (int(v) for v in key.split(","))
    return "(%d, %d)" % ((cx + 0.5) * L.CELL_U, (cz + 0.5) * L.CELL_U)


def diff(old, learned):
    """{map: {"added": [...], "dropped": [...], "changed": [...]}} with (key, text) rows."""
    out = {}
    for mid in sorted(set(old) | set(learned)):
        a = old.get(mid, {})
        new = learned.get(mid, {"weights": {}, "detail": {}})
        b, det = new["weights"], new.get("detail", {})
        rows = {"added": [], "dropped": [], "changed": []}
        for k in sorted(set(b) - set(a)):
            c = det.get(tuple(int(v) for v in k.split(",")), {})
            rows["added"].append((k, "%s x%.1f, bad in %d runs" % (centre(k), b[k], c.get("n", 0))))
        for k in sorted(set(a) - set(b)):
            c = det.get(tuple(int(v) for v in k.split(",")))
            why = c["why"] if c else ("not bad in any run" if new.get("runs") else "no runs")
            extra = ""
            if c and why == "fixed":
                extra = ", %d clean runs on newer builds" % c["clean_after"]
            elif c and why == "faded":
                extra = ", last bad %d builds ago" % c["last_bad"]
            rows["dropped"].append((k, "%s was x%.1f: %s%s" % (centre(k), float(a[k]), why, extra)))
        for k in sorted(set(a) & set(b)):
            if abs(float(a[k]) - b[k]) > 1e-6:
                rows["changed"].append((k, "%s x%.1f -> x%.1f" % (centre(k), float(a[k]), b[k])))
        out[mid] = rows
    return out


def report(learned, d):
    lines = ["# Learned spots refresh", ""]
    tot = {"added": 0, "dropped": 0, "changed": 0}
    for mid, rows in d.items():
        for k in tot:
            tot[k] += len(rows[k])
    total = sum(len(v["weights"]) for v in learned.values())
    lines.append("Doubtful cells now %d. Added %d, dropped %d, changed %d." % (
        total, tot["added"], tot["dropped"], tot["changed"]))
    if not any(tot.values()):
        lines.append("Nothing changed.")
    for mid, rows in d.items():
        new = learned.get(mid)
        head = "## %s: %d cells" % (mid, len(new["weights"]) if new else 0)
        if new:
            head += " (%d runs, %d builds)" % (new["runs"], new.get("builds", 0))
        lines += ["", head]
        for kind in ("added", "dropped", "changed"):
            for _, text in rows[kind]:
                lines.append("- %s %s" % (kind, text))
    return "\n".join(lines) + "\n"


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--data", default=DATA)
    ap.add_argument("--report")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    learned = L.learn(run_dirs(a.paths), detail=True)
    old = load_old(a.data)   # a map with no runs keeps its file as it is
    text = report(learned, diff({m: w for m, w in old.items() if m in learned}, learned))
    if not a.dry:
        L.write(a.data, learned)
    if a.report:
        with open(a.report, "w") as f:
            f.write(text)
    if not a.quiet:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

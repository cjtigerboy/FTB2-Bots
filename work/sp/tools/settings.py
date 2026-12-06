"""Collect AI, movement and objective settings from the game's ZRDR trees into JSON.

settings.py <RUN dir> <out dir>
  ai-params.json    aisystem.rdr, the dynamics.rdr values that drive aiming, damage and stuns,
                    MISSION_AI_PARAMS of every campaign mission
  mp-actions.json   the objective actions (plant bomb, grab intel, ...) of every map and mode
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rdr  # noqa: E402


def pairs(lst):
    """Flat [key, [values], key, [values], ...] -> dict; nested lists stay lists."""
    out = {}
    i = 0
    while i + 1 < len(lst):
        k, v = lst[i], lst[i + 1]
        if isinstance(k, str) and isinstance(v, list):
            if all(not isinstance(x, list) for x in v):
                out[k] = v[0] if len(v) == 1 else v
            else:
                out[k] = pairs(v) if any(isinstance(x, str) for x in v) else v
            i += 2
        else:
            i += 1
    return out


def find(lst, key):
    """First value list that follows `key` anywhere in the tree."""
    if not isinstance(lst, list):
        return None
    for i, v in enumerate(lst[:-1]):
        if v == key and isinstance(lst[i + 1], list):
            return lst[i + 1]
    for v in lst:
        r = find(v, key)
        if r is not None:
            return r
    return None


def tree(path, name):
    for _e, d in rdr.chunks(path, "ZRDR", name):
        return rdr.parse(d)
    return None


def main(run, out):
    os.makedirs(out, exist_ok=True)
    aux = os.path.join(run, "AUX_ZRDR.ZDB")
    ai = {"source": "AUX_ZRDR.ZDB aisystem.rdr and dynamics.rdr; <MAP>_SP mission.rdr",
          "aisystem": pairs(tree(aux, "aisystem")),
          "dynamics": pairs(tree(aux, "dynamics")),
          "missions": {}}
    actions = {"source": "<MAP>/<MODE>.ZDB mission.rdr, key actions", "maps": {}}
    for d in sorted(os.listdir(run)):
        p = os.path.join(run, d)
        if not os.path.isdir(p):
            continue
        for f in sorted(os.listdir(p)):
            if not f.upper().endswith(".ZDB") or f.upper().startswith("VCOMMON"):
                continue
            t = tree(os.path.join(p, f), "mission")
            if t is None:
                continue
            gt = find(t, "game_type")
            params = find(t, "MISSION_AI_PARAMS")
            if params:
                ai["missions"]["%s/%s" % (d, f[:-4])] = pairs(params)
            acts = find(t, "actions")
            if acts:
                rows = [pairs(a) for a in acts if isinstance(a, list)]
                rows = [r for r in rows if r]
                if rows:
                    actions["maps"].setdefault(d, {})[f[:-4]] = {
                        "game_type": gt[0] if gt else "", "actions": rows}
    for name, doc in (("ai-params.json", ai), ("mp-actions.json", actions)):
        with open(os.path.join(out, name), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1)
    print("missions with AI params %d, maps with actions %d" % (len(ai["missions"]), len(actions["maps"])))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

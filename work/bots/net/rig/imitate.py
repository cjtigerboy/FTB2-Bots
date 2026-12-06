"""Learn the player's decisions from his sessions (FTB499; writes brain/data/learned/decisions.json for
brain/imitate.py, switch imitate_decisions). scikit-learn in the cloud container only; the bots read
a small tree as JSON.

    python rig/imitate.py <session run>... [--out FILE] [--report FILE] [--depth 4] [--leaf 40]

Player report, 2026-11-19: bots should copy when the player pushes, holds, peeks or rotates. Never
his aim: nothing here touches where or how well a bot shoots.

Each second he is alive and in play (rig/player_play.timeline) is one example. Features, all
things a bot's brain knows too:
  enemy_d       nearest living enemy, m (99 when none is heard)
  enemies_30    enemies within 30 m
  mates_15      team mates within 15 m
  hurt          he was hit in the last 5 s (0/1)
  fighting      he fired in the last 3 s (0/1)
  round_s       seconds since the round started (999 when unknown)
The label is what he did over the next LOOK_S seconds:
  hold    stayed within HOLD_M
  peek    left a spot and came back to it (rig/player_play peek rule) within LOOK_S + 3 s
  push    moved and the nearest enemy came PUSH_M or more closer
  rotate  moved otherwise (repositioned, went round, fell back)
A decision tree (depth --depth, at least --leaf examples a leaf) is fitted and checked by 5-fold
cross validation against always guessing the commonest label; it is written only when it beats
that. Leaves carry the label shares, so the runtime can blend them with the bot's own rule.
"""
import argparse
import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.dirname(HERE)
BOTS = os.path.dirname(NET)
for p in (NET, BOTS):
    if p not in sys.path:
        sys.path.insert(0, p)

from rig import player_play as PP     # noqa: E402

FEATURES = ("enemy_d", "enemies_30", "mates_15", "hurt", "fighting", "round_s")
LABELS = ("hold", "peek", "push", "rotate")
LOOK_S = 3.0
HOLD_M = 1.0
PUSH_M = 3.0
OUT = os.path.join(BOTS, "brain", "data", "learned", "decisions.json")


def examples(rows):
    """[(features dict, label)] from one run's timeline."""
    out = []
    peeks = set()
    for i, a in enumerate(rows):                       # peek starts, as player_play._peeks
        if i and math.hypot(a.x - rows[i - 1].x, a.z - rows[i - 1].z) > 0.5:
            continue
        gone = False
        for b in rows[i + 1:]:
            if b.t - a.t > LOOK_S + 3.0:
                break
            d = math.hypot(b.x - a.x, b.z - a.z)
            if not gone and d >= PP.PEEK_OUT_M:
                gone = True
            elif gone and d <= PP.PEEK_BACK_M * 0.5:
                peeks.add(i)
                break
    last_hit = last_shot = -1e9
    for i, a in enumerate(rows):
        if a.hit:
            last_hit = a.t
        if a.shots:
            last_shot = a.t
        ahead = [b for b in rows[i + 1:] if b.t - a.t <= LOOK_S + 0.5]
        if not ahead or ahead[-1].t - a.t < LOOK_S - 0.5 or any(q.t - p.t > 1.6 for p, q in zip([a] + ahead, ahead)):
            continue                                   # the next seconds are not all there (death, gap)
        end = ahead[-1]
        moved = max(math.hypot(b.x - a.x, b.z - a.z) for b in ahead)
        if i in peeks:
            label = "peek"
        elif moved <= HOLD_M:
            label = "hold"
        elif a.enemy_d is not None and end.enemy_d is not None and a.enemy_d - end.enemy_d >= PUSH_M:
            label = "push"
        else:
            label = "rotate"
        f = {"enemy_d": a.enemy_d if a.enemy_d is not None else 99.0, "enemies_30": a.enemies_30 or 0,
             "mates_15": a.mates_15 or 0, "hurt": 1 if a.t - last_hit <= 5.0 else 0,
             "fighting": 1 if a.t - last_shot <= 3.0 else 0,
             "round_s": a.round_s if a.round_s is not None else 999.0}
        out.append((f, label))
    return out


def tree_json(clf, names):
    """The fitted tree as nested dicts: {"f": feature, "le": threshold, "lo": node, "hi": node} or
    {"p": {label: share}, "n": examples}."""
    t = clf.tree_
    classes = [str(c) for c in clf.classes_]

    def node(i):
        if t.children_left[i] == t.children_right[i]:
            v = t.value[i][0]
            s = float(sum(v)) or 1.0
            return {"p": {c: round(float(x) / s, 3) for c, x in zip(classes, v)}, "n": int(t.n_node_samples[i])}
        return {"f": names[t.feature[i]], "le": round(float(t.threshold[i]), 3),
                "lo": node(t.children_left[i]), "hi": node(t.children_right[i])}
    return node(0)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--report")
    ap.add_argument("--depth", type=int, default=4)
    ap.add_argument("--leaf", type=int, default=40)
    a = ap.parse_args(argv)
    from sklearn.model_selection import cross_val_score, GroupKFold
    from sklearn.tree import DecisionTreeClassifier
    X, y, groups = [], [], []
    for g, run in enumerate(a.runs):
        for f, label in examples(PP.timeline(run)):
            X.append([f[k] for k in FEATURES])
            y.append(label)
            groups.append(g)
    counts = collections.Counter(y)
    lines = ["# Player decisions", "", "%d examples from %d runs: %s" % (
        len(y), len(a.runs), ", ".join("%s %d %%" % (k, round(100.0 * counts[k] / max(1, len(y)))) for k in LABELS))]
    if len(set(groups)) < 2 or len(counts) < 2:
        lines.append("Too little to learn from: nothing written.")
        sys.stdout.write("\n".join(lines) + "\n")
        return 1
    clf = DecisionTreeClassifier(max_depth=a.depth, min_samples_leaf=a.leaf, class_weight=None, random_state=0)
    folds = min(5, len(set(groups)))
    cv = cross_val_score(clf, X, y, groups=groups, cv=GroupKFold(n_splits=folds))
    prior = counts.most_common(1)[0][1] / float(len(y))
    score = float(sum(cv) / len(cv))
    lines.append("cross validation by run (%d folds): %.3f right, always '%s' %.3f" % (
        folds, score, counts.most_common(1)[0][0], prior))
    clf.fit(X, y)
    imp = sorted(zip(FEATURES, clf.feature_importances_), key=lambda kv: -kv[1])
    lines.append("what decides it: " + ", ".join("%s %.2f" % kv for kv in imp if kv[1] > 0))
    if score <= prior:
        lines.append("The tree does no better than the commonest label: nothing written.")
        code = 1
    else:
        data = {"note": "player report, 2026-11-19: the player's decisions (hold, peek, push, rotate) from %d "
                        "session runs (rig/imitate.py); never aim" % len(a.runs),
                "features": list(FEATURES), "labels": list(LABELS), "examples": len(y),
                "shares": {k: round(counts[k] / float(len(y)), 3) for k in LABELS},
                "cv": round(score, 3), "prior": round(prior, 3), "tree": tree_json(clf, FEATURES)}
        with open(a.out, "w") as fh:
            json.dump(data, fh, indent=1)
            fh.write("\n")
        lines.append("Wrote %s" % a.out)
        code = 0
    text = "\n".join(lines) + "\n"
    if a.report:
        with open(a.report, "w") as fh:
            fh.write(text)
    sys.stdout.write(text)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

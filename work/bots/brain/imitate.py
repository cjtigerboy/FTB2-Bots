"""The player's decisions, copied (FTB499, switch imitate_decisions).

Player report, 2026-11-19: bots should copy when the player pushes, holds, peeks or rotates, never
his aim. rig/imitate.py fits a small decision tree to his sessions and writes
brain/data/learned/decisions.json; this reads it in plain Python (no scikit-learn on the PC).

    share(features)   {label: share} at the tree's leaf (None when off or no file)
    features(ctx)     the same six numbers, from what the bot itself knows:
      enemy_d     nearest noticed enemy (seen in the last 10 s) or heard shot, m; 99 when none
      enemies_30  noticed enemies within 30 m
      mates_15    team mates within 15 m
      hurt        hit in the last 5 s
      fighting    an enemy seen in the last 3 s
      round_s     seconds since this bot saw the round go live (BotBrain.round_live_at); 999
                  when unknown (joined mid-round)
    hold_odds(ctx, rule)   the hold roll's odds: rule blended BLEND with P(hold or peek)
    push_factor(ctx)       the hunt 'push' weight's multiplier: P(push) over his share, blended
                           BLEND and kept within PUSH_LIMIT

Only the odds of rolls the bot already makes change (the same generator calls), so nothing here
moves where a bot looks, aims or shoots. Switched off, or with no file, the rule stands as it is.
"""
import json
import os

from . import switches

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "learned", "decisions.json")
BLEND = 0.5
PUSH_LIMIT = (0.5, 2.0)
SEEN_S = 10.0

_cache = {}


def load(path=None):
    path = path or DATA
    if path not in _cache:
        try:
            with open(path, encoding="utf-8") as fh:
                d = json.load(fh) or {}
            _cache[path] = d if isinstance(d.get("tree"), dict) else {}
        except (OSError, ValueError, AttributeError):
            _cache[path] = {}
    return _cache[path]


def forget():
    _cache.clear()


def walk(tree, f):
    """The leaf's label shares for features f (a dict)."""
    node, depth = tree, 0
    while "p" not in node and depth < 64:
        v = f.get(node.get("f"))
        node = node["lo"] if v is not None and float(v) <= node["le"] else node["hi"]
        depth += 1
    return node.get("p") or {}


def share(f, path=None):
    if not switches.on("imitate_decisions"):
        return None
    d = load(path)
    if not d:
        return None
    try:
        return walk(d["tree"], f)
    except (KeyError, TypeError, ValueError):
        return None


def _round_s(ctx):
    t0 = getattr(ctx, "round_live_at", None)
    return 999.0 if t0 is None else max(0.0, ctx.now - t0)


def features(ctx):
    me, now = ctx.me, ctx.now
    per = ctx.perception
    ds = [me.pos.dist2d(c.predicted(now)) for c in per.contacts.values()
          if c.noticed and now - c.last_seen <= SEEN_S]
    s = per.best_suspect(me, now)
    near = min(ds) if ds else None
    if s is not None and now - s.time <= SEEN_S:
        sd = me.pos.dist2d(s.pos)
        near = sd if near is None else min(near, sd)
    fighting = any(c.noticed and now - c.last_seen <= 3.0 for c in per.contacts.values())
    try:
        mates = max(0, ctx.teammates_near(me.pos, 15.0) - 1)     # (counts the bot itself)
    except (AttributeError, TypeError):
        mates = 0
    return {"enemy_d": 99.0 if near is None else near, "enemies_30": sum(1 for d in ds if d < 30.0),
            "mates_15": mates, "hurt": 1 if now - per.last_hit_time <= 5.0 else 0,
            "fighting": 1 if fighting else 0, "round_s": _round_s(ctx)}


def hold_odds(ctx, rule, path=None):
    p = share(features(ctx), path) if switches.on("imitate_decisions") else None
    if not p:
        return rule
    learned = float(p.get("hold", 0.0)) + float(p.get("peek", 0.0))
    return (1.0 - BLEND) * rule + BLEND * learned


def push_factor(ctx, path=None):
    p = share(features(ctx), path) if switches.on("imitate_decisions") else None
    if not p:
        return 1.0
    base = float((load(path).get("shares") or {}).get("push") or 0.0)
    if base <= 0.0:
        return 1.0
    f = (1.0 - BLEND) + BLEND * float(p.get("push", 0.0)) / base
    return min(PUSH_LIMIT[1], max(PUSH_LIMIT[0], f))

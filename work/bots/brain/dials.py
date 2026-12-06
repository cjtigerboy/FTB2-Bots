"""Tuned dials: a small file of settings the bots read in place of a few module constants
(FTB496, switch tuned_dials).

Player report, 2026-11-19: tune the bots' dials (fire timing, pull length, peek length, pace,
hold time) so their play matches the player's recorded sessions, never more accurate than today.
rig/tune_dials.py searches them (Optuna, in the cloud) and writes brain/data/learned/dials.json:

    {"note": "...", "dials": {"brain.roles.LEAN_SHARE": 0.6, "brain.roles.LEAN.rusher.patience": 0.1, ...}}

Only the dials in SPEC are read, each within its own bounds (a value outside is clamped, an
unknown name is skipped), so a file can never reach aim, reaction or anything else. A dotted name
is module, constant and, for a dict constant, the keys inside it. apply() sets them once, at the
runner's start (net/runner/bot_runner.py); switched off, or with no file, nothing changes.
original() gives every dial's value before apply(), for the tuner and the tests.
"""
import importlib
import json
import os

from . import switches

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "learned", "dials.json")

# name -> (low, high): behaviour only. Aim, spread, reaction, damage and sight are not here.
SPEC = {
    # hold time and how much a role's lean overrides the bot's own persona
    "brain.roles.LEAN_SHARE": (0.4, 0.85),
    "brain.roles.PUSH_HOLD": (0.6, 1.0),
    "brain.roles.LEAN.rusher.patience": (0.0, 0.3),
    "brain.roles.LEAN.flanker.patience": (0.0, 0.4),
    "brain.roles.LEAN.support.patience": (0.1, 0.6),
    "brain.roles.LEAN.escort.patience": (0.0, 0.4),
    "brain.states.hunt.STALL_S": ((8.0, 25.0), (25.0, 60.0)),
    # fire timing: the pause between pulls and mid-range pull length (close-in pulls stay as tuned)
    "brain.fightfeel.PAUSE_RATIO": ((0.5, 0.65), (0.75, 1.0)),
    "brain.fightfeel.HOLD_MID_S": ((0.2, 0.25), (0.45, 0.55)),
    # sniper peek: still time to shoot, then the sideways shift
    "net.runner.aim_tune.PEEK_HOLD": ((2.0, 2.6), (3.2, 4.5)),
    "net.runner.aim_tune.PEEK_SHIFT": ((0.3, 0.4), (0.6, 1.0)),
}

_before = {}


def _module(name):
    """(module, attribute path) for a dotted dial name; the module part is the longest that imports."""
    parts = name.split(".")
    for i in range(len(parts) - 1, 0, -1):
        mod = ".".join(parts[:i])
        if mod.startswith("net."):
            mod = mod[4:]                    # the runner package is imported as runner.*
        try:
            return importlib.import_module(mod), parts[i:]
        except ImportError:
            continue
    return None, None


def _clamp(v, lim):
    lo, hi = lim
    if isinstance(lo, tuple):
        v = tuple(v)
        a = min(max(float(v[0]), lo[0]), lo[1])
        b = min(max(float(v[1]), hi[0]), hi[1])
        return (a, max(a, b))
    return min(max(float(v), lo), hi)


def get(name):
    m, path = _module(name)
    if m is None:
        raise KeyError(name)
    obj = getattr(m, path[0])
    for k in path[1:]:
        obj = obj[k]
    return obj


def put(name, value):
    """Set one dial (within its SPEC bounds); its first value is kept for original()."""
    if name not in SPEC:
        raise KeyError(name)
    m, path = _module(name)
    if m is None:
        raise KeyError(name)
    if name not in _before:
        _before[name] = get(name)
    value = _clamp(value, SPEC[name])
    if len(path) == 1:
        setattr(m, path[0], value)
        return value
    obj = getattr(m, path[0])
    for k in path[1:-1]:
        obj = obj[k]
    obj[path[-1]] = value
    return value


def original():
    """Every SPEC dial's value before any put()."""
    out = {}
    for name in SPEC:
        try:
            out[name] = _before[name] if name in _before else get(name)
        except (KeyError, AttributeError, TypeError):
            continue
    return out


def reset():
    for name, v in list(_before.items()):
        m, path = _module(name)
        if len(path) == 1:
            setattr(m, path[0], v)
        else:
            obj = getattr(m, path[0])
            for k in path[1:-1]:
                obj = obj[k]
            obj[path[-1]] = v
    _before.clear()


def load(path=None):
    try:
        with open(path or DATA, encoding="utf-8") as fh:
            return (json.load(fh) or {}).get("dials") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def apply(path=None):
    """Set the stored dials when the switch is on: {name: value set} (empty when off)."""
    if not switches.on("tuned_dials"):
        return {}
    done = {}
    for name, v in load(path).items():
        if name not in SPEC:
            continue
        try:
            done[name] = put(name, v)
        except (KeyError, AttributeError, TypeError, ValueError, IndexError):
            continue
    return done

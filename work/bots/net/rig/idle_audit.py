"""Standing still with no purpose, per alive bot-minute (FTB289 card metric).

Reads a run's bot-*.notes.jsonl (the 1 s "pos" notes, "brain <state>: <note>" lines, hit lines
and round marks). A standing spell is IDLE_S or more inside IDLE_M, in live play only (from a
round's respawn to the round's end). Each spell is put down to the purpose the bot had, by the
same rules as runner/idle_watch.py: hands busy (a plant or defuse hold), a fight (fight notes of engage, or a Hit given or taken in
the last FIGHT_S), a hold (hold state, objective holds), a look around up to LOOK_S; whatever is
left is "no purpose". A human's standing spells (from the wire, where no purpose is known) are
compared with the bots' "all standing" line.

    python3 idle_audit.py <run dir> [<run dir> ...]        one line per run and a total
    python3 idle_audit.py --spells <run dir>               also every no-purpose spell
"""
import glob
import json
import math
import os
import sys

IDLE_S = 4.0
IDLE_M = 0.5
LOOK_S = 6.0
FIGHT_S = 3.0
BUSY_S = 8.0          # a plant or defuse hold is hands busy this long at most
HOLD_NOTES = {
    'objective': ('defend', 'guard the bomb', 'cover the bomb', 'cover the defuser', 'clear the blast',
                  'guard', 'plant', 'defuse', 'escort', 'revive'),
    'engage': ('fighting', 'prone', 'confirming', 'grenade'),
}


def _purpose(state, note, fight_t, t):
    if t - fight_t < FIGHT_S:
        return "fight"
    if state == 'hold':
        return "hold"
    if note in HOLD_NOTES.get(state, ()):
        return "fight" if state == 'engage' else "hold"
    if state == 'investigate' and note == 'looking around':
        return "look"
    return None


def spells(path):
    """(alive seconds, standing, no_purpose) for one bot's notes. standing: [(start, seconds)]
    of every spell of IDLE_S or more inside IDLE_M; no_purpose: [(start, seconds, state, note,
    x, z)] of every stretch of IDLE_S or more inside one spell with no purpose all along (the
    way runner/idle_watch.py counts it: any purpose starts the count again)."""
    alive, standing, nop = 0.0, [], []
    live, state, note, fight_t, busy_until = False, None, None, -99.0, -1.0
    prev = None
    sp = None      # [t0, x, z]
    np = None      # [t0, state, note]

    def end_np(t_end):
        nonlocal np
        if np is not None and t_end - np[0] >= IDLE_S:
            nop.append((np[0], t_end - np[0], np[1], np[2], sp[1], sp[2]))
        np = None

    def end_sp(t_end):
        nonlocal sp
        if sp is None:
            return
        end_np(t_end)
        if t_end - sp[0] >= IDLE_S:
            standing.append((sp[0], t_end - sp[0]))
        sp = None

    for line in open(path):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("ev") != "note":
            continue
        tx, t = r.get("text", ""), r.get("t", 0.0)
        if tx.startswith(("round reset: respawned", "new round")):
            live = True
            continue
        if tx.startswith(("game phase 3 ->", "back in the lobby")):
            end_sp(prev[3] if prev else t)
            live, prev = False, None
            continue
        if tx.startswith("brain "):
            a, _, b = tx[6:].partition(":")
            state, note = a.strip(), b.strip()
            continue
        if tx.startswith(("hit ", "hit by ")):
            fight_t = t
            continue
        if tx.startswith(("plant hold", "defuse hold")):
            busy_until = t + BUSY_S               # hands busy until the request goes out
            continue
        if tx.startswith(("plant request", "defuse request", "plant accepted", "defuse accepted")):
            busy_until = -1.0
            continue
        if not tx.startswith("pos "):
            continue
        p = tx.split()
        if not live or len(p) < 6 or p[5] != "alive":
            end_sp(prev[3] if prev else t)
            prev = None
            continue
        x, z = float(p[1]), float(p[2])
        if prev is not None and t - prev[3] < 1.6:
            alive += t - prev[3]
        else:
            end_sp(prev[3] if prev else t)
        if sp is None or math.hypot(x - sp[1], z - sp[2]) >= IDLE_M:
            end_sp(prev[3] if prev is not None and sp is not None else t)
            sp = [t, x, z]
        else:
            why = "busy" if t < busy_until else _purpose(state, note, fight_t, t)
            if why == "look" and t - sp[0] > LOOK_S:
                why = None
            if why is not None:
                end_np(t)
            elif np is None:
                np = [prev[3] if prev is not None else t, state, note]
        prev = (x, z, state, t)
    end_sp(prev[3] if prev else 0.0)
    return alive, standing, nop


def audit(run):
    alive, stand_s, rows = 0.0, 0.0, []
    for f in sorted(glob.glob(os.path.join(run, "bot-*.notes.jsonl"))):
        a, st, nop = spells(f)
        alive += a
        stand_s += sum(d for _, d in st)
        rows += [(os.path.basename(f)[:6],) + n for n in nop]
    return alive, stand_s, rows


def main(argv):
    show = "--spells" in argv
    runs = [a for a in argv if not a.startswith("--")]
    ta = ts = tn = 0.0
    for run in runs:
        a, st, rows = audit(run)
        n = sum(r[2] for r in rows)
        ta, ts, tn = ta + a, ts + st, tn + n
        m = max(a / 60.0, 1e-9)
        print("%s: %.0f alive bot-min, standing %.2f s per alive bot-min, no purpose %.2f (%d spells, longest %.0f s)" % (
            os.path.basename(run.rstrip("/")), a / 60.0, st / m, n / m, len(rows), max([r[2] for r in rows] or [0])))
        if show:
            for r in sorted(rows, key=lambda r: -r[2]):
                print("   %s t=%.0f %.0f s %s: %s at (%.0f, %.0f)" % (r[0], r[1], r[2], r[3], r[4], r[5] * 10, r[6] * 10))
    if len(runs) > 1:
        m = max(ta / 60.0, 1e-9)
        print("total: %.0f alive bot-min, standing %.2f s per alive bot-min, no purpose %.2f" % (ta / 60.0, ts / m, tn / m))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

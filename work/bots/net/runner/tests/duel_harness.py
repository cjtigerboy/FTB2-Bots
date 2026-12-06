"""Duel harness: two bots, one room, no network, a simulated clock.

A lethality yardstick for changes to how bots fight. Two real HuntBots (brain, runner, trigger,
wire messages and all) are set down at a fixed range on Silent Canyon, on open ground or with
cover beside each, and fight until one dies. Each bot's outgoing datagrams are handed to the
other as the room would relay them. Scored per duel: first-shot delay, duel time (first Hit on
the loser to his death, the manager's "time to kill"), Hits per second on the loser, rounds the
winner fired, head share of Hits, share of rounds fired standing still.

    python -m runner.tests.duel_harness --duels 200 --out duels.json

Every number is compared with the same run with the switches under test off; nothing here is a
target on its own.
"""

import argparse
import json
import math
import os
import random
import statistics
import sys
import time
from unittest import mock

from runner import bot_runner as R
from runner import levels as LEVELS
from runner.tests.test_replay import FakePsp, HUNT, read_capture
from ftb2proto.frames import parse_frame
from ftb2proto.messages import parse_messages
from ftb2proto import client as C
from ftb2proto.objects import ObjectTable
from brain.difficulty import lobby_levels
from brain import fightfeel, switches

RANGES_M = (5.0, 15.0, 30.0, 60.0)
KINDS = ("open", "cover")
STEP = 0.01                 # s, the main loop pass of the tests
LIMIT_S = 45.0              # a duel nobody wins by then is a draw
MAP = "poppy-field"         # Silent Canyon: the map of the recorded match the bots are started from
HIDE_RING = [(math.radians(a), r) for r in (15.0, 25.0, 40.0) for a in range(0, 360, 30)]   # units


_MAP = []


def shared_map():
    """The brain's map and the runner's nav for the duel map, loaded once per process and handed
    to every bot, as the manager hands one world to its fleet. A bot that loads its own copy
    masks it against the collision mesh again (mesh_paths), seconds per bot: most of a duel's
    cost. Map and nav are only read by the bots."""
    if not _MAP:
        sys.path.insert(0, str(R.BOTS.parent / "nav"))
        from navmap import NavMap
        _MAP.append((R.load_map(MAP, "SUPPRESSION"), NavMap.load(MAP)))
    return _MAP[0]


def spawned_bot(seed, level, team=R.Team.MERC, gun=None):
    """A HuntBot brought into a match by the recorded join (as runner.tests.test_replay does),
    with its own persona, skill and loadout from the seed (gun: this primary instead, bare)."""
    rng = random.Random(seed)
    cat = R.Catalog.load()
    ident = R.make_bot(rng, R.Team.MERC, "Duel%d" % seed, level, None, cat, None, "DEMOLITION")
    if gun:
        ident.loadout.primary, ident.loadout.primary_attachments = gun, []
    world, nav = shared_map()
    bot = R.HuntBot(FakePsp(), HOST_MAC, ident, world, nav, None, rng, cat)
    bot.say = lambda text: None
    clock = [1000.0]
    bot.clock = lambda: clock[0]
    for _, dg in read_capture(HUNT):
        if dg.t > 100:
            break
        target = 1000.0 + dg.t
        while bot.state == "match" and clock[0] + STEP < target:
            clock[0] += STEP
            bot.walk(clock[0])
        clock[0] = max(clock[0], target)
        if dg.direction != "recv" or dg.frame is None:
            continue
        for b in dg.frame.blocks:
            try:
                msgs = parse_messages(b.payload)
            except Exception:
                continue
            for m in msgs:
                bot.on_message(dg.frame.channel, m)
    if team == R.Team.SEAL:
        # the second client: SEAL side, its own object block (as in test_two_bots)
        bot.ident.team = R.Team.SEAL
        bot.team_mask = 0x40000001
        bot.obj_base = 200
        bot.my_objects = {200, 201, 202}
        bot.link.objects = ObjectTable()
        bot.link.objects.accept(200, client=2)
        bot.client = 2
    bot.remotes.clear()
    return bot


def _eye(bot, pos, h):
    v = bot.vec(*pos)
    return R.Vec3(v.x, v.y, v.z + h)


def _clear(bot, a, b):
    """Head and chest of a standing body at b both in a clear line from a standing eye at a."""
    e = _eye(bot, a, R.EYE["stand"])
    return bool(bot.world.line_of_sight(e, _eye(bot, b, R.EYE["stand"]))) and \
        bool(bot.world.line_of_sight(e, _eye(bot, b, R.EYE["stand"] * 0.7)))


def _hidden(bot, a, b):
    e = _eye(bot, a, R.EYE["stand"])
    return not bot.world.line_of_sight(e, _eye(bot, b, R.EYE["stand"])) and \
        not bot.world.line_of_sight(e, _eye(bot, b, R.EYE["stand"] * 0.7))


def _standable(bot, x, y, z):
    nav, mesh = bot.nav, getattr(bot.world, "mesh", None)
    if not nav.is_walkable(x, y, z):
        return None
    h = nav.height_at(x, z, y)
    if h is None or abs(h - y) > 15.0:
        return None
    if mesh is not None and LEVELS.cluttered(mesh, x, h, z):
        return None
    return (x, h, z)


def hides(bot, pos, threat):
    """Standable points within 4 m of pos where a standing body is out of the threat's sight."""
    out = []
    for a, r in HIDE_RING:
        p = _standable(bot, pos[0] + math.cos(a) * r, pos[1], pos[2] + math.sin(a) * r)
        if p is not None and _hidden(bot, threat, p):
            out.append((r, p))
    return out


def find_spots(bot, dist_m, kind, count, seed=11):
    """Pairs of standing points dist_m apart in a clear line. 'open': neither has a hide within
    4 m; 'cover': each has one within 3 m."""
    rng = random.Random(seed * 1000 + int(dist_m) * 10 + (kind == "cover"))
    spots, tries = [], 0
    while len(spots) < count and tries < 60000:
        tries += 1
        p = bot.world.random_point(rng)
        a = _standable(bot, p.x * 10.0, p.z * 10.0, p.y * 10.0)
        if a is None:
            continue
        ang = rng.uniform(0.0, 2.0 * math.pi)
        b = _standable(bot, a[0] + math.cos(ang) * dist_m * 10.0, a[1], a[2] + math.sin(ang) * dist_m * 10.0)
        if b is None or not _clear(bot, a, b) or not _clear(bot, b, a):
            continue
        ha, hb = hides(bot, a, b), hides(bot, b, a)
        if kind == "open" and (ha or hb):
            continue
        if kind == "cover" and not (any(r <= 30.0 for r, _ in ha) and any(r <= 30.0 for r, _ in hb)):
            continue
        spots.append((a, b))
    return spots


HOST_MAC = bytes.fromhex("040909090909")


def _deliver(src, dst, start):
    """Hand src's new datagrams to dst, each message once: a bot sends every reliable block to
    the host and again to each peer it knows from the recorded match, so only the host's copy
    is passed on (two copies would land every Hit twice)."""
    for mac, data in src.psp.pdp.sent[start:]:
        f = parse_frame(data)
        if f.channel != "unreliable" and mac != HOST_MAC:
            continue
        payloads = [f.payload] if f.channel == "unreliable" else [bl.payload for bl in f.blocks]
        for p in payloads:
            try:
                msgs = parse_messages(p)
            except Exception:
                continue
            for m in msgs:
                dst.on_message(f.channel, m)
    return len(src.psp.pdp.sent)


def feel_hooks(bot):
    """Stand-ins for the runner hooks the audit thread writes (FTB154), so the gunfight feel
    switches can be measured before those exist: each Trigger gets its rhythm object, and a new
    sighting sets Trigger.not_before from first_shot_delay in place of the runner's flat clock.
    With burst_discipline off this changes nothing."""
    if not switches.on("burst_discipline"):
        return
    for name, item, mode, trig, cls in bot.guns.values():
        trig.rhythm = fightfeel.rhythm_for(bot.ident.persona.key, cls, bot.rng)
    orig = bot.return_fire
    half = math.radians(getattr(bot.ident.skill, "fov_deg", 100.0)) / 2.0

    def return_fire(it, now):
        before, last, lost = getattr(bot, "spotted", None), getattr(bot, "last_target", None), getattr(bot, "lost_t", -99.0)
        orig(it, now)
        sp = getattr(bot, "spotted", None)
        r = bot.remotes.get(sp) if sp is not None else None
        if r is None or sp == before:
            return
        me, t = bot.vec(*bot.pos), bot.vec(r.x, r.y, r.z)
        off = abs(R.wrap_angle(math.atan2(t.y - me.y, t.x - me.x) - bot.yaw))
        again = sp == last and now - lost < 3.0 and off < math.radians(20.0)
        alert = bot.now() < bot.brain.perception.alert_until
        bot.react = fightfeel.first_shot_delay(bot.ident.skill, bot.rng, alert, min(1.0, off / half), again, bot.gun)
        bot.trigger.not_before = bot.spotted_t + bot.react

    bot.return_fire = return_fire


class _Tap:
    """Counts what one bot does in a duel without changing it."""

    def __init__(self, bot, clock):
        self.bot, self.clock = bot, clock
        self.rounds = self.rounds_still = 0
        self.first_round = None
        self.hits_taken = []                     # (time, part)
        shoot, take = bot.shoot_round, bot.take_hit

        def shoot_round(now):
            self.rounds += 1
            if self.first_round is None:
                self.first_round = self.clock[0]
            mv = getattr(bot, "move", R.Vec3())
            if bot.stance == "stand" and math.hypot(mv.x, mv.y) <= 0.1:
                self.rounds_still += 1
            return shoot(now)

        def take_hit(hit):
            alive, health = bot.alive, bot.health
            out = take(hit)
            if alive and (bot.health < health or not bot.alive):
                self.hits_taken.append((self.clock[0], hit.part & 0x0F))
            return out

        bot.shoot_round, bot.take_hit = shoot_round, take_hit


def duel(seed, spot, levels=None, turn_deg=90.0, magazines="full", setup=None, gun=None):
    """One duel. Returns a dict of what happened (see module text). gun: the first bot's
    primary, to measure one gun against the lobby's mix."""
    rng = random.Random(seed)
    lv = levels or lobby_levels(rng, 2)
    a = spawned_bot(seed * 2 + 1, lv[0], gun=gun)
    b = spawned_bot(seed * 2 + 2, lv[1], team=R.Team.SEAL)
    clock = [5000.0]
    pa, pb = spot if rng.random() < 0.5 else (spot[1], spot[0])
    with mock.patch("time.time", lambda: clock[0]):
        for bot, pos, other in ((a, pa, pb), (b, pb, pa)):
            bot.clock = lambda: clock[0]
            bot.reset_t = -99.0
            bot.new_life(pos)
            bot.alive = True
            me, t = bot.vec(*pos), bot.vec(*other)
            bot.yaw = R.wrap_angle(math.atan2(t.y - me.y, t.x - me.x) + math.radians(rng.uniform(-turn_deg, turn_deg)))
            bot.target_yaw = bot.yaw
            # mid-life meeting: the brain forgets the recorded match and takes the body's view
            bot.brain.perception.reset()
            bot.brain.nav.clear()
            bot.brain.aim.sync(bot.yaw, 0.0)
            bot.events = []
            bot.turn0 = abs(R.wrap_angle(math.atan2(t.y - me.y, t.x - me.x) - bot.yaw))
            if magazines == "mixed" and rng.random() < 0.5:
                bot.trigger.mag = bot.mag = rng.randint(1, bot.trigger.mag_size)
            feel_hooks(bot)
            if setup is not None:
                setup(bot)
        ia, ib = len(a.psp.pdp.sent), len(b.psp.pdp.sent)
        a.on_message("reliable", parse_messages(C.seal_object(2, 202, b.pos, 0x40000001))[0])
        b.on_message("reliable", parse_messages(C.seal_object(1, 102, a.pos, 0x80000100))[0])
        ta, tb = _Tap(a, clock), _Tap(b, clock)
        t0 = clock[0]
        while clock[0] - t0 < LIMIT_S and a.alive and b.alive:
            clock[0] += STEP
            a.walk(clock[0])
            b.walk(clock[0])
            ia = _deliver(a, b, ia)
            ib = _deliver(b, a, ib)
        t1 = clock[0]
    out = {"seed": seed, "guns": [a.ident.loadout.primary, b.ident.loadout.primary],
           "classes": [a.guns["primary"][4], b.guns["primary"][4]],
           "personas": [a.ident.persona.key, b.ident.persona.key], "levels": [round(x, 2) for x in lv],
           "first_round": [None if t.first_round is None else round(t.first_round - t0, 3) for t in (ta, tb)],
           "turn": [round(math.degrees(a.turn0)), round(math.degrees(b.turn0))],
           "rounds": [ta.rounds, tb.rounds], "rounds_still": [ta.rounds_still, tb.rounds_still],
           "hits_landed": [len(tb.hits_taken), len(ta.hits_taken)],
           "winner": None, "length": round(t1 - t0, 2)}
    if a.alive == b.alive:
        out["draw"] = "both down" if not a.alive else "time"
        return out
    win, lose, wt, lt = (a, b, ta, tb) if a.alive else (b, a, tb, ta)
    hits = lt.hits_taken
    out["winner"] = 0 if a.alive else 1
    out["blast"] = not hits or getattr(lose, "death_weapon", 0) in (121, 126, 168, 171, 0x9C)
    if hits:
        out["duel_time"] = round(t1 - hits[0][0], 3)
        out["hits"] = len(hits)
        out["head_hits"] = sum(1 for _, p in hits if p == 0)
        out["rounds_per_kill"] = wt.rounds
        if len(hits) > 1 and hits[-1][0] > hits[0][0]:
            out["hits_per_s"] = round((len(hits) - 1) / (hits[-1][0] - hits[0][0]), 2)
    return out


def summary(rows):
    """The yardstick numbers for one cell (range, kind)."""
    won = [r for r in rows if r.get("winner") is not None and not r.get("blast")]
    first = [x for r in rows for x in r["first_round"] if x is not None]
    rounds = sum(sum(r["rounds"]) for r in rows)

    def med(key):
        v = [r[key] for r in won if key in r]
        return round(statistics.median(v), 2) if v else None

    def mean(key):
        v = [r[key] for r in won if key in r]
        return round(statistics.fmean(v), 2) if v else None

    hits = sum(r.get("hits", 0) for r in won)
    landed = sum(sum(r.get("hits_landed", (0, 0))) for r in rows)
    return {"duels": len(rows), "decided": len(won),
            "hits_per_round": round(landed / rounds, 4) if rounds else None,   # every round of both bots
            "draws": sum(1 for r in rows if r.get("winner") is None),
            "blast_kills": sum(1 for r in rows if r.get("blast")),
            "duel_time_median": med("duel_time"), "duel_time_mean": mean("duel_time"),
            "hits_per_s_median": med("hits_per_s"),
            "rounds_per_kill_median": med("rounds_per_kill"), "rounds_per_kill_mean": mean("rounds_per_kill"),
            "hits_per_kill_mean": mean("hits"),
            "head_share": round(sum(r.get("head_hits", 0) for r in won) / hits, 3) if hits else None,
            "still_share": round(sum(sum(r["rounds_still"]) for r in rows) / rounds, 3) if rounds else None,
            "first_round_median": round(statistics.median(first), 2) if first else None,
            "first_round_mean": round(statistics.fmean(first), 2) if first else None,
            "first_round_min": round(min(first), 2) if first else None,
            "length_median": round(statistics.median(r["length"] for r in rows), 2) if rows else None}


def first_side(rows):
    """The first bot's side of a cell (the bot --gun arms): its share of the decided duels,
    its duel time and rounds per kill when it wins, its rounds per second over all duels."""
    won = [r for r in rows if r.get("winner") is not None and not r.get("blast")]
    mine = [r for r in won if r["winner"] == 0]
    return {"decided": len(won), "wins": len(mine),
            "win_share": round(len(mine) / len(won), 3) if won else None,
            "duel_time_median": round(statistics.median(r["duel_time"] for r in mine), 2) if mine else None,
            "rounds_per_kill_mean": round(statistics.fmean(r["rounds_per_kill"] for r in mine), 2) if mine else None,
            "rounds_per_s": round(sum(r["rounds"][0] for r in rows) / max(1e-9, sum(r["length"] for r in rows)), 3)}


def set_switches(on=()):
    """Defaults, with the named switches on (this process only)."""
    switches._values = dict(switches.DEFAULTS, **{k: True for k in on})


def _cell(args):
    dist, kind, n, spots, magazines, seed0, on, gun = args
    set_switches(on)
    rows = []
    for i in range(n):
        rows.append(duel(seed0 + i, spots[i % len(spots)], magazines=magazines, gun=gun))
    return dist, kind, rows


def run(duels=200, ranges=RANGES_M, kinds=KINDS, magazines="full", jobs=1, seed0=1000, spots_per_cell=40, on=(),
        gun=None):
    probe = spawned_bot(1, 0.5)
    cells = []
    for d in ranges:
        for k in kinds:
            spots = find_spots(probe, d, k, spots_per_cell)
            if not spots:
                continue
            cells.append((d, k, duels, spots, magazines, seed0, tuple(on), gun))
    out = {}
    if jobs > 1:
        import multiprocessing
        with multiprocessing.Pool(jobs) as pool:
            done = pool.map(_cell, cells)
    else:
        done = [_cell(c) for c in cells]
    for d, k, rows in done:
        out["%d m %s" % (d, k)] = {"summary": summary(rows), "duels": rows}
    return out


def table(result):
    cols = ("duels", "decided", "draws", "blast_kills", "hits_per_round", "duel_time_median", "duel_time_mean", "hits_per_s_median",
            "rounds_per_kill_median", "hits_per_kill_mean", "head_share", "still_share", "first_round_median",
            "first_round_min")
    lines = ["| cell | " + " | ".join(cols) + " |", "|" + "---|" * (len(cols) + 1)]
    for cell, v in result.items():
        s = v["summary"]
        lines.append("| %s | " % cell + " | ".join(str(s[c]) for c in cols) + " |")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--duels", type=int, default=200)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--magazines", choices=("full", "mixed"), default="full")
    ap.add_argument("--on", action="append", default=[], help="a switch to turn on (repeatable)")
    ap.add_argument("--ranges", type=int, nargs="+", default=list(RANGES_M), help="metres between the two")
    ap.add_argument("--seed0", type=int, default=1000)
    ap.add_argument("--gun", help="the first bot's primary (weapons.json name), against the lobby's mix")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    t = time.perf_counter()
    res = run(a.duels, ranges=a.ranges, magazines=a.magazines, jobs=a.jobs, seed0=a.seed0, on=a.on, gun=a.gun)
    print(table(res))
    if a.gun:
        for cell, v in res.items():
            print("%s, %s: %s" % (cell, a.gun, first_side(v["duels"])))
    print("%.0f s" % (time.perf_counter() - t))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(res, fh)


if __name__ == "__main__":
    main()

"""Self-play statistics of a fleet run, for tuning the bots.

Collected inside the manager from what the bots already do (no extra traffic):
  per bot   kills, deaths, rounds fired, hits (by range band, head share), accuracy,
            time to kill (first hit on a victim to the kill credit), seconds alive,
            seconds stuck (pushing the stick but not moving), seconds bunched;
  per cell  (CELL metres square, brain coordinates: x = game x / 10, y = game z / 10)
            visits, stuck seconds, bunched seconds, deaths.

Written to <run folder>/stats.json every 30 s and at the end. tools/aggregate_stats.py
merges runs into data/selfplay-<map>.json (stuck spots, crowded cells, kill ranges) for the
brain and nav sides to load.
"""

import json
import math
import re
import time

CELL = 2.0                       # metres
STUCK_WINDOW = 3.0               # seconds of pushing with less than STUCK_DIST metres moved
STUCK_DIST = 0.6
BUNCH_RADIUS = 6.0               # metres: about one frag grenade
BUNCH_COUNT = 3                  # this many teammates inside the radius counts as bunched
RANGE_BANDS = (10, 20, 40, 80, 1e9)
HIT_RE = re.compile(r"^hit (\d+) at ([\d.]+) m \((head|body)\)")
KILLED_RE = re.compile(r"^killed by (\d+)")


def band(dist):
    for i, top in enumerate(RANGE_BANDS):
        if dist < top:
            return i
    return len(RANGE_BANDS) - 1


TTK_IDLE_S = 5.0     # a hit on a victim this long after our last one starts a new fight: a stray
                     # hit early in a round must not stretch the time to kill of a later fight


def median(values):
    if not values:
        return None
    v = sorted(values)
    mid = len(v) // 2
    return round(v[mid] if len(v) % 2 else (v[mid - 1] + v[mid]) / 2.0, 2)


class BotStats:
    def __init__(self, slot):
        self.number = slot.number
        self.name = slot.name
        self.team = slot.team
        self.persona = slot.identity.persona.key
        self.skill = round(slot.identity.skill.level, 2)
        self.weapon = None
        self.kills = self.deaths = self.shots = self.hits = self.head_hits = 0
        self.hits_by_band = [0] * len(RANGE_BANDS)
        self.alive_s = self.stuck_s = self.bunched_s = 0.0
        self.first_hit = {}          # victim obj -> [first hit, latest hit] of the fight going on
        self.ttk = []                # seconds from first hit to the kill credit
        self.trail = []              # (time, x, y) for the stuck test
        self.killers = {}

    def row(self):
        acc = self.hits / self.shots if self.shots else None
        return {
            "number": self.number, "name": self.name, "team": self.team, "persona": self.persona,
            "skill": self.skill, "weapon": self.weapon, "kills": self.kills, "deaths": self.deaths,
            "kd": round(self.kills / max(1, self.deaths), 2), "shots": self.shots, "hits": self.hits,
            "accuracy": round(acc, 3) if acc is not None else None,
            "head_share": round(self.head_hits / self.hits, 3) if self.hits else None,
            "hits_by_range": dict(zip(("0-10", "10-20", "20-40", "40-80", "80+"), self.hits_by_band)),
            "ttk_avg_s": round(sum(self.ttk) / len(self.ttk), 2) if self.ttk else None,
            "ttk_median_s": median(self.ttk),
            "ttk_n": len(self.ttk), "alive_s": round(self.alive_s), "stuck_s": round(self.stuck_s),
            "bunched_s": round(self.bunched_s),
        }


class FleetStats:
    def __init__(self, map_id):
        self.map_id = map_id
        self.t0 = time.time()
        self.bots = {}               # slot number -> BotStats
        self.cells = {}              # "cx,cy" -> [visits, stuck_s, bunched_s, deaths]
        self.last_sample = 0.0
        self.rounds = 0
        self.samples = 0

    def of(self, slot):
        b = self.bots.get(slot.number)
        if b is None:
            b = self.bots[slot.number] = BotStats(slot)
        return b

    def cell(self, x, y):
        key = "%d,%d" % (math.floor(x / CELL), math.floor(y / CELL))
        c = self.cells.get(key)
        if c is None:
            c = self.cells[key] = [0, 0.0, 0.0, 0]
        return c

    # -- events from the bots ---------------------------------------------------------
    def on_say(self, slot, bot, text):
        m = HIT_RE.match(text)
        if m:
            b = self.of(slot)
            dist = float(m.group(2))
            b.hits += 1
            b.hits_by_band[band(dist)] += 1
            if m.group(3) == "head":
                b.head_hits += 1
            now = time.time()
            fight = b.first_hit.get(int(m.group(1)))
            if fight is None or now - fight[1] > TTK_IDLE_S:
                b.first_hit[int(m.group(1))] = [now, now]       # a new fight with this victim
            else:
                fight[1] = now
            return
        m = KILLED_RE.match(text)
        if m:
            b = self.of(slot)
            b.deaths += 1
            b.killers[m.group(1)] = b.killers.get(m.group(1), 0) + 1
            if bot.pos is not None:
                self.cell(bot.pos[0] / 10.0, bot.pos[2] / 10.0)[3] += 1
        elif text.startswith("round reset"):
            b = self.of(slot)
            b.first_hit.clear()

    def on_shot(self, slot):
        self.of(slot).shots += 1

    def on_kill(self, slot, victim_obj):
        b = self.of(slot)
        b.kills += 1
        fight = b.first_hit.pop(victim_obj, None)
        now = time.time()
        if fight is not None and now - fight[1] <= TTK_IDLE_S:
            b.ttk.append(now - fight[0])

    # -- once a second ------------------------------------------------------------------
    def sample(self, slots, now):
        dt = now - self.last_sample if self.last_sample else 1.0
        self.last_sample = now
        self.samples += 1
        live = []
        for slot in slots:
            bot = slot.bot
            if slot.state != "active" or bot is None or not bot.spawned or bot.pos is None:
                continue
            b = self.of(slot)
            if b.weapon is None:
                b.weapon = getattr(getattr(bot.ident, "loadout", None), "primary", None)
            if not bot.alive:
                b.trail = []
                continue
            x, y = bot.pos[0] / 10.0, bot.pos[2] / 10.0
            b.alive_s += dt
            c = self.cell(x, y)
            c[0] += 1
            live.append((slot, b, x, y, c))
            pushing = any(abs(v) > 20 for v in getattr(bot, "stick", (0, 0)))
            b.trail.append((now, x, y, pushing))
            while b.trail and now - b.trail[0][0] > STUCK_WINDOW:
                b.trail.pop(0)
            if len(b.trail) >= 3 and now - b.trail[0][0] >= STUCK_WINDOW - 1.1 and all(p[3] for p in b.trail) \
                    and math.hypot(x - b.trail[0][1], y - b.trail[0][2]) < STUCK_DIST:
                b.stuck_s += dt
                c[1] += dt
        for slot, b, x, y, c in live:
            near = sum(1 for s2, _, x2, y2, _ in live
                       if s2 is not slot and s2.team == slot.team and math.hypot(x - x2, y - y2) <= BUNCH_RADIUS)
            if near >= BUNCH_COUNT - 1:
                b.bunched_s += dt
                c[2] += dt

    def summary(self):
        rows = [b.row() for b in sorted(self.bots.values(), key=lambda b: b.number)]
        shots = sum(r["shots"] for r in rows)
        hits = sum(r["hits"] for r in rows)
        kills = sum(r["kills"] for r in rows)
        ttks = [t for b in self.bots.values() for t in b.ttk]
        alive = sum(r["alive_s"] for r in rows)
        minutes = max(1e-6, (time.time() - self.t0) / 60.0)
        return {
            "map": self.map_id, "cell_m": CELL, "minutes": round(minutes, 1), "bots": len(rows),
            "totals": {
                "kills": kills, "deaths": sum(r["deaths"] for r in rows), "shots": shots, "hits": hits,
                "accuracy": round(hits / shots, 3) if shots else None,
                "kills_per_minute": round(kills / minutes, 2),
                "ttk_avg_s": round(sum(ttks) / len(ttks), 2) if ttks else None,
                "ttk_median_s": median(ttks), "ttk_n": len(ttks),
                "stuck_share": round(sum(r["stuck_s"] for r in rows) / alive, 4) if alive else None,
                "bunched_share": round(sum(r["bunched_s"] for r in rows) / alive, 4) if alive else None,
                "kd_spread": [min((r["kd"] for r in rows), default=None), max((r["kd"] for r in rows), default=None)],
            },
            "per_bot": rows,
            "cells": {k: [v[0], round(v[1], 1), round(v[2], 1), v[3]] for k, v in self.cells.items()},
        }

    def write(self, run_dir):
        (run_dir / "stats.json").write_text(json.dumps(self.summary()), encoding="utf-8")

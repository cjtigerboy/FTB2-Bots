"""Position readout (FTB357): where soldiers are, which way they face and their posture, read
from the game's memory and written as JSON lines to <root>/logs/plugin/.

Switch pos_readout (on): the player's own soldier (object 4, the room host) twice a second ->
own-<date>.jsonl (one debugger request a beat; slower when standing still or out of a game, because
every request costs the emulator a little: B3.1 cards 2026-11-18), about 1 MB an hour: the exact play the learning work fits bots to.
Switch draw_log (off, test copies): every soldier 10 times a second -> drawn-<date>.jsonl, where
this PPSSPP actually DRAWS each bot, to set against where the bot sent itself (its pos notes):
warps and rubber-banding measured on the player's side.
Line: {"t": unix time, "s": [[obj, x, y, z, yaw, posture, team], ...]}.
"""
import json
import time
from pathlib import Path

from plugin import soldiers as S


class Readout:
    def __init__(self, root, everyone=False, hz=None):
        self.everyone = everyone
        self.period = 1.0 / (hz or (10.0 if everyone else 2.0))
        self.still = 0                   # beats in a row with nothing new
        self.name = "draw_log" if everyone else "pos_readout"
        d = Path(root) / "logs" / "plugin"
        d.mkdir(parents=True, exist_ok=True)
        self.path = d / ("%s-%s.jsonl" % ("drawn" if everyone else "own", time.strftime("%Y%m%d-%H%M%S")))
        self.fh = None
        self.next = 0.0
        self.last = None
        self.own = S.OwnBody()

    def tick(self, dbg, now):
        if now < self.next - 0.3 * self.period:         # host ticks jitter a little around the beat
            return
        base = self.next if now - self.next < self.period else now  # on the beat, or start again from now
        slow = 1 if self.everyone or self.still < 10 else 4             # still for 5 s / no soldier: every 2 s
        self.next = base + self.period * slow
        rows = []
        if self.everyone:
            found = [v for _, (_, v) in sorted(S.bodies(dbg).items())]
        else:
            v = self.own.read(dbg, now)
            found = [v] if v is not None else []
        for v in found:
            rows.append([v["obj"]] + v["pos"] + [v["yaw"], v["posture"], v["team"]])
        if not rows:
            self.still += 1
            return
        key = json.dumps(rows)
        if not self.everyone and key == self.last:          # standing still: one line, not two a second
            self.still += 1
            return
        self.still = 0
        self.last = key
        if self.fh is None:
            self.fh = open(self.path, "a", encoding="utf-8")
        self.fh.write('{"t": %.3f, "s": %s}\n' % (now, key))
        self.fh.flush()

    def stop(self, dbg):
        if self.fh is not None:
            self.fh.close()
            self.fh = None

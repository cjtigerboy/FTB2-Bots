"""Fire pattern for the runner: how a pad player actually holds the trigger.

The brain says when it wants to shoot; this decides the rhythm: bursts by range and
persona, random burst lengths and pauses (never metronomic), recoil that widens the cone
during a burst and resets on a pause, magazine and reload time per weapon class (no shots
while reloading). Rates are typical real-world rates for each class; the game's own values
are not decoded yet.
"""

import math

# rpm, magazine, reload s, base spread deg, automatic
CLASS = {
    "assault_rifle": (750, 30, 2.4, 1.6, True),
    "rifle": (300, 20, 2.6, 0.9, True),
    "smg": (850, 30, 2.0, 2.5, True),
    "machine_gun": (650, 100, 5.0, 2.4, True),
    "shotgun": (70, 7, 3.0, 5.0, False),
    "sniper": (40, 5, 3.0, 0.2, False),
    "crossbow": (50, 5, 2.5, 0.6, False),
    "pistol": (300, 12, 1.8, 2.0, False),
}
ENGAGE_SHARE = 0.85      # of the weapon's max range (weapons.json): the farthest a bot fires
TAP_M = 30.0            # past this (metres) automatic weapons fire short taps
# FTB280 (switch human_pulls): trigger pulls as the player fires them (his PC sessions, rounds a
# pull from the shot counter: auto p50 11, p90 22; 2-round burst mode p50 5, 3-round p50 8, by
# chaining bursts back to back; past 30 m p50 2). Bots: auto p50 4, burst modes p50 2-3, never
# chained. Rounds a minute and the pause between pulls already matched.
STEADY_M = 20.0          # FTB391 steady_fire (brain\fightfeel.py): within this, no paid-back pause
HUMAN_HOLD_CLOSE_S = (0.5, 1.0)
HUMAN_HOLD_MID_S = (0.6, 1.4)
CHAIN_IN = (1, 2, 2, 3, 3, 4)       # bursts in one pull of a burst-mode gun, in range
CHAIN_FAR = (1, 1, 2)
CHAIN_GAP_S = (0.12, 0.25)          # between two chained bursts (one pull on the shot counter: under 0.35 s)
# Same fight pace (player, 2026-11-17: bot difficulty "dont change them"): the rounds a longer pull
# adds over the old rule's are paid back as pause after it, so rounds per fight second, and with
# them time to kill, stay where they were; only the shape of the fire changes.
PAY_BACK = 0.65                     # share of an auto hold's added firing time paid back (the old holds
                                    # were often merged with the next by short pauses; calibrated on the
                                    # trigger alone, then checked in duels); chained bursts pay it all
PAY_BACK_PLAIN = 0.4                # the same without burst_discipline's rhythm (its pauses are shorter)
OLD_SHARE = {"close": 1.0, "mid": 0.40 / 1.0}   # old mean hold / new mean hold (close in the old
                                                 # 0.5-1.0 s already matched the player: p50 9 rounds under 12 m)
# persona -> (burst length factor, pause factor)
PERSONA = {"rusher": (1.6, 0.7), "sniper": (0.5, 1.6), "camper": (0.8, 1.3), "sneaker": (1.2, 1.0),
           "noobtuber": (1.0, 1.0), "tryhard": (1.2, 0.8), "newbie": (1.3, 1.2)}


def _on(name):
    try:
        from brain import switches
        return switches.on(name)
    except ImportError:
        return True


def _pace(trigger, dist_m):
    """FTB432 gun_handling (brain\\gun_handling.py): the beat added after a pull, or 0."""
    try:
        from brain import gun_handling
    except ImportError:
        return 0.0
    return gun_handling.pace(trigger, dist_m)


def _feel(name):
    """The brain's fightfeel module while its switch `name` is on, else None."""
    try:
        from brain import fightfeel, switches
    except ImportError:
        return None
    return fightfeel if switches.on(name) else None


class Trigger:
    def __init__(self, gun_class, persona, rng, rhythm=None):
        self.rpm, self.mag_size, self.reload_s, self.spread, self.auto = CLASS.get(gun_class, CLASS["assault_rifle"])
        self.cls = gun_class
        self.burst_k, self.pause_k = PERSONA.get(persona, (1.0, 1.0))
        self.rng = rng
        self.mag = self.mag_size
        self.reload_until = 0.0
        self.next_shot = 0.0
        self.burst_left = 0
        self.pause_until = 0.0
        self.recoil = 0.0          # extra cone, grows per shot in a burst
        # FTB125 burst_discipline (brain\fightfeel.py): an optional rhythm object asked for each
        # burst and pause, and a time before which no round goes (the first-shot clock)
        self.rhythm = rhythm
        self.not_before = 0.0
        self.sighting = 0.0        # the not_before value the last burst was started under
        self.burst_n = 0
        self.hold = False          # FTB145 cqc_hold: the trigger is held down at arm's length
        # FTB390 ammo_count: rounds carried beside the magazine (None = endless, as before)
        self.spare = None
        self.spare_full = None

    def apply_profile(self, rpm, mag, auto, burst):
        """Real rate, magazine and fire modes for the weapon actually carried."""
        self.rpm, self.mag_size, self.auto = rpm, mag, auto
        self.fixed_burst = burst if (not auto and burst > 1) else 0
        self.mag = mag

    def carry(self, mags):
        """FTB390: the gun's real supply, `mags` magazines in all with the loaded one (the
        game's own count; its soldier shows an empty gun slung on the back)."""
        self.spare_full = max(0, int(mags) - 1) * self.mag_size
        self.spare = self.spare_full

    def empty(self):
        """FTB390: not a round left, loaded or carried."""
        return self.spare is not None and self.spare <= 0 and self.mag <= 0 and not self.reload_until

    def reset(self):
        """A new life: full magazine, no reload, no burst or recoil in progress."""
        self.mag = self.mag_size
        self.spare = self.spare_full
        self.reload_until = 0.0
        self.next_shot = 0.0
        self.burst_left = 0
        self.pause_until = 0.0
        self.recoil = 0.0
        self.hold = False

    def reloading(self, now):
        if self.reload_until and now >= self.reload_until:
            if self.spare is None:
                self.mag = self.mag_size      # the reload finished: a full magazine
            else:                             # FTB390: from what is carried
                take = min(self.mag_size - self.mag, self.spare)
                self.mag += take
                self.spare -= take
            self.reload_until = 0.0
        return now < self.reload_until

    def start_reload(self, now):
        if not self.reloading(now) and self.mag < self.mag_size and (self.spare is None or self.spare > 0):
            self.reload_until = now + self.reload_s * self.rng.uniform(0.95, 1.15)
            self.burst_left = 0

    def far(self, dist_m):
        """Past the gun's effective range (full damage): single shots and slow pauses."""
        return dist_m > getattr(self, "effective_m", 45.0)

    def max_engage(self):
        """The farthest a bot opens fire with this gun: ENGAGE_SHARE of the game's max range
        (weapons.json max_range; damage falls to zero there, about 40 % is left at this point)."""
        return ENGAGE_SHARE * getattr(self, "max_m", 80.0)

    def burst_length(self, dist_m):
        """Trigger hold from the game's AI (FUN_08aab1a8): automatic weapons in range hold
        0.5-1.0 s; past 1.2x effective range single shots; single-shot classes one round."""
        r = self.rng
        if not self.auto:
            return getattr(self, "fixed_burst", 0) or 1
        if self.far(dist_m):
            return 1
        if dist_m > TAP_M and _on("long_taps"):
            # long range: a short tap, the way players fire across a big map (the spread at full
            # auto makes a long burst a waste there; Bad Habit 8 % of rounds hit at long range)
            return r.choice((2, 3, 3, 4))
        lo, hi = (0.5, 1.0) if not _on("human_pulls") else (
            HUMAN_HOLD_CLOSE_S if dist_m < 12.0 else HUMAN_HOLD_MID_S)
        hold = r.uniform(lo, hi) * self.burst_k
        return max(1, int(round(hold * self.rpm / 60.0)))

    def pause_length(self, dist_m):
        r = self.rng
        if self.cls in ("sniper", "shotgun"):
            base = r.uniform(1.0, 3.0)
            feel = _feel("sniper_pace") if self.cls == "sniper" else None
            if feel is not None:
                # FTB125 sniper_pace: the gun's own pacing (the draw above stays, so the bot's
                # stream runs on as it did)
                return feel.sniper_pause(self, dist_m)
        elif not self.auto:
            base = 60.0 / self.rpm + r.uniform(0.0, 1.15)
            if self.far(dist_m) and _on("range_gate"):
                base *= 2.0                      # past effective range: slower, aimed bursts
        elif self.far(dist_m):
            base = r.uniform(0.15, 1.3)
        elif dist_m > TAP_M and _on("long_taps"):
            base = r.uniform(0.35, 0.8)              # between taps: the recoil settles
        else:
            # in range: 0.35-0.75 s between bursts (was 0.5-1.0; live TTK 2.54 s on 313 Hits,
            # run-20261116-075421, against about 2 s for real players; per-shot spread unchanged)
            base = r.uniform(0.35, 0.75)
        return base * self.pause_k

    def want_shot(self, now, wants_fire, dist_m):
        """True when a round goes out this instant."""
        if self.reloading(now):
            return False
        if self.mag <= 0:
            self.start_reload(now)
            return False
        if not wants_fire or (_on("range_gate") and dist_m > self.max_engage()):
            # beyond the gun's reach (the game's damage falls to nothing at max range): no round
            if now > self.pause_until:
                self.recoil = max(0.0, self.recoil - 0.5)
            self.burst_left = 0
            self.hold = False
            return False
        if now < self.next_shot or now < self.pause_until or now < self.not_before:
            return False
        if self.hold and self.burst_left > 0:
            feel = _feel("cqc_hold")
            if feel is None or dist_m > feel.CQC_OUT_M:
                # he got away from arm's length: the finger comes off, then bursts again
                self.hold = False
                self.burst_left = 0
                self.pause_until = now + (0.25 if feel is None else feel.CQC_RELEASE_S)
                return False
        if self.burst_left <= 0:
            self.burst_left = self.burst_n = self.next_burst(dist_m)
            self.recoil = 0.0 if self.rhythm is None or self.hold else self.rhythm.settle(self, self.burst_n)
        self.burst_left -= 1
        self.mag -= 1
        self.next_shot = now + 60.0 / self.rpm * self.rng.uniform(0.95, 1.1)
        if getattr(self, "chain_gaps", False) and self.burst_left > 0 and \
                (self.burst_n - self.burst_left) % self.fixed_burst == 0:
            r = getattr(self, "pull_rng", None) or self.rng
            self.next_shot += r.uniform(*CHAIN_GAP_S)      # the finger lifts and pulls again
        self.recoil = min(3.0, self.recoil + 0.15)
        if self.burst_left <= 0 and self.hold:
            self.pause_until = self.next_shot        # held until dry: the reload is the pause
        elif self.burst_left <= 0:
            self.pause_until = self.next_shot + (self.pause_length(dist_m) if self.rhythm is None else
                                                 self.rhythm.pause(self, dist_m, self.burst_n))
            self.pause_until += getattr(self, "pull_extra_s", 0.0)
            self.pause_until += _pace(self, dist_m)    # FTB432 gun_handling: long-range taps paced
        return True

    def next_burst(self, dist_m):
        """Rounds in the burst now starting: the Trigger's own rule, or the rhythm object's
        (seconds of hold for a gun on automatic, a round count otherwise). The first burst under
        a new not_before is the first on a newly sighted enemy."""
        self.hold = False
        self.pull_extra_s = 0.0
        feel = _feel("cqc_hold") if self.auto and self.cls != "sniper" else None
        if feel is not None and dist_m <= feel.CQC_M:
            # FTB145 cqc_hold: at arm's length an automatic gun is held down until it is dry or
            # he is gone, the way close fights went. No draw is taken for it.
            self.hold = True
            self.sighting = self.not_before
            return max(1, self.mag)
        feel = _feel("sniper_pace") if self.cls == "sniper" and self.auto else None
        if feel is not None:
            # FTB125 sniper_pace: the one automatic sniper rifle fires a few rounds, not a hold
            if self.rhythm is None:
                self.burst_length(dist_m)            # its draw stays in the bot's stream
            self.sighting = self.not_before
            return feel.sniper_burst(self, dist_m)
        if self.rhythm is None:
            n = self.burst_length(dist_m)
        else:
            first, self.sighting = self.not_before != self.sighting, self.not_before
            v = self.rhythm.burst(self, dist_m, first)
            n = max(1, int(round(v * self.rpm / 60.0))) if self.auto else max(1, int(v))
        n = self.chained(n, dist_m)
        self.pull_extra_s = self.paid_back(n, dist_m)
        return n

    def chained(self, n, dist_m):
        """FTB280 human_pulls: a burst-mode gun's pull is a few bursts back to back."""
        fb = getattr(self, "fixed_burst", 0)
        if self.auto or fb <= 1 or n != fb or not _on("human_pulls"):
            self.chain_gaps = False
            return n
        r = getattr(self, "pull_rng", None) or self.rng
        if self.far(dist_m):
            self.chain_gaps = False                        # past effective range: one aimed burst
            return n
        k = r.choice(CHAIN_FAR if dist_m > TAP_M else CHAIN_IN)
        self.chain_gaps = k > 1
        return min(fb * k, max(fb, self.mag))

    def paid_back(self, n, dist_m):
        """FTB280: seconds of firing this pull adds over what the old rule fired, added to the
        pause after it (same rounds per fight second)."""
        if not _on("human_pulls"):
            return 0.0
        if self.auto and dist_m <= STEADY_M and _on("steady_fire"):
            return 0.0                                     # FTB391: close in nothing is paid back
        shot = 60.0 / self.rpm
        fb = getattr(self, "fixed_burst", 0)
        pay = PAY_BACK if self.rhythm is not None else PAY_BACK_PLAIN
        if not self.auto and fb > 1:
            old, pay = fb, 1.0                             # one burst a pull before
        elif getattr(self, "was_burst", 0) > 1:
            old, pay = self.was_burst, 1.0                 # a burst gun switched to auto
        else:
            if self.cls in ("machine_gun", "sniper") or self.far(dist_m) or dist_m > TAP_M:
                return 0.0                                 # holds and taps unchanged there
            close = dist_m < (8.0 if self.cls == "smg" else 12.0)
            old = n * OLD_SHARE["close" if close else "mid"]
        gaps = (n // fb - 1) * sum(CHAIN_GAP_S) / 2.0 if getattr(self, "chain_gaps", False) else 0.0
        return pay * max(0.0, (n - old) * shot + gaps)

    def cone(self, stance_factor, moving):
        """Spread (radians, full width) for this shot."""
        return math.radians(self.spread) * stance_factor * (1.0 + 0.7 * moving) * (1.0 + self.recoil)

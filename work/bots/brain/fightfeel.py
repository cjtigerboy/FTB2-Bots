"""Gunfight feel (FTB125): how a bot in a fight holds the trigger and when it reloads.

A light pass, each part behind its own switch (brain\\switches.py), none of it meant to change
how deadly a bot is:

burst_discipline  bursts shaped by range for automatic guns, a trigger hand per bot, and one
                  first-shot clock with a human floor (Rhythm, rhythm_for, first_shot_delay)
fire_mix          on top of burst_discipline: not every burst the same shape. Long holds, quick
                  taps and double bursts, mixed by the bot's own style and by the moment
cover_reload      a reload threshold per bot and reloads that do not all start at once
                  (reload_threshold, wants_reload)

Design, numbers and scores: docs\\net-interface.md 2m. Random numbers here come from generators
of our own (own_rng), seeded from the bot's generator and a label without drawing from it, so a
bot's existing random stream is the same with these switches on or off.
"""
import hashlib
import math
import random
import weakref

from . import switches

# ---- burst_discipline -----------------------------------------------------------------------
CLOSE_M = 12.0              # under this an automatic rifle hoses
CLOSE_SMG_M = 8.0
TAP_M = 30.0                # past this automatic guns tap (long_taps, as runner\firing.py)
HOLD_CLOSE_S = (0.5, 1.0)   # trigger hold close in: as today (0.6-1.1 s put Hits per second at 5 m 4-11 % up)
HOLD_CLOSE_SMG_S = (0.5, 1.0)   # SMGs already empty most of a small magazine close in: as today
HOLD_MID_S = (0.25, 0.55)   # controlled bursts at mid range
HOLD_LMG_S = (0.8, 1.5)     # belt-fed and drum guns: longer bursts
HUMAN_HOLD_CLOSE_S = (0.5, 1.0)   # FTB280 human_pulls: the player's own auto pulls (p50 11 rounds, p90 22)
HUMAN_HOLD_MID_S = (0.6, 1.4)
LMG_MAG = 45                # machine guns with at least this magazine count as such (the M1918 does not)
LMG_TAPS = (3, 4, 4, 5, 5, 6)
TAPS = (2, 3, 3, 4)
HAND = (0.85, 1.15)         # per bot, on the hold
PAUSE_RATIO = (0.65, 0.80)  # per bot: pause as a share of the hold (today 0.55 s to 0.75 s = 0.73)
PAUSE_SPREAD = (0.7, 1.3)   # per burst
PAUSE_FLOOR_S = 0.15
GAP_K = (0.9, 1.1)          # per bot, on the gaps of burst-mode guns, snipers and shotguns
RANGING = 0.6               # the first burst on a new enemy at mid range is this share of the drawn length
RANGING_MIN_ROUNDS = 2
KICK = 0.15                 # cone growth per round, as runner\firing.py
OLD_BURST_WEIGHT = 0.778    # rounds of the old 0.5-1.0 s hold, weighted by round: 0.778 x rounds/s x burst_k
BRACE_MAX = -0.5            # a long burst starts braced, at most this far under a settled gun

# ---- steady_fire (FTB391, player report 2026-11-19: "a lot of firing gaps in close encounters or
# around corners or lanes"). His own fire with an enemy within 20 m (9 PC sessions, wire): firing
# 46 % of the time, 3.6 rounds a second, about 8 rounds a pull. Bots (B3.3, Market Day): 32 %,
# 2.0 rounds a second, about 3 a pull: short shapes (taps, quick pulls, split bursts) and a
# pause that grew with every round held. Within STEADY_M an automatic gun fires the plain hold
# (or a long one) and pauses a plain beat after it. Aim and the cone per round are unchanged.
STEADY_M = 20.0
STEADY_PAUSE_S = (0.3, 0.7)

# ---- fire_mix (only with burst_discipline; close and mid bands of guns on automatic) --------
# Clayton's own AK-47 in the capture: 9, 6, 9, 12, 4, 1 rounds. A real online player on film
# (\briefs\footage-xThWbVw1JlQ.md, an M8): 14 rounds, 0.3 s, 5 rounds; 5, 0.3 s, 5; 17 in one
# hold; 13 rounds in quick pulls of 1-2, four a second, walking in at 6-8 m; a 3-round poke
# only as a follow-up. A bot under burst_discipline alone fires one shape per band. Here a
# share of bursts takes another shape. The pause still follows the rounds fired and settle()
# still sets the cone, so rounds per second and the width of the average round stay what they
# were: variety, not accuracy.
MIX_SHARE = {"long": 0.14, "tap": 0.09, "double": 0.11}   # a middling bot at mid range
MIX_OWN = (0.5, 1.6)        # per bot and shape, on its share: two rushers do not fire alike
MIX_MAX = 0.55              # at most this share of a bot's bursts is off its band's shape
MIX_LONG = (1.5, 2.8)       # a long hold at mid range: x the band's hold (up to about 1.8 s)
MIX_LONG_CLOSE = (1.5, 2.1) # close in the hold is long already
MIX_LONG_LMG = (1.2, 1.5)   # machine-gun bursts are long already
MIX_LONG_MAG = 0.7          # ... and never more than this share of a magazine (a dump that runs the
                            # gun dry skips its pause, which would raise the rounds per second)
MIX_TAP = (1, 1, 2, 2, 3)   # rounds
MIX_DOUBLE_GAP_S = (0.2, 0.4)     # between the two halves of a double burst (film: 0.3 s, three times)
MIX_DOUBLE_FIRST = (0.6, 1.0)     # the first half: x the band's hold
MIX_DOUBLE_SECOND = (0.4, 0.6)    # the finish
MIX_PULLS = (4, 8)          # close in a "tap" is a run of this many quick pulls
MIX_PULL = (1, 1, 2)        # rounds a pull
MIX_PULL_GAP_S = (0.07, 0.15)     # between pulls (film: about four pulls a second)
MIX_PULLS_CLOSE = 0.6       # on the tap share close in
MIX_STUCK_BURSTS = 3        # this many bursts into one sighting, sprayers hold longer

# ---- press: the aggression dial ---------------------------------------------------------------
# Clayton, 2026-11-16: "bots need to be a tiny bit more aggressive". One number, PRESS, moves
# four decisions the fight state already makes (brain\\states\\engage.py); 0 is today.
PRESS = 0.25                # the dial, 0-1
PRESS_HITS = 2              # our own Hits on him inside PRESS_HITS_S: he is hurt, go
PRESS_HITS_S = 3.0
PRESS_HIT_PUSH = 1.2        # chance to push on that: PRESS x this x (0.5 + aggression), once per target
PRESS_START = 0.3           # pushing from the first round of a fight: chance + PRESS x this x what is left to 1
PRESS_STALL = 0.4           # the 9-12 s before a fight going nowhere is changed: x (1 - PRESS x this)
PRESS_STALL_PUSH = 0.6      # ... and the chance that the change is a push: + PRESS x this
PRESS_LINGER = 0.6          # the wait after losing him: x (1 - PRESS x this)
PRESS_CHASE = 0.6           # going after him: chance + PRESS x this x what is left to 1
PRESS_HOLD = 0.6            # settling into a hold after the fight: chance x (1 - PRESS x this)

REACT_SPREAD = 0.28         # log-normal sigma, as brain\difficulty.py sample_reaction
REACT_ALERT = 0.75
REACT_EDGE = 0.5            # x (1 + this x off-centre share); 0.9 put the mean first round 0.12 s later than before
REACT_FLOOR_S = 0.20        # a new enemy: never quicker
REACQUIRE = 0.7
REACQUIRE_FLOOR_S = 0.15    # the same enemy back in view within 3 s, near the aim
REACT_CAP_S = 1.5
REACT_DEFAULT_S = 0.40      # no skill given
LMG_START_S = (0.15, 0.35)  # machine guns are slower to start

ATTENTION_S = (0.20, 0.45)  # hit from out of view: nothing happens before this (hit_react, later hand-back)
ATTENTION_SHARE = 0.8       # of the bot's reaction time
HIT_MEMORY_S = 6.0          # landed Hits are remembered this long (press_hurt, later hand-back)

# ---- cover_reload ---------------------------------------------------------------------------
RELOAD_SHARE = {"newbie": (0.10, 0.20), "tryhard": (0.35, 0.45)}
RELOAD_SHARE_OTHER = (0.20, 0.40)
RELOAD_AFTER_S = (0.2, 0.8)     # after the line to the target closes
TOP_UP_SHARE = (0.50, 0.65)     # out of contact: top up under this share (per bot)
TOP_UP_QUIET_S = (3.0, 6.0)     # ... once nothing has been seen or felt this long (per bot)

_own = weakref.WeakKeyDictionary()


def _seed(source):
    """A fixed seed text for the bot behind `source`, read without drawing from it."""
    if source is None or isinstance(source, int):
        return str(source)
    per = _own.get(source)
    if per is None:
        per = _own[source] = {"seed": hashlib.sha1(repr(source.getstate()).encode("ascii")).hexdigest()}
    return per["seed"]


def own_rng(source, label):
    """A random generator of our own for `label`, tied to the bot through `source` (its
    generator, or an integer seed) without taking a draw from it. The same source and label
    give the same generator back, so draws carry on where they stopped."""
    seed = _seed(source)
    if source is None or isinstance(source, int):
        return random.Random("%s:%s" % (seed, label))
    per = _own[source]
    r = per.get(label)
    if r is None:
        r = per[label] = random.Random("%s:%s" % (seed, label))
    return r


def trait(source, label, lo, hi):
    """A number in lo..hi that belongs to the bot for the whole match: the same every time it
    is asked for."""
    return random.Random("%s:trait:%s" % (_seed(source), label)).uniform(lo, hi)


def _key(persona):
    return getattr(persona, "key", persona) or ""


def _persona(key):
    """The persona behind a key (brain\\personas.py), a middling one for a key it does not know."""
    from .personas import PERSONAS
    return PERSONAS.get(key) or PERSONAS["objective"]


class Rhythm:
    """What runner\\firing.py Trigger asks when burst_discipline is on. burst() gives the next
    burst: seconds of trigger hold for a gun on automatic, a round count for any other gun.
    pause() gives the seconds before the next one. The Trigger's persona factors (burst_k,
    pause_k) are applied here, so with this object set the Trigger adds none of its own."""

    def __init__(self, persona, gun_class, rng):
        self.persona = _key(persona)
        self.gun_class = gun_class
        self.rng = own_rng(rng, "rhythm:%s" % gun_class)
        self.hand = trait(rng, "hand", *HAND)                 # the bot's, whatever gun it holds
        self.ratio = trait(rng, "pause-ratio", *PAUSE_RATIO)
        self.gap_k = trait(rng, "gap", *GAP_K)
        # fire_mix: the bot's own leaning toward each shape, and a generator of its own so that
        # burst_discipline draws the same numbers with fire_mix on or off
        self.mix_rng = own_rng(rng, "mix:%s" % gun_class)
        self.style = {k: trait(rng, "mix-" + k, *MIX_OWN) for k in MIX_SHARE}
        self.in_sighting = 0          # bursts since the last new sighting
        self.series = []              # holds still due: the finish of a double burst, the rest of a run of pulls
        self.series_shape = "double"
        self.series_gap = MIX_DOUBLE_GAP_S
        self.series_rounds = 0        # rounds fired in the series so far
        self.series_owed = 0.0        # the breaths taken inside it, taken off the pause after it
        self.shape = "plain"          # the last burst's shape (tests, logs)
        self.dist = 999.0             # metres to the target at the last burst (steady_fire)
        self.steady_rng = own_rng(rng, "steady:%s" % gun_class)

    @staticmethod
    def _lmg(t):
        return t.cls == "machine_gun" and t.mag_size >= LMG_MAG

    @staticmethod
    def _taps(t, dist_m):
        return dist_m > TAP_M and switches.on("long_taps")

    def steady(self, dist_m):
        """FTB391 steady_fire: a fight this close gets the player's long pulls."""
        return dist_m <= STEADY_M and switches.on("steady_fire")

    def band(self, t, dist_m):
        """'single', 'taps', 'close' or 'mid' for a gun on automatic at this range."""
        if t.far(dist_m):
            return "single"
        if self._taps(t, dist_m):
            return "taps"
        return "close" if dist_m < (CLOSE_SMG_M if t.cls == "smg" else CLOSE_M) else "mid"

    def burst(self, t, dist_m, first=False):
        if not t.auto:
            return getattr(t, "fixed_burst", 0) or 1
        shot = 60.0 / t.rpm
        band = self.band(t, dist_m)
        self.dist = dist_m
        if band == "single":
            return shot
        if band == "taps":
            return self.rng.choice(LMG_TAPS if self._lmg(t) else TAPS) * shot
        if self._lmg(t):
            lo, hi = HOLD_LMG_S
        elif band == "close":
            lo, hi = HOLD_CLOSE_SMG_S if t.cls == "smg" else HOLD_CLOSE_S
        else:
            lo, hi = HOLD_MID_S
        if not self._lmg(t) and switches.on("human_pulls"):
            # FTB280: the player's own pulls (as runner\firing.py HUMAN_HOLD_*)
            lo, hi = HUMAN_HOLD_CLOSE_S if band == "close" else HUMAN_HOLD_MID_S
        hold = self.rng.uniform(lo, hi) * t.burst_k * self.hand
        if first and band == "mid" and not self._lmg(t):
            hold = max(hold * RANGING, RANGING_MIN_ROUNDS * shot)
        if switches.on("fire_mix"):
            hold = self._mixed(t, band, hold, first)
        return hold

    def mix(self, t, band):
        """This bot's share of long holds, taps and double bursts in `band` right now."""
        p = _persona(self.persona)
        spray, calm, bold = p.spray, p.caution, p.aggression
        lean = {"long": 0.4 + 1.6 * spray, "tap": 0.4 + 1.4 * calm * (1.0 - spray), "double": 0.5 + bold}
        if band == "close":                     # close in the trigger is held, or pulled fast
            lean["long"] *= 1.6
            lean["tap"] = MIX_PULLS_CLOSE * (0.5 + bold)
        if self._lmg(t):                        # a machine gun is held down or not fired
            lean["tap"] *= 0.2
            lean["double"] *= 0.5
        if self.in_sighting >= MIX_STUCK_BURSTS:   # he is still up: sprayers lean on it
            lean["long"] *= 1.0 + spray
        if t.mag_size and t.mag <= 0.35 * t.mag_size:   # low: the careful nurse it, the others dump it
            lean["long"] *= 0.4 if calm > 0.5 else 1.3
            lean["tap"] *= 1.5 if calm > 0.5 else 0.7
        out = {k: MIX_SHARE[k] * self.style[k] * lean[k] for k in MIX_SHARE}
        if self.steady(self.dist):
            out["tap"] = out["double"] = 0.0       # FTB391: close in, no short or split pulls
        total = sum(out.values())
        if total > MIX_MAX:
            out = {k: v * MIX_MAX / total for k, v in out.items()}
        return out

    def _mixed(self, t, band, hold, first):
        """fire_mix: the band's hold, or another shape in its place."""
        shot = 60.0 / t.rpm
        if first:
            self.in_sighting = 0
            self.series, self.series_rounds, self.series_owed = [], 0, 0.0
        self.in_sighting += 1
        if self.series:                         # the finish of a double burst, the next pull of a run
            self.shape = self.series_shape + "-2"
            return self.series.pop(0)
        self.series_rounds, self.series_owed = 0, 0.0
        self.shape = "plain"
        if first:
            return hold                          # the first burst on a new enemy keeps its shape
        r, x = self.mix_rng, self.mix_rng.random()
        for shape, share in self.mix(t, band).items():
            if x < share:
                self.shape = shape
                break
            x -= share
        if self.shape == "long":
            lmg = self._lmg(t)
            by = MIX_LONG_LMG if lmg else MIX_LONG_CLOSE if band == "close" else MIX_LONG
            return min(hold * r.uniform(*by),
                       max(hold, MIX_LONG_MAG * t.mag_size * shot))
        if self.shape == "tap" and band == "close" and not self._lmg(t):
            self.shape = "pulls"                 # quick pulls of 1-2 rounds, walking in
            pulls = [r.choice(MIX_PULL) * shot for _ in range(r.randint(*MIX_PULLS))]
            self.series, self.series_shape, self.series_gap = pulls[1:], "pulls", MIX_PULL_GAP_S
            return pulls[0]
        if self.shape == "tap":
            return r.choice(MIX_TAP) * shot
        if self.shape == "double":
            self.series = [max(2 * shot, hold * r.uniform(*MIX_DOUBLE_SECOND))]
            self.series_shape, self.series_gap = "double", MIX_DOUBLE_GAP_S
            return max(2 * shot, hold * r.uniform(*MIX_DOUBLE_FIRST))
        return hold

    def settle(self, t, rounds):
        """The cone growth a burst of `rounds` starts from. The old rhythm started every burst
        from a settled gun and then fired 0.5-1.0 s. A shorter burst from a settled gun would
        put every round nearer the aim, so a short burst starts a little unsettled (the pause
        before it was short too), and a longer one starts braced: by so much that the average
        round flies as wide as it did. Bursts are a matter of rhythm here, not of accuracy."""
        if not t.auto or t.cls in ("sniper", "shotgun"):
            return 0.0
        old = OLD_BURST_WEIGHT * t.rpm / 60.0 * t.burst_k
        if self.steady(self.dist):
            # FTB391: close in a long pull starts from a settled gun, not braced under it, so the
            # longer pulls do not tighten the average round (duels at 10 m: Hits a round +3.5 %
            # with the brace)
            return max(0.0, KICK / 2.0 * (old - rounds))
        return max(BRACE_MAX, KICK / 2.0 * (old - rounds))

    def pause(self, t, dist_m, rounds):
        if not t.auto or t.cls in ("sniper", "shotgun"):
            return t.pause_length(dist_m) * self.gap_k        # the gun's own pacing, a bot's own beat
        band = self.band(t, dist_m)
        if band == "single":
            return t.pause_length(dist_m)
        if band == "taps":
            # machine guns tap 3-6 where the others tap 2-4: the pause grows with the tap
            return t.pause_length(dist_m) * (rounds / 3.0 if self._lmg(t) else 1.0)
        if self.steady(dist_m) and not self.series and not self.series_rounds:
            # FTB391: a plain beat after the pull, however long it was
            return self.steady_rng.uniform(*STEADY_PAUSE_S) * t.pause_k * self.gap_k
        # the pause follows the burst, so the rounds per second stay what they were
        if self.series:
            # inside a double burst or a run of pulls: a breath. The pause after the last part
            # is the one all the rounds have earned, less the breaths taken.
            gap = self.mix_rng.uniform(*self.series_gap)
            self.series_rounds += rounds
            self.series_owed += gap
            return gap
        owed = 0.0
        if self.series_rounds:
            rounds, owed = rounds + self.series_rounds, self.series_owed
            self.series_rounds, self.series_owed = 0, 0.0
        hold = rounds * 60.0 / t.rpm / max(0.1, t.burst_k)
        return max(PAUSE_FLOOR_S, hold * self.ratio * t.pause_k * self.rng.uniform(*PAUSE_SPREAD) - owed)


def rhythm_for(persona, gun, rng):
    """The rhythm object for a new Trigger (gun = its weapon class), or None while
    burst_discipline is off: the Trigger then fires exactly as before."""
    if not switches.on("burst_discipline"):
        return None
    return Rhythm(persona, gun, rng)


def first_shot_delay(skill, rng, alert, off_centre, reacquire, gun_class):
    """Seconds from an enemy coming into view to the first round at him: the bot's own reaction
    time, spread log-normally, quicker when alert, slower the farther off centre he appeared.
    Never under REACT_FLOOR_S (REACQUIRE_FLOOR_S for an enemy just lost and near the aim)."""
    r = own_rng(rng, "first-shot")
    base = getattr(skill, "reaction_time", None) or REACT_DEFAULT_S
    d = base * math.exp(r.gauss(0.0, REACT_SPREAD)) * (REACT_ALERT if alert else 1.0)
    d *= 1.0 + REACT_EDGE * max(0.0, min(1.0, off_centre or 0.0))
    if reacquire:
        d = max(REACQUIRE_FLOOR_S, d * REACQUIRE)
    else:
        d = max(REACT_FLOOR_S, d)
    d = min(REACT_CAP_S, d)
    if gun_class == "machine_gun":
        d += r.uniform(*LMG_START_S)
    return d


def attention_delay(skill, rng):
    """Seconds before a bot hit from out of view starts to turn toward the shot: its reaction
    time x ATTENTION_SHARE with a little spread, kept inside ATTENTION_S."""
    base = getattr(skill, "reaction_time", None) or REACT_DEFAULT_S
    d = base * ATTENTION_SHARE * math.exp(own_rng(rng, "attention").gauss(0.0, 0.15))
    return max(ATTENTION_S[0], min(ATTENTION_S[1], d))


def hit_landed(ctx, target_id, part, dist_m, now):
    """The runner claimed a Hit on target_id. Only our own Hits are counted, never the enemy's
    health. press_on_hits reads the count."""
    hits = ctx.__dict__.setdefault("_feel_hits", {})
    mine = hits.setdefault(target_id, [])
    mine.append(now)
    while mine and now - mine[0] > HIT_MEMORY_S:
        del mine[0]


def hits_on(ctx, target_id, now, within=3.0):
    """How many of our Hits landed on target_id in the last `within` seconds."""
    return sum(1 for t in getattr(ctx, "_feel_hits", {}).get(target_id, ()) if now - t <= within)


def _press():
    return PRESS if switches.on("press") else 0.0


def press_start(chance):
    """The chance that the bot pushes in from the start of a fight."""
    return chance + _press() * PRESS_START * (1.0 - chance)


def press_stall(seconds):
    """How long a fight may go nowhere before the bot changes something."""
    return seconds * (1.0 - _press() * PRESS_STALL)


def press_push(chance):
    """The chance that a fight going nowhere is answered by pushing in (else a new angle)."""
    return chance + _press() * PRESS_STALL_PUSH


def press_linger(seconds):
    """How long the bot waits where it lost him."""
    return seconds * (1.0 - _press() * PRESS_LINGER)


def press_chase(chance):
    """The chance that the bot goes after a target it lost."""
    return chance + _press() * PRESS_CHASE * (1.0 - chance)


def press_hold(chance):
    """The chance that the bot settles into a hold when the fight is over."""
    return chance * (1.0 - _press() * PRESS_HOLD)


def press_on_hits(ctx, target_id, aggression, now):
    """True once per target when our own Hits say he is hurt and this bot goes in on it: at
    least PRESS_HITS of our Hits on him inside PRESS_HITS_S. Reads only what the runner told
    us through on_hit_landed, never his health. The draw is from a generator of our own."""
    k = _press()
    if k <= 0.0 or target_id is None:
        return False
    asked = ctx.__dict__.setdefault("_feel_pressed", {})
    if now - asked.get(target_id, -99.0) < HIT_MEMORY_S or hits_on(ctx, target_id, now, PRESS_HITS_S) < PRESS_HITS:
        return False
    asked[target_id] = now
    return own_rng(ctx.rng, "press").random() < k * PRESS_HIT_PUSH * (0.5 + aggression)


def reload_threshold(persona, rng):
    """The share of a magazine at or under which this bot reloads once its target is out of
    view. Drawn once per bot at spawn."""
    lo, hi = RELOAD_SHARE.get(_key(persona), RELOAD_SHARE_OTHER)
    return trait(rng, "reload-share", lo, hi)


class _Reloads:
    """One bot's reload habits (kept on its brain)."""

    def __init__(self, persona, rng):
        self.rng = own_rng(rng, "reloads")
        self.share = reload_threshold(persona, rng)
        self.top_up = trait(rng, "top-up", *TOP_UP_SHARE)
        self.quiet_s = trait(rng, "quiet", *TOP_UP_QUIET_S)
        self.lost_since = None
        self.reload_at = 0.0


def _reloads(ctx):
    h = getattr(ctx, "_feel_reloads", None)
    if h is None:
        h = ctx._feel_reloads = _Reloads(ctx.persona, ctx.rng)
    return h


def _quiet_for(ctx):
    """Seconds since this bot last saw a noticed enemy or was hit."""
    p = ctx.perception
    last = max([c.last_seen for c in p.contacts.values() if c.noticed] + [p.last_hit_time])
    return ctx.now - last


def wants_reload(ctx, weapon, share, lost_since=None):
    """Whether a state's reload wish stands this tick. `share` is the state's own threshold,
    used as it is while cover_reload is off. With it on: a target just lost (lost_since given)
    is answered at the bot's own threshold, a moment after the line closed; out of contact a
    bot under its threshold reloads at once and otherwise tops up only after a quiet spell of
    its own length. The caller keeps its other conditions (not already reloading, rounds in
    reserve)."""
    full = weapon.mag_size
    if not switches.on("cover_reload"):
        return weapon.ammo_in_mag < full * share
    h = _reloads(ctx)
    if lost_since is not None:
        if h.lost_since != lost_since:
            h.lost_since = lost_since
            h.reload_at = lost_since + h.rng.uniform(*RELOAD_AFTER_S)
        return ctx.now >= h.reload_at and weapon.ammo_in_mag <= full * h.share
    if weapon.ammo_in_mag <= full * h.share:
        return True
    return weapon.ammo_in_mag < full * h.top_up and _quiet_for(ctx) >= h.quiet_s


# ---- sniper_pace (runner\firing.py asks; works with or without burst_discipline) -------------
# Clayton, 2026-11-16 8:20 PM: snipers were scary at long range in good hands, much more
# accurate than rifles, never sprayed, a hit usually killed; nobody was cracked at it on PSP
# controls. The M1 fires slowly anyway, hits less hard, did a lot of damage up close and was
# mostly run close in with a laser sight. Today every sniper-class gun waits 1.0-3.0 s x the
# persona's pause factor on top of its own cycle, at any range: a bolt gun fires every
# 2.2-6.6 s, an SR-25 or M1 every 1.0-5.3 s, 5 m away as well as 80.
SNIPER_BOLT_CYCLE_S = 1.2            # a gun whose own cycle is at least this is worked by hand
SNIPER_BOLT_AIM_S = (0.05, 0.6)      # on top of the cycle: back on the target
SNIPER_BOLT_MAX_S = 2.6              # so a shot every 1.5-2.6 s (cycles: M40A1 1.5 s, L96AW 1.8 s, M87ELR 2.1 s)
SNIPER_SEMI_S = {"close": (0.6, 1.0), "mid": (0.8, 1.4), "far": (1.0, 1.9)}   # shot to shot, self-loaders
SNIPER_SEMI_AIMED = 2.0              # from mid range out never faster than this x the gun's cycle (M1: 1.0 s)
SNIPER_SEMI_SNAP_S = 0.1             # close in never faster than the cycle + this (M1: 0.6 s, SR-25: 0.4 s)
SNIPER_AUTO_ROUNDS = {"close": (2, 3, 3, 4), "mid": (2, 2, 3), "far": (1, 1, 2)}   # the VSV-39, the one automatic
SNIPER_AUTO_PAUSE_S = {"close": (0.5, 1.0), "mid": (0.6, 1.2), "far": (0.9, 1.6)}
SNIPER_K = (0.8, 1.3)                # the persona's pause factor, kept inside this
SNIPER_CLOSE_M, SNIPER_FAR_M = 12.0, 30.0


def _sniper_band(dist_m):
    return "close" if dist_m < SNIPER_CLOSE_M else "far" if dist_m > SNIPER_FAR_M else "mid"


def sniper_pause(t, dist_m):
    """sniper_pace: seconds a sniper-class gun waits after a round's own cycle (t = the
    Trigger). Bolt guns: back on the target, a shot every 1.5-2.6 s. Self-loaders (M1, SR-25,
    SAS-R): aimed single shots, quick close in, slower with range, never at the gun's own
    rate. The automatic one: the pause between its short bursts. Draws from a generator of
    its own."""
    r = own_rng(t.rng, "sniper-pace")
    k = min(SNIPER_K[1], max(SNIPER_K[0], t.pause_k))
    cycle = 60.0 / t.rpm
    band = _sniper_band(dist_m)
    if t.auto:
        return r.uniform(*SNIPER_AUTO_PAUSE_S[band]) * k
    if cycle >= SNIPER_BOLT_CYCLE_S:
        return max(0.05, min(r.uniform(*SNIPER_BOLT_AIM_S) * k, SNIPER_BOLT_MAX_S - cycle))
    gap = r.uniform(*SNIPER_SEMI_S[band]) * k
    least = cycle + SNIPER_SEMI_SNAP_S if band == "close" else cycle * SNIPER_SEMI_AIMED
    return max(0.05, max(gap, least) - cycle)


def sniper_burst(t, dist_m):
    """sniper_pace: rounds in the next burst of a sniper-class gun: one, or a few from the
    automatic one. No spray."""
    if not t.auto:
        return getattr(t, "fixed_burst", 0) or 1
    return own_rng(t.rng, "sniper-pace").choice(SNIPER_AUTO_ROUNDS[_sniper_band(dist_m)])


# ---- cqc_hold (runner\firing.py asks; works with or without burst_discipline) ----------------
# Clayton, 2026-11-16 8:57 PM: "make bots fire full auto within like 5m ... thats usually how
# gunfights work in FTB2". Inside CQC_M a gun on automatic is held down until the magazine is
# dry, the enemy is down or out of view, or he is past CQC_OUT_M. Nothing else changes: the
# cone grows by the round as in any burst (so a long hold is wider, not tighter), and from
# CQC_OUT_M out the bursts and pauses are what they were.
CQC_M = 6.0             # metres, eye to eye: inside this the trigger is held ("like 5 m": two
                        # bots 5 m apart on the ground measure 5-6 m while they strafe)
CQC_OUT_M = 8.0         # a hold ends once he is past this
CQC_RELEASE_S = 0.25    # the finger comes off for this long before the bursts start again

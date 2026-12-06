"""How a weak link lags (switch lag_personas, FTB490).

Player report, 2026-11-19: the laggy players of 2013 did not all lag the same way. One was
choppy all game, one was fine and then hung for a moment and snapped on, one was clean for a
while and then stuttered for a few seconds. With this switch the player on a weak link
(laggy_link, FTB332; who it is: laggy_weak, FTB351) gets one of those ways, kept for the night:

- choppy: frequent tiny stalls (CHOPPY_S), every CHOPPY_EVERY_S or so;
- spiky: a rare longer stall (SPIKE_S), and SNAP_AFTER_S after it lets go a short second
  hitch (SNAP_S): the body jumps on, then catches up once more, a little rubber-band;
- bursty: clean for CLEAN_S, then a cluster of short stalls for BURST_S, then clean again.

Only the timing changes. The stall itself is laggy_link's: the whole position/heading/stick
update waits and then goes out as it is, so the sticks always match the motion sent, and Hits,
deaths, the shot counter and reliable messages never wait. No stall in the spawn grace or while
dead (laggy_link). The total stall time per alive minute stays about the same as before
(about 2 s a minute, tests in net/runner/tests/test_lag_personas.py). The persona and its
timings come from their own generator seeded by the name, so no other random stream moves.
"""
import random

PERSONAS = ("choppy", "spiky", "bursty")

CHOPPY_EVERY_S = 6.0
CHOPPY_GAP_S = (2.5, 15.0)
CHOPPY_S = (0.15, 0.25)

SPIKE_EVERY_S = 26.0
SPIKE_GAP_S = (10.0, 60.0)
SPIKE_S = (0.6, 0.85)
SNAP_AFTER_S = (0.25, 0.45)    # clean time between the spike letting go and the hitch
SNAP_S = (0.1, 0.18)

CLEAN_S = (28.0, 48.0)
BURST_S = (2.5, 5.0)
BURST_GAP_S = (0.5, 1.0)       # start to start inside a burst
BURST_STALL_S = (0.15, 0.3)


def pick(name):
    """The persona for this name (the same every time)."""
    return random.Random("%s:lagpersona" % (name or "").lower()).choice(PERSONAS)


class Persona:
    """Stall timing for one weak link. laggy_link.Link asks gap() each time a stall is due
    (seconds to the next one) and length() when the due stall really starts."""

    def __init__(self, name):
        self.kind = pick(name)
        self.rng = random.Random("%s:lagtimes" % (name or "").lower())
        self.cur = None            # length of the stall due now
        self.nxt = None            # length of the stall gap() last scheduled
        self.snap_due = False      # spiky: the hitch after a spike is next
        self.burst_left = 0.0      # bursty: seconds left in the burst

    def _clamped(self, mean, lo_hi):
        return max(lo_hi[0], min(lo_hi[1], self.rng.expovariate(1.0 / mean)))

    def _next(self):
        u = self.rng.uniform
        if self.kind == "choppy":
            return self._clamped(CHOPPY_EVERY_S, CHOPPY_GAP_S), u(*CHOPPY_S)
        if self.kind == "spiky":
            if self.snap_due and self.cur is not None:
                self.snap_due = False
                return self.cur + u(*SNAP_AFTER_S), u(*SNAP_S)
            self.snap_due = True
            return self._clamped(SPIKE_EVERY_S, SPIKE_GAP_S), u(*SPIKE_S)
        if self.burst_left > 0.0:
            g = u(*BURST_GAP_S)
            self.burst_left -= g
            return g, u(*BURST_STALL_S)
        self.burst_left = u(*BURST_S)
        return u(*CLEAN_S), u(*BURST_STALL_S)

    def gap(self):
        self.cur = self.nxt
        g, self.nxt = self._next()
        return g

    def length(self):
        return self.cur if self.cur is not None else self.rng.uniform(*CHOPPY_S)

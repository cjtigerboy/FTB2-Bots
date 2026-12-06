"""A steady clock for a bot soldier's position updates.

The main loop passes every 20 to 40 ms and is sometimes late (the game takes the processor, a
slow pass). Position updates should still leave at an even beat, the real client's about 0.12 s:

- a slot is due every `period` seconds on a fixed beat, so small lateness does not pile up;
- after a late pass exactly one update goes out, with the position the soldier has now; the
  slots that were missed are dropped, never sent as a burst of old positions;
- after a pass late by more than half a period the beat starts again from that send, so two
  updates are never closer than half a period.

position_due() says whether a due slot carries x and z: every slot while the soldier moves, even
by a fraction of a unit (slow movement goes out as many small steps, not as a jump every few
tenths of a second), and once more when it has come to rest.
"""

PERIOD_S = 0.12            # the captured client's beat while moving
MIN_MOVE = 0.05            # units; under this the position has not changed


class SendClock:
    """due(now) is True once per slot.

        clock = SendClock()
        clock.reset(now)                 # spawn, respawn, round start
        if clock.due(now):               # every pass
            ... send what is current ...
    """

    def __init__(self, period=PERIOD_S):
        self.period = float(period)
        self.next = None
        self.last = None
        self.stats = {"sent": 0, "late": 0, "skipped": 0, "restarted": 0, "worst_late_s": 0.0}

    def reset(self, now=None):
        """Start the beat again; the first slot is due at once."""
        self.next = now
        self.last = None

    def due(self, now):
        if self.next is None:
            self.next = now
        if now < self.next:
            return False
        late = now - self.next
        if late > self.period * 0.5:
            # late by more than half a slot: one update now, the beat restarts here
            missed = int(late / self.period)
            self.stats["skipped"] += missed
            self.stats["restarted"] += 1
            self.next = now + self.period
        else:
            self.next += self.period
        if late > 0.03:
            self.stats["late"] += 1
        self.stats["worst_late_s"] = max(self.stats["worst_late_s"], late)
        self.stats["sent"] += 1
        self.last = now
        return True


def position_due(sent, pos, moving):
    """Whether a due slot carries x and z. sent: the (x, z) last sent, or None; pos: the (x, z)
    now; moving: the body is under way (MotionOut.moving())."""
    if sent is None or sent[0] is None or sent[1] is None:
        return True
    d = max(abs(pos[0] - sent[0]), abs(pos[1] - sent[1]))
    if d < 1e-9:
        return False
    return d >= MIN_MOVE or not moving

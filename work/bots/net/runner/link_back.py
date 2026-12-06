"""No link, ledge or ladder move straight off the landing of the last one (switch link_back, FTB342).

climb.advance starts a hand-made link's move (a window), a ledge at a link or a ladder on its own
whenever the body stands at one end and one of the next waypoints of the bot's path lies beyond
the far end (climb._path_ahead). The waypoints are read from the path follower's index, and the
follower does not run while a move owns the body. At the landing the index still points at the
waypoint before the move: on the far side of the link, behind the body. So the move back was
started at once, and at its landing the waypoints past the link were ahead again. Route check,
Thin Ice, the boathouse's upper room out through the window onto the sloped roof ((1284, 48,
912) to (1204, 66, 1092), the lanes thread's flank lane): the body went through the window and
back every 1.5 s for as long as the walk ran, on both seeds, and the path follower never once
saw it outside.

ended() marks the end of every move. For HOLD_S after it, holds() keeps climb.advance from
starting a move on its own until the path follower has moved on: its index changed or it has a
new path. The step rule's own climbs and drops (climb.begin, from a refused step) are not held:
they follow a step the follower aimed.
"""
HOLD_S = 0.6          # at most this long after a move ends (a brain tick or two)


def _on():
    try:
        from brain import switches
        return switches.on("link_back")
    except ImportError:
        return True


def _follower(bot):
    return getattr(getattr(bot, "brain", None), "nav", None)


def ended(bot, now):
    """climb.advance: a move just ended."""
    if not _on():
        return
    f = _follower(bot)
    try:
        bot._link_end = (now, getattr(f, "path", None), getattr(f, "index", None))
    except AttributeError:
        pass


def holds(bot, now):
    """True while no move may start on its own: just after one ended, before the path follower
    has looked at where the body is now."""
    e = getattr(bot, "_link_end", None)
    if e is None:
        return False
    if not _on() or now - e[0] >= HOLD_S:
        bot._link_end = None
        return False
    f = _follower(bot)
    if getattr(f, "path", None) is not e[1] or getattr(f, "index", None) != e[2]:
        bot._link_end = None
        return False
    return True

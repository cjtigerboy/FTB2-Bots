"""The look-ahead aim keeps to floor (switch aim_floor, FTB309; with steady_steer).

steady_steer aims LOOK_AHEAD (2.5 m) along the path when the point there is level with the body
and in sight at chest height. Sight is not floor: on a narrow ramp or a walkway with a drop beside
it the straight line to that point runs over the drop, and the body walks off the side. Route
check, Frosty's Revenge: on the ramp from (1100, 0, 740) to (1133, 16, 708), a diagonal 14 over the
ground beside it, the body at (1120, 11, 720) aimed at the path past the ramp's top corner, cut
across the drop to (1123, 3, 709) and stood by the face below; 5 Demolition routes to the Merc
plant spots stopped there.

A waypoint steady_steer counts as reached from within REACH_STEADY (1.2 m), before the body is
past it, is not reached while the line from the body to the next waypoint, level with the body
(within 0.65 m: not a climb, a drop or a stair), has no floor under it:
the body walks on to it (the same ramp: its top corner counted reached 11 units short, and the
line on to the next corner ran over the drop).

keep(m, path, nudged): the wobble PathFollower._nudge puts on a waypoint (up to 0.45 m) is taken
off again when a leg to or from the moved waypoint has no floor under it and the planner's own
leg has (the same ramp: a waypoint at its top corner moved 4 units south put the leg up it over
the edge).

ok(m, a, b): every SAMPLE units along the line from the body a to the aim point b (heights taken
on the line between them), the collision mesh has floor within a step (6.5) of the line. Without
a mesh, or with the switch off, the aim is taken as before.
"""
import math

STEP = 6.5            # the game's step (sweep.STEP), units
SAMPLE = 3.0          # units between floor samples along the aim line


def _on():
    try:
        from . import switches
        return switches.on("aim_floor")
    except ImportError:
        return True


def ok(m, a, b):
    """True when the line from a to b (brain points, z up) has floor under it all the way."""
    mesh = getattr(m, "mesh", None)
    if mesh is None or not _on() or not hasattr(m, "to_game"):
        return True
    try:
        ga, gb = m.to_game(a), m.to_game(b)
        d = math.hypot(gb[0] - ga[0], gb[2] - ga[2])
        n = int(d / SAMPLE)
        for i in range(1, n + 1):
            t = i * SAMPLE / d
            x, y, z = ga[0] + (gb[0] - ga[0]) * t, ga[1] + (gb[1] - ga[1]) * t, ga[2] + (gb[2] - ga[2]) * t
            if mesh.ground_y(x, z, y, reach=STEP, depth=2.0 * STEP) is None:
                return False
    except Exception:
        return True
    return True


def keep(m, path, nudged):
    """nudged, with each moved waypoint whose legs lose their floor put back where path had it."""
    if getattr(m, "mesh", None) is None or not _on() or len(path) != len(nudged):
        return nudged
    out = list(nudged)
    for i in range(len(out)):
        if out[i] is path[i]:
            continue
        for j in (i - 1, i + 1):
            if 0 <= j < len(out) and not ok(m, out[j], out[i]) and ok(m, path[j], path[i]):
                out[i] = path[i]
                break
    return out

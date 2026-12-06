"""Joins between nav grids as wide as the map has them (switch wide_seams, FTB149).

A map's nav is several grids (the ground, an upper floor, a ship). Where two grids meet they
overlap by a row or a patch of cells at the same place and height, and the game's data links
them at one cell of that overlap. The game changes grid by position alone, so for its soldiers
the whole overlap is open; our nav hops only at the linked cell, so every path between the two
grids runs through one 1 m cell (Getaway, the way out of the SEAL yard at (-495, 597): the
opening is 3 m wide, eight bots queued at its one linked cell).

apply() links every cell of an overlap that already holds one of the game's links: a hop between
the two cells at the same place, as the game's link is. Overlaps without a link are left alone.

One call from bot_runner.mask_paths (apply_bot), for the runner's and the brain's nav.
"""

STEP = 6.5           # two cells at one place are the same floor when their heights are this close


def _on():
    try:
        from brain import switches
        return switches.on("wide_seams")
    except ImportError:
        return True


def twins(nav):
    """{(grid i, grid j, cell x, cell z): (node on i, node on j)}: walkable cells of two grids at
    the same place and height. Cell x, z count in cells of grid i from its own origin."""
    out = {}
    grids = list(nav.grids)
    for i, g in enumerate(grids):
        for j in range(i + 1, len(grids)):
            h = grids[j]
            if abs(g.cell - h.cell) > 1e-6:
                continue
            fx, fz = (g.x_min - h.x_min) / g.cell, (g.z_min - h.z_min) / g.cell
            if abs(fx - round(fx)) > 1e-3 or abs(fz - round(fz)) > 1e-3:
                continue                         # the grids of a map sit on one lattice of cells
            ox, oz = int(round(fx)) + g.ix0 - h.ix0, int(round(fz)) + g.iz0 - h.iz0
            for lz in range(max(0, -oz), min(g.rows, h.rows - oz)):
                row = lz * g.width
                hz = lz + oz
                for lx in range(max(0, -ox), min(g.width, h.width - ox)):
                    if not g.walk[row + lx]:
                        continue
                    hx = lx + ox
                    o = hz * h.width + hx
                    if h.walk[o] and abs(h.h[o] - g.h[row + lx]) <= STEP:
                        out[(i, j, lx, lz)] = (g.base + row + lx, h.base + o)
    return out


def wider(nav):
    """[(a, b)] cell pairs to link: the twins of every overlap that holds a link of the game's."""
    tw = twins(nav)
    if not tw:
        return []
    linked = set()
    for a, ls in nav.links.items():
        for b, _dy, vert in ls:
            if not vert:
                linked.add((a, b))
    left, out = set(tw), []
    while left:
        k = left.pop()
        group, todo = [k], [k]
        while todo:
            i, j, x, z = todo.pop()
            for dz in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    q = (i, j, x + dx, z + dz)
                    if q in left:
                        left.discard(q)
                        group.append(q)
                        todo.append(q)
        ends = set()
        for q in group:
            ends.update(tw[q])
        if any(a in ends or b in ends for a, b in linked
               if nav._split(a)[0] is not nav._split(b)[0]):
            out.extend(tw[q] for q in group if tw[q] not in linked)
    return sorted(out)


def apply(nav):
    """Adds the links to a nav object. Once per nav; returns how many cell pairs were linked."""
    if nav is None or not _on():
        return 0
    done = getattr(nav, "_seams_applied", None)
    if done is not None:
        return done
    n = 0
    for a, b in wider(nav):
        dy = nav.pos(b)[1] - nav.pos(a)[1]
        if not any(m == b for m, _, _ in nav.links.get(a, ())):
            nav.links.setdefault(a, []).append((b, dy, False))
        if not any(m == a for m, _, _ in nav.links.get(b, ())):
            nav.links.setdefault(b, []).append((a, -dy, False))
        n += 1
    if n:
        nav._comp = None
    try:
        nav._seams_applied = n
    except AttributeError:
        pass
    return n


def apply_bot(bot):
    """The runner's nav and the brain's nav of one bot. Never raises: map data must not stop a bot."""
    try:
        brain_nav = getattr(getattr(getattr(bot.world, "world", None), "_m", None), "nav", None)
        for nav in {id(x): x for x in (getattr(bot, "nav", None), brain_nav) if x is not None}.values():
            apply(nav)
    except Exception as e:
        try:
            bot.link.note("wide_seams: %s" % e)
        except Exception:
            pass

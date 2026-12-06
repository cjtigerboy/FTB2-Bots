"""Check the mesh line of sight against the nav grid on every map.

Dev tool. Usage: python check_los.py [map_id ...] [--pairs N]
  ground   for every walkable grid cell, the mesh floor under it must sit near the grid height
  agree    random eye-to-eye pairs: how often mesh and grid estimate agree, and where they differ
  speed    mean time per sight test
"""
import os, sys, random, time, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
from losmesh import LosMesh, EYE_STAND, EYE_CROUCH, EYE_PRONE  # noqa: E402
from navmap import NavMap, list_maps  # noqa: E402


def check(map_id, pairs, rng):
    nav = NavMap.load(map_id)
    t = time.time()
    mesh = LosMesh.load(map_id)
    load_ms = (time.time() - t) * 1000
    # ground
    n = ok = miss = 0
    errs = []
    for g in nav.grids:
        for lz in range(0, g.rows, 2):
            for lx in range(0, g.width, 2):
                o = lz * g.width + lx
                if not g.walk[o]:
                    continue
                x = g.x_min + (lx + g.ix0 + 0.5) * g.cell
                z = g.z_min + (lz + g.iz0 + 0.5) * g.cell
                y = g.h[o]
                gy = mesh.ground_y(x, z, y, reach=8.0, depth=40.0)
                n += 1
                if gy is None:
                    miss += 1
                    continue
                errs.append(abs(gy - y))
                if abs(gy - y) <= 5.0:
                    ok += 1
    errs.sort()
    med = errs[len(errs) // 2] if errs else -1
    # agreement on random pairs within 60 m on the main floor
    nodes = [nav.random_node(rng) for _ in range(pairs * 3)]
    c = collections.Counter()
    tm = tg = 0.0
    done = 0
    for i in range(0, len(nodes) - 1, 2):
        a, b = nav.pos(nodes[i]), nav.pos(nodes[i + 1])
        if (a[0] - b[0]) ** 2 + (a[2] - b[2]) ** 2 > 600 ** 2:
            continue
        ea = (a[0], a[1] + EYE_STAND, a[2]); eb = (b[0], b[1] + EYE_STAND, b[2])
        t = time.perf_counter(); m = mesh.visible(ea, eb); tm += time.perf_counter() - t
        t = time.perf_counter(); gr = nav.line_of_sight(ea, eb, None, None); tg += time.perf_counter() - t
        # symmetric check
        if m != mesh.visible(eb, ea):
            c["asym"] += 1
        c[(m, gr)] += 1
        done += 1
        if done >= pairs:
            break
    # stances: lower eyes should rarely see more; teammates at round start spawns should mostly see each other
    st = collections.Counter()
    for i in range(0, min(len(nodes) - 1, 2 * pairs), 2):
        a, b = nav.pos(nodes[i]), nav.pos(nodes[i + 1])
        if (a[0] - b[0]) ** 2 + (a[2] - b[2]) ** 2 > 400 ** 2:
            continue
        s, c_, p = (mesh.visible_from_feet(a, b, e, e) for e in (EYE_STAND, EYE_CROUCH, EYE_PRONE))
        st["n"] += 1
        st["stand"] += s
        st["crouch"] += c_
        st["prone"] += p
        st["low_sees_more"] += (p and not s) or (c_ and not s)
    sp = collections.Counter()
    mode = "DEM" if "DEM" in nav.modes() else nav.modes()[0]
    for side in (0, 1):
        ss = nav.spawns(mode, side=side, group=0)
        for i in range(len(ss)):
            for j in range(i + 1, len(ss)):
                a = (ss[i]["x"], ss[i]["y"], ss[i]["z"]); b = (ss[j]["x"], ss[j]["y"], ss[j]["z"])
                sp["n"] += 1
                sp["see"] += mesh.visible_from_feet(a, b)
    print("    stance (pairs within 40 m, %d): stand sees %.0f%%, crouch %.0f%%, prone %.0f%%, lower sees more %d;"
          " %s base spawns see teammates %.0f%%" % (
              st["n"], 100.0 * st["stand"] / max(1, st["n"]), 100.0 * st["crouch"] / max(1, st["n"]),
              100.0 * st["prone"] / max(1, st["n"]), st["low_sees_more"], mode, 100.0 * sp["see"] / max(1, sp["n"])))
    print("%-20s load %4.0f ms | ground %5.1f%% within 0.5 m, %4.1f%% no floor, median err %.2f | "
          "pairs %d: both see %d, both blocked %d, mesh-only see %d, grid-only see %d, asym %d | "
          "mesh %.3f ms grid %.3f ms" % (
              map_id, load_ms, 100.0 * ok / max(1, n), 100.0 * miss / max(1, n), med, done,
              c[(True, True)], c[(False, False)], c[(True, False)], c[(False, True)], c["asym"],
              1000 * tm / max(1, done), 1000 * tg / max(1, done)))


def main(argv):
    pairs = 400
    if "--pairs" in argv:
        i = argv.index("--pairs"); pairs = int(argv[i + 1]); del argv[i:i + 2]
    rng = random.Random(1)
    ids = argv or [m["map_id"] for m in list_maps()]
    for m in ids:
        check(m, pairs, rng)


if __name__ == "__main__":
    main(sys.argv[1:])

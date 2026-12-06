"""Self test for navmap: loads every map, checks spawn reachability, paths and sight lines."""
import os, sys, time, random, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from navmap import NavMap, list_maps

def main():
    rng = random.Random(7)
    fails = 0
    for m in list_maps():
        t0 = time.time()
        nav = NavMap.load(m["map_id"])
        t_load = time.time() - t0
        comp = nav._components()
        sizes = collections.Counter(comp.values())
        main_c, main_n = sizes.most_common(1)[0]
        total = len(comp)
        # spawns and objectives in the main component
        sp = bad = 0
        hub = None
        for mode in nav.modes():
            for s in nav.spawns(mode):
                n = nav.nearest_node(s["x"], s["y"], s["z"])
                sp += 1
                if nav.component(n) == main_c:
                    hub = hub or n
                elif hub is None or nav.find_path_nodes(n, hub) is None:
                    bad += 1  # not even a drop down leads to the main area
            for p in nav.points(mode):
                n = nav.nearest_node(p["x"], p["y"], p["z"])
                sp += 1
                if nav.component(n) != main_c:
                    bad += 1
        # paths between random spawn pairs
        ffa = nav.spawns("FFA")
        t0 = time.time(); npaths = 0; nfail = 0; ratio = []
        for _ in range(20):
            a, b = rng.choice(ffa), rng.choice(ffa)
            pa, pb = (a["x"], a["y"], a["z"]), (b["x"], b["y"], b["z"])
            p = nav.find_path(pa, pb)
            npaths += 1
            if p is None:
                nfail += 1
            elif len(p) > 1:
                raw = nav.find_path(pa, pb, smooth=False)
                ratio.append(len(p) / float(len(raw)))
        t_path = (time.time() - t0) / npaths / 2
        # sight lines
        t0 = time.time(); see = 0; nl = 200
        for _ in range(nl):
            a, b = rng.choice(ffa), rng.choice(ffa)
            see += nav.line_of_sight((a["x"], a["y"], a["z"]), (b["x"], b["y"], b["z"]))
        t_los = (time.time() - t0) / nl
        ok = bad == 0 and nfail == 0
        fails += not ok
        print("%-19s load %.2fs nodes %6d main %5.1f%% comps %3d | spawns+points %4d off-main %2d | path fail %d/%d avg %.0f ms keep %.0f%% | los %.2f ms see %2d%% %s" % (
            m["map_id"], t_load, total, 100.0 * main_n / total, len(sizes), sp, bad, nfail, npaths,
            t_path * 1000, 100 * sum(ratio) / max(1, len(ratio)), t_los * 1000, 100 * see // nl, "OK" if ok else "CHECK"))
    print("maps needing a look:", fails)
    return fails

if __name__ == "__main__":
    sys.exit(1 if main() else 0)

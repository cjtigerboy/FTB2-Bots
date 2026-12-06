"""Build or check the stored lanes (brain/data/lanes/<map id>.json; rules in brain/lane_data.py).

From the folder that holds the brain package (work\\bots):

    python brain/tools/make_lanes.py --map morocco-market        build one map
    python brain/tools/make_lanes.py --map dam --mode TAR          build only the set that serves a mode
    python brain/tools/make_lanes.py --all                        build every map with nav data
    python brain/tools/make_lanes.py --check                      check every stored file
    python brain/tools/make_lanes.py --check --map villa

Run it again whenever a map's nav grid or collision mesh changes. A lane that fails a rule is
not written; --check prints every fault and ends with exit code 1 when there is one.
"""
import argparse
import os
import sys

BOTS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
if BOTS not in sys.path:
    sys.path.insert(0, BOTS)

from brain import lane_data                 # noqa: E402
from brain.worldmap import load_map         # noqa: E402


def map_ids():
    load_map('poppy-field', 'SUP')          # puts the nav folder on the path
    from navmap import list_maps
    return [m['map_id'] if isinstance(m, dict) else m for m in list_maps()]


def main(argv=None):
    ap = argparse.ArgumentParser(description='Build or check the stored lanes.')
    ap.add_argument('--map', action='append', help='a map id (may repeat)')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--flanks', action='store_true', help='make the flank lanes afresh, keeping the stored lanes')
    ap.add_argument('--mode', help='with --map: build only the stored set that serves this mode (DEM, TAR, ...)')
    a = ap.parse_args(argv)
    ids = a.map or (map_ids() if a.all or a.check or a.flanks else [])
    if not ids:
        ap.error('give --map or --all')
    if a.mode and not a.map:
        ap.error('--mode goes with --map')
    bad = 0
    for map_id in ids:
        if a.check:
            if not os.path.isfile(os.path.join(lane_data.DATA_DIR, '%s.json' % map_id)):
                continue
            faults = lane_data.check(map_id, load_map)
            print('%s: %s' % (map_id, 'good' if not faults else '%d faults' % len(faults)))
            for f in faults:
                print('  ' + f)
            bad += len(faults)
        elif a.flanks:
            if not os.path.isfile(os.path.join(lane_data.DATA_DIR, '%s.json' % map_id)):
                continue
            data = lane_data.add_flanks(map_id, load_map, log=print)
            print('wrote %s' % lane_data.write(data))
        elif a.mode:
            data = lane_data.rebuild_set(map_id, a.mode, load_map, log=print)
            print('wrote %s' % lane_data.write(data))
        else:
            data = lane_data.build_map(map_id, load_map, log=print)
            print('wrote %s' % lane_data.write(data))
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())

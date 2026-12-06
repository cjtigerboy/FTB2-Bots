"""Feed the rig one map after another: a short Suppression run per map, to see where bots fight.

  python tools/map_sweep.py 2 8 3 5 6 7 9 10 11      (positions in the game's map list)

Start it together with a cycling rig (python -m manager.rig --cycle-minutes 5 --gap 30 ...).
It writes logs/room.json for the first map at once, and for the next map every time the rig
logs that a fleet run started (the file is read by the walk of the run after that). When the
list is used up the file is removed, so the rig is back on the default room. Each finished
run is summarised in logs/map-sweep.json from its stats.json: map, minutes, kills, shots,
accuracy, stuck and bunched share.
Map list positions: 0 Silent Canyon, 1 Bad Habit, 2 Getaway, 3 Surge, 4 Tripwire, 5 Siege,
6 Frosty's Revenge, 7 Cutoff, 8 Market Day, 9 Rockslide, 10 Rift, 11 Thin Ice.
"""
import json
import sys
import time
from pathlib import Path

LOGS = Path(__file__).resolve().parents[1] / "logs"
MODE_SUPPRESSION = 4            # presses right on Game Type


def write_room(position):
    (LOGS / "room.json").write_text(json.dumps({"maps": [{"map": position, "mode": MODE_SUPPRESSION}]}),
                                    encoding="utf-8")


def runs_started():
    try:
        text = (LOGS / "rig-console.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line.split("run folder ")[-1].strip() for line in text.splitlines() if "fleet: run" in line and "started" in line]


def summarise(run):
    try:
        s = json.loads((LOGS / run / "stats.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    t = s["totals"]
    return {"run": run, "map": s["map"], "minutes": s["minutes"], "kills": t["kills"], "shots": t["shots"],
            "hits": t["hits"], "accuracy": t["accuracy"], "kills_per_minute": t["kills_per_minute"],
            "stuck_share": t["stuck_share"], "bunched_share": t["bunched_share"]}


def main():
    queue = [int(x) for x in sys.argv[1:]]
    seen = len(runs_started())
    done = []
    if queue:
        write_room(queue.pop(0))
    while not (LOGS / "stop-rig").exists():
        runs = runs_started()
        if len(runs) > seen:
            seen = len(runs)
            if queue:
                write_room(queue.pop(0))            # for the run after the one that just started
            else:
                (LOGS / "room.json").unlink(missing_ok=True)
        rows = [r for r in (summarise(run) for run in runs) if r]
        if rows != done:
            done = rows
            (LOGS / "map-sweep.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
        if not queue and seen and not (LOGS / "room.json").exists() and len(rows) >= seen:
            pass
        time.sleep(5)


if __name__ == "__main__":
    main()

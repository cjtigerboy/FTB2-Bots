"""Have the rig host's own soldier stand, walk, crouch and go prone, with timestamps.

  python tools/host_postures.py [--port 45002]

For reading the posture index on a live host (network thread request). Each step is
logged with wall-clock time to logs/host-postures.jsonl and a VRAM screenshot is kept
per step in logs/rig-shots (posture-<n>-<label>.png) so the label can be checked.
Buttons: Triangle tap = stance down one step, Triangle hold = prone, analog up = walk.
"""
import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parents[0] / "net" / "rig"))
from ppsspp_dbg import Dbg  # noqa: E402

STEPS = [
    ("stand_still", None, 6),
    ("walk_forward", ("analog", 0.0, 1.0), 5),
    ("stand_still_2", ("analog", 0.0, 0.0), 4),
    ("triangle_tap_1", ("press", "triangle", 4), 6),
    ("triangle_tap_2", ("press", "triangle", 4), 6),
    ("triangle_hold", ("press", "triangle", 50), 7),
    ("triangle_tap_3", ("press", "triangle", 4), 6),
    ("triangle_tap_4", ("press", "triangle", 4), 6),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=45002)
    a = ap.parse_args()
    d = Dbg(a.port)
    shots = HERE / "logs" / "rig-shots"
    shots.mkdir(parents=True, exist_ok=True)
    out = (HERE / "logs" / "host-postures.jsonl").open("a", encoding="utf-8")
    try:
        for n, (label, act, hold) in enumerate(STEPS):
            t = time.time()
            if act and act[0] == "analog":
                d.call("input.analog.send", x=act[1], y=act[2], stick="left")
            elif act:
                d.send("input.buttons.press", button=act[1], duration=act[2])
            time.sleep(hold - 1.5)
            shot = shots / ("posture-%d-%s.png" % (n, label))
            d.vram_shot(str(shot))
            time.sleep(1.0)
            rec = {"label": label, "input": act, "start": time.strftime("%H:%M:%S", time.localtime(t)),
                   "start_epoch": round(t, 2), "end_epoch": round(time.time(), 2), "shot": shot.name}
            out.write(json.dumps(rec) + "\n")
            out.flush()
            print(rec, flush=True)
        d.call("input.analog.send", x=0.0, y=0.0, stick="left")
    finally:
        out.close()
        d.close()


if __name__ == "__main__":
    main()

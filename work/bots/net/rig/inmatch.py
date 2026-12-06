"""Scripted in-match input routine with an epoch-stamped log, to line up with pdp_capture.

  python inmatch.py --port 45002 --out ../../../re/capture/match-2p/inputs-2.jsonl

Each step: label, inputs, hold time. Labels name the intended action; FTB2's actual
mapping for some buttons is still to be confirmed from screenshots/traffic.
"""
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from ppsspp_dbg import Dbg

ROUTINE = [
    ("stand_still", [], 10),
    ("walk_forward", [("analog", 0.0, 1.0)], 5),
    ("stop", [("analog", 0.0, 0.0)], 2),
    ("strafe_right", [("analog", 1.0, 0.0)], 3),
    ("strafe_left", [("analog", -1.0, 0.0)], 3),
    ("stop", [("analog", 0.0, 0.0)], 2),
    ("turn_right_square", [("hold", "square", 120)], 3),     # face buttons turn the view in FTB2 (to confirm)
    ("turn_left_circle", [("hold", "circle", 120)], 3),
    ("look_up_triangle", [("hold", "triangle", 30)], 1),
    ("look_down_cross", [("hold", "cross", 30)], 1),
    ("crouch_down_dpad", [("press", "down", 6)], 2),         # stance (to confirm)
    ("prone_down_dpad", [("press", "down", 6)], 2),
    ("stand_up_dpad", [("press", "up", 6), ("press", "up", 6)], 2),
    ("fire_single_R", [("press", "rtrigger", 4)], 1),
    ("fire_single_R", [("press", "rtrigger", 4)], 1),
    ("fire_burst_R", [("hold", "rtrigger", 60)], 2),
    ("aim_L_hold", [("hold", "ltrigger", 60)], 2),
    ("reload_select", [("press", "select", 6)], 3),           # reload candidate (to confirm)
    ("weapon_switch_right_dpad", [("press", "right", 6)], 2),
    ("weapon_switch_left_dpad", [("press", "left", 6)], 2),
    ("stand_still_end", [], 5),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=45002)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    d = Dbg(a.port)
    with open(a.out, "a") as f:
        for label, acts, hold in ROUTINE:
            t = time.time()
            f.write(json.dumps({"epoch": t, "label": label, "inputs": acts, "hold_s": hold}) + "\n"); f.flush()
            for act in acts:
                if act[0] == "analog":
                    d.call("input.analog.send", x=act[1], y=act[2], stick="left")
                elif act[0] in ("press", "hold"):
                    d.send("input.buttons.press", button=act[1], duration=act[2])  # don't wait for release
            time.sleep(hold)
        d.call("input.analog.send", x=0.0, y=0.0, stick="left")
        f.write(json.dumps({"epoch": time.time(), "label": "routine_end"}) + "\n")
    d.close()
    print("routine done")


if __name__ == "__main__":
    main()

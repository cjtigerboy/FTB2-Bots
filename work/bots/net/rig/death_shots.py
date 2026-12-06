"""Screenshots of a visible PPSSPP window around each bot death, without touching the window.

  python death_shots.py --pid <host PPSSPP pid> --log <bot.jsonl | folder> [--out dir] [--keep 20]

Follows one bot log, or every bot-*.jsonl / bot.jsonl under a folder (for a fleet: the
manager's logs folder; new runs and new bot logs are picked up as they appear). Whenever a
bot reports a death ("killed by"), grabs the window with PrintWindow (no focus change, no
input) 4 times a second for 3 seconds into <out>/death-NNN/ with a note naming the log and
the bot's time, and keeps only the newest --keep death folders (older ones of ours are
deleted). Stops when the window's process ends or <out>/stop exists.
"""
import argparse
import json
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "re" / "scripts"))
import window_shot  # noqa: E402


def logs_under(root):
    root = Path(root)
    if root.is_file():
        return [root]
    runs = sorted(p for p in root.glob("run-*") if p.is_dir())
    found = list(root.glob("bot*.jsonl"))
    if runs:
        found += list(runs[-1].glob("bot*.jsonl"))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--out", default=str(HERE.parents[2] / "re" / "capture" / "death-shots"))
    ap.add_argument("--keep", type=int, default=20)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pos = {}
    for p in logs_under(a.log):
        pos[p] = p.stat().st_size                    # only deaths from now on
    n = max([int(p.name[6:]) for p in out.glob("death-*") if p.name[6:].isdigit()] or [0])
    while not (out / "stop").exists():
        hwnd = window_shot.find(a.pid)
        if not hwnd:
            break
        for log in logs_under(a.log):
            start = pos.get(log, 0)
            try:
                size = log.stat().st_size
            except OSError:
                continue
            if size <= start:
                continue
            with log.open("r", encoding="utf-8") as f:
                f.seek(start)
                chunk = f.read()
            pos[log] = size
            for line in chunk.splitlines():
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("ev") == "note" and str(rec.get("text", "")).startswith("killed by"):
                    n += 1
                    d = out / ("death-%03d" % n)
                    d.mkdir(exist_ok=True)
                    (d / "note.txt").write_text("%s\n%s bot t=%s\n" % (log, rec["text"], rec.get("t")))
                    for i in range(12):
                        try:
                            window_shot.shot(hwnd, str(d / ("%02d.png" % i)))
                        except Exception:
                            pass
                        time.sleep(0.25)
                    folders = sorted(p for p in out.glob("death-*") if p.is_dir())
                    for old in folders[:-a.keep]:
                        shutil.rmtree(old, ignore_errors=True)
        time.sleep(0.2)


if __name__ == "__main__":
    main()

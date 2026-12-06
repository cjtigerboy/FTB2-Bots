"""Measure what N bots cost: CPU, memory, loop smoothness, wire update rate.

  python -m manager.bench [--counts 1,4,8,12,15] [--seconds 75]

Each count runs in a fresh manager process against a fresh mock host process on
test ports (27412, port offset 20000), so the game and the real ad hoc server
are never touched. All bots join at once, ready within 5-6 s, the mock host
starts the match 3 s later; the in-match 10 s samples are averaged. Results go
to logs/bench-<time>/bench.json and a table on stdout.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from .metrics import free_ram_gb

HERE = Path(__file__).resolve().parent
BOTS = HERE.parent


def run_one(n, seconds, out, port):
    out.mkdir(parents=True, exist_ok=True)
    report = out / "mock-report.json"
    py = sys.executable
    flags = 0x08000000 if sys.platform == "win32" else 0          # CREATE_NO_WINDOW
    host = subprocess.Popen([py, "-m", "manager.mock_host", "--port", str(port), "--report", str(report)],
                            cwd=str(BOTS), stdout=open(out / "mock.log", "w"), stderr=subprocess.STDOUT,
                            creationflags=flags)
    try:
        time.sleep(2.0)
        mgr = subprocess.run([py, "-m", "manager", "--bots", str(n), "--stagger", "0", "--ready-min", "5",
                              "--ready-max", "6", "--seconds", str(seconds), "--server-port", str(port),
                              "--port-offset", "20000", "--first-index", "101", "--log-dir", str(out),
                              "--no-wire-log", "--lobby-cap", "0", "--seed", str(1000 + n)],
                             cwd=str(BOTS), stdout=open(out / "manager.log", "w"), stderr=subprocess.STDOUT,
                             creationflags=flags, timeout=seconds + 60)
    finally:
        (out / "mock-stop").write_text("")
        try:
            host.wait(timeout=10)
        except subprocess.TimeoutExpired:
            host.kill()
    run_dirs = sorted(out.glob("run-*"))
    status = json.loads((run_dirs[-1] / "status.json").read_text(encoding="utf-8"))
    mock = json.loads(report.read_text(encoding="utf-8"))
    return status, mock, mgr.returncode


def summarise(n, status, mock):
    samples = [s for s in status.get("samples_all", []) if s.get("bots_active") == n]
    clients = mock["clients"]
    in_match = [c for c in clients if c.get("in_match_s")]
    rates = [c["updates"] / c["in_match_s"] for c in in_match if c["in_match_s"] > 5]
    match_samples = samples[2:] or samples         # skip the joining / lobby windows
    avg = lambda k: round(sum(s[k] for s in match_samples) / max(1, len(match_samples)), 2)  # noqa: E731
    return {
        "bots": n,
        "accepted": sum(1 for c in clients if c.get("block")),
        "spawned": len(in_match),
        "cpu_pct_one_core": avg("cpu_pct_one_core") if match_samples else None,
        "cpu_pct_machine": avg("cpu_pct_machine") if match_samples else None,
        "working_set_mb": max((s["working_set_mb"] for s in samples), default=None),
        "private_mb": max((s["private_mb"] for s in samples), default=None),
        "pass_p95_ms": max((s["pass_p95_ms"] for s in match_samples), default=None),
        "pass_max_ms": max((s["pass_max_ms"] for s in match_samples), default=None),
        "updates_per_bot_s": round(sum(rates) / len(rates), 1) if rates else None,
        "samples": len(match_samples),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m manager.bench")
    ap.add_argument("--counts", default="1,4,8,12,15")
    ap.add_argument("--seconds", type=float, default=75)
    ap.add_argument("--port", type=int, default=27412)
    a = ap.parse_args(argv)
    root = HERE / "logs" / time.strftime("bench-%Y%m%d-%H%M%S")
    rows = []
    for n in [int(x) for x in a.counts.split(",")]:
        if free_ram_gb() < 1.5:
            print("free RAM %.2f GB: stopping the bench before %d bots" % (free_ram_gb(), n), flush=True)
            break
        status, mock, rc = run_one(n, a.seconds, root / ("n-%02d" % n), a.port)
        row = summarise(n, status, mock)
        row["exit"] = rc
        row["free_ram_gb_after"] = round(free_ram_gb(), 2)
        rows.append(row)
        print(json.dumps(row), flush=True)
        (root / "bench.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    keys = ["bots", "accepted", "spawned", "cpu_pct_one_core", "cpu_pct_machine", "working_set_mb",
            "pass_p95_ms", "pass_max_ms", "updates_per_bot_s"]
    print(" | ".join(keys))
    for r in rows:
        print(" | ".join(str(r.get(k)) for k in keys))
    return 0


if __name__ == "__main__":
    sys.exit(main())

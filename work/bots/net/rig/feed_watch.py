"""Read-only kill feed audit of a running host.

  python feed_watch.py --port <host debugger port> --run <manager run folder> [--out dir] [--seconds N]

Reads the host's kill feed text buffer (RAM 0x08D3C000, 4 KB; lines from 0x08D3C2B0, 0x114
bytes apart) through the PPSSPP debugger's memory.read twice a second (5 a second for 4 s after a bot
notes a death), with the safe reader in hostread.py. It never pauses the CPU,
never writes memory and sets no breakpoints; if the host is paused by someone else it waits.
Every new line goes to <out>/feed.jsonl. At the end (or when the host closes) the lines are
matched to the bots' "death sent" notes in the run folder: <out>/feed-audit.json counts
complete / cut / missing / duplicated / wrong-weapon lines, one row per bot death.
"""
import argparse
import glob
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ppsspp_dbg import Dbg  # noqa: E402

FEED_BASE, FEED_SIZE = 0x08D3C000, 0x1000
TOP_SLOTS = (0x2B0, 0x2B1)            # the newest line (its first byte is sometimes a colour code)
LINE = re.compile(r"(.+?) fragged (.+?) with (.+)")


def weapon_names():
    p = HERE.parents[2] / "sp" / "data" / "weapons.json"
    try:
        return {w["id"]: (w["name"], str(w.get("display", "")).split(":")[-1])
                for w in json.load(open(p, encoding="utf-8"))["weapons"]}
    except OSError:
        return {}


def norm(s):
    s = re.sub(r"\{\*.\}", "", s)            # FTB352: color codes in names are not drawn
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def bot_deaths(run):
    """(epoch, victim name, killer obj, weapon id) per 'death sent' note."""
    status = json.load(open(os.path.join(run, "status.json"), encoding="utf-8"))
    by_num = {b["number"]: b for b in status["bots"]}
    by_seal = {b["obj_base"] + 2: b["name"] for b in status["bots"] if b.get("obj_base")}
    out = []
    for p in sorted(glob.glob(os.path.join(run, "bot-*.jsonl"))):
        num = int(re.search(r"bot-(\d+)", p).group(1))
        t0 = None
        own = None
        for line in open(p, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("ev") == "start":
                t0 = r.get("epoch")
            text = str(r.get("text", "")) if r.get("ev") == "note" else ""
            if text.startswith("in the game lobby as"):
                m = re.search(r"as '(.*)' \(", text)
                if m:
                    own = m.group(1)          # the bot's own name (status.json numbers get reused)
            if text.startswith("death sent"):
                m = re.search(r"killer (\d+) weapon (\d+)", r["text"])
                out.append({"t": (t0 or 0) + r["t"], "victim": own or by_num.get(num, {}).get("name"),
                            "killer": by_seal.get(int(m.group(1)), "obj %s" % m.group(1)),
                            "weapon": int(m.group(2))})
    return sorted(out, key=lambda d: d["t"])


def unique_lines(lines, window=30.0):
    """The buffer shows each line in several slots as it scrolls: one record per text."""
    out, last = [], {}
    for l in sorted(lines, key=lambda x: x["ts"]):
        if l["ts"] - last.get(l["text"], -1e9) > window:
            out.append(l)
        last[l["text"]] = l["ts"]
    return out


def victim_of(text):
    """The victim's name in "<killer> fragged <victim> with <weapon>" (None for other lines)."""
    m = LINE.search(text)
    return m.group(2) if m else None


def same_name(shown, name):
    """The feed's victim name against the bot's name (the first character is sometimes a colour
    code byte the watcher cannot read)."""
    if not shown or not name:
        return False
    a, b = norm(shown), norm(name)
    return a == b or (len(a) >= 3 and b.endswith(a) and len(b) - len(a) <= 1)


def audit(lines, deaths, names, top_only=False):
    """top_only: lines are slot changes logged by this version (new lines arrive in the top
    slot); older logs only kept each (slot, text) once, so they are deduplicated by text."""
    if top_only:
        lines = [l for l in lines if int(l["addr"], 16) - FEED_BASE in TOP_SLOTS]
    lines = unique_lines(lines, window=2.0 if top_only else 15.0)
    rows, used = [], set()
    counts = dict(complete=0, cut=0, missing=0, duplicated=0, wrong_weapon=0)
    for d in deaths:
        cands = [i for i, l in enumerate(lines) if same_name(victim_of(l["text"]), d["victim"])
                 and -1.5 <= l["ts"] - d["t"] < 6.0]
        if not cands:
            counts["missing"] += 1
            rows.append(dict(d, result="missing"))
            continue
        if len(cands) > 1:
            counts["duplicated"] += 1
        i = cands[0]
        used.add(i)
        m = LINE.search(lines[i]["text"])
        want = names.get(d["weapon"], ("", ""))
        got = norm(m.group(3)) if m else ""
        if not m or not got:
            res = "cut"
        elif any(want) and not any(n and (got in norm(n) or norm(n) in got) for n in want):
            res = "wrong_weapon"
        else:
            res = "complete"
        counts[res] += 1
        rows.append(dict(d, result=res, line=lines[i]["text"]))
    return counts, rows


BASE_S = 0.5                  # 2 reads a second
FAST_S = 0.2                  # for FAST_FOR seconds after the fleet notes a death
FAST_FOR = 4.0
OVERFLOW_KILLS = 3            # this many deaths inside OVERFLOW_S fill the 4-line buffer
OVERFLOW_S = 1.0


def mark_overflow(rows, deaths):
    """A missing line where 3+ kills landed inside one second is explained by the 4-line buffer
    (several lines print at once and the oldest scroll out between two reads)."""
    times = sorted(d["t"] for d in deaths)
    n = 0
    for r in rows:
        if r["result"] != "missing":
            continue
        t = r["t"]
        burst = max(sum(1 for x in times if s0 <= x < s0 + OVERFLOW_S) for s0 in [x for x in times if t - OVERFLOW_S < x <= t] or [t])
        if burst >= OVERFLOW_KILLS:
            r["result"] = "explained by overflow"
            n += 1
    return n


def main():
    import lowprio
    from hostread import FleetEvents, HostReader, HostUnavailable, host_closed as closed_now
    lowprio.lower()
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", default=str(HERE.parents[2] / "re" / "capture" / ("feed-" + time.strftime("%Y%m%d-%H%M"))))
    ap.add_argument("--seconds", type=float, default=3600)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    lines, slots = [], {}
    t_start = time.time()
    host = HostReader(a.port)
    fleet = FleetEvents(a.run)
    fast_until = 0.0
    host_closed = False
    with open(out / "feed.jsonl", "a", encoding="utf-8") as f:
        while time.time() - t_start < a.seconds and not (out / "stop").exists() and not host.gave_up:
            if fleet.poll():
                fast_until = time.time() + FAST_FOR
            if closed_now(host, a.run):
                host_closed = True
                break                                   # the run is over and the host closed
            if not host.available():
                time.sleep(1.0)
                continue
            try:
                if host.paused():
                    time.sleep(1.0)
                    continue
                raw = host.read(FEED_BASE, FEED_SIZE)
            except HostUnavailable:
                continue                                # backing off (hostread) or closed (above)
            now_slots = {}
            for m in re.finditer(rb"[ -~]{6,}", raw):
                now_slots[m.start()] = m.group()
            for off, text in now_slots.items():
                if slots.get(off) == text:
                    continue
                rec = {"ts": time.time(), "addr": hex(FEED_BASE + off), "text": text.decode()}
                f.write(json.dumps(rec) + "\n")
                f.flush()
                # a new line always arrives in the top slot; the other slots are the same lines
                # scrolling down (a repeat of an earlier identical line is still a new line)
                if off in TOP_SLOTS and ("fragged" in rec["text"] or "with" in rec["text"]):
                    lines.append(rec)
            slots = now_slots
            time.sleep(FAST_S if time.time() < fast_until else BASE_S)
    host.close()
    deaths = [x for x in bot_deaths(a.run) if x["t"] >= t_start]
    report = {"host": host.report(), "deaths": len(deaths), "lines": len(lines)}
    if host.ok_reads == 0 or host.gave_up:
        # never a zero audit that looks like a result
        report.update(status="no host data", reason="debugger did not answer" if host.ok_reads == 0 else
                      "debugger stopped answering after %d reads" % host.ok_reads, counts=None)
    else:
        # judged on every slot change logged this run, one record per text within 15 s (at 2
        # reads a second a line can scroll out of the top slot before it is seen there;
        # run-20261116-090656: top-slot only gave 22 of 56, all changes 55 of 56)
        every = []
        for line in open(out / "feed.jsonl", encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("ts", 0) >= t_start and ("fragged" in r["text"] or "with" in r["text"]):
                every.append(r)
        counts, rows = audit(every, deaths, weapon_names())
        counts["explained_by_overflow"] = mark_overflow(rows, deaths)
        counts["missing"] -= counts["explained_by_overflow"]
        report.update(status="ok" if not host_closed else "ok (host closed)", counts=counts, rows=rows)
    json.dump(report, open(out / "feed-audit.json", "w", encoding="utf-8"), indent=1)
    print(json.dumps({"status": report["status"], "counts": report.get("counts"), "host": host.report()}))


if __name__ == "__main__":
    main()

"""Read-only check of every soldier as the HOST sees it: no window, no pause, no writes.

  python state_watch.py --port <host debugger port> --run <manager run folder> [--out dir] [--seconds N]
  python state_watch.py --state <save state.ppst>          (offline: print what it finds)

What it reads (PPSSPP debugger memory.read only; it waits while someone else has the CPU paused):
- The host's copy of each SealObject's state (the replicated SealState, 0x80 bytes, two buffers
  0x90 apart per object). Found by signature: team mask at +0x0C (SEAL 0x40000001 / Merc
  0x80000100), field 3 at +0x14 = CRC32 of a character type name, unit id at +0x2C = object + 32.
  Fields are decoded with ftb2proto.schema (offsets from FTB2's registration table): body state
  record (36), health (24-29), current item (8), fire mode (32), net life (30), killer (10),
  kill weapon (31), unit id (9), stats (12-17), position (0-2).
- The soldier body list: begin/end pointers at 0x08D58910 (a vector of body pointers); body +0x00
  = the SealObject id, +0x18 f32 x, y, z = where the host actually draws the soldier, +0xD8 team,
  +0x620 bits 18-22 posture index (spread and lock-on pick), +0x324 bit 0x400000 (posture
  override flag); both logged per change for the posture question.
  Found in the 2-player save states (match-2p-host/client.ppst).

Round starts (3+ soldiers back to life within 2 s): 3 s later every bot must be up, at full
health, with a stance record (named regressions: the third-life freeze, the crouched ghost at the
death spot). Bots whose soldier copy disappears from the host between scans count as drops.

Checks, one row per death (net life 1 -> 2 on the host's copy):
  record state 11 with a valid death code (or 15 then 11 for blasts) within 1.5 s, head and torso
  health 0, item 255 and fire mode 0, killer and weapon set, the drawn body within 5 units of the
  death spot 1 s later. Per respawn (2/3 -> 1): record stance state, health 255, item not 255,
  killer 0xFFFF, weapon 255. Always: unit id = object + 32.
Output: <out>/state.jsonl (changes), <out>/state-audit.json (counts and rows), <out>/bodies/
(raw body bytes around the first deaths, for finding the animation fields; capped).
"""
import argparse
import json
import math
import os
import struct
import sys
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from ftb2proto import schema  # noqa: E402

TEAMS = {0x40000001: "seal", 0x80000100: "terr"}
STATE_INDEX = {1: 0, 2: 1, 3: 2}
# Baseline from real players (2026-11-16): the real client keeps sending its body's position
# for about 2.6 s after death (capture play-20261116-022802): a bullet death moved 6 units by
# 1.2 s and 6 more by 2.5 s, a grenade death 41 units in 0.7 s; the rig host's own soldier
# (run-20261116-065302): falls 2.0-13.8, then 0.1-2.8 (bullets) and 20.3 (blast) more.
FALL_LIMIT = 18.0       # units in the first 1.2 s
SLIDE_LIMIT = 12.0      # units from 1.2 s to 2.5 s after a bullet death
SLIDE_LIMIT_BLAST = 45.0  # after a blast ([15] record): thrown bodies keep moving      # body record state -> animation index (crouch, stand, prone)
CHAR_TYPES = ("seal_heavy_mp", "seal_normal_mp", "seal_female_mp", "seal_ghillie_mp",
              "terr_light_mp", "terr_normal_mp", "terr_female_mp", "terr_casual_mp")
CRCS = {zlib.crc32(n.encode()): n for n in CHAR_TYPES}
BODY_LIST = 0x08D58910
HEAP = (0x09800000, 0x0A000000)
SIZE = 0x80
BASE_S = 0.5            # 2 reads a second (the debugger choked at match start with 10, run 082926)
FAST_S = 0.2            # while a death or round start is being checked
FAST_FOR = 4.0          # seconds of FAST_S after the fleet notes a death
VALID_DEATH = set(range(0, 4)) | set(range(8, 11)) | set(range(16, 19)) | set(range(72, 79)) | \
    set(range(80, 84)) | set(range(88, 90)) | {148, 149, 154, 155, 156, 157}


def find_replicas(mem, lo=HEAP[0], hi=HEAP[1]):
    """{object id: [addresses]} of SealState copies in mem[lo:hi] (mem: bytes from lo)."""
    out = {}
    for crc in CRCS:
        pat = struct.pack("<I", crc)
        i = mem.find(pat)
        while i >= 0:
            a = i - 0x14
            if a >= 0 and a + SIZE <= len(mem):
                mask = struct.unpack_from("<I", mem, a + 0x0C)[0]
                unit = struct.unpack_from("<H", mem, a + 0x2C)[0]
                if mask in TEAMS and unit >= 32:
                    out.setdefault(unit - 32, []).append(lo + a)
            i = mem.find(pat, i + 1)
    return out


def decode(raw):
    v = {}
    for row in schema.fields(0):
        idx, off, size, _, count, _ = row
        chunk = raw[off:off + size * count]
        if len(chunk) == size * count:
            v[idx] = schema.decode_value(0, idx, chunk)
    v[36] = bytes(raw[0x54:0x59])
    v[34] = bytes(raw[0x48:0x54])
    v[35] = bytes(raw[0x34:0x46])
    return v


def summary(v):
    return {"pos": [round(v[0], 1), round(v[1], 1), round(v[2], 1)], "life": v[30], "rec": v[36].hex(),
            "item": v[8], "mode": v[32], "hp": [v[24], v[25], v[26], v[27], v[28], v[29]],
            "killer": v[10], "weapon": v[31], "unit": v[9], "stats": [v[i] for i in range(12, 18)],
            "team": TEAMS.get(v[5] & 0xFFFFFFFF, hex(v[5] & 0xFFFFFFFF)), "type": CRCS.get(v[3] & 0xFFFFFFFF)}


class Live:
    """The host through hostread.HostReader: short timeouts, backoff, merged span reads."""

    def __init__(self, port):
        from hostread import HostReader
        self.host = HostReader(port)

    def paused(self):
        return self.host.paused()

    def read(self, addr, size):
        return self.host.read(addr, size)

    def read_many(self, ranges):
        return self.host.read_many(ranges)


class Offline:
    def __init__(self, path):
        sys.path.insert(0, str(HERE.parents[2] / "re" / "scripts"))
        import state_ram
        self.ram = state_ram.load_ram(path)

    def paused(self):
        return False

    def read(self, addr, size):
        o = addr - 0x08000000
        return self.ram[o:o + size]

    def read_many(self, ranges):
        return {a: self.read(a, n) for a, n in ranges}


def bodies(mem):
    begin, end = struct.unpack("<II", mem.read(BODY_LIST, 8))
    n = (end - begin) // 4
    if not (0 < n <= 32) or not (0x08800000 <= begin < 0x0A000000):
        return {}
    ptrs = [p for p in struct.unpack("<%dI" % n, mem.read(begin, 4 * n)) if 0x08800000 <= p < 0x0A000000]
    raws = mem.read_many([(p, 0x630) for p in ptrs])
    out = {}
    for p in ptrs:
        raw = raws.get(p)
        if raw:
            obj = struct.unpack_from("<I", raw, 0)[0]
            posture = (struct.unpack_from("<I", raw, 0x620)[0] >> 18) & 0x1F if len(raw) >= 0x624 else None
            flag = bool(struct.unpack_from("<I", raw, 0x324)[0] & 0x400000) if len(raw) >= 0x328 else None
            out[obj] = (p, struct.unpack_from("<3f", raw, 0x18), posture, flag)
    return out


def names_by_seal(run):
    try:
        st = json.load(open(os.path.join(run, "status.json"), encoding="utf-8"))
        return {b["obj_base"] + 2: b["name"] for b in st["bots"] if b.get("obj_base")}
    except (OSError, ValueError, KeyError):
        return {}


def active_seals(run, quiet_s=30.0):
    """Seal ids of bots whose log was written in the last quiet_s (still in the room)."""
    import glob
    out = set()
    try:
        st = json.load(open(os.path.join(run, "status.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return out
    now = time.time()
    for b in st.get("bots", []):
        p = os.path.join(run, "bot-%02d.jsonl" % b.get("number", 0))
        try:
            if b.get("obj_base") and now - os.path.getmtime(p) < quiet_s:
                out.add(b["obj_base"] + 2)
        except OSError:
            pass
    return out


def check_death(d):
    recs = d["recs"]
    states = [bytes.fromhex(r)[0] for r in recs]
    codes = [bytes.fromhex(r)[1] for r in recs if bytes.fromhex(r)[0] == 11]
    why = []
    if not codes:
        why.append("no state 11 (records %s)" % recs)
    elif codes[-1] not in VALID_DEATH:
        why.append("death code %d invalid" % codes[-1])
    if 15 in states and states.index(15) > (states.index(11) if 11 in states else 99):
        why.append("15 after 11")
    if 13 in states:
        why.append("state 13 (falling)")
    before = [x for x in states[:states.index(11)] if x in STATE_INDEX] if 11 in states else []
    # the index check is for bots only: the host's real game itself sent 72 from state 2 now and
    # then (Clayton's deaths too), probably a stance change in the same frame
    if codes and before and codes[-1] < 144 and 15 not in states and d.get("obj", 100) >= 100:
        idx = (codes[-1] % 24) // 8
        if idx != STATE_INDEX[before[-1]]:
            why.append("death code %d is animation index %d, soldier was in state %d (index %d)"
                       % (codes[-1], idx, before[-1], STATE_INDEX[before[-1]]))
    if d["hp"][0] and d["hp"][1]:
        why.append("head and torso health not 0: %s" % d["hp"])
    if d["item"] != 255 or d["mode"] != 0:
        why.append("item %s mode %s" % (d["item"], d["mode"]))
    if d["killer"] == 0xFFFF or d["weapon"] == 255:
        why.append("killer %s weapon %s" % (d["killer"], d["weapon"]))
    # two parts: the fall itself carries the body (real players' falls on the host: up to about
    # 14 units), and after the fall the body must lie still (a slide = sticks left on)
    if d.get("drift") is not None and d["drift"] > FALL_LIMIT:
        why.append("fall moved the body %.1f units" % d["drift"])
    blast = 15 in states
    limit = SLIDE_LIMIT_BLAST if blast else SLIDE_LIMIT
    if d.get("slide") is not None and d["slide"] > limit:
        why.append("body slid %.1f units after the fall (limit %.0f)" % (d["slide"], limit))
    return why


def check_respawn(v):
    why = []
    st = v[36][0]
    if st not in (1, 2, 3, 4, 5, 6, 37, 38):
        why.append("record state %d" % st)
    if v[24] != 255 or v[25] != 255:
        why.append("health %s" % [v[24], v[25]])
    if v[8] == 255:
        why.append("empty hands")
    if v[10] != 0xFFFF or v[31] != 255:
        why.append("killer %s weapon %s" % (v[10], v[31]))
    return why


def main():
    import lowprio
    lowprio.lower()
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int)
    ap.add_argument("--state")
    ap.add_argument("--run", default="")
    ap.add_argument("--out", default=str(HERE.parents[2] / "re" / "capture" / ("state-" + time.strftime("%Y%m%d-%H%M"))))
    ap.add_argument("--seconds", type=float, default=3600)
    ap.add_argument("--keep-bodies", type=int, default=20)
    a = ap.parse_args()
    if a.state:
        mem = Offline(a.state)
        reps = find_replicas(mem.read(HEAP[0], HEAP[1] - HEAP[0]))
        for obj, addrs in sorted(reps.items()):
            for ad in addrs:
                print(obj, hex(ad), json.dumps(summary(decode(mem.read(ad, SIZE)))))
        for obj, (p, xyz, posture, flag) in sorted(bodies(mem).items()):
            print("body", obj, hex(p), [round(c, 1) for c in xyz], "posture index", posture, "flag", flag)
        return
    out = Path(a.out)
    (out / "bodies").mkdir(parents=True, exist_ok=True)
    mem = Live(a.port)
    from hostread import FleetEvents, HostUnavailable, host_closed
    fleet = FleetEvents(a.run)
    fast_until = 0.0
    tick = 0
    playing = set()
    names = names_by_seal(a.run) if a.run else {}
    reps, t_scan = {}, 0.0
    last, deaths, respawns, open_d = {}, [], [], {}
    counts = dict(deaths=0, death_pass=0, death_fail=0, respawns=0, respawn_pass=0, respawn_fail=0,
                  unit_id_wrong=0, rounds=0, spawn_checks=0, spawn_fail=0, bots_seen_max=0, bot_vanished=0)
    rounds, round_t, revived = [], None, []      # round starts: several soldiers back to life at once
    present = set()
    kept = 0
    t_end = time.time() + a.seconds
    log = open(out / "state.jsonl", "a", encoding="utf-8")
    try:
        while time.time() < t_end and not (out / "stop").exists():
            if mem.host.gave_up or host_closed(mem.host, a.run):
                break                                   # given up, or the run is over and the host closed
            if fleet.poll():
                fast_until = time.time() + FAST_FOR
            if not mem.host.available():
                time.sleep(1.0)
                continue
            try:
                if tick % 10 == 0 and mem.paused():       # the pause check every 10th tick only
                    time.sleep(1.0)
                    continue
                now = time.time()
                tick += 1
                # the 8 MB heap scan only when a bot that is still playing (its log written in
                # the last 30 s) has no soldier copy yet, at most every 60 s, else every 120 s
                # (run-20261116-090656: bots that had left made it rescan every 20 s, 378 MB)
                if a.run and tick % 20 == 1:
                    names = names_by_seal(a.run)
                    playing = active_seals(a.run)
                missing = any(o not in reps for o in names if o in playing)
                # an empty list (lobby, loading) rescans at most every 20 s (run-20261116-101318: 913 MB)
                if (not reps and now - t_scan > 20.0) or (missing and now - t_scan > 60.0) or now - t_scan > 120.0:
                    reps = find_replicas(mem.read(HEAP[0], HEAP[1] - HEAP[0]))
                    t_scan = now
                busy_now = bool(open_d) or any(not rd["checked"] for rd in rounds) or bool(revived)
                body = bodies(mem) if (busy_now or tick % 10 == 0) else {}
                raws = mem.read_many([(ad, SIZE) for addrs in reps.values() for ad in addrs[:2]])
                for obj, addrs in reps.items():
                    vs = [decode(raws[ad]) for ad in addrs[:2] if ad in raws]
                    if not vs:
                        continue
                    v = vs[0]
                    if v[5] & 0xFFFFFFFF not in TEAMS:
                        continue
                    s = summary(v)
                    if obj in body:
                        s["posture_index"], s["flag_400000"] = body[obj][2], body[obj][3]
                    prev = last.get(obj)
                    if prev is None or s != prev["s"]:
                        log.write(json.dumps({"ts": now, "obj": obj, "name": names.get(obj), **s}) + "\n")
                    if v[9] != obj + 32:
                        counts["unit_id_wrong"] += 1
                    if prev is not None and prev["v"][30] == 1 and v[30] in (2, 3):
                        open_d[obj] = {"obj": obj, "name": names.get(obj), "t": now, "recs": [],
                                       "spot": body.get(obj, (0, None))[1]}
                    if obj in open_d:
                        d = open_d[obj]
                        for x in vs:
                            r = x[36].hex()
                            if not d["recs"] or d["recs"][-1] != r:
                                d["recs"].append(r)
                        d.update(hp=[v[24], v[25]], item=v[8], mode=v[32], killer=v[10], weapon=v[31])
                        if d.get("mid") is None and now - d["t"] >= 1.2 and obj in body:
                            d["mid"] = body[obj][1]           # where the fall ended
                        if now - d["t"] >= 2.5:
                            if d["spot"] and obj in body:
                                d["drift"] = math.dist(d["spot"], d.get("mid") or body[obj][1])
                                if d.get("mid") is not None:
                                    d["slide"] = math.dist(d["mid"], body[obj][1])
                            d["why"] = check_death(d)
                            d["result"] = "fail" if d["why"] else "pass"
                            counts["deaths"] += 1
                            counts["death_" + d["result"]] += 1
                            deaths.append(d)
                            if kept < a.keep_bodies and obj in body:
                                (out / "bodies" / ("death-%03d-obj%d.bin" % (len(deaths), obj))).write_bytes(
                                    mem.read(body[obj][0], 0x1000))
                                kept += 1
                            del open_d[obj]
                    if prev is not None and prev["v"][30] in (2, 3) and v[30] == 1:
                        why = check_respawn(v)
                        counts["respawns"] += 1
                        counts["respawn_" + ("fail" if why else "pass")] += 1
                        respawns.append({"obj": obj, "name": names.get(obj), "t": now, "why": why})
                        revived.append(now)
                    last[obj] = {"s": s, "v": v}
                # a round start: 3+ soldiers back to life within 2 s; 3 s later every bot must be
                # up, full health, standing record, away from where it died (no ghosts, no freeze)
                revived = [t for t in revived if now - t < 2.0]
                if len(revived) >= 3 and (round_t is None or now - round_t > 20.0):
                    round_t = now
                    counts["rounds"] += 1
                    rounds.append({"t": now, "checked": False, "fails": []})
                for rd in rounds:
                    if not rd["checked"] and now - rd["t"] >= 3.0:
                        rd["checked"] = True
                        for obj, lv in last.items():
                            if obj < 100:
                                continue
                            v = lv["v"]
                            counts["spawn_checks"] += 1
                            why = []
                            if v[30] != 1:
                                why.append("still net life %d" % v[30])
                            elif v[24] != 255 or v[25] != 255:
                                why.append("health %s" % [v[24], v[25]])
                            elif v[36][0] not in (1, 2, 3):
                                why.append("record state %d" % v[36][0])
                            if why:
                                counts["spawn_fail"] += 1
                                rd["fails"].append({"obj": obj, "name": names.get(obj), "why": why})
                # drops: a bot's soldier copy that disappears from the host between scans
                bots_now = {o for o in reps if o >= 100}
                counts["bots_seen_max"] = max(counts["bots_seen_max"], len(bots_now))
                gone = present - bots_now
                if gone and now - t_scan < 1.0:
                    counts["bot_vanished"] += len(gone)
                    log.write(json.dumps({"ts": now, "vanished": sorted(gone)}) + "\n")
                present = bots_now if now - t_scan < 1.0 else present | bots_now
                log.flush()
            except HostUnavailable:
                continue                                # backing off or given up (checked above)
            except (ConnectionError, OSError, RuntimeError, struct.error):
                continue
            # 5 reads a second while a death or a round start is being checked or just after the
            # fleet noted a death, else 2
            busy = bool(open_d) or any(not rd["checked"] for rd in rounds) or bool(revived) or time.time() < fast_until
            time.sleep(FAST_S if busy else BASE_S)
    finally:
        log.close()
        host = mem.host.report()
        mem.host.close()
        report = {"host": host, "deaths": deaths, "respawns": respawns, "rounds": rounds}
        if mem.host.ok_reads == 0 or mem.host.gave_up or (counts["deaths"] == 0 and counts["respawns"] == 0
                                                          and counts["bots_seen_max"] == 0):
            # never an all-zero audit that looks like a result
            report.update(status="no host data", counts=None, partial_counts=counts,
                          reason="debugger did not answer" if mem.host.ok_reads == 0 else
                          "debugger stopped answering" if mem.host.gave_up else "no soldiers found")
        else:
            report.update(status="ok", counts=counts)
        json.dump(report, open(out / "state-audit.json", "w", encoding="utf-8"), indent=1, default=str)
        print(json.dumps({"status": report["status"], "counts": report["counts"], "host": host}))


if __name__ == "__main__":
    main()

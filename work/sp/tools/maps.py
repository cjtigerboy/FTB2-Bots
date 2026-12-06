"""Map and mission ids from GLOBAL.ZDB (chunk MSNl "missionlist.rdr") to JSON.

maps.py <RUN dir> <out.json>

Chunk layout: 0x28 world records of 140 bytes (name[64], folder[64], u32 id 0x05040000 | number,
u32 hash, u32), up to the offset at 0x04. Then a 32-byte header and mission records of 92 bytes:
u32 hash, name[64], file[16], u32 info, u32. info bits 0-9 mission number, bits 10-15 game type,
bits 16-23 world number.
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rdr  # noqa: E402
from zdb import Zdb  # noqa: E402

GAME_TYPES = {2: "DEMOLITION", 3: "TARGET", 5: "EXTRACTION", 6: "SUPPRESSION", 10: "base",
              13: "FREEFORALL", 14: "CONTROL", 15: "CAPTURETHEFLAG"}


def cstr(b):
    return b.split(b"\0")[0].decode("latin1")


def find(lst, key):
    if not isinstance(lst, list):
        return None
    for i, v in enumerate(lst[:-1]):
        if v == key and isinstance(lst[i + 1], list):
            return lst[i + 1]
    for v in lst:
        r = find(v, key)
        if r is not None:
            return r
    return None


def main(run, out):
    g = Zdb(os.path.join(run, "GLOBAL.ZDB"))
    d = g.data(g.find("MSNl")[0])
    end = struct.unpack_from("<I", d, 4)[0]
    worlds = {}
    o = 0x28
    while o + 140 <= end:
        wid = struct.unpack_from("<I", d, o + 128)[0]
        folder = cstr(d[o + 64:o + 128]).rstrip("\\").split("\\")[-1]
        worlds[wid & 0xFFFF] = {"world": wid & 0xFFFF, "world_id": "%08x" % wid, "name": cstr(d[o:o + 64]),
                                "folder": folder, "missions": []}
        o += 140
    o = end + 32
    while o + 92 <= len(d):
        h, = struct.unpack_from("<I", d, o)
        info, = struct.unpack_from("<I", d, o + 84)
        w = worlds.get((info >> 16) & 0xFF)
        if w is not None:
            gt = (info >> 10) & 0x3F
            w["missions"].append({"mission": info & 0x3FF, "game_type": gt,
                                  "game_type_name": GAME_TYPES.get(gt, "type_%d" % gt),
                                  "name": cstr(d[o + 4:o + 68]), "file": cstr(d[o + 68:o + 84]),
                                  "hash": "%08x" % h})
        o += 92
    maps = []
    for w in sorted(worlds.values(), key=lambda x: x["world"]):
        p = os.path.join(run, w["folder"])
        w["on_disc"] = os.path.isdir(p)
        w["multiplayer"] = any(m["game_type"] != 10 for m in w["missions"])
        if w["multiplayer"] and w["folder"].upper().endswith("_MP") or w["folder"].upper().startswith("MP_"):
            nav = w["folder"].lower()
            nav = nav[3:] if nav.startswith("mp_") else nav[:-3]
            w["nav_id"] = nav.replace("_", "-")
        if w["on_disc"] and w["multiplayer"]:
            # the short id the map's own files use (load screen name, mode file prefix)
            for f in sorted(os.listdir(p)):
                if "short_id" in w or not f.upper().endswith(".ZDB") or f.upper().startswith(("VCOMMON", "ISLAND")):
                    continue
                for _e, data in rdr.chunks(os.path.join(p, f), "ZRDR", "mission"):
                    img = find(rdr.parse(data), "loadscreen_image")
                    if img:
                        w["short_id"] = str(img[0]).split("_")[0].upper()
        maps.append(w)
    doc = {"source": "PSP_GAME/USRDIR/RUN/GLOBAL.ZDB MSNl",
           "note": "world = low word of the world id (0x05040000 | world); mission = number in the mission "
                   "list; game types 2 demolition, 3 target, 5 extraction, 6 suppression, 13 free for all, "
                   "14 control (tug of war), 15 capture the flag (intel grab), 10 the map's base mission",
           "maps": maps}
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    for w in maps:
        if w["on_disc"] and w["multiplayer"]:
            print(w["world"], w["name"], w["folder"], w.get("short_id"),
                  [(m["mission"], m["game_type_name"][:3]) for m in w["missions"]])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

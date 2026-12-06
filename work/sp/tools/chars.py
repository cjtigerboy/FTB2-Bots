"""Character definitions (chunk CHAR "character.rdr" of a mission ZDB) to JSON.

chars.py <RUN dir> <weapons.json> <out.json>

Chunk: vector of record offsets at +0x24 (begin, end). Record (0x4D4 bytes), fields used here:
  +0x000 CRC32 of the character type name
  +0x300 vector of item name hashes (the character's weapons and gear)
  +0x378 four packed 8-byte loadouts (see loadout.py)
  +0x3A8 AI parameter block: u32 mask of the fields that are set, then floats. The same block
         exists per spawn; FUN_08b02054 merges the two (the spawn's value wins when its bit is set).
         accuracy (FUN_08a85718), courage (FUN_089ef520), sight_range and view_half_angle_deg
         (FUN_089f8ff0 area, 089f.c) and near_miss_radius are confirmed in code; awareness_scale,
         aggression and reaction_time_s are likely; f_ names are unknown
  +0x404 AI class number
  +0x40C health: 6 floats current, 6 armor, 6 maximum (parts 0 head, 3 torso, others limbs)
  +0x454 second health set, used in multiplayer when a rule variant is on (FUN_089cfbdc)
Reads one multiplayer mode file (types are the same on every map) and every campaign mission.
"""
import json
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "nav", "tools"))
from zdb import Zdb  # noqa: E402

MP_TYPES = ["seal_normal_mp", "seal_heavy_mp", "seal_female_mp", "seal_ghillie_mp",
            "terr_light_mp", "terr_normal_mp", "terr_casual_mp", "terr_female_mp"]
AI_FIELDS = [(0x3AC, "accuracy"), (0x3B0, "courage"), (0x3B4, "f_3b4"), (0x3B8, "f_3b8"),
             (0x3BC, "awareness_scale"), (0x3C0, "sight_range"), (0x3C4, "view_half_angle_deg"),
             (0x3C8, "range_3c8"), (0x3CC, "f_3cc"), (0x3D0, "aggression"), (0x3D4, "near_miss_radius"),
             (0x3DC, "reaction_time_s"), (0x3E0, "f_3e0")]


def records(path, items):
    z = Zdb(path)
    out = []
    for e in z.find("CHAR"):
        d = z.data(e)
        b, en = struct.unpack_from("<II", d, 0x24)
        for p in struct.unpack_from("<%dI" % ((en - b) // 4), d, b):
            crc, = struct.unpack_from("<I", d, p)
            lb, le = struct.unpack_from("<II", d, p + 0x300)
            gear = []
            if 0 < lb <= le <= len(d) and (le - lb) <= 64:
                for h in struct.unpack_from("<%dI" % ((le - lb) // 4), d, lb):
                    gear.append(items.get(h, "%08x" % h))
            hp = [round(x, 2) for x in struct.unpack_from("<18f", d, p + 0x40C)]
            alt = [round(x, 2) for x in struct.unpack_from("<18f", d, p + 0x454)]
            out.append({
                "type_crc": "%08x" % crc,
                "ai_class": struct.unpack_from("<I", d, p + 0x404)[0],
                "ai": {n: round(struct.unpack_from("<f", d, p + o)[0], 4) for o, n in AI_FIELDS},
                "health": hp[0:6], "armor": hp[6:12], "health_max": hp[12:18],
                "health_alt": alt[0:6], "armor_alt": alt[6:12],
                "gear": gear,
            })
    return out


def main(run, weapons, out):
    with open(weapons, encoding="utf-8") as fh:
        w = json.load(fh)
    items = {int(x["name_crc"], 16): (x["name"] or x.get("display") or x["name_crc"])
             for x in w["weapons"] + w["attachments"] + w["equipment"]}
    names = {zlib.crc32(n.encode()) & 0xFFFFFFFF: n for n in MP_TYPES}
    mp = []
    for r in records(os.path.join(run, "POPPY_FIELD_MP", "DEM.ZDB"), items):
        n = names.get(int(r["type_crc"], 16))
        if n:
            r["type"] = n
            mp.append(r)
    sp = {}
    for d in sorted(os.listdir(run)):
        for f in ("SP.ZDB", "SP1.ZDB", "SP2.ZDB"):
            p = os.path.join(run, d, f)
            if os.path.isfile(p):
                sp["%s/%s" % (d, f[:-4])] = records(p, items)
    doc = {"source": "CHAR chunks: POPPY_FIELD_MP/DEM.ZDB and every campaign mission",
           "parts": "index 0 head, 3 torso, 1 2 4 5 limbs",
           "note": "health in points (weapon damage 1.0 = 14 points); see chars.py for which ai names are confirmed",
           "multiplayer": mp, "campaign": sp}
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print("mp", len(mp), "campaign missions", len(sp), "records", sum(len(v) for v in sp.values()))
    for r in mp[:1]:
        print(r["type"], r["health_max"], r["health_alt"], r["gear"])
    import collections
    c = collections.Counter()
    for v in sp.values():
        for r in v:
            c[(r["ai_class"], tuple(r["ai"].values()), tuple(r["health_max"]))] += 1
    for k, n in c.most_common(14):
        print(n, k)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])

"""Preset voice and message lines per multiplayer character type to JSON.

voice.py <RUN dir> <out.json>

Each character definition (CHAR chunk, see chars.py) has a vector at +0x4B8 of 20-byte line
records: u32 line id, u32 text key hash, u32 sound hash, u32 text key hash, u32. The "Message"
app message (app 9, 6 bytes: s16 sender object id, s16 target, s16 line id) plays line id on the
sender (FUN_088f9928 -> FUN_08aa08dc -> FUN_08aa55bc). Target: -1 everyone, -2 and -3 one team
each, otherwise one soldier's object id. Line ids 65-69 are the player's own five taunt texts.
"""
import json
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "nav", "tools"))
from zdb import Zdb  # noqa: E402

MP_TYPES = ["seal_heavy_mp", "seal_normal_mp", "seal_female_mp", "seal_ghillie_mp",
            "terr_light_mp", "terr_normal_mp", "terr_female_mp", "terr_casual_mp"]


def main(run, out):
    s = Zdb(os.path.join(run, "STATES.ZDB"))
    L = s.data(s.find("LOCZ")[0])
    t = struct.unpack_from("<I", L, 0x28)[0]
    tab = dict(struct.unpack_from("<II", L, t + 8 * i) for i in range((len(L) - t) // 8))

    def text(h):
        o = tab.get(h)
        return "" if o is None else L[o:L.index(b"\0", o)].decode("latin1")

    names = {zlib.crc32(n.encode()) & 0xFFFFFFFF: n for n in MP_TYPES}
    z = Zdb(os.path.join(run, "POPPY_FIELD_MP", "DEM.ZDB"))
    d = z.data(z.find("CHAR")[0])
    b, en = struct.unpack_from("<II", d, 0x24)
    types = {}
    for p in struct.unpack_from("<%dI" % ((en - b) // 4), d, b):
        name = names.get(struct.unpack_from("<I", d, p)[0])
        if not name:
            continue
        lb, le = struct.unpack_from("<II", d, p + 0x4B8)
        lines = []
        for e in struct.unpack_from("<%dI" % ((le - lb) // 4), d, lb):
            lid, h_text, h_sound = struct.unpack_from("<3I", d, e)
            lines.append({"id": lid, "text": text(h_text), "sound_hash": "%08x" % h_sound})
        types[name] = sorted(lines, key=lambda x: x["id"])
    doc = {"source": "POPPY_FIELD_MP/DEM.ZDB CHAR, STATES.ZDB LOCZ",
           "message": "app 9 'Message', 6 bytes: s16 sender object id, s16 target (-1 all, -2 / -3 one team, "
                      "else a soldier object id), s16 line id",
           "custom_taunt_ids": [65, 66, 67, 68, 69],
           "auto_lines": {"49": "played on the killer after a kill", "50": "after an explosive kill"},
           "types": types}
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    for n in MP_TYPES:
        print(n, [(x["id"], x["text"][:28]) for x in types.get(n, []) if x["id"] >= 60 and x["id"] != 82])
    print("shared", [(x["id"], x["text"]) for x in types["seal_normal_mp"] if x["id"] < 60 or x["id"] == 82])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

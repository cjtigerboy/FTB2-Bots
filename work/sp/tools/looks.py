"""Character customization table (CUSTOMCH.ZDB, chunk CCCD) to JSON.

looks.py <RUN dir> <out.json>

Chunk header: u32 offset and count of character types (0x1C bytes each), then of the 8 preset
looks, then of 4 further records. Character type: +0 name text hash, +4 CRC32 of the type name,
+8 model slot list, +0xC texture slot list, +0x10 and +0x14 their lengths, +0x18 team (1 SEAL).
Slot list entry: u32 slot, u32 option count, u32 options. A model option is 8 bytes (model hash,
name text hash); a texture option is 16 bytes (hash, name text hash, count, list of 12-byte
texture swaps: CRC32 of the base texture, CRC32 of the replacement, -1).
Text hashes are CRC32 of the text key and resolve through STATES.ZDB.

On the network the look is SealState field 35 (18 bytes at +0x34), nine u16:
  [0] character type index, [1 + slot] model option for slots 0-4, [6 + slot] texture option
  for slots 0-2. An index at or past the option count is ignored (FUN_08a44ac0).
"""
import json
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "nav", "tools"))
from zdb import Zdb  # noqa: E402

TYPES = ["seal_normal_mp", "seal_heavy_mp", "seal_female_mp", "seal_ghillie_mp",
         "terr_light_mp", "terr_normal_mp", "terr_casual_mp", "terr_female_mp"]
TYPE_CRC = {zlib.crc32(n.encode()) & 0xFFFFFFFF: n for n in TYPES}
MODEL_SLOTS = {0: "headgear", 1: "eyewear", 2: "back", 3: "belt", 4: "pouches"}
TEX_SLOTS = {0: "torso", 1: "pants", 2: "face"}


def main(run, out):
    z = Zdb(os.path.join(run, "CUSTOMCH.ZDB"))
    d = z.data(z.find("CCCD")[0])
    s = Zdb(os.path.join(run, "STATES.ZDB"))
    L = s.data(s.find("LOCZ")[0])
    t = struct.unpack_from("<I", L, 0x28)[0]
    tab = dict(struct.unpack_from("<II", L, t + 8 * i) for i in range((len(L) - t) // 8))

    def text(h):
        o = tab.get(h)
        return "" if o is None else L[o:L.index(b"\0", o)].decode("latin1")

    # texture file names: every name mentioned by the mission files, hashed
    tex_names = {}
    cat = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "bots", "brain", "data",
                       "game_catalog.json")
    if os.path.exists(cat):
        with open(cat, encoding="utf-8") as fh:
            for names in json.load(fh)["textures"].values():
                for n in names:
                    tex_names[zlib.crc32((n + ".tif").encode()) & 0xFFFFFFFF] = n

    types = []
    base, count = struct.unpack_from("<II", d, 0)
    for i in range(count):
        h_text, h_name, pp, tp, npart, ntex, team = struct.unpack_from("<7I", d, base + i * 0x1C)
        models, textures = {}, {}
        for j in range(npart):
            slot, cnt, op = struct.unpack_from("<3I", d, pp + j * 12)
            models[str(slot)] = {"slot": MODEL_SLOTS.get(slot, "slot%d" % slot),
                                 "options": [text(struct.unpack_from("<2I", d, op + k * 8)[1]) for k in range(cnt)]}
        for j in range(ntex):
            slot, cnt, op = struct.unpack_from("<3I", d, tp + j * 12)
            opts = []
            for k in range(cnt):
                _h, h_disp, n, p = struct.unpack_from("<4I", d, op + k * 16)
                swaps = [struct.unpack_from("<2I", d, p + m * 12) for m in range(n)]
                opts.append({"name": text(h_disp),
                             "texture": tex_names.get(swaps[0][1], "%08x" % swaps[0][1]) if swaps else ""})
            textures[str(slot)] = {"slot": TEX_SLOTS.get(slot, "slot%d" % slot), "options": opts}
        types.append({"index": i, "name": TYPE_CRC.get(h_name, "%08x" % h_name), "display": text(h_text),
                      "team": "seal" if team else "terr", "models": models, "textures": textures})
    presets = []
    pbase, pcount = struct.unpack_from("<II", d, 8)
    for i in range(pcount):
        _h, h_disp, idx = struct.unpack_from("<3I", d, pbase + i * 12)
        presets.append({"index": idx, "name": text(h_disp)})
    doc = {"game": "SOCOM U.S. Navy SEALs Fireteam Bravo 2 (UCUS-98645)",
           "source": "PSP_GAME/USRDIR/RUN/CUSTOMCH.ZDB CCCD, STATES.ZDB LOCZ",
           "wire": "SealState field 35, 18 bytes = nine u16: [0] character type index, [1..5] model option "
                   "for slots 0-4, [6..8] texture option for slots 0-2 (0 torso, 1 pants, 2 face). "
                   "An index >= the option count leaves the slot unchanged.",
           "types": types, "presets": presets}
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print("types", len(types), [(x["index"], x["name"], x["display"]) for x in types])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

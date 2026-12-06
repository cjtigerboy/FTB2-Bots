"""Copied from work/sp/tools/loadout.py (single-player mining thread, 2026-11-16), unchanged apart from this line.

Pack and unpack the 8-byte loadout the game sends (first 8 bytes of SealState field 34).

Two little-endian u32 words (builder FUN_08b1afe0):
  word 0  bits 0-4   primary weapon index (31 = none)
          bits 5-10  primary attachment 1     bits 11-16 primary attachment 2
          bits 17-22 secondary attachment 1   bits 23-28 secondary attachment 2
  word 1  bits 0-5   equipment 1   bits 6-11 equipment 2   bits 12-17 equipment 3
          bits 18-21 secondary weapon index (15 = none)
Indexes are the loadout_index values of weapons.json. An unused attachment holds the index of
EMPTY_ATTACH_PRIM (primary) or EMPTY_ATTACH_SECO (secondary); unused equipment holds EMPTY_EQUIP.
Bytes 8-11 of the field: u16 character definition index, overwritten by the receiver, then 0.

Run: loadout.py <weapons.json> [16 hex digits ...]   (no hex: decodes the two default loadouts)
"""
import json
import struct
import sys


class Table:
    def __init__(self, path):
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        self.defaults = doc.get("default_loadouts", {})
        self.by = {"primary": {}, "secondary": {}, "equipment": {}, "attachment": {}}
        for w in doc["weapons"] + doc["equipment"] + doc["attachments"]:
            if w.get("slot") in self.by:
                self.by[w["slot"]][w["loadout_index"]] = w["name"] or w["display"] or "id_%d" % w["id"]
        self.idx = {slot: {n: i for i, n in names.items()} for slot, names in self.by.items()}

    def decode(self, raw):
        w0, w1 = struct.unpack_from("<II", raw, 0)
        att = self.by["attachment"]
        eq = self.by["equipment"]
        return {
            "primary": self.by["primary"].get(w0 & 0x1F),
            "primary_attachments": [att.get((w0 >> 5) & 0x3F), att.get((w0 >> 11) & 0x3F)],
            "secondary": self.by["secondary"].get((w1 >> 18) & 0xF),
            "secondary_attachments": [att.get((w0 >> 17) & 0x3F), att.get((w0 >> 23) & 0x3F)],
            "equipment": [eq.get(w1 & 0x3F), eq.get((w1 >> 6) & 0x3F), eq.get((w1 >> 12) & 0x3F)],
        }

    def encode(self, primary, secondary, primary_attachments=(), secondary_attachments=(), equipment=()):
        a = self.idx["attachment"]
        pa = [a.get(n, a["EMPTY_ATTACH_PRIM"]) for n in (list(primary_attachments) + [None, None])[:2]]
        sa = [a.get(n, a["EMPTY_ATTACH_SECO"]) for n in (list(secondary_attachments) + [None, None])[:2]]
        e = self.idx["equipment"]
        eq = [e.get(n, e["EMPTY_EQUIP"]) for n in (list(equipment) + [None, None, None])[:3]]
        w0 = (self.idx["primary"].get(primary, 0x1F) | pa[0] << 5 | pa[1] << 11 | sa[0] << 17 | sa[1] << 23)
        w1 = eq[0] | eq[1] << 6 | eq[2] << 12 | self.idx["secondary"].get(secondary, 0xF) << 18
        return struct.pack("<II", w0, w1)


if __name__ == "__main__":
    t = Table(sys.argv[1])
    items = sys.argv[2:] or list(t.defaults.values())
    for h in items:
        d = t.decode(bytes.fromhex(h))
        back = t.encode(d["primary"], d["secondary"], d["primary_attachments"], d["secondary_attachments"],
                        d["equipment"])
        print(h, json.dumps(d), "roundtrip", back.hex() == h.lower())

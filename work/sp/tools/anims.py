"""Death and hit reaction animation tables from AUX_GZAN.ZDB (chunk ANMS "animset.rdr").

anims.py <RUN dir> <out.json>

The animation set holds three tables of int[6 body parts][3 stances][8 variants] (-1 = empty):
  +0x74 death, +0x78 death of a downed friendly in the campaign, +0x7C hit reaction.
The game picks table[part][stance][random variant]; an empty row falls back to part 3 (torso),
then to stance 0 (FUN_08a68128 for deaths, FUN_08a7495c for hit reactions).
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "nav", "tools"))
from zdb import Zdb  # noqa: E402

STANCES = ("0", "1", "2")   # posture index, see the note written into the file
TABLES = (("death", 0x74), ("death_downed_friendly_sp", 0x78), ("hit_reaction", 0x7C))


def main(run, out):
    z = Zdb(os.path.join(run, "AUX_GZAN.ZDB"))
    d = z.data(z.find("ANMS")[0])
    doc = {"source": "PSP_GAME/USRDIR/RUN/AUX_GZAN.ZDB ANMS",
           "parts": "0 head, 3 torso; 1, 2, 4, 5 limbs (which limb is which is not confirmed)",
           "index": "code = part x 24 + posture index x 8 + variant; rows are keyed by posture index",
           "posture_index": {
               "from_state": "the receiver derives it from the body record state: 1 -> 0, 2 -> 1, "
                             "3 -> 2 (FUN_08a24490)",
               "by_player_traffic": {"0": "crouch (state 1)", "1": "stand (state 2)", "2": "prone (state 3)"},
               "by_data_names": {"0": "STANCE_STAND / standing", "1": "STANCE_CROUCH / crouching",
                                 "2": "STANCE_PRONE / prone"},
               "note": "confirmed for deaths by real play (network thread): standing deaths sent codes "
                       "80, 82, 9 and 8, a standing flinch 80, a crouched death 78, so row 1 is standing "
                       "and row 0 crouch. A posture read on live standing bodies gave index 1 (flag 0x400000 clear), "
                       "so the weapon and aiming data names (index 0 named standing) are offset by one."},
           "tables": {}}
    for name, ptr in TABLES:
        off = struct.unpack_from("<I", d, ptr)[0]
        t = {}
        for part in range(6):
            row = {}
            for si, st in enumerate(STANCES):
                v = struct.unpack_from("<8i", d, off + part * 0x60 + si * 0x20)
                row[st] = [x for x in v if x != -1]
            t[str(part)] = row
        doc["tables"][name] = t
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print("tables", len(doc["tables"]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

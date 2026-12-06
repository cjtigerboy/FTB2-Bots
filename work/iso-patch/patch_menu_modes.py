r"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

Create Game offers only Demolition (FTB245).

The Game Type row of a map's rules in Create Game walks the map's missions in the mission
list (GLOBAL.ZDB missionlist.rdr, game type = bits 10-14 of the mission info word) and keeps
every multiplayer type: Demolition, Extract, Free For All, Intel Grab, Suppression, Target,
Control. Four inlined copies of that filter (two map list walks, the Game Type step forward
and back, all in the Create Game code near 0x08C4C000 in the project's Ghidra listing) test
"type is not 10, 12, 0 or 11". This tool rewrites each copy to "type is 2 (Demolition)", same
length, so the selector shows only Demolition and every map entry is Demolition. The fixed
game type stepper used for other entries (FUN_088B4CDC, also used by one other screen) keeps
0 (any) and 2 only. Stepping past either end of the Game Type list used to land on "Random"
(which can pick any type); it now wraps to the other end, which is Demolition again.

Bytes change only inside SOCOMPSP.PRX, in place: nothing moves, the image keeps its size.

Usage (copies under work\ only, never the original image or the unpacked ISO):
    python -I patch_menu_modes.py check  <image.iso>
    python -I patch_menu_modes.py apply  <image.iso>     switch ON
    python -I patch_menu_modes.py revert <image.iso>     switch OFF
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prx_patch  # noqa: E402

PATCHES = [
    # 0x08C4CBC0: mission filter, map list walk (copy 1)
    (0x448C40,
     bytes.fromhex("0028053409008510000007340030053407008550ff00e43004008010002c053403008510ff00e430"),
     bytes.fromhex("00080534080085100000073400080534050085100000000004000010000000000000000000000000")),
    # 0x08C4D240: mission filter, map list walk (copy 2)
    (0x4492C0,
     bytes.fromhex("0028053409008510000007340030053407008550ff00e43004008010002c053403008510ff00e430"),
     bytes.fromhex("00080534080085100000073400080534050085100000000004000010000000000000000000000000")),
    # 0x08C4F558: mission filter, Game Type step (forward walk)
    (0x44B5D8,
     bytes.fromhex("0028063409008610000005340030063407008650ff00a43004008010002c063403008610ff00a430"),
     bytes.fromhex("00080634080086100000053400080634050086100000000004000010000000000000000000000000")),
    # 0x08C4FA2C: mission filter, Game Type step (backward walk)
    (0x44BAAC,
     bytes.fromhex("0028063409008610000005340030063407008650ff00a43004008010002c063403008610ff00a430"),
     bytes.fromhex("00080634080086100000053400080634050086100000000004000010000000000000000000000000")),
    # 0x08C8E300: jump table of the fixed game type stepper FUN_088B4CDC (types 0-15):
    # only 0 (any) and 2 stay selectable
    (0x48A380,
     bytes.fromhex("380d0b003c0d0b00380d0b00380d0b003c0d0b00380d0b00380d0b003c0d0b003c0d0b003c0d0b003c0d0b003c0d0b003c0d0b00380d0b00380d0b00380d0b00"),
     bytes.fromhex("380d0b003c0d0b00380d0b003c0d0b003c0d0b003c0d0b003c0d0b003c0d0b003c0d0b003c0d0b003c0d0b003c0d0b003c0d0b003c0d0b003c0d0b003c0d0b00")),
    # 0x08C4FC18 and 0x08C4FC44: stepping past either end of the Game Type list stored 0, which
    # shows as "Random" (any type, also the removed ones); now it wraps to the other end
    (0x44BC98,
     bytes.fromhex("0a00e010"),
     bytes.fromhex("0500e010")),
    (0x44BCC4,
     bytes.fromhex("000080a00e000010e000448e"),
     bytes.fromhex("a4ffa526f9ff001000000000")),
]


if __name__ == "__main__":
    sys.exit(prx_patch.main(sys.argv, PATCHES, __doc__))

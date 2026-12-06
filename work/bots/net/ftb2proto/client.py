"""Messages a joining client sends, built the way the real FTB2 client built them.

Every builder returns one whole message (``[len][type]...``). With the defaults of
the first capture (client 1, MAC 00:02:02:02:02:02, name "client", objects 100-102)
they reproduce the captured client bytes exactly (tests/test_client.py).
Source: work/re/capture/pdp-2-join.jsonl (client side of a real join).
"""

import struct
import zlib

from . import schema
from .messages import build_dme, build_field_update

TAUNTS = (
    "YOU COULDN'T HIT A BUS STUCK IN TRAFFIC.",
    "I'LL MAKE THIS AS PAINFUL AS POSSIBLE.",
    "YOU'RE GOING TO NEED A LOT MORE BACKUP.",
)

# SealState loadout (field 34, 12 bytes) and look (field 35, 18 bytes) of the captured soldiers:
# the Mercenary client and the SEAL host, both with every look option at its first entry.
MERC_LOADOUT = bytes.fromhex("80401e0904c0000005000000")
MERC_LOOK = bytes.fromhex("04" + "00" * 17)
SEAL_LOADOUT = bytes.fromhex("01401e0904c0080002000000")
SEAL_LOOK = bytes(18)
WEAPON_STATE = bytes.fromhex("020000ffff")
MERC_SPAWN = (-33.260, -8.018, -511.072)   # Silent Canyon Demolition, client start (capture)


# Character types in look order (first u16 of SealState field 35); copied from
# work/sp/data/looks.json "types" (single-player data thread). SealState field 3 is the CRC32 of
# the type's name (the receiver finds the type by it): the captured SEAL host was seal_heavy_mp
# (0xd1ea9de0), the captured Mercenary client terr_light_mp (0x1ae3fe84).
CHARACTER_TYPES = ("seal_heavy_mp", "seal_normal_mp", "seal_female_mp", "seal_ghillie_mp",
                   "terr_light_mp", "terr_normal_mp", "terr_female_mp", "terr_casual_mp")


def character_crc(look):
    """SealState field 3 for a look (field 35 bytes): signed CRC32 of the character type name."""
    t = struct.unpack_from("<H", look)[0] if len(look) >= 2 else 0
    c = zlib.crc32(CHARACTER_TYPES[t % len(CHARACTER_TYPES)].encode("ascii"))
    return c - (1 << 32) if c >= 1 << 31 else c


def unit_id(seal_obj):
    """SealState field 9: the soldier's own SealObject id + 32 (host 4 -> 36, first client 102 -> 134)."""
    return (seal_obj + 32) & 0xFFFF


def join_request(conn_id, bcast_conn):
    """Payload of the first reliable block (block flags 4, header flags 0x08)."""
    return bytes.fromhex("05000b020200") + struct.pack("<HH", conn_id, bcast_conn)


def hello():
    """The two short records the client sends after the host's peer table."""
    return [bytes.fromhex("04100009"), bytes.fromhex("0208")]


def client_connect(client, mac):
    body = bytes((0, client, 0, 0)) + bytes(mac)
    return build_dme(0, 0x10, body.ljust(76, b"\0"))


def update_client_status(status, client, word=0x64, extra=b""):
    body = bytes((status, client)) + (struct.pack("<H", word) + extra if status != 2 else b"")
    return build_dme(0, 0x16, body.ljust(16, b"\0"))


def arbitrate_join(client, obj_base):
    return build_dme(0, 0x15, bytes((3, client)) + struct.pack("<H", obj_base))


def after_accept(client, obj_base):
    """What the client sent right after AcceptClient (one reliable burst)."""
    return [
        update_client_status(4, client, obj_base, bytes.fromhex("0000ff09")),
        bytes.fromhex("04100100"),
        update_client_status(4, client, obj_base, bytes.fromhex("0000bb080200")),
        client_update(client, 0x00, obj_base, bytes.fromhex("0000000065770200" "8862b808"), start=obj_base),
    ]


BLOCK_SIZE = 100      # ids per client object block (the captured client announced 100)


def client_update(client, sub, obj, tail=b"", start=0x64, count=BLOCK_SIZE):
    """DME ClientUpdate (0x0F), 32 bytes: client, sub, then u16 object (0x1000 = none),
    u16 object block start, u16 block size. The host hands out the next AcceptClient above the
    highest id in use or announced here, so every client must announce its own block: a copied
    start 100 / size 100 made the host give out blocks only 2 ids apart and two clients' objects
    collided (host crash, FTB040)."""
    body = bytes((client, sub)) + struct.pack("<HHH", obj if sub else 0x1000, start, count)
    return build_dme(0, 0x0F, (body + tail).ljust(32, b"\0"))


def obj_block(obj, sub):
    return 0x64


def _object_header(creator, cls, b3, b5, owner, obj, w0c, name, name_tail):
    head = struct.pack("<BBBBBBhH2xII", creator, cls, 0, b3, 2, b5, owner, obj, w0c, 0)
    return head + (name.encode("ascii")[:15] + b"\0" + name_tail).ljust(16, b"\0")[:16]


def persona_object(client, obj, name, team_mask, blather_obj, b5=0x3C, w0c=0x2CAA0,
                   name_tail=bytes.fromhex("1d14"), f7=0, f8=0, f10=0, clan=""):
    head = _object_header(client, 1, 1, b5, client, obj, w0c, "PersonaObject", name_tail)
    values = {0: team_mask, 1: 0, 2: 0, 3: blather_obj, 4: name, 5: clan, 6: 0, 7: f7, 8: f8, 9: 32, 10: f10}
    return build_dme(0, 4, head + _fields(1, values))


def blather_object(client, obj, taunts=TAUNTS, b5=0x3C, w0c=0x2CAA0, name_tail=bytes.fromhex("14")):
    head = _object_header(client, 2, 1, b5, client, obj, w0c, "QBlatherObject", name_tail)
    text = b"".join(t.encode("ascii")[:45].ljust(46, b"\0") for t in taunts)
    return build_dme(0, 4, head + text.ljust(138, b"\0")[:138])


# The captured SEAL host and Mercenary client, as defaults for seal_object: field 3 (CRC32 of
# the character type), 9 (unit id = seal + 32), loadout (34), look (35), current item (8) and
# its fire mode (32). Bots pass their own loadout, look, item and mode.
TEAM_SOLDIER = {
    0x40000001: dict(id_word=-773153312, f9=36, loadout=SEAL_LOADOUT, look=SEAL_LOOK, action=51, posture=4),
    0x80000100: dict(id_word=451149444, f9=134, loadout=MERC_LOADOUT, look=MERC_LOOK, action=58, posture=8),
}


def seal_object(client, obj, pos, team_mask, id_word=None, heading=32766, loadout=None,
                look=None, weapon_state=WEAPON_STATE, b5=0x26, w0c=0x39435,
                name_tail=bytes.fromhex("de90e2ff09"), action=None, f9=None, posture=None,
                stats=None, shots=None, fields=None):
    team = TEAM_SOLDIER.get(team_mask & 0xFFFFFFFF, TEAM_SOLDIER[0x80000100])
    loadout = team["loadout"] if loadout is None else loadout
    look = team["look"] if look is None else look
    id_word = character_crc(look) if id_word is None else id_word
    action = team["action"] if action is None else action
    f9 = unit_id(obj) if f9 is None else f9
    posture = team["posture"] if posture is None else posture
    head = _object_header(client, 0, 1, b5, client, obj, w0c, "SealObject", name_tail)
    head = head[:2] + bytes((1,)) + head[3:]          # flag byte 1 on SealObjects
    v = {0: pos[0], 1: pos[1], 2: pos[2], 3: id_word, 4: 1, 5: team_mask, 6: 0, 7: 0, 8: action,
         9: f9, 10: 65535, 11: heading, 12: 0, 13: 0, 14: 0, 15: 0, 16: 0, 17: 0, 18: 0, 19: 0,
         20: 0, 21: 0, 22: 255, 23: 2, 24: 255, 25: 255, 26: 255, 27: 255, 28: 255, 29: 255,
         30: 1, 31: 255, 32: posture, 33: 0, 34: loadout, 35: look, 36: weapon_state}
    if shots is not None:
        v[33] = shots & 0xFF                  # the shot counter: a change plays a shot on every screen
    for i, val in (stats or ()):
        if 12 <= i <= 17:                     # scoreboard: the owner's current numbers, not zeros
            v[i] = val
    for i, val in (fields or {}).items():     # the soldier as it is now (a dead one: dead flag, life 2)
        if i in v:
            v[i] = val
    return build_dme(0, 4, head + _fields(0, v))


def grenade_object(client, obj, pos, vel, thrower, w0c=0, state=1):
    """GrenadeState ObjectUpdate (class 3, "KProjectileObject") as the real client created it
    for a thrown M67 (capture play-20261116-022802): header creator / owner = client index,
    flag 0, status 2, b5 0x26, word 0x0C a millisecond count; fields position, velocity
    (units/s), state 1, thrower = the thrower's SealObject id."""
    head = _object_header(client, 3, 0, 0x26, client, obj, w0c & 0xFFFFFFFF, "KProjectileObject", b"")
    return build_dme(0, 4, head + _fields(3, {0: tuple(pos), 1: tuple(vel), 2: state, 3: thrower}))


def _fields(cls, values):
    return b"".join(schema.encode_value(cls, row[0], values[row[0]]) for row in schema.fields(cls))


def persona_fields(obj, **named):
    """FieldUpdate on the bot's PersonaState: persona_fields(100, ready_state=1, game_phase=2)."""
    index = {name: i for i, (name, _) in schema.FIELD_NAMES[1].items()}
    return build_field_update(1, obj, [(index[k] if k in index else int(k[1:]), v) for k, v in named.items()])


def clock(ms):
    return bytes((6, 0x78)) + struct.pack("<I", ms & 0xFFFFFFFF)

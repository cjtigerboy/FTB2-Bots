"""The answer a hosted FTB2 room gives the Join list (lobby record 0x1A).

A PSP in the Ad Hoc Lobby broadcasts a discovery query (record 0x19, connection value 0x1C3) on
PDP 3658 about every 32 s and when Refresh List is pressed; every host answers it with this
record, unicast, and the Join list is rebuilt from the answers. A room that stops answering drops
off the list at the next query.

Layout (offsets in the record body, after the 4-byte unreliable frame header), checked live on
the cloud test copy of the game (FTB242):
  +0x6C   host MAC (6 bytes)
  +0x76   u16, differs per session (random here)
  +0xCC   u16 NUM PLAYERS in the room
  +0xD4   u32 mission number: drives MAP NAME and GAME TYPE in GAME DETAILS
  +0x100  u8 locked: 1 = the Join list's GAME DETAILS shows a closed padlock and Select asks for a
          password (found on the cloud test copy, FTB389; 0 = the open padlock of a public room)
  +0x10C  0x40 bytes of NUL-separated text: the room name first (the list row and the details
          title); then mission title, mode, respawn, rounds, round time (not shown by the list)
  +0x151  current rotation slot
  +0x154  rotation slots of 12 bytes: byte 0 mission, word 0 bits 8-11 rounds,
          word 1 bits 0-4 round minutes, bits 7-8 respawn style
MAX shows 16 whatever +0x14 or +0xD0 hold; where it comes from is not known. The Join list,
game lobby and scoreboard draw names as plain text: the game's "#C" colour code is printed
literally there. Text is UTF-8; see room_names.DRAWABLE for the glyphs the font has.
"""
import struct
from typing import Optional

from ftb2proto.frames import build_unreliable

DISCOVERY_CONN = 0x1C3
QUERY = 0x19
RECORD = 0x1A
GAME_PORT = 3658
BROADCAST = b"\xff" * 6

MAC_AT = 0x6C
SESSION_AT = 0x76
PLAYERS_AT = 0xCC
LOCKED_AT = 0x100
MISSION_AT = 0xD4
TEXT_AT, TEXT_END = 0x10C, 0x14C
SLOT_INDEX_AT = 0x151
SLOTS_AT = 0x154
MAX_PLAYERS = 16
RESPAWN_TEXT = {0: 'Off', 1: 'Classic', 2: 'Captive'}

# A real host's answer (captured 2026-11-16, Silent Canyon Demolition, 11 rounds, 6 minutes).
TEMPLATE = bytes.fromhex(
    "001ad6010180a00002000000504f0000010000001000000046000b020100000000000000000000000000000000000000"
    "000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
    "00000000000000000600000004070707070700004a0ef404010000000000000001000000000000000000000000000000"
    "00000000000000000000000000000000000000000000000002802c010000000000000000000000000000000000000000"
    "000000000000000000000000010002001000000065000000000000000000000000000000000000000000000000000000"
    "00000000000000000000000000000000000000000100000002000000686f737427732047616d650053494c454e542043"
    "414e594f4e2044454d4f4c4954494f4e0044656d6f6c6974696f6e004f66660031310036206d696e757465734a000000"
    "00000000650b241106fe0e00000000000000000000000000000000000000000000000000000000000000000000000000"
    "000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
    "00000000000000000000000000000000000000000000000000000000000000000000000000000000")
assert len(TEMPLATE) == 472


def is_query(data) -> bool:
    """True for a Join-list discovery query frame (any connection value)."""
    return data is not None and len(data) >= 6 and data[1] & 0x80 == 0x80 and data[4] == 0 and data[5] == QUERY


def build_record(mac: bytes, name: bytes, mission: int, players: int, rounds: int = 11, minutes: int = 6,
                 respawn: int = 0, session: int = 0, mission_title: str = '', mode_title: str = '',
                 locked: bool = False) -> bytes:
    """Record body for one room. `name` is the room name already encoded (UTF-8)."""
    b = bytearray(TEMPLATE)
    b[MAC_AT:MAC_AT + 6] = bytes(mac)[:6]
    struct.pack_into('<H', b, SESSION_AT, session & 0xFFFF)
    struct.pack_into('<H', b, PLAYERS_AT, max(1, min(MAX_PLAYERS, players)))
    struct.pack_into('<I', b, MISSION_AT, mission)
    b[LOCKED_AT] = 1 if locked else 0
    parts = [name, mission_title.upper().encode('ascii', 'replace'), mode_title.encode('ascii', 'replace'),
             RESPAWN_TEXT.get(respawn, 'Off').encode(), b'%d' % rounds, b'%d minutes' % minutes]
    text = b'\0'.join(parts)[:TEXT_END - TEXT_AT - 1]
    b[TEXT_AT:TEXT_END] = text.ljust(TEXT_END - TEXT_AT, b'\0')
    b[SLOT_INDEX_AT] = 0
    w0, w1 = struct.unpack_from('<II', TEMPLATE, SLOTS_AT)
    w0 = (w0 & ~0xFFF) | (rounds & 0xF) << 8 | (mission & 0xFF)
    w1 = (w1 & ~(0x1F | 0x180)) | (minutes & 0x1F) | (respawn & 3) << 7
    struct.pack_into('<II', b, SLOTS_AT, w0, w1)
    return bytes(b)


def build_answer(record: bytes) -> bytes:
    """The datagram: unreliable frame on the discovery connection value."""
    return build_unreliable(DISCOVERY_CONN, record)


# the captured client's query (bot_join.DISCOVERY); its MAC is swapped for ours
QUERY_BODY = bytes.fromhex(
    "00199a0001809400504f0000020000000100000046000b020400000000020202020200004a0e"
    "0000000000000100").ljust(156, b"\0")
CAPTURED_MAC = bytes.fromhex("000202020202")


def build_query(mac: bytes) -> bytes:
    """A discovery query as a PSP in the Ad Hoc Lobby sends it (used to see whether a real host
    is up)."""
    return build_unreliable(DISCOVERY_CONN, QUERY_BODY.replace(CAPTURED_MAC, bytes(mac)[:6]))


def players_of(record: bytes) -> Optional[int]:
    if record is None or len(record) < PLAYERS_AT + 2:
        return None
    return struct.unpack_from('<H', record, PLAYERS_AT)[0]

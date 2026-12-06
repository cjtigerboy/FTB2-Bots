"""Datagram framing of FTB2 ad hoc gameplay traffic (PDP port 3658).

Every datagram is ``[u8 tag][u8 flags]`` then optional acks and blocks:

* ``tag`` plus the low 2 bits of ``flags`` form a 10-bit connection value that is
  fixed per connection and direction but changes between sessions (old session:
  reliable 0x076, client broadcast 0x2AB, host 0x320; new session: 0x3D0, 0x112,
  0x3CC; lobby discovery 0x1C3 in both). The client announces its broadcast value
  in the join request (last u16). Treated as opaque here.
* ``flags`` 0x80: blocks follow; 0x40: an ack list follows (``u8 n, u8 0, n x u16
  seq``); 0x08: join request; no 0x80/0x40: keepalive, four zero bytes.
* block: ``u16 word`` (length = word & 0x0FFF, block flags = word >> 12); when the
  block flags have bit 2 (seen 4, 6, 7) the block is reliable and a ``u16 seq``
  follows; block flags 0 = unreliable, no seq. Then the payload: a run of
  messages (messages.py), or raw bytes for discovery and join records.
"""

import struct
from dataclasses import dataclass, field
from typing import List, Optional

SUB_KINDS = {1: "broadcast", 2: "client", 3: "host"}   # low 2 bits of flags, names from the first capture


class FrameError(ValueError):
    pass


@dataclass
class Block:
    flags: int
    seq: Optional[int]
    payload: bytes


@dataclass
class Frame:
    channel: str                  # "reliable" or "unreliable"
    raw: bytes
    flags: int = 0                # reliable header flags
    acks: List[int] = field(default_factory=list)
    blocks: List[Block] = field(default_factory=list)
    cookie: Optional[int] = None  # 10-bit connection value (see module doc)
    kind: str = ""                # name of the low 2 flag bits
    payload: bytes = b""          # unreliable message bytes
    trailing: bytes = b""         # bytes left over that did not parse

    @property
    def is_keepalive(self):
        if self.channel == "reliable":
            return self.flags == 0
        return self.payload == b"\x02\x20"


def parse_frame(data: bytes) -> Frame:
    if len(data) < 2:
        raise FrameError("datagram shorter than 2 bytes")
    tag, flags = data[0], data[1]
    f = Frame("reliable", data, flags=flags, cookie=tag | (flags & 3) << 8)
    f.kind = SUB_KINDS.get(flags & 3, "")
    pos = 2
    if not flags & 0xC0:
        f.trailing = data[pos:] if data[pos:] != b"\0\0\0\0" else b""
        return f
    if flags & 0x40:
        if len(data) < pos + 2:
            raise FrameError("ack header truncated")
        count = data[pos]
        pos += 2
        for _ in range(count):
            if len(data) < pos + 2:
                raise FrameError("ack list truncated")
            f.acks.append(struct.unpack_from("<H", data, pos)[0])
            pos += 2
    if flags & 0x80:
        while pos + 2 <= len(data):
            (word,) = struct.unpack_from("<H", data, pos)
            n, bflags = word & 0x0FFF, word >> 12
            pos += 2
            seq = None
            if bflags & 4:
                if pos + 2 > len(data):
                    raise FrameError("block seq truncated")
                (seq,) = struct.unpack_from("<H", data, pos)
                pos += 2
            body = data[pos:pos + n]
            if len(body) != n:
                raise FrameError("block length %d, have %d" % (n, len(body)))
            f.blocks.append(Block(bflags, seq, body))
            pos += n
    f.trailing = data[pos:]
    if f.blocks and all(b.seq is None for b in f.blocks):
        f.channel = "unreliable"
        f.payload = b"".join(b.payload for b in f.blocks)
    return f


def build_unreliable(conn: int, payload: bytes, sub=None) -> bytes:
    """conn: the 10-bit connection value (tag | low flag bits << 8)."""
    return bytes((conn & 0xFF, 0x80 | (conn >> 8) & 3)) + struct.pack("<H", len(payload)) + payload


def build_reliable(conn: int, blocks=(), acks=(), connect=False) -> bytes:
    """blocks: iterable of (block flags, seq, payload); flags must have bit 2."""
    blocks = list(blocks)
    acks = list(acks)
    flags = (0x80 if blocks else 0) | (0x40 if acks else 0) | (0x08 if connect else 0) | (conn >> 8) & 3
    out = bytearray((conn & 0xFF, flags))
    if not flags & 0xC0:
        return bytes(out) + b"\0\0\0\0"
    if acks:
        out += bytes((len(acks), 0))
        for s in acks:
            out += struct.pack("<H", s)
    for bflags, seq, payload in blocks:
        out += struct.pack("<HH", (bflags << 12) | len(payload), seq) + payload
    return bytes(out)

"""Messages inside FTB2 frames.

Every message is ``[u8 len][u8 type][body]`` with ``len`` counting the whole
message. Types seen:

* 0x50 DME message: ``[u8 kind][u8 id][payload]``; kind 0 = DME internal
  (ids from Sony's DME library, 3 FieldUpdate, 4 ObjectUpdate, 0x0F ClientUpdate,
  0x10 ClientConnect, 0x16 UpdateClientStatus ...), kind 2 = game (app) message,
  id = FTB2 registration order (APP_MESSAGES).
* 0x78 clock sync: client sends u32 ms, host echoes it and adds its own u32 ms.
* 0x20 unreliable keepalive (empty body).
* 0x00, 0x10: connection set-up records seen during the join (kept raw).
"""

import struct
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from . import schema

TYPE_DME = 0x50
TYPE_CLOCK = 0x78
TYPE_KEEPALIVE = 0x20

DME_IDS = {
    0x00: 'ServerVersion', 0x01: 'Ping', 0x02: 'PacketFragment',
    0x03: 'FieldUpdate', 0x04: 'ObjectUpdate', 0x05: 'DataStreamEnd',
    0x09: 'AcceptClient', 0x0A: 'DeleteNetObject', 0x0B: 'RequestOwnership',
    0x0C: 'GrantOwnership', 0x0D: 'ReleaseOwnership', 0x0E: 'DataStreamUpdate',
    0x0F: 'ClientUpdate', 0x10: 'ClientConnect', 0x12: 'ClientLeaves',
    0x13: 'RequestServers', 0x14: 'ServerResponse', 0x15: 'ArbitrateJoin',
    0x16: 'UpdateClientStatus', 0x17: 'SMMigrateOrder',
}

# FTB2 app messages, registration order in FUN_088fb4a8 (= wire id, kind 2).
APP_MESSAGES = [
    'Anim', 'Hit', 'Collision', 'Action Anim', 'Action Points',
    'Entity Ownership', 'E3 Index', 'Lights', 'Reject', 'Message', 'Chat',
    'Wep PU', 'Wep Ammo PU', 'PU May I', 'PU OK', 'SeatAsk', 'SeatAck',
    'ClimbAsk', 'ClimbOK', 'Names', 'Voter', 'Spec Vote', 'Team Switch',
    'All Switch', 'Bomb', 'MPFlag', 'Alert', 'Game Signal', 'Control Point',
    'Support Effect', 'Freeze Tag', 'Player Revive', 'Request Revive',
]


class MessageError(ValueError):
    pass


@dataclass
class Message:
    type: int
    body: bytes
    kind: Optional[int] = None    # DME kind
    id: Optional[int] = None      # DME / app id
    name: str = ''
    decoded: Optional[object] = None

    def describe(self):
        if self.decoded is not None and hasattr(self.decoded, 'describe'):
            return '%s %s' % (self.name, self.decoded.describe())
        return '%s %s' % (self.name, self.body.hex())


@dataclass
class FieldUpdate:
    cls: int
    obj: int
    fields: List[Tuple[int, object]] = field(default_factory=list)
    raw_fields: List[Tuple[int, bytes]] = field(default_factory=list)
    trailing: bytes = b''

    def named(self):
        return {schema.field_name(self.cls, i): v for i, v in self.fields}

    def describe(self):
        parts = ['%s=%s' % (schema.field_name(self.cls, i), _fmt(v))
                 for i, v in self.fields]
        s = '%s#%d %s' % (schema.struct_name(self.cls), self.obj, ' '.join(parts))
        if self.trailing:
            s += ' +' + self.trailing.hex()
        return s


@dataclass
class ObjectUpdate:
    creator: int
    cls: int
    flag: int
    b3: int
    status: int
    b5: int
    owner: int
    obj: int
    word0c: int
    word10: int
    obj_name: str
    fields: List[Tuple[int, object]] = field(default_factory=list)
    raw: bytes = b''              # field bytes (all fields in order)

    def named(self):
        return {schema.field_name(self.cls, i): v for i, v in self.fields}

    def describe(self):
        head = '%s#%d %r creator=%d owner=%d status=%d flag=%d b3=%d b5=%d w0c=%#x w10=%#x' % (
            schema.struct_name(self.cls), self.obj, self.obj_name, self.creator,
            self.owner, self.status, self.flag, self.b3, self.b5, self.word0c,
            self.word10)
        if not self.fields:
            return head + ' raw=' + self.raw.hex()
        return head + ' ' + ' '.join('%s=%s' % (schema.field_name(self.cls, i), _fmt(v))
                                     for i, v in self.fields)


@dataclass
class Hit:
    shooter: int
    victim: int
    weapon: int
    damage: int
    g: int
    part: int

    def describe(self):
        return 'shooter=%d victim=%d weapon=%#x damage=%d g=%d part=%#x' % (
            self.shooter, self.victim, self.weapon, self.damage, self.g, self.part)


@dataclass
class Clock:
    times: Tuple[int, ...]

    def describe(self):
        return ' '.join(str(t) for t in self.times)


def _fmt(v):
    if isinstance(v, float):
        return '%.3f' % v
    if isinstance(v, tuple):
        return '(' + ','.join(_fmt(x) for x in v) + ')'
    if isinstance(v, bytes):
        return v.hex()
    if isinstance(v, list):
        if len(v) > 8 and not any(v):
            return '0*%d' % len(v)
        return '[' + ','.join(str(x) for x in v) + ']'
    if isinstance(v, str):
        return repr(v)
    return str(v)


def parse_messages(data: bytes) -> List[Message]:
    out = []
    pos = 0
    while pos < len(data):
        n = data[pos]
        if n < 2 or pos + n > len(data):
            raise MessageError('bad message length %d at %d in %s' % (n, pos, data.hex()))
        out.append(parse_message(data[pos:pos + n]))
        pos += n
    return out


def parse_message(m: bytes) -> Message:
    typ = m[1]
    body = m[2:]
    if typ == TYPE_DME and len(body) >= 2:
        kind, mid = body[0], body[1]
        payload = body[2:]
        msg = Message(typ, payload, kind, mid)
        if kind == 0:
            msg.name = DME_IDS.get(mid, 'DME%02x' % mid)
            if mid == 3:
                msg.decoded = parse_field_update(payload)
            elif mid == 4:
                msg.decoded = parse_object_update(payload)
        elif kind == 2:
            msg.name = APP_MESSAGES[mid] if mid < len(APP_MESSAGES) else 'App%d' % mid
            if msg.name == 'Hit' and len(payload) == 8:
                msg.decoded = Hit(*struct.unpack('<HHBBBB', payload))
        else:
            msg.name = 'DME%d.%02x' % (kind, mid)
        return msg
    if typ == TYPE_CLOCK and len(body) % 4 == 0:
        return Message(typ, body, name='Clock',
                       decoded=Clock(struct.unpack('<%dI' % (len(body) // 4), body)))
    if typ == TYPE_KEEPALIVE:
        return Message(typ, body, name='Keepalive')
    return Message(typ, body, name='Type%02x' % typ)


def parse_field_update(p: bytes) -> FieldUpdate:
    if len(p) < 4:
        raise MessageError('FieldUpdate too short')
    cls, nfields, obj = p[0], p[1], struct.unpack_from('<H', p, 2)[0]
    fu = FieldUpdate(cls, obj)
    pos = 4
    for _ in range(nfields):
        if pos >= len(p):
            raise MessageError('FieldUpdate truncated')
        idx = p[pos]
        size = schema.field_bytes(cls, idx)
        if size is None:
            fu.trailing = p[pos:]
            return fu
        raw = p[pos + 1:pos + 1 + size]
        if len(raw) != size:
            raise MessageError('FieldUpdate field %d truncated' % idx)
        fu.raw_fields.append((idx, raw))
        fu.fields.append((idx, schema.decode_value(cls, idx, raw)))
        pos += 1 + size
    fu.trailing = p[pos:]
    return fu


def parse_object_update(p: bytes) -> ObjectUpdate:
    if len(p) < 36:
        raise MessageError('ObjectUpdate too short')
    creator, cls, flag, b3, status, b5 = p[:6]
    owner, obj = struct.unpack_from('<hH', p, 6)
    w0c, w10 = struct.unpack_from('<II', p, 0x0C)
    name = p[0x14:0x24].split(b'\0', 1)[0].decode('latin-1')
    raw = p[36:]
    ou = ObjectUpdate(creator, cls, flag, b3, status, b5, owner, obj, w0c, w10, name, raw=raw)
    pos = 0
    for row in schema.fields(cls):
        size = row[2] * row[4]
        chunk = raw[pos:pos + size]
        if len(chunk) != size:
            break
        ou.fields.append((row[0], schema.decode_value(cls, row[0], chunk)))
        pos += size
    return ou


def build_field_update(cls: int, obj: int, values) -> bytes:
    """values: iterable of (field index, value). Returns a whole DME message."""
    values = list(values)
    body = bytearray(struct.pack('<BBH', cls, len(values), obj))
    for idx, v in values:
        body.append(idx)
        body += schema.encode_value(cls, idx, v)
    return build_dme(0, 3, bytes(body))


def build_dme(kind: int, mid: int, payload: bytes) -> bytes:
    n = 4 + len(payload)
    if n > 255:
        raise MessageError('message too long for a single length byte')
    return bytes((n, TYPE_DME, kind, mid)) + payload

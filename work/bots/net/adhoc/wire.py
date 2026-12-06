"""Byte layouts of the adhocctl server protocol and matching packets.

All structs are packed (no padding) and multi-byte integers are little
endian, except IPv4 addresses, which travel as the 4 raw bytes of an
in_addr (so 127.0.1.5 is 7f 00 01 05).

Pinned to PPSSPP v1.20.4, Core/HLE/proAdhoc.h and sceNetAdhocMatching.cpp.
"""

import struct
from collections import namedtuple

from . import constants as c
from .addresses import ip_from_wire, ip_to_wire, parse_mac

# --- sizes ----------------------------------------------------------------

LOGIN_C2S_SIZE = 1 + 6 + 128 + 9        # 144
CONNECT_C2S_SIZE = 1 + 8                # 9
CHAT_C2S_SIZE = 1 + 64                  # 65
CONNECT_S2C_SIZE = 1 + 128 + 6 + 4      # 139
DISCONNECT_S2C_SIZE = 1 + 4             # 5
SCAN_S2C_SIZE = 1 + 8 + 6               # 15
BSSID_S2C_SIZE = 1 + 6                  # 7
CHAT_S2C_SIZE = 1 + 64 + 128            # 193

C2S_SIZES = {
    c.OPCODE_PING: 1,
    c.OPCODE_LOGIN: LOGIN_C2S_SIZE,
    c.OPCODE_CONNECT: CONNECT_C2S_SIZE,
    c.OPCODE_DISCONNECT: 1,
    c.OPCODE_SCAN: 1,
    c.OPCODE_CHAT: CHAT_C2S_SIZE,
}

S2C_SIZES = {
    c.OPCODE_CONNECT: CONNECT_S2C_SIZE,
    c.OPCODE_DISCONNECT: DISCONNECT_S2C_SIZE,
    c.OPCODE_SCAN: SCAN_S2C_SIZE,
    c.OPCODE_SCAN_COMPLETE: 1,
    c.OPCODE_CONNECT_BSSID: BSSID_S2C_SIZE,
    c.OPCODE_CHAT: CHAT_S2C_SIZE,
}

# --- field helpers --------------------------------------------------------


def _fixed(data, size):
    return bytes(data[:size]).ljust(size, b"\x00")


def _cstr(raw):
    return raw.split(b"\x00", 1)[0]


def encode_nickname(nickname):
    """128-byte field, always NUL terminated (at most 127 name bytes)."""
    raw = nickname if isinstance(nickname, (bytes, bytearray)) else str(nickname).encode("utf-8")
    raw = bytes(raw)[: c.NICKNAME_LEN - 1]
    if not raw:
        raise ValueError("nickname must not be empty")
    return _fixed(raw, c.NICKNAME_LEN)


def decode_nickname(raw):
    return _cstr(raw).decode("utf-8", "replace")


def encode_group(group):
    """8-byte field, NUL padded, not NUL terminated when 8 chars long."""
    raw = group if isinstance(group, (bytes, bytearray)) else str(group).encode("ascii")
    raw = bytes(raw)
    if len(raw) > c.GROUPNAME_LEN:
        raise ValueError("group name longer than 8 bytes: %r" % (group,))
    if not valid_group(raw):
        raise ValueError("group name must be A-Z a-z 0-9: %r" % (group,))
    return _fixed(raw, c.GROUPNAME_LEN)


def decode_group(raw):
    return _cstr(raw).decode("ascii", "replace")


def valid_group(raw):
    """Server rule (connect_user): only A-Z a-z 0-9 before the first NUL."""
    for b in bytes(raw)[: c.GROUPNAME_LEN]:
        if b == 0:
            break
        if not (48 <= b <= 57 or 65 <= b <= 90 or 97 <= b <= 122):
            return False
    return True


def encode_product(product):
    raw = product if isinstance(product, (bytes, bytearray)) else str(product).encode("ascii")
    raw = bytes(raw)
    if len(raw) != c.PRODUCT_CODE_LEN or not valid_product(raw):
        raise ValueError("product code must be 9 chars of A-Z 0-9: %r" % (product,))
    return raw


def valid_product(raw):
    """Server rule (login_user_data): all 9 bytes are A-Z or 0-9."""
    raw = bytes(raw)
    return len(raw) == c.PRODUCT_CODE_LEN and all(48 <= b <= 57 or 65 <= b <= 90 for b in raw)


# --- client to server -----------------------------------------------------


def pack_ping():
    return bytes([c.OPCODE_PING])


def pack_login(mac, nickname, product):
    return bytes([c.OPCODE_LOGIN]) + parse_mac(mac) + encode_nickname(nickname) + encode_product(product)


def pack_connect(group):
    return bytes([c.OPCODE_CONNECT]) + encode_group(group)


def pack_disconnect():
    return bytes([c.OPCODE_DISCONNECT])


def pack_scan():
    return bytes([c.OPCODE_SCAN])


def pack_chat(message):
    raw = message if isinstance(message, (bytes, bytearray)) else str(message).encode("utf-8")
    # PPSSPP itself keeps chat to 60 bytes; the field is 64 with a NUL.
    return bytes([c.OPCODE_CHAT]) + _fixed(bytes(raw)[:60], c.CHAT_MESSAGE_LEN)


Login = namedtuple("Login", "mac nickname product")
Connect = namedtuple("Connect", "group")
Chat = namedtuple("Chat", "message")


def unpack_login(packet):
    return Login(packet[1:7], packet[7:135], packet[135:144])


def unpack_connect(packet):
    return Connect(packet[1:9])


def unpack_chat_c2s(packet):
    return Chat(packet[1:65])


# --- server to client -----------------------------------------------------


def pack_peer_connect(nickname_raw, mac, ip):
    """OPCODE_CONNECT: a peer is in (or has joined) the group."""
    return bytes([c.OPCODE_CONNECT]) + _fixed(nickname_raw, c.NICKNAME_LEN) + parse_mac(mac) + ip_to_wire(ip)


def pack_peer_disconnect(ip):
    return bytes([c.OPCODE_DISCONNECT]) + ip_to_wire(ip)


def pack_scan_result(group_raw, host_mac):
    return bytes([c.OPCODE_SCAN]) + _fixed(group_raw, c.GROUPNAME_LEN) + parse_mac(host_mac)


def pack_scan_complete():
    return bytes([c.OPCODE_SCAN_COMPLETE])


def pack_bssid(mac):
    return bytes([c.OPCODE_CONNECT_BSSID]) + parse_mac(mac)


def pack_chat_s2c(message_raw, nickname_raw):
    return (bytes([c.OPCODE_CHAT]) + _fixed(message_raw, c.CHAT_MESSAGE_LEN)
            + _fixed(nickname_raw, c.NICKNAME_LEN))


PeerConnect = namedtuple("PeerConnect", "nickname mac ip")
PeerDisconnect = namedtuple("PeerDisconnect", "ip")
ScanResult = namedtuple("ScanResult", "group host_mac")
ScanComplete = namedtuple("ScanComplete", "")
Bssid = namedtuple("Bssid", "mac")
ChatMessage = namedtuple("ChatMessage", "message nickname")


def unpack_s2c(packet):
    op = packet[0]
    if op == c.OPCODE_CONNECT:
        return PeerConnect(decode_nickname(packet[1:129]), packet[129:135], ip_from_wire(packet[135:139]))
    if op == c.OPCODE_DISCONNECT:
        return PeerDisconnect(ip_from_wire(packet[1:5]))
    if op == c.OPCODE_SCAN:
        return ScanResult(decode_group(packet[1:9]), packet[9:15])
    if op == c.OPCODE_SCAN_COMPLETE:
        return ScanComplete()
    if op == c.OPCODE_CONNECT_BSSID:
        return Bssid(packet[1:7])
    if op == c.OPCODE_CHAT:
        return ChatMessage(_cstr(packet[1:65]).decode("utf-8", "replace"), decode_nickname(packet[65:193]))
    raise ValueError("unknown server opcode %d" % op)


class ProtocolError(Exception):
    pass


class StreamSplitter:
    """Cuts a TCP byte stream into whole packets using a size-per-opcode table.

    The protocol has no length prefix: byte 0 of each packet is the opcode and
    every opcode has one fixed size per direction.
    """

    def __init__(self, sizes):
        self._sizes = sizes
        self._buf = bytearray()

    def feed(self, data):
        self._buf += data
        out = []
        while self._buf:
            size = self._sizes.get(self._buf[0])
            if size is None:
                raise ProtocolError("unknown opcode 0x%02x" % self._buf[0])
            if len(self._buf) < size:
                break
            out.append(bytes(self._buf[:size]))
            del self._buf[:size]
        return out

    def pending(self):
        return len(self._buf)


# --- sceNetAdhocMatching packets (carried in PDP datagrams) ---------------

_I32 = struct.Struct("<i")
_I32I32 = struct.Struct("<ii")


def pack_matching_ping():
    return bytes([c.MATCHING_PACKET_PING])


def _pack_opt(opcode, opt):
    opt = bytes(opt or b"")
    return bytes([opcode]) + _I32.pack(len(opt)) + opt


def pack_matching_hello(opt=b""):
    return _pack_opt(c.MATCHING_PACKET_HELLO, opt)


def pack_matching_join(opt=b""):
    return _pack_opt(c.MATCHING_PACKET_JOIN, opt)


def pack_matching_cancel(opt=b""):
    return _pack_opt(c.MATCHING_PACKET_CANCEL, opt)


def pack_matching_bulk(data):
    data = bytes(data)
    if not data:
        raise ValueError("bulk data must not be empty")
    return _pack_opt(c.MATCHING_PACKET_BULK, data)


def pack_matching_accept(opt=b"", siblings=()):
    opt = bytes(opt or b"")
    macs = b"".join(parse_mac(m) for m in siblings)
    return (bytes([c.MATCHING_PACKET_ACCEPT]) + _I32I32.pack(len(opt), len(macs) // 6) + opt + macs)


def pack_matching_birth(mac):
    return bytes([c.MATCHING_PACKET_BIRTH]) + parse_mac(mac)


def pack_matching_death(mac):
    return bytes([c.MATCHING_PACKET_DEATH]) + parse_mac(mac)


def pack_matching_bye():
    return bytes([c.MATCHING_PACKET_BYE])


MatchingPacket = namedtuple("MatchingPacket", "opcode opt siblings mac")


def unpack_matching(data):
    """Parse one matching datagram. Returns None if it is malformed.

    Length checks follow the actOn*Packet handlers: extra trailing bytes are
    allowed, short packets are dropped.
    """
    if not data:
        return None
    op = data[0]
    n = len(data)
    if op in (c.MATCHING_PACKET_PING, c.MATCHING_PACKET_BYE, c.MATCHING_PACKET_BULK_ABORT):
        return MatchingPacket(op, b"", (), None)
    if op in (c.MATCHING_PACKET_HELLO, c.MATCHING_PACKET_JOIN, c.MATCHING_PACKET_CANCEL,
              c.MATCHING_PACKET_BULK):
        if n < 5:
            return None
        (optlen,) = _I32.unpack_from(data, 1)
        if optlen < 0 or n < 5 + optlen:
            return None
        if op == c.MATCHING_PACKET_BULK and optlen == 0:
            return None
        return MatchingPacket(op, bytes(data[5:5 + optlen]), (), None)
    if op == c.MATCHING_PACKET_ACCEPT:
        if n < 9:
            return None
        optlen, count = _I32I32.unpack_from(data, 1)
        if optlen < 0 or count < 0 or n < 9 + optlen + 6 * count:
            return None
        base = 9 + optlen
        sibs = tuple(bytes(data[base + 6 * i: base + 6 * i + 6]) for i in range(count))
        return MatchingPacket(op, bytes(data[9:base]), sibs, None)
    if op in (c.MATCHING_PACKET_BIRTH, c.MATCHING_PACKET_DEATH):
        if n < 7:
            return None
        return MatchingPacket(op, b"", (), bytes(data[1:7]))
    return None

"""MAC and loopback address helpers.

PPSSPP identifies a peer by the IPv4 address the ad hoc server saw it log in
from, and compares MAC addresses on bytes 1..5 only (isMacMatch in
proAdhoc.cpp ignores byte 0). Both facts shape how fake PSPs are addressed.
"""

import ipaddress
import random
import socket

from .constants import BROADCAST_MAC, ETHER_ADDR_LEN, ZERO_MAC


class LoopbackOnlyError(ValueError):
    """Raised when an address outside 127.0.0.0/8 is used.

    The library is offline only: every socket it opens is bound to, and only
    ever talks to, loopback addresses on this machine.
    """


def parse_mac(value):
    """Return a MAC as 6 bytes. Accepts bytes or 'aa:bb:cc:dd:ee:ff'."""
    if isinstance(value, (bytes, bytearray)):
        mac = bytes(value)
    else:
        parts = str(value).replace("-", ":").split(":")
        if len(parts) != ETHER_ADDR_LEN:
            raise ValueError("bad MAC address: %r" % (value,))
        mac = bytes(int(p, 16) for p in parts)
    if len(mac) != ETHER_ADDR_LEN:
        raise ValueError("bad MAC address: %r" % (value,))
    return mac


def format_mac(mac):
    return ":".join("%02x" % b for b in mac)


def mac_key(mac):
    """Key under which PPSSPP considers two MACs equal (bytes 1..5)."""
    return bytes(mac[1:ETHER_ADDR_LEN])


def mac_match(a, b):
    return mac_key(a) == mac_key(b)


def is_broadcast_mac(mac):
    return bytes(mac) == BROADCAST_MAC


def is_zero_mac(mac):
    return bytes(mac) == ZERO_MAC


def random_mac(rng=None, taken=()):
    """Random MAC shaped like PPSSPP's own (CreateRandMAC in Config.cpp).

    The two low bits of byte 0 are cleared. `taken` is a collection of MACs
    already in use; the result differs from all of them on bytes 1..5, and
    never looks like the all-same-byte MAC that PPSSPP gives to its second
    and later instances.
    """
    rng = rng or random
    used = {mac_key(parse_mac(m)) for m in taken}
    while True:
        mac = bytes([rng.randrange(256) & 0xFC] + [rng.randrange(256) for _ in range(5)])
        key = mac_key(mac)
        if key in used or len(set(key)) == 1:
            continue
        return mac


def require_loopback(host):
    """Resolve `host` and return its dotted IPv4 form; reject non-loopback."""
    if host == "localhost":
        host = "127.0.0.1"
    try:
        ip = ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError:
        raise LoopbackOnlyError("not a loopback IPv4 address: %r" % (host,))
    if not ip.is_loopback:
        raise LoopbackOnlyError("not a loopback IPv4 address: %r" % (host,))
    return str(ip)


def is_loopback(ip):
    try:
        return ipaddress.IPv4Address(ip).is_loopback
    except ipaddress.AddressValueError:
        return False


def ip_from_wire(raw):
    """4 raw bytes of an in_addr (network order) -> dotted string."""
    return socket.inet_ntoa(raw)


def ip_to_wire(ip):
    return socket.inet_aton(ip)


def bot_ip(index):
    """Loopback address for fake PSP number `index` (1..254): 127.0.1.index.

    PPSSPP instance N uses 127.0.0.N (N is a uint8), so the 127.0.1.x block
    can never collide with a real emulator instance.
    """
    if not 1 <= index <= 254:
        raise ValueError("bot index must be 1..254")
    return "127.0.1.%d" % index


def ppsspp_instance_ip(instance_id):
    """Address PPSSPP instance `instance_id` (1-based) binds to: 127.0.0.id."""
    if not 1 <= instance_id <= 255:
        raise ValueError("instance id must be 1..255")
    return str(ipaddress.IPv4Address(0x7F000001 + instance_id - 1))


def ppsspp_instance_mac(instance_id):
    """MAC of PPSSPP instance 2 and up (instance 1 uses the configured MAC)."""
    if not 2 <= instance_id <= 255:
        raise ValueError("only instances 2..255 have a derived MAC")
    return bytes([instance_id & 0xFC] + [instance_id] * 5)

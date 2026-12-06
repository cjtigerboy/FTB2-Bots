"""PDP sockets: PSP datagrams, carried by PPSSPP as plain UDP.

A PDP socket on PSP port P is a UDP socket bound to
(this PSP's loopback IP, P + port offset). The UDP payload is the PDP
payload with nothing added. The receiver works out the sender's MAC from the
UDP source IP (via the adhocctl peer table) and the sender's PDP port from
the UDP source port minus the port offset.
"""

import select
import socket
import time

from . import constants as c
from .addresses import is_broadcast_mac, is_zero_mac, parse_mac
from .ctl_client import AdhocError


class PdpSocket:
    def __init__(self, ctl, port, rcvbuf=None):
        """Bind PDP port `port` (0 picks a free one) for the fake PSP `ctl`."""
        if not 0 <= port <= 0xFFFF:
            raise ValueError("bad PDP port %r" % (port,))
        self._ctl = ctl
        self._offset = ctl.port_offset
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            if rcvbuf:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, int(rcvbuf))
            # No address reuse: two sockets on one port would split the traffic.
            bind_port = 0 if port == 0 else (port + self._offset) & 0xFFFF
            if port != 0 and bind_port == 0:
                bind_port = 65535   # same fallback as sceNetAdhocPdpCreate
            sock.bind((ctl.local_ip, bind_port))
            sock.setblocking(False)
        except OSError:
            sock.close()
            raise
        self._sock = sock
        self.udp_port = sock.getsockname()[1]
        self.port = (self.udp_port - self._offset) & 0xFFFF
        self.dropped = 0            # datagrams discarded because the source IP is unknown

    def fileno(self):
        return self._sock.fileno()

    def close(self):
        self._sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- sending -----------------------------------------------------------

    def send(self, dst_mac, dst_port, data):
        """Send one datagram. Returns the number of peers it went to.

        A broadcast MAC (ff:ff:ff:ff:ff:ff) sends one copy to every group
        member, as PPSSPP does. An unknown unicast MAC sends nothing and
        returns 0, matching PPSSPP's silent success.
        """
        dst_mac = parse_mac(dst_mac)
        if is_zero_mac(dst_mac):
            raise AdhocError("zero MAC is not a valid destination")
        if not 1 <= dst_port <= 0xFFFF:
            raise AdhocError("bad destination port %r" % (dst_port,))
        if len(data) > c.PDP_MAX_DATAGRAM:
            raise AdhocError("datagram too large (%d bytes)" % len(data))
        if is_broadcast_mac(dst_mac):
            targets = self._ctl.peers()
        else:
            peer = self._ctl.resolve_mac(dst_mac)
            targets = [peer] if peer is not None else []
        sent = 0
        for peer in targets:
            addr = (peer.ip, (dst_port + peer.port_offset) & 0xFFFF)
            try:
                self._sock.sendto(data, addr)
                sent += 1
            except (BlockingIOError, ConnectionError):
                pass
        return sent

    def broadcast(self, dst_port, data):
        return self.send(c.BROADCAST_MAC, dst_port, data)

    # -- receiving ---------------------------------------------------------

    def recv(self, timeout=0.0):
        """Next datagram as (src_mac, src_port, data), or None.

        timeout=0 polls, None waits forever. Datagrams from an IP that is not
        a known group member are discarded, as PPSSPP does.
        """
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            try:
                data, (ip, udp_port) = self._sock.recvfrom(65536)
            except BlockingIOError:
                data = None
            except ConnectionError:
                # Windows reports an ICMP port-unreachable from an earlier
                # sendto as an error on the next recvfrom. Not a real failure.
                continue
            except OSError:
                return None
            if data is not None:
                peer = self._ctl.resolve_ip(ip)
                if peer is None:
                    self.dropped += 1
                    continue
                return peer.mac, (udp_port - self._offset) & 0xFFFF, data
            if deadline is None:
                wait = None
            else:
                wait = deadline - time.monotonic()
                if wait <= 0:
                    return None
            try:
                select.select([self._sock], [], [], wait)
            except (OSError, ValueError):
                return None

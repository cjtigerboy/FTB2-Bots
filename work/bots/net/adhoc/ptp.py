"""PTP sockets: PSP reliable streams, carried by PPSSPP as plain TCP.

A PTP socket on PSP port P is a TCP socket bound to
(this PSP's loopback IP, P + port offset). The stream carries the PTP bytes
with no framing. The accepting side works out the connector's MAC from the
TCP source IP and its PTP port from the TCP source port minus the port
offset, so the connecting side must bind its source port before connecting.
"""

import socket
import sys

from .addresses import is_broadcast_mac, is_zero_mac, parse_mac
from .ctl_client import AdhocError, AdhocTimeout


def _new_tcp_socket():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # PPSSPP sets address reuse on every PTP socket so a listener and an
    # outgoing connection can share one local port. Mirror it.
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT") and not sys.platform.startswith("win"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return sock


def _udp_like_port(port, offset):
    if port == 0:
        return 0
    bound = (port + offset) & 0xFFFF
    return bound if bound != 0 else 65535


class PtpSocket:
    """An established PTP stream."""

    def __init__(self, sock, local_port, peer_mac, peer_port):
        self._sock = sock
        self.port = local_port
        self.peer_mac = peer_mac
        self.peer_port = peer_port

    @classmethod
    def connect(cls, ctl, dst_mac, dst_port, src_port=0, timeout=5.0):
        """Open a PTP stream to `dst_mac`:`dst_port` (sceNetAdhocPtpOpen + Connect)."""
        dst_mac = parse_mac(dst_mac)
        if is_broadcast_mac(dst_mac) or is_zero_mac(dst_mac):
            raise AdhocError("PTP needs a unicast destination MAC")
        peer = ctl.resolve_mac(dst_mac)
        if peer is None:
            raise AdhocError("unknown peer MAC; it is not in our group")
        sock = _new_tcp_socket()
        try:
            sock.bind((ctl.local_ip, _udp_like_port(src_port, ctl.port_offset)))
            sock.settimeout(timeout)
            sock.connect((peer.ip, (dst_port + peer.port_offset) & 0xFFFF))
        except socket.timeout:
            sock.close()
            raise AdhocTimeout("PTP connect timed out")
        except OSError:
            sock.close()
            raise
        local_port = (sock.getsockname()[1] - ctl.port_offset) & 0xFFFF
        sock.settimeout(None)
        return cls(sock, local_port, peer.mac, dst_port)

    def fileno(self):
        return self._sock.fileno()

    def send(self, data):
        self._sock.sendall(data)

    def recv(self, maxlen=65536, timeout=None):
        """Up to `maxlen` bytes; b'' when the peer closed; None on timeout."""
        self._sock.settimeout(timeout)
        try:
            return self._sock.recv(maxlen)
        except (socket.timeout, BlockingIOError):
            return None
        except ConnectionError:
            return b""

    def recv_exact(self, size, timeout=None):
        """Exactly `size` bytes, or fewer if the peer closed or time ran out."""
        chunks = []
        got = 0
        while got < size:
            chunk = self.recv(size - got, timeout)
            if not chunk:
                break
            chunks.append(chunk)
            got += len(chunk)
        return b"".join(chunks)

    def close(self):
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class PtpListener:
    """A listening PTP port (sceNetAdhocPtpListen + Accept)."""

    def __init__(self, ctl, port, backlog=8):
        if not 0 <= port <= 0xFFFF:
            raise ValueError("bad PTP port %r" % (port,))
        self._ctl = ctl
        sock = _new_tcp_socket()
        try:
            sock.bind((ctl.local_ip, _udp_like_port(port, ctl.port_offset)))
            sock.listen(backlog)
        except OSError:
            sock.close()
            raise
        self._sock = sock
        self.tcp_port = sock.getsockname()[1]
        self.port = (self.tcp_port - ctl.port_offset) & 0xFFFF
        self.rejected = 0           # connections closed because the source IP is unknown

    def fileno(self):
        return self._sock.fileno()

    def accept(self, timeout=None):
        """Next incoming stream as a PtpSocket, or None on timeout.

        Connections from an IP that is not a known group member are closed,
        as PPSSPP does.
        """
        self._sock.settimeout(timeout)
        while True:
            try:
                conn, (ip, tcp_port) = self._sock.accept()
            except (socket.timeout, BlockingIOError):
                return None
            peer = self._ctl.resolve_ip(ip)
            if peer is None:
                conn.close()
                self.rejected += 1
                continue
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            conn.settimeout(None)
            peer_port = (tcp_port - self._ctl.port_offset) & 0xFFFF
            return PtpSocket(conn, self.port, peer.mac, peer_port)

    def close(self):
        self._sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

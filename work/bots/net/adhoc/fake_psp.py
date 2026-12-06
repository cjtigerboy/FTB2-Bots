"""One fake PSP: an identity plus its sockets.

Typical use, with PPSSPP hosting a match on this PC:

    psp = FakePsp(index=1, nickname="Viper")
    psp.login()
    psp.join_group()                    # "SOCOMPSP"
    host = psp.wait_for_peer()
    sock = psp.pdp_open(port)
    sock.send(host.mac, port, payload)
    src_mac, src_port, data = sock.recv(timeout=1.0)
    psp.close()
"""

from . import constants as c
from .addresses import bot_ip, format_mac, random_mac
from .ctl_client import AdhocctlClient
from .matching import MatchingContext
from .pdp import PdpSocket
from .ptp import PtpListener, PtpSocket


class FakePsp:
    def __init__(self, index=None, nickname="Player", mac=None, local_ip=None,
                 product_code=c.FTB2_PRODUCT_CODE, server=("127.0.0.1", c.SERVER_PORT),
                 port_offset=c.DEFAULT_PORT_OFFSET, rng=None, taken_macs=()):
        """`index` (1..254) picks the loopback address 127.0.1.index.

        Give `local_ip` instead to choose the address directly. `mac` defaults
        to a random one that differs from every MAC in `taken_macs`.
        """
        if local_ip is None:
            if index is None:
                raise ValueError("give index or local_ip")
            local_ip = bot_ip(index)
        if mac is None:
            mac = random_mac(rng, taken_macs)
        self.ctl = AdhocctlClient(mac, nickname, local_ip, product_code, server, port_offset)
        self._open = []

    # -- identity ----------------------------------------------------------

    @property
    def mac(self):
        return self.ctl.mac

    @property
    def nickname(self):
        return self.ctl.nickname

    @property
    def ip(self):
        return self.ctl.local_ip

    def __repr__(self):
        return "FakePsp(%s, %r, %s)" % (format_mac(self.mac), self.nickname, self.ip)

    # -- adhocctl ----------------------------------------------------------

    def login(self, timeout=5.0):
        self.ctl.login(timeout)

    def join_group(self, group=c.FTB2_GROUP_NAME, timeout=5.0):
        return self.ctl.join_group(group, timeout)

    def leave_group(self):
        self.ctl.leave_group()

    def scan(self, timeout=5.0):
        return self.ctl.scan(timeout)

    def peers(self):
        return self.ctl.peers()

    def wait_for_peer(self, mac=None, timeout=5.0):
        return self.ctl.wait_for_peer(mac, timeout)

    # -- sockets -----------------------------------------------------------

    def pdp_open(self, port, rcvbuf=None):
        return self._track(PdpSocket(self.ctl, port, rcvbuf))

    def ptp_listen(self, port, backlog=8):
        return self._track(PtpListener(self.ctl, port, backlog))

    def ptp_connect(self, dst_mac, dst_port, src_port=0, timeout=5.0):
        return self._track(PtpSocket.connect(self.ctl, dst_mac, dst_port, src_port, timeout))

    def matching(self, mode, port, **kwargs):
        ctx = MatchingContext(self.ctl, mode, port, **kwargs)
        self._open.append(ctx)
        return ctx

    def _track(self, sock):
        self._open.append(sock)
        return sock

    def close(self):
        """Close every socket this PSP opened, then log out of the server."""
        for item in reversed(self._open):
            try:
                item.stop() if isinstance(item, MatchingContext) else item.close()
            except OSError:
                pass
        self._open = []
        self.ctl.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

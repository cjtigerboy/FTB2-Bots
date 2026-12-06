"""Smoke-test tool: put one fake PSP in a group and print what it sees.

    python -m adhoc.probe --index 1 --name Viper --pdp 3658

Logs in to the local ad hoc server, joins the group, prints members as they
come and go, and hex-dumps every datagram that arrives on the given PDP
ports. Stop it with Ctrl+C. Loopback only.
"""

import argparse
import time

from . import constants as c
from .addresses import format_mac
from .fake_psp import FakePsp


def _hexdump(data, limit=64):
    head = " ".join("%02x" % b for b in data[:limit])
    return head + (" ..." if len(data) > limit else "")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Join a local ad hoc group as a fake PSP.")
    parser.add_argument("--index", type=int, default=1, help="uses address 127.0.1.INDEX")
    parser.add_argument("--name", default="Probe")
    parser.add_argument("--group", default=c.FTB2_GROUP_NAME)
    parser.add_argument("--product", default=c.FTB2_PRODUCT_CODE)
    parser.add_argument("--port-offset", type=int, default=c.DEFAULT_PORT_OFFSET)
    parser.add_argument("--server-port", type=int, default=c.SERVER_PORT)
    parser.add_argument("--pdp", type=int, action="append", default=[], help="PDP port to listen on")
    parser.add_argument("--seconds", type=float, default=0, help="stop after this long (0 = never)")
    args = parser.parse_args(argv)

    psp = FakePsp(index=args.index, nickname=args.name, product_code=args.product,
                  server=("127.0.0.1", args.server_port), port_offset=args.port_offset)
    psp.login()
    bssid = psp.join_group(args.group)
    print("%s at %s joined %s, bssid %s" % (format_mac(psp.mac), psp.ip, args.group,
                                             format_mac(bssid)))
    socks = [psp.pdp_open(port) for port in args.pdp]
    stop_at = time.monotonic() + args.seconds if args.seconds else None
    try:
        while psp.ctl.online and (stop_at is None or time.monotonic() < stop_at):
            ev = psp.ctl.get_event(0)
            while ev is not None:
                if ev.peer is not None:
                    print("%s %s %s %r" % (ev.kind, format_mac(ev.peer.mac), ev.peer.ip,
                                           ev.peer.nickname))
                else:
                    print("%s %r" % (ev.kind, ev.data))
                ev = psp.ctl.get_event(0)
            for sock in socks:
                got = sock.recv(0)
                while got is not None:
                    mac, port, data = got
                    print("pdp %d <- %s:%d  %d bytes  %s" % (sock.port, format_mac(mac), port,
                                                              len(data), _hexdump(data)))
                    got = sock.recv(0)
            time.sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        psp.close()


if __name__ == "__main__":
    main()

"""The host's end of a connection is seen (FTB216).

Frames are the host's own from a join that hung (player session, 2026-11-16 20:37): its last data
frame with flag 0x20, then the bare frames it repeated for 1.7 s before it went silent.
"""
import unittest

from ftb2proto import client as C
from ftb2proto.link import Link

HOST = bytes.fromhex("0821c409dcea")
H = bytes.fromhex
LAST = H("51a10470031804100009146004181450001602000000000000000100000000000000")
BARE = (H("512100400518"), H("5121"))
PLAIN = H("51810470fb17041001000a70fc170a780000000020240000")


class Pdp:
    def __init__(self):
        self.sent = []

    def send(self, mac, port, data):
        self.sent.append(data)
        return 1


class HostCloseTests(unittest.TestCase):
    def link(self):
        link = Link(Pdp(), HOST, 0x151, 0x1C3)
        link.notes = []
        link.note = link.notes.append
        return link

    def test_a_plain_frame_is_no_close(self):
        link = self.link()
        link.feed(HOST, PLAIN)
        self.assertIsNone(link.host_closed)

    def test_flag_0x20_from_the_host_is_the_close_and_is_noted_once(self):
        link = self.link()
        link.feed(HOST, LAST)
        self.assertIsNotNone(link.host_closed)
        first = link.host_closed
        for frame in BARE * 3:
            link.feed(HOST, frame)
        self.assertEqual(link.host_closed, first)
        self.assertEqual([n for n in link.notes if "closed" in n], ["host closed the connection (frame flag 0x20)"])

    def test_the_same_flag_from_another_client_is_not_the_host(self):
        link = self.link()
        link.feed(bytes.fromhex("e025f3c4aec9"), BARE[1])
        self.assertIsNone(link.host_closed)

    def test_a_new_join_request_is_a_new_connection(self):
        link = self.link()
        link.feed(HOST, BARE[1])
        link.send_reliable([C.join_request(0x151, 0x1C3)], bflags=4, connect=True)
        self.assertIsNone(link.host_closed)


if __name__ == "__main__":
    unittest.main()

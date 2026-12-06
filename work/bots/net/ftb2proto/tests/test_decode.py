"""Decoder tests on datagrams taken from the 2-player captures."""

import os
import struct
import unittest

from ftb2proto import parse_frame, parse_messages, decode_datagram
from ftb2proto import frames, messages, schema
from ftb2proto.capture import read_capture

H = bytes.fromhex

# client SealState heartbeat (stick axes), match-2p
STICKS = H('ab820e000e50000300036600120013001400')
# two messages in one unreliable frame: field 21 then position z
TWO = H('ab8217000a5000030001660015000d5000030001660002a59cd0c3')
# heading + stick_turn while turning right
TURN = H('ab820d000d500003000266000b987e13db')
# reliable clock ping and host reply
PING = H('76800670100b06788bbf0300')
PONG = H('76800a702fab0a788bbf0300e3870400')
ACK = H('76400100100b')
KEEP = H('760000000000')
# client ArbitrateJoin + host acks piggy-backed, join capture
DATA_ACK = H('76c00100f8aa1460dc0a14500016040164000000ff0900000000000000000470dd0a041001001460de0a14500016040164000000bb0802000000000000002460df0a2450000f010000106400640000000000657702008862b808000000000000000000000000')
CONNECT = H('76880a40d50a05000b020200578fab02')

HERE = os.path.dirname(os.path.abspath(__file__))
CAPTURE_DIR = os.path.join(HERE, '..', '..', '..', '..', 're', 'capture')


class FrameTests(unittest.TestCase):
    def test_unreliable(self):
        f = parse_frame(STICKS)
        self.assertEqual((f.channel, f.cookie, f.kind), ('unreliable', 0x2AB, 'client'))
        self.assertEqual(len(f.payload), 14)
        self.assertEqual(parse_frame(H('208302000220')).cookie, 0x320)
        # second session: other connection values, same layout
        f = parse_frame(H('d083047099db041001090a709adb0a7800000000da5b0000'))
        self.assertEqual((f.cookie, f.channel, [b.seq for b in f.blocks]), (0x3D0, 'reliable', [0xDB99, 0xDB9A]))
        self.assertTrue(parse_frame(H('ab8202000220')).is_keepalive)

    def test_reliable(self):
        f = parse_frame(PING)
        self.assertEqual(f.flags, 0x80)
        self.assertEqual([(b.flags, b.seq) for b in f.blocks], [(7, 0x0B10)])
        self.assertEqual(parse_frame(ACK).acks, [0x0B10])
        self.assertTrue(parse_frame(KEEP).is_keepalive)
        f = parse_frame(DATA_ACK)
        self.assertEqual(f.acks, [0xAAF8])
        self.assertEqual([b.seq for b in f.blocks], [0x0ADC, 0x0ADD, 0x0ADE, 0x0ADF])

    def test_connect(self):
        f = parse_frame(CONNECT)
        self.assertTrue(f.flags & 0x08)
        _, msgs, err = decode_datagram(CONNECT)
        self.assertEqual((err, msgs[0].name), ('', 'ConnectRequest'))

    def test_build_roundtrip(self):
        for raw in (PING, PONG, ACK, KEEP, DATA_ACK):
            f = parse_frame(raw)
            again = frames.build_reliable(f.cookie, [(b.flags, b.seq, b.payload) for b in f.blocks], f.acks)
            self.assertEqual(again, raw)
        f = parse_frame(TWO)
        self.assertEqual(frames.build_unreliable(f.cookie, f.payload), TWO)


class MessageTests(unittest.TestCase):
    def test_field_update(self):
        (m,) = parse_messages(parse_frame(STICKS).payload)
        self.assertEqual((m.type, m.kind, m.id, m.name), (0x50, 0, 3, 'FieldUpdate'))
        fu = m.decoded
        self.assertEqual((fu.cls, fu.obj), (0, 102))
        self.assertEqual(fu.named(), {'stick_forward': 0, 'stick_turn': 0, 'stick_strafe': 0})

    def test_two_messages(self):
        a, b = parse_messages(parse_frame(TWO).payload)
        self.assertEqual(a.decoded.fields, [(21, 0)])
        self.assertAlmostEqual(b.decoded.named()['z'], -417.224, places=3)

    def test_heading(self):
        (m,) = parse_messages(parse_frame(TURN).payload)
        self.assertEqual(m.decoded.named(), {'heading': 32408, 'stick_turn': -37})

    def test_clock(self):
        (m,) = parse_messages(parse_frame(PONG).blocks[0].payload)
        self.assertEqual(m.name, 'Clock')
        self.assertEqual(m.decoded.times, (0x0003BF8B, 0x000487E3))

    def test_dme_ids(self):
        f = parse_frame(DATA_ACK)
        names = [m.name for b in f.blocks for m in parse_messages(b.payload)]
        self.assertEqual(names, ['UpdateClientStatus', 'Type10', 'UpdateClientStatus', 'ClientUpdate'])

    def test_build_field_update(self):
        msg = messages.build_field_update(0, 102, [(18, 0), (19, 0), (20, 0)])
        self.assertEqual(msg, parse_frame(STICKS).payload)
        msg = messages.build_field_update(0, 102, [(11, 32408), (19, -37)])
        self.assertEqual(msg, parse_frame(TURN).payload)

    def test_object_update(self):
        body = struct.pack('<BBBBBBhH2xII', 1, 3, 0, 0, 2, 207, 1, 103, 0x5741E, 0)
        body += b'KProjectileObje\0'
        # fields in order: pos vec3, vel vec3, state u8, thrower u16
        body += struct.pack('<3f3fBH', -67.6, 0.97, -250.6, 8.26, 33.27, 148.17, 1, 102)
        (m,) = parse_messages(messages.build_dme(0, 4, body))
        ou = m.decoded
        self.assertEqual((ou.cls, ou.obj, ou.obj_name, ou.creator), (3, 103, 'KProjectileObje', 1))
        self.assertEqual(ou.named()['thrower_obj'], 102)


class SchemaTests(unittest.TestCase):
    def test_class_sizes(self):
        # ObjectUpdate lengths seen live: 4 header + 36 + all field bytes
        seen = {0: 141, 1: 107, 2: 178, 4: 84, 5: 57}
        for cls, n in seen.items():
            total = sum(r[2] * r[4] for r in schema.fields(cls))
            self.assertEqual(4 + 36 + total, n, schema.struct_name(cls))


@unittest.skipUnless(os.path.isdir(CAPTURE_DIR), 'captures not present')
class CaptureTests(unittest.TestCase):
    def test_all_captures_decode(self):
        n = 0
        for root, _, files in os.walk(CAPTURE_DIR):
            for name in files:
                if name.startswith('pdp-') and name.endswith('.jsonl'):
                    for _, dg in read_capture(os.path.join(root, name)):
                        n += 1
                        if dg.frame and dg.frame.kind == 'discovery':
                            continue
                        self.assertEqual(dg.error, '', '%s t=%s' % (name, dg.t))
        self.assertGreater(n, 1000)


if __name__ == '__main__':
    unittest.main()

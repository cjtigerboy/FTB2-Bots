"""The client builders reproduce the captured client join bytes (pdp-2-join.jsonl)."""

import unittest

from ftb2proto import client as C

MAC = bytes.fromhex('000202020202')
H = bytes.fromhex


class ClientJoinBytes(unittest.TestCase):
    def test_join_request(self):
        self.assertEqual(C.join_request(0x8F57, 0x02AB), H('05000b020200578fab02'))

    def test_connect_and_status(self):
        self.assertEqual(C.client_connect(1, MAC), H('50500010000100000002020202020000' + '00' * 64))
        self.assertEqual(C.update_client_status(2, 1), H('1450001602010000000000000000000000000000'))
        self.assertEqual(C.arbitrate_join(1, 100), H('0850001503016400'))

    def test_after_accept(self):
        self.assertEqual(C.after_accept(1, 100), [
            H('14500016040164000000ff090000000000000000'),
            H('04100100'),
            H('14500016040164000000bb080200000000000000'),
            H('2450000f010000106400640000000000657702008862b808000000000000000000000000'),
        ])

    def test_persona(self):
        want = H('6b50000401010001023c010064000000a0ca020000000000506572736f6e614f626a656374001d14'
                 '0001008000000000000000006500636c69656e74' + '00' * 45 + '2000')
        self.assertEqual(C.persona_object(1, 100, 'client', 0x80000100, 101), want)

    def test_blather(self):
        got = C.blather_object(1, 101)
        self.assertEqual(got[:8], H('b250000401020001'))
        self.assertEqual(len(got), 178)
        self.assertIn(b"YOU COULDN'T HIT A BUS", got)

    def test_seal(self):
        want = H('8d50000401000101022601006600000035940300000000005365616c4f626a65637400de90e2ff09'
                 '400a05c2374a00c13289ffc384fee31a01000000000100800000000000003a008600fffffe7f'
                 '00000000000000000000000000000000ff02ffffffffffff01ff080080401e0904c000000500'
                 '0000040000000000000000000000000000000000020000ffff')
        import struct
        x, y, z = struct.unpack('<3f', want[40:52])
        self.assertEqual(C.seal_object(1, 102, (x, y, z), 0x80000100), want)

    def test_persona_fields(self):
        self.assertEqual(C.persona_fields(100, game_phase=2), H('0a500003010164000802'))
        self.assertEqual(C.persona_fields(100, ready_state=1, game_phase=1, rank=-1),
                         H('0e50000301036400070108010aff'))


if __name__ == '__main__':
    unittest.main()

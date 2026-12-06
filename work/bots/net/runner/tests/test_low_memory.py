"""FTB152: the launcher's low-memory rule (rig\\launch_instance.py). The 14:36 rig start was closed
by a failed GlobalMemoryStatusEx that read as 0.00 GB.

* a failed call gives None, never 0;
* one low reading does not close; two valid low readings at least GAP_S apart do;
* failed and zero readings count for nothing and do not reset the count of low ones.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'rig'))
if sys.platform == 'win32':                 # the launcher loads Windows libraries (ctypes.wintypes)
    import launch_instance as LI  # noqa: E402
else:
    LI = None


class Reads:
    def __init__(self, values):
        self.values = list(values)

    def __call__(self):
        return self.values.pop(0)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 3.5
        return self.t


@unittest.skipUnless(sys.platform == 'win32', 'the launcher is Windows only')
class LowMemoryTests(unittest.TestCase):
    def test_failed_call_is_none(self):
        self.assertIsNone(LI.free_gb(call=lambda p: 0))

    def test_real_call_reads(self):
        gb = LI.free_gb()
        self.assertTrue(gb is None or gb > 0.0)

    def test_one_blip_does_not_close(self):
        g = LI.LowMemory(1.0, read=Reads([2.0, 0.6, 2.0, 2.0]), clock=Clock())
        self.assertEqual([g.check() for _ in range(4)], [False] * 4)

    def test_two_low_readings_close(self):
        g = LI.LowMemory(1.0, read=Reads([2.0, 0.8, 0.7]), clock=Clock())
        self.assertEqual([g.check() for _ in range(3)], [False, False, True])
        self.assertEqual(len(g.low), 2)

    def test_failed_and_zero_readings_count_for_nothing(self):
        g = LI.LowMemory(1.0, read=Reads([None, 0.0, None, 0.0, 2.0]), clock=Clock())
        self.assertEqual([g.check() for _ in range(5)], [False] * 5)
        g = LI.LowMemory(1.0, read=Reads([0.8, None, 0.7]), clock=Clock())
        self.assertEqual([g.check() for _ in range(3)], [False, False, True])


if __name__ == '__main__':
    unittest.main()

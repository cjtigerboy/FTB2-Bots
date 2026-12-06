"""FTB288 carrier_keeps: a bot that took a free bomb nobody of its role table had keeps it.

Rig, Market Day, 6e26445: the grab job named a player outside the table, so the nearest bot took
the carrier role after 1.5 s, gave it back 1 s later ("covers the bomb"), took it again, every
2.7 s for as long as the bomb lay there (player report, 2026-11-17: bots keep changing their
minds).
"""
import unittest

from brain import role_table
from brain.interface import Vec3
from brain.role_table import CARRIER_KEEP_S, CARRIER_REST_S, NO_CARRIER_S, RoleTable


def run(t, seconds, dt=0.1, start=0.0):
    """One bot (pid 9) as roles._duty sees a bomb whose grab job is someone else's: duty is
    'grab' when unclaimed says so, else cover (escort). The role follows the duty at once.
    Returns the role changes as (time, role)."""
    pos = {9: Vec3(0.0, 0.0, 0.0)}
    bomb = Vec3(5.0, 0.0, 0.0)
    out, now, last = [], start, None
    while now < start + seconds:
        role = 'carrier' if t.unclaimed(9, now, pos, bomb) else 'escort'
        if role == 'carrier':
            t.take_over(9, 'carrier')
        else:
            t.take(9, 'escort')
        if role != last:
            out.append((round(now, 1), role))
            last = role
        now += dt
    return out


class CarrierKeepsTests(unittest.TestCase):
    def test_off_it_flips(self):
        t = RoleTable()
        t.join(9)
        orig = role_table._keeps
        role_table._keeps = lambda: False
        try:
            ch = run(t, 20.0)
        finally:
            role_table._keeps = orig
        self.assertGreater(len(ch), 8, ch)          # the old flip, every 1.6 s here

    def test_on_it_keeps_for_a_minute_then_rests(self):
        t = RoleTable()
        t.join(9)
        orig = role_table._keeps
        role_table._keeps = lambda: True
        try:
            ch = run(t, CARRIER_KEEP_S + CARRIER_REST_S + 10.0)
        finally:
            role_table._keeps = orig
        self.assertEqual(ch[0][1], 'escort')
        self.assertEqual(ch[1][1], 'carrier')
        self.assertAlmostEqual(ch[1][0], NO_CARRIER_S, delta=0.15)
        self.assertEqual(ch[2][1], 'escort')         # held a full minute, then rests
        self.assertAlmostEqual(ch[2][0], CARRIER_KEEP_S, delta=0.15)   # from when it first lay unclaimed
        self.assertEqual(ch[3][1], 'carrier')        # and takes it again only after the rest
        self.assertGreaterEqual(ch[3][0] - ch[2][0], CARRIER_REST_S)
        self.assertEqual(len(ch), 4, ch)

    def test_another_bot_of_the_table_carrying_still_wins(self):
        t = RoleTable()
        t.join(9)
        t.join(4)
        t.take_over(4, 'carrier')
        self.assertFalse(t.unclaimed(9, 10.0, {9: Vec3(0, 0, 0), 4: Vec3(1, 0, 0)}, Vec3(5, 0, 0)))

    def test_quit_forgets_the_rest(self):
        t = RoleTable()
        t.rest[9] = 1.0
        t.quit(9)
        self.assertNotIn(9, t.rest)


if __name__ == "__main__":
    unittest.main()

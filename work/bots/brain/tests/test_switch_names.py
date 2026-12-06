"""Every switch name the code asks for is in the switch table (manager report, 2026-11-17: a retired
name, fake_stats, read as ON because switches.on() answers True for names it does not know).

The code is read, not run: switches.on("x"), BSW.on("x") and the like, outside the tests."""
import os
import re
import unittest

from brain import switches

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
CALL = re.compile(r'''\b(?:switches|BSW|SW|_sw|sw)\.on\(\s*["']([A-Za-z0-9_]+)["']''')


def asked():
    out = {}
    for root, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ('__pycache__', 'tests', 'logs')]
        for f in files:
            if f.endswith('.py'):
                p = os.path.join(root, f)
                with open(p, encoding='utf-8', errors='replace') as fh:
                    for i, line in enumerate(fh, 1):
                        for m in CALL.finditer(line):
                            out.setdefault(m.group(1), []).append('%s:%d' % (os.path.relpath(p, ROOT), i))
    return out


class SwitchNameTests(unittest.TestCase):
    def test_every_name_asked_for_is_in_the_table(self):
        got = asked()
        self.assertGreater(len(got), 50)                  # the scan finds the code's switches
        unknown = {k: v[:3] for k, v in got.items() if k not in switches.DEFAULTS}
        self.assertEqual(unknown, {}, 'switch names the table does not have (typo or retired)')


if __name__ == '__main__':
    unittest.main()

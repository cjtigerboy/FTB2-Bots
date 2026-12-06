"""Audit that every switch name read by bot code exists in switches.DEFAULTS.

switches.on() returns True for unknown names, so a typo or retired name silently
stays ON. This test parses every non-test .py file under work\\bots with ast and
checks string-literal switch names passed to switches.on(...), BSW.on(...),
_switch(...), and _on(...).
"""
import ast
import os
import unittest

from brain import switches

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ATTR_CALLS = {("switches", "on"), ("BSW", "on")}
FUNC_CALLS = {"_switch", "_on"}


def scan_source(source, label="<memory>"):
    """Return {switch_name: ['file:line', ...]} for literal switch reads in source."""
    found = {}
    tree = ast.parse(source, filename=label)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        is_switch_call = (
            (isinstance(func, ast.Name) and func.id in FUNC_CALLS)
            or (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and (func.value.id, func.attr) in ATTR_CALLS
            )
        )
        if not is_switch_call:
            continue
        arg0 = node.args[0]
        if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
            found.setdefault(arg0.value, []).append("%s:%d" % (label, node.lineno))
    return found


def scan_bots(root=ROOT):
    """Scan every .py file under work\\bots, excluding __pycache__ and tests."""
    found = {}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "tests")]
        for fname in files:
            if not fname.endswith(".py"):
                continue
            path = os.path.join(dirpath, fname)
            rel = os.path.relpath(path, root)
            with open(path, encoding="utf-8", errors="replace") as fh:
                hits = scan_source(fh.read(), rel)
            for name, locs in hits.items():
                found.setdefault(name, []).extend(locs)
    return found


class SwitchAuditTests(unittest.TestCase):
    def test_all_referenced_switches_exist_in_defaults(self):
        found = scan_bots()
        self.assertGreater(len(found), 200, "scan found too few switch references")
        missing = {
            name: locs[:5]
            for name, locs in sorted(found.items())
            if name not in switches.DEFAULTS
        }
        self.assertEqual(
            missing,
            {},
            "Switch names referenced in work\\bots but missing from switches.DEFAULTS",
        )

    def test_scanner_catches_all_four_patterns_and_ignores_methods(self):
        sample = (
            'switches.on("a")\n'
            'BSW.on("b")\n'
            '_switch("c")\n'
            '_on("d")\n'
            'self._switch("respawn")\n'
            'other.on("ignored")\n'
        )
        got = scan_source(sample, "sample.py")
        self.assertEqual(sorted(got.keys()), ["a", "b", "c", "d"])


if __name__ == "__main__":
    unittest.main()

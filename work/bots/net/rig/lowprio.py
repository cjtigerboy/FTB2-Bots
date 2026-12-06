"""Run our own tools beside the game without getting in its way.

  python rig/lowprio.py -m unittest runner.tests.test_fields      (any module, like python -m)
  python rig/lowprio.py rig/engagement.py <run folder>            (any script)

Sets this process to Windows "below normal" priority first (no-op elsewhere); the audit tools
call lower() themselves.
"""
import runpy
import sys

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


def lower():
    """Below-normal priority for this process (Windows); silently does nothing elsewhere."""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.SetPriorityClass(k32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass


def main():
    lower()
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    if args[0] == "-m":
        import os
        sys.path.insert(0, os.getcwd())          # like python -m: the current folder first
        sys.argv = [args[1]] + args[2:]
        runpy.run_module(args[1], run_name="__main__", alter_sys=True)
    else:
        sys.argv = args
        runpy.run_path(args[0], run_name="__main__")


if __name__ == "__main__":
    main()

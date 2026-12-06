"""Run the fake Join-list rooms (FTB242).

  python -m lobbies                    rooms until Ctrl+C, or until a PPSSPP instance hosts a game
  python -m lobbies --seconds 600 --seed 7 --log logs/lobbies.txt

Runs only when the switch fake_lobbies is on (switches.json), unless --force is given. Talks to
the local ad hoc server only (127.0.0.1:27312 by default).
"""
import argparse
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.dirname(HERE)
for p in (NET, os.path.dirname(NET)):
    if p not in sys.path:
        sys.path.insert(0, p)

from lobbies.fake_lobbies import FakeLobbies, Settings   # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m lobbies')
    ap.add_argument('--rooms', type=int, default=None, help='rooms at start (default 10)')
    ap.add_argument('--min', type=int, default=None, help='fewest rooms up (default 7)')
    ap.add_argument('--max', type=int, default=None, help='most rooms up (default 13)')
    ap.add_argument('--seconds', type=float, default=0.0, help='stop after N s (0 = until Ctrl+C)')
    ap.add_argument('--seed', type=int)
    ap.add_argument('--server', default='127.0.0.1:27312')
    ap.add_argument('--subnet', default='127.0.3')
    ap.add_argument('--stay', action='store_true', help='keep the rooms up while a PPSSPP instance hosts '
                    '(only once the manager ignores the fake rooms\' subnet)')
    ap.add_argument('--log', help='append one line per event to this file')
    ap.add_argument('--force', action='store_true', help='run even when the switch fake_lobbies is off')
    a = ap.parse_args(argv)
    if not a.force:
        try:
            from brain import switches
            on = switches.on('fake_lobbies')
        except Exception:                       # noqa: BLE001
            on = False
        if not on:
            print('fake_lobbies is off (switches.json); nothing to do')
            return 0
    host, port = a.server.rsplit(':', 1)
    s = Settings(server=(host, int(port)), subnet=a.subnet, stand_down=not a.stay)
    if a.rooms is not None:
        s.rooms_start = a.rooms
    if a.min is not None:
        s.rooms_min = a.min
    if a.max is not None:
        s.rooms_max = max(a.max, s.rooms_min)
    out = open(a.log, 'a', encoding='utf-8') if a.log else None

    def log(text):
        line = '%s %s' % (time.strftime('%H:%M:%S'), text)
        print(line, flush=True)
        if out:
            out.write(line + '\n')
            out.flush()

    lobbies = FakeLobbies(s, random.Random(a.seed), log)
    try:
        lobbies.run(a.seconds)
    except KeyboardInterrupt:
        pass
    finally:
        lobbies.close()
        if out:
            out.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())

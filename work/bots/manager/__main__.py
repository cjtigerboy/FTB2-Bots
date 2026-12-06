"""Bot manager command line. Run from work/bots:

  python -m manager                       fill Clayton's hosted room to 16 (15 bots)
  python -m manager --fill-to 8           4v4 with him
  python -m manager --bots 5              exactly five bots
  python -m manager --seals 3 --mercs 4   exact sides
  python -m manager --team-size 4         at most 4 per side (humans counted)
  python -m manager --mock --bots 15      test against a mock host on test ports (no game)

Stop with Ctrl+C or a file named stop in the run's log folder; every bot leaves
cleanly. Settings: manager.json next to this file (optional), then --config,
then the options below.
"""

import argparse
import sys
import threading
import time

from . import settings as S


def parse(argv):
    ap = argparse.ArgumentParser(prog="python -m manager")
    ap.add_argument("--config")
    ap.add_argument("--bots", type=int)
    ap.add_argument("--fill-to", type=int, dest="fill_to")
    ap.add_argument("--team-size", type=int, dest="team_size")
    ap.add_argument("--seals", type=int)
    ap.add_argument("--mercs", type=int)
    ap.add_argument("--humans", type=int)
    ap.add_argument("--human-team", dest="human_team", choices=("seal", "merc"))
    ap.add_argument("--human-name", dest="human_names", action="append")
    ap.add_argument("--stagger", type=float, help="mean seconds between arrivals (0 = all at once)")
    ap.add_argument("--first-delay", type=float, dest="first_delay")
    ap.add_argument("--ready-min", type=float, dest="ready_min")
    ap.add_argument("--ready-max", type=float, dest="ready_max")
    ap.add_argument("--respawn", type=float, dest="respawn_seconds", help="seconds dead before respawning (0 = round reset)")
    ap.add_argument("--spawn-mid-round", dest="late_join_waits", action="store_const", const=False,
                    help="bots joining during a round spawn at once instead of waiting for the next round")
    ap.add_argument("--share", dest="share_in_process", action="store_const", const=True,
                    help="fallback: pass team, life and Hits between our bots in this process")
    ap.add_argument("--free-slots", type=int, dest="free_slots", help="seats left open for other people")
    ap.add_argument("--fill-lobby", dest="hold_last_seat", action="store_const", const=False,
                    help="let the bots fill the last seat in a lobby too (a full room starts by itself)")
    ap.add_argument("--no-follow", dest="follow_room", action="store_const", const=False,
                    help="do not read map and mode from the host; use --map")
    ap.add_argument("--room-wait", type=float, dest="room_wait")
    ap.add_argument("--lobby-cap", type=int, dest="lobby_cap",
                    help="most bots allowed to sit in a game lobby before the match runs (0 = no cap)")
    ap.add_argument("--map", dest="map_id")
    ap.add_argument("--mode")
    ap.add_argument("--difficulty", type=float)
    ap.add_argument("--subnet", help="bot addresses are <subnet>.<n> (default 127.0.2)")
    ap.add_argument("--first-index", type=int, dest="first_index")
    ap.add_argument("--server-port", type=int, dest="server_port", help="ad hoc server port (loopback)")
    ap.add_argument("--port-offset", type=int, dest="port_offset")
    ap.add_argument("--log-dir", dest="log_dir")
    ap.add_argument("--conn", choices=("random", "captured"))
    ap.add_argument("--seconds", type=float)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--tick", type=float, help="seconds between passes over the bots (default 0.02)")
    ap.add_argument("--no-fast", dest="fast", action="store_const", const=False,
                    help="turn off the shared line of sight / parse cache / lazy log flush")
    ap.add_argument("--no-wire-log", dest="wire_log", action="store_const", const=False)
    ap.add_argument("--bot-log", dest="bot_log", choices=("full", "notes", "notes+raw", "off"))
    ap.add_argument("--pos-log", dest="pos_log", action="store_const", const=True,
                    help="once a second a position note per bot (position, brain state, goal)")
    ap.add_argument("--bot-log-mb", type=float, dest="bot_log_mb", help="cap per bot log file in MB")
    ap.add_argument("--mock", action="store_true", help="run a mock ad hoc server and FTB2 host on test ports")
    ap.add_argument("--mock-port", type=int, default=27412)
    ap.add_argument("--mock-match", type=float, default=3.0, help="mock host starts the match N s after all are ready")
    return ap.parse_args(argv)


def main(argv=None):
    a = parse(argv)
    opts = {k: v for k, v in vars(a).items() if k not in ("config", "mock", "mock_port", "mock_match")}
    if a.mock:
        opts.update(server_port=a.mock_port, port_offset=20000)
        if opts.get("first_index") is None:
            opts["first_index"] = 101
    s = S.load(a.config, **opts)
    from .manager import BotManager
    stop = threading.Event()
    if not a.mock:
        return BotManager(s).run(stop)
    from .mock_host import MockRoom
    say = lambda text: print(time.strftime("%H:%M:%S ") + "host " + text, flush=True)  # noqa: E731
    with MockRoom(a.mock_port, 20000, host_name=(s.human_names or ["host"])[0], auto_match=a.mock_match,
                  log=say) as room:
        rc = BotManager(s).run(stop)
        for row in room.host.report():
            print(row)
    return rc


if __name__ == "__main__":
    sys.exit(main())

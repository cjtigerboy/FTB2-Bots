"""Lobby settings for the bot manager.

Defaults live here; a JSON file (manager.json next to this file, or --config)
and the command line override them. Every path is relative to the package.
"""

import json
from dataclasses import dataclass, field, asdict, fields
from pathlib import Path
from typing import List, Optional

HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = HERE / "manager.json"
MAX_PLAYERS = 16             # FTB2 ad hoc maximum (host menu: 2..16)


@dataclass
class LobbySettings:
    # how many bots
    bots: Optional[int] = None          # exact bot count; None = use fill_to
    fill_to: int = 16                   # fill the room to this many players (humans included)
    team_size: Optional[int] = None     # cap per side (humans included); None = fill_to // 2
    seals: Optional[int] = None         # exact bot count on SEALs (overrides the above with mercs)
    mercs: Optional[int] = None         # exact bot count on Mercenaries
    # the humans already in the room
    humans: int = 1
    human_team: str = "seal"            # side of the host until the bots see the real one
    human_names: List[str] = field(default_factory=list)
    # how they arrive
    stagger: float = 7.0                # mean seconds between arrivals (0 = all at once)
    first_delay: float = 3.0            # seconds before the first bot shows up
    friend_chance: float = 0.2          # chance the next bot arrives right behind the last one
    ready_min: float = 5.0              # each bot readies a random time after entering the lobby
    ready_max: float = 25.0
    join_timeout: float = 40.0          # give up on a bot the host has not accepted by then
    # match
    respawn_seconds: float = 0.0        # 0 = wait for the round reset (Respawn Style Off)
    # lobby_cap: most bots allowed to sit in a Game Lobby before the match runs (0 = no cap). It
    # was 1 while a lobby start with 2+ bots crashed the host (soldier ids collided; fixed in the
    # library by FTB041 and verified with 2 and 15 bots on the rig), and stays as a switch.
    lobby_cap: int = 0
    hold_last_seat: bool = True         # in a lobby stop one short of a full room: 16 players start the
                                        # match by themselves, and pressing START is the host's call
    follow_room: bool = True            # read map, mode and rules from the host's game record
    room_wait: float = 20.0             # seconds a joining bot waits for a host and its game
    room_settle: float = 3.0            # seconds the first bot waits after it first sees the room before it joins
    respawn_default: float = 10.0       # seconds dead before respawning when the room has respawn on
    free_slots: int = 0                 # seats in the room the bots leave open for other people
    share_in_process: bool = False      # fallback: hand team/life/Hits between our bots in this process
    late_join_waits: bool = True        # a bot joining mid-round spawns at the next round
    map_id: str = "poppy-field"
    mode: str = "DEMOLITION"
    difficulty: float = 0.45
    # network (loopback only)
    server_host: str = "127.0.0.1"
    server_port: int = 27312
    port_offset: int = 10000
    subnet: str = "127.0.2"             # bots are fake PSPs at <subnet>.<n>, n from first_index up
    first_index: int = 1
    conn: str = "random"                # "random" per bot, or "captured" (one real client's values)
    # run
    seconds: float = 0.0                # 0 = until stopped
    seed: Optional[int] = None
    tick: float = 0.02                  # seconds between passes over the bots (brains think at 10 Hz anyway)
    fast: bool = True                   # share line of sight answers, parsed broadcasts and log flushes
    wire_log: bool = True               # every datagram to logs/<run>/bot-XX.jsonl
    bot_log: str = ""                   # "" = follow wire_log; "full", "notes" (the bot's own notes only),
                                        # "notes+raw" (all notes in bot-NN.notes.jsonl + the capped raw log), "off"
    pos_log: bool = False               # once a second a "pos ..." note per bot (position, brain state, goal)
    bot_log_mb: float = 0.0             # cap per bot log file in MB (0 = none); one older file is kept
    log_dir: str = "logs"               # relative to this folder

    def bot_count(self):
        """Total bots wanted, before the room limit."""
        if self.seals is not None or self.mercs is not None:
            return (self.seals or 0) + (self.mercs or 0)
        if self.bots is not None:
            return self.bots
        return max(0, self.fill_to - self.free_slots - self.humans)

    def check(self):
        if self.humans < 0 or self.humans > MAX_PLAYERS:
            raise ValueError("humans must be 0..16")
        if not 2 <= self.fill_to <= MAX_PLAYERS:
            raise ValueError("fill_to must be 2..16")
        if self.human_team not in ("seal", "terr", "merc"):
            raise ValueError("human_team must be seal or merc")
        if self.human_team == "merc":
            self.human_team = "terr"
        if self.ready_max < self.ready_min:
            self.ready_max = self.ready_min
        if not 1 <= self.first_index <= 254 - 15:
            raise ValueError("first_index must leave room for 15 bots under 255")
        parts = self.subnet.split(".")
        if len(parts) != 3 or parts[0] != "127" or self.subnet == "127.0.0":
            raise ValueError("subnet must be 127.x.y and not 127.0.0 (PPSSPP's own instances)")
        if self.conn not in ("random", "captured"):
            raise ValueError("conn must be random or captured")
        return self

    def log_root(self):
        p = Path(self.log_dir)
        return p if p.is_absolute() else HERE / p

    def to_dict(self):
        return asdict(self)


def load(path=None, **overrides):
    """Defaults, then the JSON file (if any), then keyword overrides that are not None."""
    s = LobbySettings()
    path = Path(path) if path else DEFAULT_CONFIG
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        names = {f.name for f in fields(LobbySettings)}
        for k, v in data.items():
            if k in names:
                setattr(s, k, v)
    for k, v in overrides.items():
        if v is not None:
            setattr(s, k, v)
    return s.check()

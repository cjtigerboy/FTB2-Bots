# Bot manager

One process that fills a human-hosted FTB2 ad hoc room with bots, so the room feels like people trickling in on a 2013 evening. Code in `work\bots\manager`. It uses `HuntBot` (`work\bots\net\runner\bot_runner.py`) as a library.

## Run it

From `work\bots` (Python 3.11+):

| Command | What happens |
|---|---|
| `python -m manager` | fill the room to 16 players (15 bots with one human host), 8v8 |
| `python -m manager --fill-to 8` | 4v4 with the host |
| `python -m manager --bots 5` | exactly five bots, on the smaller side each time |
| `python -m manager --seals 3 --mercs 4` | exact bots per side |
| `python -m manager --team-size 4` | at most 4 per side, humans counted |
| `python -m manager --respawn 8` | timed respawn 8 s after death (for Respawn Style on); default waits for the round reset |
| `python -m manager --spawn-mid-round` | bots that join during a round spawn at once (default: they wait for the next round) |
| `python -m manager --mock --bots 15` | test run against a mock host on test ports (no game) |
| `python -m manager.bench` | CPU / memory / smoothness at 1, 4, 8, 12, 15 bots (mock host, test ports) |
| `python -m unittest discover -s manager/tests -t .` | tests (18; one runs 3 bots against the mock host) |

Other options: `--human-team merc`, `--human-name NAME` (kept out of the bot names), `--stagger SECONDS` (mean gap between arrivals, 0 = all at once), `--ready-min/--ready-max`, `--map`, `--difficulty`, `--first-index`, `--seconds`, `--seed`, `--no-wire-log`, `--config file.json`. All of them can also live in `work\bots\manager\manager.json` (same names as in settings.py).

Change the bot count while it runs: write a number into a file named `set-bots` in the run's log folder (for example 15). More bots arrive one by one as usual; a lower number makes the newest bots leave.

Stop: Ctrl+C, or create a file named `stop` in the run's log folder. Every bot then leaves (HuntBot.leave: deletes its objects, sends ClientLeaves, waits up to 1 s for acks), closes its sockets and logs out of the ad hoc server.

Logs: `work\bots\manager\logs\run-<time>\` (git ignored): `settings.json`, `status.json` (every 10 s: players per side, each bot's state, client index, object block, CPU and memory samples), and `bot-NN.jsonl` per bot (every datagram; read with `python -m ftb2proto.timeline` from work\bots\net).

## What it does

| Part | File | Behaviour |
|---|---|---|
| Settings | settings.py | defaults, JSON file, command line; checks (2..16 players, loopback server only) |
| Sides | roster.py | each arriving bot takes the side with fewer players (humans counted), ties at random; per-side cap; exact counts; never past 16; a seat that fails opens again |
| Arrivals | arrivals.py | first bot 1.5-4.5 s after start, then lognormal gaps around 7 s (1.5 s to 28 s), 20 % chance a "friend" follows 0.8-3 s behind |
| Ready up | arrivals.py | each bot presses START 5-25 s after entering the lobby; rushers and tryhards early, newbies, snipers and campers late; a bot still in the lobby when the match starts plays anyway |
| Identity | manager.py | names from the brain's 2013 name generator (unique in the room, human names reserved), skill spread from `lobby_levels`, persona, look and loadout from `make_bot` for the bot's side |
| Addresses | manager.py | every bot start gets a fresh fake PSP address 127.0.2.x (`subnet`, from `first_index` up) and a fresh random PPSSPP-style MAC; an address is never reused in a run and not for 10 minutes after a run ends (logs\addresses.json), because the host ignores a quick rejoin from the same address and keeps a ghost entry (FTB020); an address already in use is skipped |
| Connection values | bot.py | each bot its own join conn id and 10-bit reliable / broadcast values, unique, never 0x1C3 or any captured value |
| Client index | bot.py | u32 at offset 24 of our MAC's record in the host's peer table (confirmed live: 15 bots got 1..15); the object block comes from AcceptClient and is not 100 x index (live: 100, 200, 400, 203, 406, 206, 412, ...) |
| Host | manager.py | the group member that is not one of our bots, PPSSPP instances (127.0.0.N) first (`peers()[0]` could be another bot) |
| The room | manager.py | Persona objects the bots see that are not ours are the people in the room; their sides re-balance the next arrivals |
| One loop | manager.py | one thread runs every bot's network and brain every 10 ms; the ad hoc login of an arriving bot runs in a short helper thread; map, nav and catalog loaded once and shared |
| Late joiners | bot.py | a bot accepted while a round is being played (GameState phase 3) waits and spawns at the next round (new round clock, play resuming after a round end, or a new bomb object), as a real late joiner does with Respawn Style off; it spawns anyway after 7 minutes; `--spawn-mid-round` turns the wait off |
| Bots among themselves | manager.py | since FTB033 the bots keep their own reliable link to every other client (the host does not relay one client's reliable traffic to the others). The manager's in-process hand-over of team, life and Hits is kept only as a fallback (`--share`), off by default: with both on, Hits would count twice |
| Safety | manager.py | stops adding bots under 1 GB free RAM; gives up on a bot the host has not accepted in 40 s; stops after 3 failed joins |
| Mock host | mock_host.py | fake ad hoc server + fake FTB2 host on test ports (27412, port offset 20000) replaying the captured host messages (data\mock-host.json from tools\extract_mock_host.py): peer table, ClientConnect, Game Signal, AcceptClient (100, 200, ...), objects, match start, round reset, Hits |

## Sharing inside the fleet (fastpath.py)

On by default (`--no-fast` turns it off); nothing on the wire changes:

- line of sight: one answer per pair of places (endpoints rounded to 0.5 m, 0.25 m in height) kept 0.35 s for the whole fleet; A looking at B and B looking at A is one test;
- parsing: a broadcast datagram is parsed once and handed to every bot that receives it;
- wire logs are flushed once a second.

Mock host, 15 bots in a match, same seed: 32.8 % -> 23.5 % of one core; loop pass p95 12.5 -> 4.3 ms; worst pass 150 -> 26 ms; working set 32 -> 39 MB.

## Self-play statistics

Every run folder gets `stats.json` (stats.py), rewritten every 30 s:

- `totals`: kills, deaths, shots, hits, accuracy, kills per minute, average time to kill, share of alive time stuck and bunched, K/D spread.
- `per_bot`: name, team, persona, skill, weapon, kills, deaths, K/D, shots, hits, accuracy, head share, hits by range band (0-10, 10-20, 20-40, 40-80, 80+ m), time to kill, seconds alive / stuck / bunched.
- `cells`: per 2 m cell `"cx,cy": [visits, stuck seconds, bunched seconds, deaths]`, in brain coordinates (x = game x / 10, y = game z / 10; cell index = floor(metres / 2)).

Definitions: stuck = the stick is pushed but the bot moved under 0.6 m in 3 s; bunched = 3 or more teammates within 6 m (about one frag grenade); time to kill = first hit on a victim to the kill credit.

## Self-hosted test rig (dev and test only)

**How the rig runs now (since 2026-11-16 14:35 Pacific).** One command from work\bots keeps it going until `stop-rig`:

`..\tools\venv\Scripts\python.exe -m manager.rig --bots 15 --own-server -- --ready-min 5 --ready-max 12 --tick 0.033`

| Step of a cycle | What happens |
|---|---|
| tests | once per new commit: the manager's own tests (mock host, three bots, about 36 s, no PPSSPP). "pretest: passed on <commit>" in logs\rig.log. A failing commit gets no live run and a line in logs\rig-runs.jsonl; the next commit is tested again |
| memory | a host instance starts only after free memory stayed at 2.0 GB or more for 60 s. The instance takes about 0.5 GB and its launcher closes it under 1.0 GB |
| room | the next room of logs\room-rotation.json: Silent Canyon Demolition, Market Day Demolition, Bad Habit Suppression, Getaway Demolition, then a two-map playlist (Silent Canyon then Bad Habit). All with 3 rounds and a short round time. The rotation moves on after every run of 5 minutes or more |
| run | host walks to its Game Lobby, 15 bots join, START, 10 minutes of match (`--quick`: 5). A host lost in mid-run ends the run there; it still counts from 5 minutes |
| record | one line in logs\rig-runs.jsonl: run folder, commit, room as read back, minutes, cut or full and why |
| gap | 60 s with no fleet, so code can land on master. While the file logs\hold exists nothing starts; the landing script creates it and removes it. The instance stays up over the gap when the next run plays the same room |

Stop for play: the player's launcher refuses to start while the rig holds port 27312, so the rig is stopped (`stop-rig`, about 15 s) before every play session and started again after it.

For unattended self-play the manager can run its own host: a hidden PPSSPP test copy (work\tools\ppsspp-2, instance-2.ini: offline DNS lock, sound off, software renderer, debugger on 45002) driven through the network thread's rig tools. It never touches the user's own PPSSPP and is not part of the shipped product.

| Command (from work\bots) | What happens |
|---|---|
| `python -m manager.rig --bots 15 -- <manager options>` | the whole rig, unattended: host up, fleet up, START pressed when the host sits in the Game Lobby, audit watchers (feed_watch, state_watch) beside every fleet run, host restarted if the game halts, fleet restarted on request |
| `python -m manager.rig_host up / start / status / down` | the host alone: walk to the Game Lobby, press START, read the screen, close |
| file `swap` in manager\logs | rolling swap to the code then on disk: the running fleet shrinks to two anchor bots at the round break, the new fleet joins around them, the anchors leave, the new fleet fills up; the room is never empty |
| file `restart` in manager\logs | the fleet leaves at the next round break (8 minutes at most) and comes back on the code then on disk (exit code 3) |
| file `stop-rig` in manager\logs | fleet leaves, host closes |
| `python tools\host_postures.py` | the host soldier stands, walks and changes stance with timestamps (logs\host-postures.jsonl) |

More rig controls:

| Control | Effect |
|---|---|
| `--cycle-minutes 10 --gap 180 --until 11:50` | runs cycle by themselves: 10 minutes of match (the default since 2026-11-16; `--quick` = 5 minutes for a quick check, `--runs N` stops the rig after N full runs, `--cycle-minutes 0` = one run until stop-rig) from the first START, then fleet and host close, 3 minutes pause, a new host and fleet on the tree as it is; the rig stops at the given time and closes the host. Run ends and next starts are written to logs\rig-state.json |
| memory | an instance starts only after free memory has stayed at 2.0 GB or more for 60 s (it takes about 0.5 GB and its launcher closes it under 1.0 GB); a host lost in mid-run ends that run and the rig waits again |
| logs\room-rotation.json | `{"rooms": [{"name": "...", "maps": [...]}, ...]}`: each new instance hosts the next room (same recipe as room.json; no maps = the default room); the rotation moves on after every run of 5 minutes or more (position in logs\room-rotation.pos) |
| logs\rig-runs.jsonl | one line per run that reached a match: run folder, commit, room as read back, minutes of match, cut or full and why, whether it counts (5 minutes or more) |
| `--own-server` | the rig serves the ad hoc lobby itself on 127.0.0.1:27312 (the packaged product's setup) |
| logs\room.json | room recipe read before every host walk: `{"maps": [{"map": 1, "mode": 4, "rounds": -4, "minutes": -2}, {"map": 0}]}`. map = position in the game's map list (0 Silent Canyon, 1 Bad Habit ...), the other keys = presses right (+) or left (-) on that rule row. Measured: mode +4 = Suppression, rounds -4 = 3 rounds, minutes -2 = 4 minutes; two entries = a two-map rotation. No file = Silent Canyon Demolition, 11 rounds, 6 minutes |
| priority | everything the rig starts runs at below-normal priority, spread over all cores (`--cores N` pins it, `--normal-priority` turns it off) |

During a match the rig reads nothing from the host's debugger: the room's phase comes from the bots (the host's GameState, in the fleet's status.json), and START in the lobby between two matches is a plain button press. Screenshots are used for the menu walk before a run and to notice a host that fell back to the menus.

Fleet rules added for full rooms and long sessions (manager.py):

- Seat held open: when a match ends and the Game Lobby comes back with a full room (host + 15), the bot on the last seat leaves at once (a full room starts the next match by itself before the host can change map or mode); the same player (same identity) rejoins after the next START.
- One bot's exceptions are logged to errors.log; a bot is dropped only when it raises on every pass for 15 s.
- When a bot loads another map by itself (rotation), the fleet's shared line of sight cache starts over.

How the host walk works (rig_host.py): VRAM screenshots are classified (title, profile keyboard, dialog, Main Lobby, Ad Hoc Lobby, Game Lobby; data\screens.json holds the header signatures) and each screen gets its one action. Dialogs are answered OK, or NO when there is a choice (never retry a load, never overwrite the test copy's save). The Main Lobby step is the rig's guarded adhoc() (cursor checked twice before the confirm), so the walk cannot enter INFRASTRUCTURE. State: logs\rig-state.json; events: logs\rig.log.

Fleet behaviour added for unattended runs (manager.py, bot.py):

- Scout: until the host has accepted one bot, only one bot tries at a time, with slow retries; a host that is not there yet does not use up the failure limit.
- Host gone: when the ad hoc server drops every bot, or no clock reply has come from the host for 20 s, the run ends with exit code 4 so the rig can check the host.
- One bot's exception no longer stops the fleet: it is written to errors.log in the run folder; a bot with 20 errors is dropped and its seat opens again.
- Lobby cap (`lobby_cap`, default 1; `--lobby-cap 0` turns it off): at most that many bots wait in a Game Lobby; the rest join once the match runs. Reason: early builds halted the game when starting from the lobby with 15 bots (lobby object blocks overlapped). Fixed by announcing distinct 100-id blocks (`FTB041`), and the cap remains the default so the host stays responsive in the lobby.
- Late joiners: a bot accepted within 30 s of a round start still spawns (round clock from GameState field 1 against the host clock from the Clock replies); later ones wait for the next round.
- A full room (16 players) starts the match by itself; with fewer, the host has to press START, and the game refuses with the host alone ("At least two players are required").

## Results

Live match test hosting Silent Canyon Demolition (16 threads, 15 GB RAM), 2026-11-16:

- 3 bots (1 SEAL, 2 Mercs): all accepted and spawned in the running match. Finding: the host does not relay one client's reliable traffic, so the bots saw each other move but had no team or life for each other and never landed a hit. Fixed first by an in-process hand-over in the manager, then properly by the library's peer links (`FTB033`).
- 7 bots (4v4): joined over 30 s, fought each other and the host, died, and all 7 respawned on the round reset.
- 15 bots (8v8, a full 16 player room): raised from 7 to 15 while running through `set-bots`; every bot accepted, client indexes 1..15.
- Cost of the manager process with 15 bots live (wire logs on, peer links on): 23-45 % of one core (1.4-2.8 % of the machine), 31 MB working set, loop pass p95 4-8 ms, rare single passes of 30-60 ms. With 7 bots: 7-12 % of one core, 29 MB. PPSSPP itself: about 24 % of one core, 110 MB. Free RAM stayed between 2.6 and 4.2 GB.
- No failed joins, no errors in the fleet logs (logs\live-1.log to live-4.log, run-20261116-04*).

Self-hosted rig, hidden test host, 2026-11-16 04:34-05:20:

- Lobby start with 15 bots on the pre-FTB041 library: the game halted at match start (see lobby cap above). After FTB041: lobby start with 2 bots passed (05:03), with 15 bots passed (05:06, blocks 100..1500, match auto-started when the room filled).
- Fleet restart at a round break through the `restart` file: worked (asked 05:08:00, left 05:09:11, back and playing by 05:10).
- Pace finding for tuning: in about 6 minutes of 15-bot play there were only 6 kills and no round end; rounds run the full 6 minutes.

Rig, 2026-11-16 06:25-09:23 (15-minute runs, low priority, own ad hoc server):

- Seven full 15-minute runs with 15 bots, zero drops and no host halt in any; fleet 12-16 % of one core, 41-45 MB; bunching fell from 24-35 % to 2-6 % with the library's anti-bunching.
- Second game after the lobby (3-round room): match 1 ended, lobby, START, match 2 with all bots, twice (08:03 and 08:55); the held seat was vacated and retaken by the same identity both times.
- Another map and mode with a rotation (09:07, Bad Habit Suppression then Silent Canyon Suppression): the fleet loaded the right nav from the room record and played (accuracy 0.07-0.10, lower than on Silent Canyon); at the map switch six bots raised a nav exception on every tick (teammate positions from the old map) and were replaced by fresh joins on the new map; reported, library fix pending.
- One run lost the host's debugger at match start (08:29, both watchers and the rig's screen reads); the game itself ran on. Since then the rig does not read the debugger during a match.

Mock host (no game), same PC:

- 15 bots, all at once: all joined and spawned, 8v8; 17-18 unreliable soldier updates per bot per second at the host; 11-17 % of one core and 30 MB before peer links.
- Bench per bot count (`python -m manager.bench`): not run yet; the live numbers above cover 3, 7 and 15.

## Open points

- No real leave has been captured; the leave is best effort.
- How a second human client opens peer links is not captured; today the only human is the host.
- A late joiner's wait is decided from the GameState phase alone; a bot arriving in the first seconds of a round also waits.
- Bots join the room's first host; one room per manager.

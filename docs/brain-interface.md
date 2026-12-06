# Brain interface

The bot brain: who each bot is (name, look, kit, play style, skill) and what it does each tick. Code lives in `work\bots\brain`. Standard library only, relative paths only, nothing in it knows about packets.

- Input each tick: a `Snapshot` (what this bot's client knows).
- Output each tick: an `Intent` (what the bot's body should do).
- Map questions go through `MapQuery`, answered by the nav side's `BrainMap`.

All types are in `work\bots\brain\interface.py`. That file is the contract; this page explains it.

## Quick start

```python
import random, sys
sys.path.insert(0, r"work\bots")            # the folder that holds the brain package
from brain.identity import make_lobby
from brain.worldmap import load_map
from brain.interface import Snapshot, SelfState, PlayerView, MatchState, GameMode

world = load_map("DAM_MP", "DEMOLITION")     # nav data, metres, z up
bots = make_lobby(random.Random(), seals=7, mercs=8, map_name="DAM_MP", mode="DEMOLITION",
                  difficulty=0.45, taken_names=["Player1"])
for bot in bots:
    bot.name            # "xXxSNIPERxXx"
    bot.appearance      # character type + head / torso / pants
    bot.loadout         # primary, attachments, secondary, equipment (game internal names)
    brain = bot.make_brain(world)
    # every tick (10 to 30 times a second, steady):
    intent = brain.tick(snapshot_for_this_bot)
```

Run a match with no game at all:

```
cd work\bots
python -m brain.sim --mode DEMOLITION --seals 6 --mercs 6 --seconds 240 --feed
python -m unittest discover -s brain\tests -t .
```

## Conventions

| Thing | Brain uses | Notes |
|---|---|---|
| distance | metres | game world units are 10 per metre |
| axes | x east, y north, z up | nav adapter maps brain.x = game.x/10, brain.y = game.z/10, brain.z = game.y/10 |
| yaw | radians, 0 = +x, counter-clockwise, (-pi, pi] | adapter converts to the game's heading |
| pitch | radians, 0 level, + up | |
| time | seconds, one steady clock per match | |
| teams | `Team.SEAL` = "seal", `Team.MERC` = "terr", `Team.NONE` for free for all | "terr" is the game's own key for the Mercenary side |

## Snapshot (net side fills this)

| Field | Meaning |
|---|---|
| `time` | match clock, seconds |
| `me: SelfState` | `player_id, team, alive, pos, vel, yaw, pitch, stance, health 0..1, current_slot, weapons{Slot: WeaponState}, reloading, carrying` |
| `players: [PlayerView]` | everyone else: `player_id, team, alive, pos, vel, yaw, stance, firing, name, visible` |
| `match: MatchState` | `mode, phase (warmup/live/over), time_left, respawn, objectives, scores, winner` |
| `events: [Event]` | new since last tick: `shot_heard, damage_taken, killed, kill, teammate_down, spawned, objective` |

- `PlayerView.visible`: True/False if the adapter already knows; `None` lets the brain ask `MapQuery.line_of_sight` itself. Send every player the client knows about. The brain decides what the bot has actually noticed (field of view, distance, reaction delay), so there is no need to filter.
- `WeaponState`: `slot, item (catalog internal name), ammo_in_mag, ammo_reserve, mag_size, attachments`. For grenades and launchers in equipment slots, `ammo_in_mag` is the count left.
- `Event.pos` for `shot_heard` is where the sound came from, for `damage_taken` the shooter's position if known. `killed.info` may carry the weapon name.
- If the game does not report something (for example reserve ammo), send a sensible constant; nothing breaks.

### Objectives

Game modes are mapped onto a few generic kinds (`ObjectiveKind`). `owner` is the team that holds or defends it, `for_team` the team meant to act on it.

| Mode (game_type) | Objectives to send |
|---|---|
| SUPPRESSION, FREEFORALL | none |
| DEMOLITION | bomb = `PICKUP`; enemy base = `DELIVER` (for the attackers); planted bomb = `DISARM` (for the defenders); own base = `DEFEND` |
| EXTRACTION | hostages = `HOSTAGE` (for SEALs) and `DEFEND` (for Mercenaries); safe zone = `EXTRACT` |
| CAPTURETHEFLAG (intel) | enemy intel = `PICKUP`; own base = `DELIVER` |
| CONTROL | each point = `CONTROL_POINT` with its current owner |
| TARGET | target = `PICKUP`; where it goes = `DELIVER` |
| FREEZETAG | frozen teammates = `REVIVE` |

Set `me.carrying` to the objective id while the bot holds the bomb / intel / target, and `Objective.carrier` to the holder's player id. Positions for these come from the nav data (`nav.points(mode)`).

## Intent (net side sends this)

| Field | Meaning |
|---|---|
| `move` | world-space ground direction, length 0..1 = share of top speed for the stance |
| `yaw`, `pitch` | where the bot faces this tick (absolute). Already smoothed and rate limited; send as is |
| `stance` | stand / crouch / prone |
| `fire` | trigger held this tick (semi-auto weapons get single-tick taps) |
| `alt_fire` | underbarrel launcher trigger |
| `aim` | scoped / zoomed |
| `lock_target` | player id the bot is locked on to, or None |
| `reload` | start a reload |
| `switch_to` | `Slot` to change to (primary, secondary, equip1..3), or None |
| `interact` | action button held: plant, defuse, pick up, capture, revive |
| `taunt` | press the in-game taunt |
| `chat`, `chat_team` | one finished line of typed chat, and whether it is team only |
| `state`, `note` | for logs only: behaviour state and what it is doing |

Grenades: the bot sets `switch_to` to the equipment slot, then `fire` once, then switches back.

## MapQuery

`line_of_sight(a, b)`, `find_path(start, goal)`, `nearest_walkable(p)`, `random_point(rng, near, radius)`, `spawn_points(team)`, `points_of_interest()`. Points are `Vec3` in brain units. `brain.worldmap.load_map(map, mode)` returns the nav side's `BrainMap`; `brain.worldmap.OpenField` and `brain.sim.gridmap.GridMap` are stand-ins for tests.

## Who a bot is

`make_lobby(rng, seals, mercs, map_name, mode, difficulty, taken_names, rules)` returns one `BotIdentity` per bot: `name, team, persona, skill, appearance, loadout`, and `make_brain(map)`.

### Names (`names.py`)

House style is the 2013 lobby: `xXxSNIPERxXx`, `[KoS]Reaper13`, `SilentKilla`, `tylerrr12`, `PR1M3BL4Z3`, `Sgt_Frag`, `-=Ghost=-`, `iSnipeNoobs`. Wrapped names are the most common single style (about a third); the rest mix clan tags, leetspeak, lazy caps, misspellings, birth years and SOCOM words. A few bots in each lobby share a clan tag. Unique per lobby, 16 characters or fewer by default (`max_name_len`), built only from word lists in the file, never "bot". Pass the human's name in `taken_names`. `NameGenerator(plain=True)` restricts to letters, digits, `_` and `-` if the game's name field turns out to be stricter.

### Looks (`appearance.py`)

`Appearance(character_type, head, torso, pants)`. Character types are the game's four per side (`seal_normal_mp`, `seal_heavy_mp`, `seal_female_mp`, `seal_ghillie_mp`, `terr_light_mp`, `terr_normal_mp`, `terr_casual_mp`, `terr_female_mp`). Head, torso and pants are texture names from the multiplayer mission files. Female types get female heads, ghillie types get the ghillie set, most bots wear a matching torso and pants.

### Loadouts (`loadout.py`)

`Loadout(primary, primary_attachments[2], secondary, secondary_attachment, equipment[3])`, all game internal names (`M4A1`, `m203_frag_attachment`, `EMPTY_EQUIP`). Picked from the armory list of the bot's team for that map and mode, weighted by persona. `LoadoutRules.banned_classes` applies room weapon restrictions. `loadout.validate()` returns the problems with any loadout (empty list = fine).

### Where the lists come from

Run `python scripts/extract_game_data.py --iso <path-to-UCUS-98645.iso>` (which calls `work/bots/brain/tools/extract_game_data.py`) to build `work/bots/brain/data/game_catalog.json` from your own ISO:

- `PSP_GAME\USRDIR\RUN\<map>\<mode>.ZDB`, `mission.rdr`: `game_type`, `mission_armory` (`seal_weapons`, `terr_weapons`), `mission_chartypes`, character textures, `mp_settings` scoring. 12 maps, 8 modes each.
- `STATES.ZDB`: every on-screen item name is checked against the game's text (all 59 found).
- `tools\item_meta.py` holds what the files do not give in readable form: on-screen name, class, slot, rough range.

Armories are the same on every map and mode except that Mercenaries get the `MAG7` (SG-7) only on some.

### Not yet confirmed (needs a real loadout or join packet)

- Which weapons sit in the secondary slot. Current reading: `9MM_SUB`, `MP7`, `SKORPION`, `MAG7`, both crossbows. Marked `slot_checked: false` in the catalog.
- Which attachments each weapon accepts. The game keeps this in a hashed binary table (`WEAP` in GLOBAL.ZDB). Until it is decoded the picker is deliberately tight: optics and suppressors by weapon class, underbarrel launchers only on the rifles they are named for.
- Number of primary attachment slots (2 assumed) and whether equipment may repeat (assumed not).
- How head / torso / pants are chosen on the wire (index or name) and which textures each team's menu really offers. Team split is read from texture names.
- Name length and allowed characters.

## How a bot plays

### Personas (`personas.py`)

`rusher`, `sniper`, `sneaker`, `noobtuber`, `camper`, `objective`, `support`, `flanker`, `newbie`, `tryhard`. Each sets aggression, patience, objective focus, strafing, crouch and prone habits, preferred range, grenade and launcher use, and kit weights. `LOBBY_MIX` sets how common each is.

### Skill (`difficulty.py`)

One 0..1 level per bot (`recruit` 0.15, `regular` 0.40, `veteran` 0.68, `elite` 0.90) becomes reaction time (median 0.62 s down to 0.21 s, log-normal so some are slow), aim wobble, flick error, turn speed, field of view, hearing range, memory, trigger and burst discipline, mistake rate and hesitation. Every bot gets its own small offsets. `lobby_levels()` gives a room mostly average players, about one in eight a shark and one in six brand new.

### What makes it look human

- View never snaps: turn rate builds, tops out at 150 to 300 deg/s and eases off. First shots after a swing land off and settle. Aim wobbles more when either side moves or the bot is hit.
- It only reacts to enemies inside its field of view, in range, in sight, after its reaction delay. Prone and crouched players are harder to spot.
- Gunfire, being shot and teammates dying give it a rough place to check, not a target.
- Movement is smoothed, waypoints are nudged off the exact line, it glances around while moving, sidesteps and replans when stuck.
- It hesitates after changing its mind, squeezes an empty gun for a beat before reloading (worse players longer), sprays at where a target went, bursts or holds the trigger depending on skill.
- It only types chat while dead or between rounds, the way people did on a PSP.

### States (`states\`)

| State | Does | Leaves when |
|---|---|---|
| `respawn` | dead; then a short beat finding its bearings; idles before the round | alive and the round is live |
| `hunt` | roams: enemy spawn, overlooks, recent fights, teammates, flank routes | sees an enemy, hears something, objective calls, reaches a post |
| `hold` | sits on a spot watching an arc (campers and snipers for a long time) | enemy seen, shot at, time is up |
| `investigate` | goes to a noise or a last known position, looks around | enemy seen, nothing there |
| `engage` | aims, fires in bursts or taps, strafes or holds, manages range, reloads, swaps guns, backs off when hurt, uses launcher and grenades | target down or lost |
| `objective` | grab, carry, plant, defuse, capture, escort, guard | no job left, enemy too close to ignore |

## Chat

What the game has, from its own text and code strings: typed text chat in the briefing room and lobby (`Text Chat {R1}`, `/w` whisper, `SendChatText`, `MPChatText_`), headset voice chat (`{L1} Voice Chat`), and an in-game taunt (`TAUNT`, `RANDOM TAUNT`). The chat code path goes through the online lobby service (`SendMediusChat`), so whether typed chat is carried between players in an ad hoc game is not known; the net side needs to check with a capture.

The brain produces chat anyway (`chat.py`): greetings, round start calls, kill and death reactions (it knows a launcher death from a sniper death), streaks, "gg" at the end. Lower case, short, typos, 48 characters at most. Most bots barely type; a few talk a lot. `Intent.chat` carries a line when one is ready and `Intent.taunt` asks for the in-game taunt after some kills. If the game cannot carry them, drop the fields.

## Simulator (`sim\`)

`python -m brain.sim` runs bots against each other on small tile maps with guns, reloads, grenades, launchers, respawns, and Suppression, Free For All, Demolition and Control style play. It is a sandbox with the same inputs and outputs as the real adapter, not FTB2's rules. Same seed, same match. It prints the lobby, kill feed, chat, scoreboard and time spent in each state.

## Files

| Path | What |
|---|---|
| `interface.py` | Snapshot, Intent, MapQuery and friends |
| `brain.py` | `BotBrain.tick` |
| `perception.py`, `aim.py`, `navigation.py` | noticing, view control, path following |
| `states\*.py`, `objectives.py` | behaviour states and the objective planner |
| `personas.py`, `difficulty.py` | play style and skill |
| `names.py`, `appearance.py`, `loadout.py`, `identity.py`, `chat.py` | who the bot is and what it types |
| `catalog.py`, `data\game_catalog.json` | the game's option lists |
| `worldmap.py` | loads the nav side's map |
| `tools\` | game data extractor (dev only, not shipped) |
| `sim\`, `tests\` | headless simulator and 31 tests |

## Inputs the brain now relies on (FTB061, network/audit thread)

- MatchState.time_left: seconds left in the round (the runner counts down GameState field 0 from the round start). Under 120 s the brain is in "late round" (BotBrain.late_round): no camping, no sneaking, hunting favours pushes and recent fights.
- Events from the runner: SHOT_HEARD (another soldier's shot counter stepped; his position), TEAMMATE_DOWN (a teammate's net life went 1 -> 2/3), KILL (our credited kill), DAMAGE_TAKEN (as before). PlayerView.firing is true for 0.6 s after a shot.
- Engage: 6-8 s without being hit while a target is up makes the bot push or move to a new angle; beyond 20 m strafing is cut to 0.3.
- Hold: at most 30-45 s per spot.


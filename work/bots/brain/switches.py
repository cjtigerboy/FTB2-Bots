"""On/off switches for the changes that reach Clayton's package with unit tests only.

Each batch's changes sit behind a named switch here, so one that misbehaves can be turned off in
the package without a rebuild: put a switches.json next to the bots folder (work\\bots or the
package's app\\bots) or point FTB2_SWITCHES at one, e.g. {"wall_slide": false}. Unknown names
are ignored; a missing or broken file leaves the defaults.
"""
import json
import os

BATCH = "C4"          # written to every bot's log at start, to tie feedback to a batch

DEFAULTS = {
    # batch A
    "range_gate": True,          # no rounds past 0.85 x the weapon's max range (weapons.json)
    "long_taps": True,           # 2-4 round taps past 30 m for automatic weapons
    "decks": True,               # walk under decks (a cell that only has floor on another level)
    "wall_slide": True,          # a blocked step slides along the wall
    "stuck_recovery": True,      # back off and, the second time, a new destination
    "wall_clearance": True,      # picked points keep 2 m from walls
    "base_cap": True,            # at most 2 bots hold their own base
    "short_holds": True,         # holds 10-20 s (campers and snipers 30-45 s)
    "crouch_campers_only": True,  # outside fights only campers and snipers crouch
    "keep_destination": True,    # a lost path is planned again, not a new destination
    "stall_limit": True,
    # FTB122
    "wall_rules": True,          # no Hits, fire or live aim through the collision mesh
    "dark_sight": True,          # FTB433: on Thin Ice and Frosty's Revenge bots spot you later and from closer, more so when you keep still or low far off
    "dead_forget": True,         # FTB456: a dead bot learns nothing while dead and comes back knowing only what it saw itself
    "staggered_start": True,     # FTB516: players leave spawn at different times (a rusher still goes at once)
    "opening_spread": True,      # FTB517: teammates call their opening spots; no two head for the same one
    "mate_spacing": True,        # FTB518: the same, lighter, for the rest of the life
    "round_variety": True,       # FTB519: a bot avoids the opening it took last life
    "home_areas": True,          # FTB520: each player leans to a favourite part of each map
    "home_spots": True,          # FTB540: the favourite part is drawn from lane stops and map spots outside the bases, not the bomb and tents
    "veteran_all": True,         # FTB522: every bot plays at one standard level, Veteran (no skill tiers)
    "bot_lock_on": True,         # FTB523: bots aim with the player's R lock-on: aim held on the chest, only the gun's own spread
    "close_moves": True,         # FTB524: inside 50 m bots keep strafing in a fight (short beats only); snipers peek, never stand
    "fight_moves_keep": True,    # FTB534: in a close fight, backing off, cover, heal breaks, a new angle and objective runs keep the brain's sticks (runner\fight_moves.py)
    "fight_sight": True,         # FTB535: the runner opens fire only on a man the brain has noticed (view cone, distance, low stance, grass, dark) or who just shot it (runner\fight_sight.py)
    "one_target": True,          # FTB536: the brain plans its fight (strafe, range, cover) against the man the runner's gun is on (brain\one_target.py)
    "enemy_speed": True,         # FTB538: the brain gets each soldier's speed from his last two position updates (lost-him look, chase, investigate follow where he went; runner\enemy_speed.py)
    "lock_strafe": True,         # FTB539: under the lock-on a man crossing fast close in pulls the reticle off his chest (wobble up to 4x; runner\lock_on.py)
    "lane_focus": True,          # FTB525: each round a team leans on one lane (left, middle or right), seldom the same twice
    "wide_roam": True,           # FTB526: roaming picks near a lane often stay off it, so bots cover more of the map
    "medkit_common": True,       # FTB527: most kits carry a medkit, and hurt bots break off to heal more often
    "lane_spacing": True,        # FTB521: a bot right behind a teammate stops a moment to let him get ahead
    "spacing_levels": True,      # FTB543: lane_spacing ignores teammates > 2.5 m above/below and never pauses a carrier, defuser, or anyone while a bomb is planted
    "map_knowledge": True,       # FTB431: bots know each map's classic spots: they check them first, look at them when passing and sometimes hold them
    "open_stalls": True,         # FTB217: the tall plain boxes around the market stalls do not block eyes or bullets (Market Day)
    "fast_cast": True,           # FTB220: the sight mesh tests a triangle's height span first (same answers, about half the time per line)
    "no_prone_in_water": True,   # FTB223: no bot goes prone with its feet in water, and one that crawls into water gets up (player report, 2026-11-16)
    "dry_points": True,          # FTB252: holds, guard posts and goals are never drawn in water (wading through is as before)
    "type_in_loadout": True,     # FTB256: field 34 carries the look's character type, so a female bot keeps female hurt cries after a respawn (player report, 2026-11-17)
    "ground_snap": True,         # FTB261: a bot's sent height is the drawn floor where the nav runs under it, so the player's lock-on is not pulled down
    "sunk_bodies": True,         # FTB255: a bot that dies in water sinks to the bed, not floating on the surface (player report, 2026-11-17)
    "hit_margin": True,          # FTB170: a last look in game units before a Hit, with clear air either side of the line
    # batch B (FTB121)
    "plant_edge": True,          # plant from beside the tent, not on its node (maps without captured plants)
    "refused_plant": True,       # 2 unanswered plants mark a spot bad; next candidate, else fight
    "diagonal_spells": False,
    # batch C1 (FTB123)
    "mesh_steps": True,          # no step into clutter the collision mesh has and the nav lacks
    "watchdog": True,            # staged recovery when a bot wanting to move makes no progress
    "last_alive": True,          # the last bot alive on a team does not hold or camp
    # batch C3 (FTB131): run 1's frozen bunch at the bomb
    "single_grabber": True,      # one bot per team goes for a lying bomb, one covers it, the rest play
    "unfreeze": True,            # yields and easing capped in time; the fail-safe counts held sticks
    # batch C4 (FTB132): steering without thrash (rubber banding, running back and forth)
    "steady_steer": True,        # one heading per packet, pad-style sticks and looks, forward-only waypoints
    # FTB151: fail-safe stage 1 at 4 a bot-minute on run 142331
    # FTB158: sliding along a wall toward a goal behind it, back and forth, never "stuck"
    # FTB160: Clayton's session, a carrier circled a crate-ringed tent node for 2 min
    "site_reach": True,          # plant from anywhere inside the site's measured reach; never aim at a pocketed node
    "goal_progress": True,       # the fail-safe counts moving without path progress as not moving
    "fast_paths": True,          # FTB213: the planner keeps each cell's neighbour list until the grid changes (same paths, about half the search time)
    "mesh_paths": True,          # paths avoid nav cells the collision mesh fills (crates, walls the grid lacks)
    "smooth_height": True,       # FTB165: floor height blended between joined cell centres (no sinking into slopes, no pops)
    # FTB172: a bot on a spawn point off the nav grid stood still until killed (Silent Canyon, Bad Habit)
    "off_grid_exit": True,       # off the grid: walk straight to the nearest walkable cell centre first;
                                 # a third brain reset at one place moves the bot onto that centre
    "mesh_edges": True,          # FTB172: grid edges a body cannot cross (a wall between walkable cells) leave the paths
    "slide_ends": True,          # FTB172: a wall slide goes toward the side where the wanted way opens
    "two_way_body": True,        # FTB172: the mask keeps the main two-way body (directed links) whole
    "carrier_delivers": True,    # FTB173: the bomb carrier only delivers (no defend or guard beside him)
    "learned_mask": False,       # FTB166's learned refusals take cells out of the nav (off: counted only)
    "base_spawns": True,         # FTB175: team modes start every round on the base spawns (group 0), as the game does
    "dead_intro": True,          # FTB249: a dead bot introduces its soldier to a newcomer dead, not live then dead
    "eta_keep": True,            # FTB248: the fuse rule keeps its path length to the bomb for 2 s instead of a path search on every step of every defender (the fleet stood still after a plant)
    "spawn_facing": True,        # FTB229: a bot spawns facing the way its spawn record says, as a real client does (player report, 2026-11-17: Thin Ice SEAL spawns backwards)
    "spawn_spread": True,        # FTB247: any free base spawn each round and respawn, never one a soldier stands on, never the host's slot (player report, 2026-11-17)
    "host_spots": True,          # FTB251: no bot spawns on or beside the spot the host's own game put him on (seen at match start and every reset)
    "spawn_widest": True,        # FTB253: with no base spawn a body's width from everyone, the one with most room, not the old draw
    "spread_detours": True,      # FTB225: a detour's three path searches go one a step, not all in one (the fleet stood still for 30 to 150 ms)
    "calm_replans": True,        # FTB176: on its path a bot re-plans an unchanged goal every 15 s, not every 2.5 s
    "shared_worlds": True,       # FTB178: one loaded map per map and mode for the whole process, not one per bot
    "live_requests": True,       # FTB177: no plant, defuse or pickup is asked or counted down outside a live round
    "plant_at_target": True,     # FTB179: a carrier plants only right at the base's crate structure, facing it
    "plant_snug": True,          # FTB212: the plant starts on the stand point (2.5 units), the defuser walks to the bomb's own place
    "grab_keeps": True,          # FTB214: the grab stays with its bot (no hand-over for a shorter straight line); at the bomb means on its floor
    "grab_notes": True,          # FTB222: a note with the reason each time the grab job changes hands (reading aid; no change to play)
    "grabber_goes": True,        # FTB210: the grab goes to a teammate that plays the objective, and he goes for the bomb
    "steady_scope": True,        # FTB215: a still bot on a single-shot sniper rifle holds its scope on a man it has watched for a second
    "match_clock": True,         # FTB219: the brains of one match run on one clock, so a late joiner reads the team's shared times right
    "classic_respawn": True,     # FTB226: in a room with RESPAWN STYLE Classic a dead bot comes back at its base after the Respawn Timer (player report, 2026-11-16)
    "revives": True,             # FTB200/FTB201: bots can be revived and revive (room RESPAWN STYLE on its third choice); on since FTB202 (rig probe run-20261117-042337)
    "safe_revive": True,         # FTB429: a bot does not run into an open line of fire to revive; it fights, smokes or waits a beat first
    "bomb_rotate": True,         # FTB430: when the enemy picks up, carries or plants the bomb, idle defenders shift to that lane's approach after a 1-4 s beat, one or two stay on the other lanes
    "bomb_timing": True,         # FTB434: a carrier sometimes waits for a late plant, a defuser sneaks in from the side while mates fight, attackers now and then fake a push on one lane
    # FTB146: the game's own climb cells and ladder links; steps tested along the move
    "climb_moves": True,         # climb marked ledges up to 2.65 m, take ladders, drop off ledges on the path
    "shore_climbs": True,        # FTB228: a bank over the water that the path crosses is climbed without the game's climb mark (Getaway: a carrier never got out of the sea to the site)
    "climb_states": True,        # FTB224: climbs, vaults and falls send the body states a real client sends, at its timing (player report, 2026-11-16)
    "over_level": True,          # FTB321: a mesh climb or drop to another level needs the path to go to that level (Surge's 120 block at (932, 795))
    "climb_hold": True,          # FTB321: no move back over the edge just crossed within 4 s unless the goal's height changed (Bad Habit's ladder at (993, 1208))
    "sweep_steps": True,         # clutter tested along the step (sphere 5, step 6.5); FTB233: on, with wall_cuts
    "link_climbs": True,         # FTB230: a nav link that is a ledge onto another grid (Thin Ice, the roof by the house) is climbed
    "sill_windows": True,        # FTB232: Silent Canyon's three building windows are crossed by the climb move, at the opening; the body refuses a step a link closes
    "mesh_runs": True,           # FTB231: steep runs of the grid the collision mesh does not carry are not planned up (nav\data\runs.json)
    "closed_tents": True,        # FTB237: the cells inside each base's tent the nav joined only through the crates are out of the nav (nav\data\tents.json)
    "closed_stalls": True,       # FTB236: the cells inside Market Day's two closed tents are out of the nav; a plan to a tent goes to the nearest cell outside (nav\data\stalls.json)
    "corner_steps": True,        # FTB239: a step whose own line crosses a wall is refused in a corner too (FTB233 left it to the cell test)
    "low_tops": True,            # FTB291: a way out from under a top the sweep reads as ground (Market Day box awning)
    "push_out": True,            # FTB235: a standing bot is moved out of walls it stands within a body's width of (runner\push_out.py)
    "room_floor": True,          # FTB290: a bot walking out of a spawn room takes the walked floor's height, never one in the air, and goes back to the nearest walked cell when it is off it
    "room_level": True,          # FTB343: a body standing at the height of a nav cell (walkable or not) is not sent back down into a spawn room (Tripwire's deck over the oil-rig room)
    "room_air": True,            # FTB340: a body in the air off a spawn room's walked floor (no walked cell, no mesh floor under it) steps back toward it through the air (Tripwire, under the deck)
    "air_steps": True,           # FTB293: no walking off a ledge into the air over a lower cell (Siege walkway end at 82)
    "plan_start": True,          # FTB294: a plan starts on the main part of the nav, not in a pocket the body is not in (Tripwire under the SEAL roof)
    "up_edges": True,            # FTB295: no plan up a ledge the body can never step up or climb (Frosty's Revenge, the fence at x 372 to 391, z 1185 to 1204)
    "pocket_exit": True,         # FTB296: a body standing in a pocket of the nav plans from the main part when its goal is out of the pocket (Tripwire under the SEAL roof, again)
    "pocket_joins": True,        # FTB297: a pocket of the nav the body walks out of is joined to the main part (Tripwire oil-rig room, under the SEAL roof)
    "slide_lines": True,         # FTB298: a straight line's body walk slides along a wall it grazes, within 4 units of the line
    "body_lines": True,          # FTB298: a path's straight lines are walked by the body's own step rule, not only checked on the grid
    "sealed_rooms": True,        # FTB301: rooms of the nav the body never walks into (work/nav/data/sealed.json) are not walkable cells
    "fill_cells": True,          # FTB306: floor the body walks that the nav has at a wrong height or not at all (work/nav/data/fill.json), Thin Ice's ramp to the SEAL tent
    "air_cells": True,           # FTB307: nav cells stored over a lower floor with no floor at their height are not walkable (fill.json "air"), Bad Habit's sunken yard
    "climb_heights": True,       # FTB308: climb and stair cells stored between the floors round them are put on the floor at their centre (fill.json "climb")
    "void_cells": True,          # FTB316: nav cells with no collision floor near their height and none under them are not walkable (fill.json "void"), Tripwire's deck hatch, Silent Canyon's buried cells
    "land_heights": True,        # FTB317: cells a climb or drop lands on, off their floor, are put on it (fill.json "land"), Tripwire's slab, Surge's walkway feet
    "over_floor": True,          # FTB319: cells stored over every floor in their footprint by 1.5 and the centre by 3 go onto the centre's floor (fill.json "settle"), Siege's slope at (833, 1418)
    "aim_floor": True,           # FTB309: steady_steer's look-ahead aim needs collision floor under the line to it (Frosty's ramp at (1120, 720): bodies cut across the drop beside it)
    "line_rise": True,           # FTB309: a smoothed line the body walks only by rising more than a step in one stride (out from inside a ramp's side, Frosty (1117, 722)) is not walked
    "free_landing": True,        # FTB300: a climb, drop or window lands the body where the step rule takes a step on (runner\free_landing.py)
    "line_steer": True,          # FTB299: a bot off its path's line steers back onto it, goes back to a corner it cut, and drops waypoint wobble on a leg it makes no way on
    "corner_reach": True,        # FTB304: a corner counted as reached from where the way on is not clear for the body (a fence's end) is walked to (brain\line_steer.py)
    "drop_edges": True,          # FTB313: no plan down a drop (12 to 30 units) the body never makes (runner\drop_edges.py)
    "climb_floors": True,        # FTB314: a climb or a drop lands on the floor the mesh has there, not on a cell height between two floors (runner\climb_floors.py)
    "landing_level": True,       # FTB315: a mesh landing off the nav's height is still moved to where the body has a way on (runner\free_landing.py)
    "edge_air": True,            # FTB320: no walking out over a ledge's edge inside a nav cell that straddles it (Surge's terrace at 120 over 100)
    "link_back": True,           # FTB342: no window, ledge or ladder move straight off the last one's landing before the path follower moves on (Thin Ice boathouse window)
    "edge_solid": True,          # FTB344: no walking into a block's corner inside a nav cell that straddles its edge (Surge's 140 block at (840 to 870, 837 to 845))
    "probe_cells": True,         # FTB359: nav cells the live floor probe finds inside an object or over no floor leave with the mesh mask (Market Day (861, 837), (781, 437))
    "grass_hide": True,          # FTB506: a prone player in tall grass (grid kind 12) is seen only within 12 m (Siege, Rift, Thin Ice, Silent Canyon)
    "slide_keep": True,          # FTB303: a wall slide keeps its side while its spell runs (runner\slide_keep.py)
    "clutter_exit": True,        # FTB302: a step out of clutter or a taken cell lands where the body has a way on (runner\clutter_exit.py)
    "spawn_rooms": True,         # FTB234: a bot in a room the game spawns in and the nav has no cells for walks out along the mesh (nav\data\rooms.json)
    "host_next_spawn": True,     # FTB368: bots keep 12 units off the spots the player's game puts him on next (logs/plugin/next-spawn.json from FTB364 spawn_rotate)
    "target_stick": True,        # FTB481: the runner stays on the enemy it is fighting while he is in view and not much farther than the nearest; back on one fought in the last 3 s is a quick reacquire
    "steady_sight": True,        # FTB480: firing at him when the line closes, the trigger stays down up to 0.4 s (rounds into cover, never a Hit)
    "steady_fire": True,         # FTB391: in fights under 20 m automatic guns fire the player's long pulls with plain pauses after them (no taps, no paid-back pauses)
    "human_slips": True,         # FTB427: now and then, more for weaker bots: a panic spray at a close surprise, a fight started with a near-empty magazine, the first shots wide at point-blank
    "nerve": True,               # FTB436: a bot just hit is jumpy for a moment (its turn swings past, wild shots, a duck, a dash to cover); the last man alive walks crouched and makes no blind runs
    "gun_handling": True,        # FTB432: single-shot and burst guns tap at a steadier pace at long range; a sniper up close scopes in and settles before its first shot
    "ammo_count": True,          # FTB390: each gun carries the game's own magazines (weapons.json mags); a spent primary means the secondary comes out and stays out
    "cover_kit_reload": True,    # FTB400: a reload in a fight walks behind cover within 7 m, else crouches (brain/cover_kit.py)
    "cover_kit_heal": True,      # FTB401: hurt bots with a medkit sometimes break off to cover, then heal once nobody is on them (brain/cover_kit.py, runner/medkit.py)
    "cover_kit_react": True,     # FTB402: shot and hurt, a quick dive to cover within 8 m on the side away from the shooter; back-off spots picked the same way
    "medkit_in_hand": True,      # FTB403: a bot using its medkit holds the kit (field 8 = 214, 32 = 1) and the gun comes back after (net/runner/medkit.py)
    "test_patrol": False,        # FTB372: rig tests only: bots named in FTB2_TEST_PATROL walk between two points, no fire (runner\test_patrol.py)
    "look_mix": True,            # FTB371: ghillie suits rare (about 1 in 12 bots), every top, bottom and hat the game has (Hawaiian, Ninja, officer hats) on the table, showy pieces picked more
    "water_bed": True,           # FTB370: a bot wading through water is sent on the bed under it, not on the water's surface (no bobbing on Rockslide and Getaway)
    "bomb_blast": True,          # FTB369: the Demolition bomb going off kills every bot within 15 m in its line, both sides (no friendly-fire exception)
    "map_wait": True,            # FTB367: after a map loads, no brain or fail-safe until the bot's spawn on it (no stage 4 loops at the old map's spot)
    "room_stall": True,          # FTB346: a walk out of a spawn room that gets nowhere for 5 s is given up there; routing and the fail-safe take over (Tripwire's pit under the deck)
    "wall_cuts": True,           # FTB233: neighbour steps through a wall (closed along the move) are not planned (nav\data\walls.json); goes with sweep_steps
    "slide_ledges": True,        # marked ledges listed in nav\data\slides.json are slides: dropped down, never climbed or pathed up
    # FTB147: ground under rock arches, gateways and decks, where the grid stores the top
    "mesh_floors": True,         # nav heights from work/nav/data/<map>.floors.json
    # FTB149: Getaway's SEAL yard, eight bots queued at the one linked cell of a 3 m opening
    "wide_seams": False,         # two nav grids are joined over their whole overlap, not at one cell; off: no route gain alone, the gain to show is at crowded gates (rig)
    # FTB145: sniper rifles at their own pace, full auto at arm's length (brain\\fightfeel.py, asked by runner\\firing.py; no bot_runner hook)
    "sniper_pace": True,         # a bolt gun every 1.5-2.6 s, quick single shots close in from the M1 and SR-25, no spray
    "cqc_hold": True,            # inside 6 m a gun on automatic is held down until dry or the enemy is gone (no bursts and pauses)
    # FTB227: with the room's friendly fire off, a team mate's blasts and Hits do no damage (runner\\friendly.py)
    "friendly_fire_rule": True,  # a bug fix: off brings back team mates' grenades killing bots in friendly-fire-off rooms
    # FTB241: taunts the way players used them (runner\\voice.py): after a round or match win, after a kill, now and then early in a round or after breaking off an encounter
    "taunt_moments": True,       # FTB241, on since FTB254 (player request, 2026-11-17); off: the kill taunt of FTB076 alone
    "reset_elsewhere": True,     # FTB266: a bot wedged in a cell is moved to the most open next cell, not back to its own cell's centre
    "alive_taunts": True,        # FTB265: a kill credited while the bot is dead starts no kill taunt (player report, 2026-11-17)
    "corpse_dance": True,        # FTB254: after a round won, now and then a standing bot crouches up and down over an enemy body
    "ground_deep": True,         # FTB267: the sent height is also lifted 3.5-6 units to a floor that is the only surface over and under the bot (Thin Ice Merc ramp)
    "slope_body": True,          # FTB530: sent height keeps the drawn feet on slopes and ramps between updates (lock-on, runner\slope_body.py)
    "victory_laps": True,        # FTB491: after a round win 1-3 of the winners' live bots run a little, crouch up and down and taunt before the next round (no jump: the game has none)
    "dance_fit": True,           # FTB267: the victory dance picks a closer body, waits less, and fits its stance changes before the next round
    "dying_motion": True,        # FTB269: a bot killed keeps its sticks (still moving) until its death message, instead of standing frozen for the 0.15-0.3 s order delay
    "human_pulls": True,         # FTB280: trigger pulls as long as the player's (auto holds 0.6-1.6 s, burst guns chain bursts and go auto half the time)
    "goal_moves": True,          # FTB281: the watchdog counts a goal that moves on ahead of a moving bot as progress (carriers were told "goal unreachable")
    "plan_watch": True,          # FTB282: a bot whose plans to its goal keep failing climbs the fail-safe stages (it asked for no move, so nothing fired)
    "dither_watch": True,        # FTB283: wanting to move 12 s and never 2.5 m from where it began counts as stuck (to-and-fro swings counted as progress)
    "tuned_dials": False,        # FTB496: a few behaviour dials (hold, role lean, pull pause, sniper peek) set from brain/data/learned/dials.json, tuned to the player's play (off until its rig A/B)
    "imitate_decisions": False,  # FTB499: the hunt's hold-on-arrival odds and push weight blended with the player's own decisions (brain/data/learned/decisions.json, a tree from rig/imitate.py; never aim; off until its rig A/B)
    "learned_habits": False,     # FTB328: personas nudged toward the player's own habits (hold longer, open fights closer, more prone in fights), 10 % a pass; the pro at full strength (CUT by the player 2026-11-19: stays off)
    "learned_routes": True,      # FTB327: ways the player walks that no lane covers are extra lanes, dealt as flank lanes are (rig A/B passed 2026-11-19: Thin Ice, 2 pairs)
    "player_track": True,        # FTB326: once a second bot 01 notes where the player is, his stance and rounds fired (pos_log on), for learning from his play
    "learned_cost": True,        # FTB284: doubtful spots (learned from runs and this match) cost more to plan through; nothing leaves the nav
    "wedge_out": True,           # FTB285: a bot that has not moved from fail-safe stage 1 to 3 is moved out at stage 3
    "move_main": True,           # FTB287: a reset's move goes onto the nav's main part, never back to a cell it just tried (Tripwire pocket by the SEAL spawn)
    "carrier_keeps": True,       # FTB288: a bot that took a free bomb nobody of its table had keeps the carrier role (no carrier/escort flip every 2.7 s)
    "human_turn": True,          # FTB337: outside fights the view turns like Clayton's thumb (rate by turn size, quick start, let go at the end), fitted to his 72 alive min
    "idle_watch": True,          # FTB289: a bot standing 4 s with no purpose (no fight, hold, camp, plant, revive) moves on to a new goal
    "aim_tune": True,            # FTB329: a still bot that has held its man sets its aim at range; prone men are aimed at mid-body
    "rivalries": True,           # FTB488: a bot you keep killing makes you its rival a few minutes: it hunts where it last saw or heard you, takes flank lanes your way, backs off less, taunts more when it gets you
    "camper_answer": True,       # FTB330: a man lying still who drops a teammate is marked 30 s: bots route round his lane, nade his spot, crouch to fight him
    "sniper_steady": True,       # FTB335: a settled sniper scope (still, its man held) a little steadier; runners, close range and fresh targets as before
    "strafe_duel": True,         # FTB336: most fights at 5-12 m become strafe duels (full stick left-right, no holds); a strafing man is harder to track
    "sniper_hold": False,        # FTB338: a bot fighting with a single-shot sniper rifle past 15 m stops to shoot (the scope settles); up close as before (OFF in B3: trial 2 peek 0.14 Hits a round past 12 m against B2 0.25; tune in B3.1)
    "sniper_peek": True,         # FTB338: a holding sniper holds 2.6-3.8 s, steps aside 0.4-0.7 s, holds again (not the whole fight)
    "hold_edge": True,           # FTB345: a hold goal's edge: the return goes well inside and an outward brain move is held, no in-out dance
    # FTB331-334: a real lobby (player report, 2026-11-18)
    "coming_going": True,        # FTB331 (manager): now and then a bot leaves between games, the odd rage-quit after a bad game; new players take the seats
    "laggy_link": True,          # FTB332: one bot in eight or so has a weak link: its position and heading updates stall now and then (never a Hit or a death)
    "lobby_life": True,          # FTB486: between games the odd player tries another gun, one in nine is slow to press START, friends ready together
    "loadout_swaps": True,       # FTB333: a bot that keeps dying sometimes picks another kit, as a player does with R while dead (next spawn)
    "human_mistakes": True,      # FTB334: rare slips by skill: a run into the open, a wasted reload, a short or wide nade
    "pace_mood": True,           # FTB428: each bot plays a round fast, normal or slow (leaves spawn, holds and pushes by it), changing round to round
    "footsteps": True,           # FTB426: careful players walk or crouch-walk when they think the enemy is near, and run when the clock says go
    "spawn_rush": True,          # FTB437: at the round start one to three bots a side sprint to an early spot (a lane's middle, high ground) to catch the enemy coming out
    # FTB125 gunfight feel (brain\\fightfeel.py, docs\\net-interface.md 2m): each lands off and goes on
    # alone on the rig, bursts first
    "burst_discipline": True,    # bursts by range, a trigger hand per bot, one first-shot clock with a floor
    "cover_reload": True,        # a reload threshold per bot; top-ups wait for a quiet spell
    # grpe (FTB458, FTB457, FTB435)
    "door_hold": True,           # FTB458: bots crouch back from a door, stair or narrow choke the enemy came through this match, 15-40 s, then move on (never the last one alive)
    "ammo_aware": True,          # FTB457: a bot on its last magazine plays safer (fewer long pushes, back to the team, no fights opened at range) and draws its secondary sooner when the primary is nearly dry in a fight
    "voice_calls": True,         # FTB435: bots key the radio at real moments: FIRE AT WILL at first contact, COVER ME on a reload in a fight, I'VE GOT POINT leading a push, CLEAR THE AREA after a won fight by a site, DEFUSE BOMB when the bomb is planted at home
    # FTB127
    "situational_roles": True,   # every bot can play every role, picked by the situation (brain\roles.py)
    "roles_push": True,          # with situational_roles: a tiny bit more push (roles.PUSH; Clayton, 17:35)
    # FTB124: lanes
    "lanes": True,               # each bot keeps one of the map's stored lanes for the round (brain/lanes.py)
                                 # (off until a rig run confirms the sims: docs/changes/FTB124.md, part 2)
    "lane_guards": True,         # with lanes: defenders stand on the lanes to their site, not on the base
    "guard_pullback": True,      # with lane_guards: no guard out by the bomb or in the lane's middle (FTB124 part 8)
    "flank_lanes": True,         # with lanes: wide outer lanes for a flanker or two, sneak plants, defenders on them (FTB124 part 11; on from B3, FTB341)
    "via_hold": True,            # with lanes: a bot gone straight for the bomb or a site does not flip back to its lane (part 10)
    "roam_quiet": True,          # hunters now and then go where the team has not been this match (brain/quiet.py)
    "fire_mix": True,            # with burst_discipline: long holds, taps and double bursts mixed per bot
    "press": True,               # the aggression dial: push after landed Hits, chase and come back sooner
    # FTB240
    "pair_seats": True,          # FTB258 (manager): the k-th bot on each side takes pair k of the room's levels, so the
                                 # two bots of every close pair play on opposite sides (off: level by join number)
    "skill_mix": True,           # a room like a 2013 lobby: a few great, some average, some bad (brain\skill_mix.py)
    "skill_buff": True,          # FTB349: every bot about 10 % sharper (reaction, aim, settle, turns, decisions); the gap between tiers kept, nothing past a fast human
    "fewer_bad": True,           # FTB351: one bad seat fewer in rooms of 10+ (it goes to the average tier); small rooms keep their one bad player
    "path_vary": True,           # FTB347: the way to a far goal drawn per trip (detour or not, side, how far out), not once a life (net/runner/routes.py)
    "plan_ahead": False,         # FTB348 (CUT by the player 2026-11-19: stays off; it had about a third more bot think-time spikes over 100 ms on the Surge rig): 4.5 m before a roaming destination the bot knows its next step: holds there, or picks the next spot and walks on without slowing in (brain/states/hunt.py)
    "pro_bot": True,             # FTB350: on the side against the human, the bot in the best seat plays as a pro (top skill in every part, human floors; net/runner/pro_seat.py)
    "laggy_weak": True,          # FTB351: the player on a weak link (laggy_link) is the room's bad-seat player, not anyone by name
    "lag_personas": True,        # FTB490: the player on a weak link lags his own way: choppy (tiny stalls often), spiky (a rare hang, then a snap) or bursty (a few seconds of stutter, then clean)
    # FTB242
    "fake_lobbies": True,        # fake rooms in the Ad Hoc Join list (net/lobbies): look only, nobody can join them
    # FTB243
    "bot_name_colors": True,     # FTB352: about 1 bot in 8 has a colored or animated name, some tags colored (brain/name_colors.py)
    "fake_rooms_locked": True,   # FTB389: every fake Join list room is locked (closed padlock, Select asks for a password) so it is never joined by mistake
    "room_name_colors": True,    # FTB388: a few fake Join list rooms have colored or animated names (brain/name_colors.room_frames; the animation moves on at each list refresh)
    "name_profile_fix": True,    # FTB392: my_name finds the profile record when its two name copies differ only by color codes (a colored name saved by profile: on) and searches all game memory on process memory; logs/plugin/my-name.log says what it found
    "tag_full_color": True,      # FTB385: the whole clan tag in its color, both brackets included: the plugin host changes the game's "[%s]" tag formats to "%s]" in the player's game memory and every tag brings its own "[" (needs my_name + plugin_writes; logs/plugin/tag-format.json)
    "lobby_name_anim": True,     # FTB386: bots' animated names and tags play in the game lobby too, not only in the match
    "name_strict_persona": True, # FTB514: my_name takes only a real PersonaState (heap header 0x61, a real team, blather id, clean fields) and reads each copy again right before every write; a loose match had written the name into the profile and a pointer table
    "name_soldier_anim": True,   # FTB532: my_name also updates the player's own soldier name buffer (*(char **)(body + 0x10)) in place (never past its initial length), so the in-game HUD name box and scoreboards animate live
    "more_animated_bots": True,  # FTB515: about 1 bot in 10 has an animated name (was 1 in 29: a 16-bot room often had none); colored names stay 1 in 10
    "name_fast_find": True,      # FTB387: on process memory the player's name is found in the whole heap at once, about a second after the room opens
    "my_name": True,             # FTB353: the player's own colored/animated name and clan tag from my-name.txt (plugin/names.py)
    "clan_tags": True,           # some bots wear clan tags ([TAG] in the lobby and scoreboard); shared tags, clan wars (brain/clan_tags.py)
    # FTB262-264: what the bots' soldiers send, so the other screen draws them like real players
    "turn_stick_sign": True,     # FTB262: turn stick (field 19) in the real client's sign, for the turn just ahead (off: backwards, the last pass's rate)
    "host_kill_now": True,       # FTB263: a bot killed by the room host's player sends its death at once (off: 0.15-0.3 s later, as for bot kills)
    "head_beat": True,           # FTB264: heading on a steady 0.1 s beat, the real client's (off: 0.1 s after the last send, 0.133 s on 33 ms passes)
    "regulars": True,            # FTB310: a kept crowd of regulars and a dozen clans on a weekly schedule (PC clock); lobby-regulars.json in the package (brain/regulars.py)
    "regular_habits": True,      # FTB487: a regular keeps his own style, favorite gun (per side) and favorite lane per map across nights (brain/regular_habits.py)
    "stay_after_loss": True,     # FTB489 (manager): after you beat them, the regulars on the losing side mostly stay for another game (strangers still come and go)
    "regular_rooms": True,       # FTB311: tonight's regulars and clans host some of the fake Join-list rooms (net/lobbies/crowd_rooms.py)
    # PSP plugins thread (package PPSSPP only; read by the launcher from switches.json)
    "plugin_host": True,         # FTB355/FTB363: the plugin host that runs the features below (bots/plugin), on the package PPSSPP's own process memory (no debugger)
    "plugin_writes": True,       # FTB363: the plugin host may WRITE the package PPSSPP's process memory (my_name, spawn_rotate, test tools). On at the player's request, 2026-11-18; PC write check (plugin/writecheck.py) PASSED 2026-11-18 14:32 PT
    "spawn_rotate": True,        # FTB364: the player's own spawn moves to another base record every round (swaps his slot's record in game memory; needs plugin_writes) and logs/plugin/next-spawn.json tells the bots where he goes next
    "pos_readout": True,         # FTB357/FTB363: the player's own soldier (position, facing, posture) 2 a second from the package PPSSPP's process memory (read only, no emulator cost) -> logs/plugin/own-*.jsonl, for fitting bots to his play
    "draw_log": False,           # FTB357: test copies: where this PPSSPP draws every soldier, 10 a second -> logs/plugin/drawn-*.jsonl (smoothness from the player's side)
    "test_tools": False,         # FTB357: test copies: spectator cam and mark/recall through plugin-cmd.json (bots/plugin/spectate.py)
    # 3D map thread
    "wall_vision": False,        # FTB395: a bot about to touch a wall (0.6 m) on the 3D layout (work/nav/data3d, FTB394) turns along it (brain/wall_vision.py). OFF: route check 2026-11-19 no better (Thin Ice 8 -> 14 fail-safe side steps, the other 3 maps the same)
    # FTB406-408: hearing, grenades before a push, the odd mid-match drop (player request 2026-11-19 "Add all of that")
    "sound_turn": True,          # FTB406: outside fights a bot glances toward enemy gunfire and running footsteps it hears (a blurred spot, after a reaction delay; no aim or trigger change)
    "push_nades": True,          # FTB407: a bot heading for an enemy it lost behind cover or in a room 10-30 m off cooks a frag and lobs it there first
    "mid_drop": True,            # FTB408 (manager): now and then one player drops mid-match (about 1 game in 8), his seat refilled as after any leave
    # FTB466-468 (player request 2026-11-19 "yep all of it")
    "smoke_cover": True,         # FTB466: a smoke on an enemy's line before a revive or before running across it
    "nade_rush": True,           # FTB467: after a push's frag goes off the bot goes straight in on the spot
    "respawn_grudge": True,      # FTB468: Classic respawn rooms only: a bot killed comes back and heads to where it last saw its killer
    "wall_cost": False,          # FTB397: plans keep off walls: cells within 0.9 m of a wall (3D layout) cost up to 1.6x, smoothing lines do not pass within 0.35 m of one (net/runner/wall_cost.py)
    "arc_fix": True,             # FTB469: a lobbed frag, flash or smoke whose high arc outlasts what is left of its fuse goes on the low arc (they burst overhead)
    "light_lookups": True,       # FTB483: lighter bots: per-map answers that never change in a match (night sight) are kept, not looked up per sight check
    "ram_pace": True,            # FTB484 (manager): under 1 GB free the bots arrive more slowly instead of stopping; they stop only under 0.3 GB
    "full_join_list": True,      # FTB513: the fake Join list never has fewer than 10 rooms (8 rows on screen); a room that closes is replaced at once
    "psp_stick": True,           # FTB354: the analog stick shaped like the PSP nub (square range, dead zone 0.10, linear), old values put back when off
    "cam_pullback": True,        # FTB510: the player's third-person camera sits about 30% farther back (dynamics.rdr in the package disc copy, set by the launcher before PPSSPP starts)
    "lock_tune": True,           # FTB511: the player's R lock-on picks up targets in a wider cone (45 x 55 degrees, was 35 x 47) and rates the chest over the hips; the bots never use the game's lock-on
    "wide_fov": True,            # FTB512: the player's field of view 25% wider (about 78 degrees across, was 65; one constant in the package disc copy's program)
    # FTB416-425: team tactics (brain\\tactics.py, one file each; player request, 2026-11-19)
    "last_seen_aim": True,       # FTB416: a bot watches the spot it last saw a man it lost (pre-aim, a look only) for 7-12 s
    "trade_in": True,            # FTB417: one of the two nearest bots runs in when a teammate drops within 30 m, to trade or revive
    "buddy_pairs": True,         # FTB418: walkers pair up: the second takes his buddy's lane, keeps pace, watches the other side
    "retake_stack": True,        # FTB419: a retake or defuse of the enemy's bomb waits 20 m out for a teammate (up to 10 s of fuse)
    "score_mood": True,          # FTB420: a team behind on rounds pushes a little more and holds less; ahead, holds a little more
    "sniper_relocate": True,     # FTB421: a sniper moves on after one or two kills from a spot (no hold within 15 m of it for 60 s)
    "hit_react": True,           # FTB422: a bot that is hit jukes or ducks in a fight, breaks sideways out of one (7 hits in 10)
    "drop_shot": True,           # FTB423: about 1 close fight (3-15 m) in 10, a drop prone for 1-2.5 s; no fire while going down
    "body_block": True,          # FTB424: one guard of our planted bomb crouches right on it (blast still cleared at 6 s)
    "clutch_play": True,         # FTB425: the last bot alive walks in near where the enemy was, and always watches the last spot
}

# FTB257: switches that landed off and went on at the player's request (2026-11-17: "Why are you
# switching stuff off when you ship to me?"). SHIPPED is what a player gets. Tests written while
# they were off compare a feature with LANDED, the defaults as they were then (use_landed).
TURNED_ON = ("skill_mix", "clan_tags", "fake_lobbies", "situational_roles", "lanes", "roam_quiet",
             "burst_discipline", "cover_reload", "fire_mix", "press", "sniper_pace", "cqc_hold")
SHIPPED = DEFAULTS
# features that came on after FTB257 and change what the tests above compare (FTB280: the fire
# rhythm the FTB125 tests pin); the tests that use LANDED see them off, as when they were written
LATER_ON = ("last_seen_aim", "trade_in", "buddy_pairs", "retake_stack", "score_mood", "sniper_relocate",
            "hit_react", "drop_shot", "body_block", "clutch_play", "bot_name_colors", "my_name", "human_pulls", "regulars", "regular_rooms", "coming_going", "laggy_link", "loadout_swaps",
            "human_mistakes", "skill_buff", "fewer_bad", "laggy_weak", "pro_bot", "plan_ahead", "path_vary", "look_mix", "learned_routes", "ammo_count", "steady_fire", "steady_sight", "target_stick",
            "cover_kit_reload", "cover_kit_heal", "cover_kit_react", "medkit_in_hand",
            "sound_turn", "push_nades", "mid_drop", "smoke_cover", "nade_rush", "respawn_grudge", "arc_fix")
LATER_ON += ("pace_mood", "footsteps", "spawn_rush")   # FTB426/428/437: landed tests see them off
LATER_ON += ("lobby_life", "rivalries")                # FTB486/488
LATER_ON += ("human_slips", "nerve", "gun_handling")     # FTB427, FTB436, FTB432
LATER_ON += ("staggered_start", "opening_spread", "mate_spacing", "round_variety", "home_areas", "lane_spacing")   # FTB516-521
LATER_ON += ("veteran_all", "bot_lock_on", "close_moves", "lane_focus", "wide_roam", "medkit_common")   # FTB522-527
LATER_ON += ("fight_moves_keep", "fight_sight", "one_target", "enemy_speed", "lock_strafe")   # FTB534-539
LANDED = dict(DEFAULTS, **{n: False for n in TURNED_ON + LATER_ON})

_values = None


def use_landed(on=True):
    """Tests: DEFAULTS as they were before FTB257 (on=True), or as shipped again (on=False)."""
    global DEFAULTS, _values
    DEFAULTS = LANDED if on else SHIPPED
    _values = None


def _load():
    vals = dict(DEFAULTS)
    here = os.path.dirname(os.path.abspath(__file__))
    paths = [os.environ.get("FTB2_SWITCHES", ""), os.path.join(here, "..", "switches.json"),
             os.path.join(here, "..", "..", "switches.json")]
    for p in paths:
        if p and os.path.isfile(p):
            try:
                with open(p, encoding="utf-8") as fh:
                    for k, v in json.load(fh).items():
                        if k in vals:
                            vals[k] = bool(v)
            except (OSError, ValueError, AttributeError):
                pass
            break
    return vals


def on(name):
    global _values
    if _values is None:
        _values = _load()
    return _values.get(name, True)


def summary():
    if _values is None:
        on("range_gate")
    off = [k for k, v in _values.items() if not v]
    return "batch %s, switches off: %s" % (BATCH, ", ".join(off) if off else "none")

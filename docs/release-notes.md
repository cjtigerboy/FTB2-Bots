# Release notes

Created by **Clayton Collins ([@cjtigerboy](https://github.com/cjtigerboy))** — player-facing notes, newest first.

## No hold, guard post or goal in water (FTB252, 2026-11-17)

- Bots no longer pick a spot in water to stand guard (a Getaway defender stood in the sea by a bomb site); walking through water is as before.

## No bot spawns on the host's own spot (FTB251, 2026-11-17)

- Bots never spawn on top of you or right beside you, including at the very start of a match.

## A dead bot introduces its soldier dead (FTB249, 2026-11-17)

- A bot that died earlier in the round no longer pops up standing for a moment when someone joins mid-round.

## Interim build 982fbf1 (FTB199, 2026-11-17)

- Bots no longer pick a spot in water to stand guard, never spawn on top of you or right beside you, and a bot that died earlier in the round no longer pops up standing for a moment when someone joins (details below).

## What changed in tonight's builds (FTB198, 2026-11-17)

Most of tonight's change notes (FTB200 to FTB248) were written for the code, without a part for players. Here is what they mean in play, newest build first.

- Build b90af55 (1:45 AM):
  - Busy Join list: the AD HOC Join list shows a changing list of rooms with 2013-style names, maps and player counts. Look only: joining one times out, and they all close the moment you host (FTB242, FTB197).
  - Spawns: bots spawn facing the way the map intends, and spread over the base's spawn points each round and respawn, never on top of a player or on your spot (FTB229, FTB247).
  - Friendly fire off really is off: a teammate's grenades, flashes and shots no longer hurt bots in those rooms (FTB227).
  - Bots climb out of the water onto banks (Getaway) and walk out of rooms the map has no paths for (Tripwire) (FTB228, FTB234).
  - PPSSPP is set up for this game: no logging, plugins, texture-pack look-ups, overlays or reports to PPSSPP's server; your controller and picture settings are untouched (FTB196).
- Build 1eb79aa (12:44 AM):
  - Create Game offers Demolition only, no Random (FTB245).
  - Classic respawn: in a Classic room dead bots come back at their base after the timer (FTB226).
  - Climbs, vaults and falls look like a real player's (FTB224).
  - Fewer short freezes of all bots at once when they plan detours (FTB225).
- Build 55fb02c (11:46 PM):
  - Bots no longer plan steps through walls and test for clutter along each step (FTB233).
  - No lying down with feet in water; a bot that crawls into water gets up (FTB223).
- Build 19577e5 (11:07 PM):
  - The line-of-sight test costs about half as much (FTB220); a bot that joins mid-match acts on its team's clock (FTB219).
- Build 9e19a89 (9:36 PM):
  - Revives: in a Captive room you can revive a downed bot, and bots revive each other and you (FTB200, FTB201, FTB202).
  - Snipers that hold still land their shots (FTB215); bots pick roles by the situation (FTB127).
  - Map fixes: Market Day stalls are posts and a roof, not a box (FTB217); Silent Canyon's building windows (FTB232); Thin Ice and Rockslide routes, ledges and stairs (FTB146, FTB147, FTB230, FTB231).
  - The bomb grab job stays with one bot, and carriers plant from the right spot (FTB212, FTB214).
- Built but still switched off, waiting for their test runs: lanes (FTB124), clan tags (FTB243), sniper pace, held full auto up close, taunts after wins and kills, a 2013-style skill mix, the aggression dial (FTB145, FTB240, FTB241).

## Busy Join list (FTB197, 2026-11-17)

- With fake_lobbies on, the AD HOC Join list shows a changing list of rooms with 2013-style names, maps and player counts, like a live room browser. They are for looks only: joining one times out. They close the moment you host your own game, so only your bots join you.

## PPSSPP tuned for this game (FTB196, 2026-11-17)

- The game's own emulator copy no longer does things this folder has no use for: no logging, no plugins, no texture-pack look-ups, no achievements sounds, no warnings on screen, and it never reports anything to PPSSPP's server.
- Your controller, your graphics choices and the network setup are untouched. Your own PPSSPP in Documents is not touched either.
- It can be switched off with "tune": false in settings.json, which puts the old values back.

## Only a closed connection turns a join away (FTB195, 2026-11-16)

- Nothing changes in the game compared with the build installed now.

## A join the host has dropped starts over; the first bot gives a new room a moment (FTB194, 2026-11-16)

- If the first bot's join is turned away by the game right after you open a room, it now tries again within seconds instead of leaving the room empty.

## The room line prints Respawn Style and friendly fire from the rotation slot's bits (FTB193, 2026-11-16)

- Nothing changes in the game.

## The brain sim's bodies stand on the floor under them (FTB129, 2026-11-16)

- None.

## Interim build 4aff321 (FTB191, 2026-11-16)

- The bots plan their routes far less often, which removes the heavy processor stretches seen on Rockslide.
- The bomb carrier now delivers the bomb to a site instead of stalling with it.
- Team rounds start from the base spawns.
- On a slow or busy PC the first bot no longer gives up while the game is still answering.

## Join clock follows the join's progress; the first bot waits three times as long (FTB190, 2026-11-16)

- Nothing changes for a normal start. On a slow or busy PC the first bot no longer gives up while the game is still answering.

## Interim build 17e95bd (FTB189, 2026-11-16)

- Bots slide along a wall only as long as they need to and stop pushing against it; a bot that moves without getting anywhere now counts as stuck and picks a new way.
- Bomb carriers go to plant spots that are known to work and try up to three places per carry.
- A bot only gets a hit when it really had a clear line to you, also when you were running.
- Smoother movement over slopes and steps.
- The bots use less processor time: 30 passes a second, and next to nothing while you are in menus or a lobby. When you host a new room, the first bot joins like the others.
- Still open: lanes and roles (built, switched off until they pass their tests), and the last of the rubber-band look.

## Test rig: a failed pretest is tried once more, tests run before the host boots, memory gate 1.7 GB (FTB188, 2026-11-16)

- Nothing changes in the game.

## Test rig can run the fleet from another tree (FTB187, 2026-11-16)

- Nothing changes in the game.

## Join clock stands still while the host loads a game (FTB186, 2026-11-16)

- After a match, the last bot comes back into the next game even when the game takes long to load.

## Fleet idles at 10 passes a second in the lobby and while waiting for a room (FTB185, 2026-11-16)

- The bots use almost no processor time while you are in the menus or waiting in a lobby.

## Lighter bots, and no missing bot after a new room (FTB184, 2026-11-16)

- When you leave a room and host a new one, the first bot now joins like the others (it used to give up right as the room appeared, and its seat filled a little later).
- The bots use about a third less processor time. All 15 already run inside one small program, not 15 emulators.

## One-folder version keeps two hours of raw bot capture per session (FTB183, 2026-11-16)

- Nothing changes in the game. Sessions keep more of their recordings, so problems from the first minutes of a long session can still be looked up.

## Time to kill in the fleet statistics: fights only, median beside the mean (FTB182, 2026-11-16)

- Nothing changes in the game.

## Tool that folds the per-change notes into changelog and release notes (FTB181, 2026-11-16)

- Nothing changes in the game.

## Interim build 42a4ccd (FTB180, 2026-11-16)

- New in the one-folder version: when the bomb is dropped, one bot goes for it and one covers instead of a group freezing around it; fewer shots through walls; stuck bots work themselves free; no typed chat from bots.
- Still open: the rubber-band look of some bot movement (the steering fix is in testing), lanes and roles.
- The standalone app cannot start while a local test rig holds the Ad Hoc port; stop the test rig first.

## Steering without thrash (FTB132, 2026-11-16)

- Bots no longer jitter or "rubber band" while running: they run the way they look, glance around now and then, and steer like someone on a pad.
- A bot that bumps into a wall slides along it or steps aside instead of backing up and trying again.

## No frozen bunch at the bomb; tick cost logged (FTB131, 2026-11-16)

- In Demolition one bot goes for a dropped bomb and one covers it; bots that bunch up string out again instead of freezing.

## Smoother bot movement, groundwork (FTB126, 2026-11-16)

- Found why bots looked laggy: for about half the time they were moving, they flicked their stick in a new direction about ten times a second, so they twitched on the spot. It was not the connection. The steering fix for that comes separately.
- Ready, not switched on yet: an even beat for position updates, no lost distance after a hitch, no running on the spot against a wall, and slow movement sent as many small steps instead of jumps.
- Nothing changes in the game from this entry alone.

## Test rig: 60 s gap, tests before every live run, host kept for the same room, short rooms (FTB118, 2026-11-16)

- Nothing changes in the game. Fixes get checked faster: shorter pauses between hidden test matches, shorter rounds in them, and an automatic 36-second check before each one.

## Test rig hold file; launcher design note brought up to date (FTB117, 2026-11-16)

- Nothing changes in the game.

## Shorter test runs (FTB116, 2026-11-16)

- Nothing changes in the game. Hidden test runs are now 10 minutes (5 for a quick check) and go through four maps in turn, so fixes get checked faster.
- The test setup reserves about half a gigabyte less memory.

## Test rig and low memory (FTB114, 2026-11-16)

- Nothing changes in the game. The overnight test setup now waits when the PC is short of memory and picks up again by itself, instead of stopping.
- FTB115: it now also waits for 2 GB of free memory held for a minute before it starts, so it no longer gets cut off a few minutes in.
- The room title without "AD HOC:" was checked in a real lobby: it shows just the room's name.

## Room title without "AD HOC:" (FTB112, 2026-11-16)

- The room title in the lobby no longer starts with "AD HOC:". It shows just the room's name, for example "CJ2142God's Game", like an online room.
- Only the disc copy inside the one-folder version changed. The AD HOC entry in the main menu is still called that.

## Local Influence maxed (FTB113, 2026-11-16)

- Your profile in the one-folder version now has 800 Local Influence, the most the game allows and well past the "Superb" rating.
- Your Command Equity and everything you bought are unchanged. A copy of the save from before the change is kept in work\save\backups.

## Teams stay even when you switch sides (FTB103, 2026-11-16)

- If you move to the other team in the lobby, the bots now notice: the last bot to join after START takes the side that is one short, so it ends up 8 against 8.

## Command Equity maxed (FTB105, 2026-11-16)

- Your profile in the one-folder version now has 999,999 Command Equity, the most the game allows, so you can buy every customization and item in the menus without earning it first.
- Nothing else in the profile changed. A copy of the save from before the change is kept in work\save\backups.

## No typed chat (FTB128, 2026-11-16)

- Bots no longer type chat lines, since FTB2 had no text chat for players. Their voice and radio callouts and taunts stay.

## No more bots wedged in crates (FTB123, 2026-11-16)

- Bots no longer walk or camp inside stacks of crates and barrels at the bomb sites, and one that gets stuck tries step by step to get going again instead of waiting there. The last bot alive on a team no longer sits and waits: it plays the round out.

## Planting from the side (FTB121, 2026-11-16)

- On most maps a bot now plants standing beside the tent instead of inside it, and a bot whose plant does not go through tries another spot or fights on with the bomb instead of trying the same spot forever.

## No shooting through walls, for real this time (FTB122, 2026-11-16)

- Bots can no longer hit you through a wall or a corner, and once you duck out of sight they stop tracking you through the wall: they watch the corner where they last saw you instead.

## Batch A: smarter movement (FTB120, 2026-11-16)

- No more everyone taking a shot when a round starts.
- Bots stick to where they were going instead of turning around every few seconds, slide along walls instead of hanging on them, and back off and try another way when they really are stuck.
- Nobody idles in one spot for a minute or two any more unless it is a camper or sniper on a post; fewer bots sit on their own base, and they stand rather than crouch when nothing is happening.
- Bots know their gun's range: no more shooting across the map with an SMG; at long range they tap instead of spraying.

## Fewer noob tubes (FTB106, 2026-11-16)

- Only about 1 bot in 10 carries a grenade launcher now, it fires far less often (at most 3 a life, half a minute apart), and its rounds land near you rather than on you, so they wound more often than they kill.

## Dead means dead until the next round (FTB103, 2026-11-16)

- Fixed: in Demolition the bots came back to life every few seconds while you stayed dead. They now respawn only when the game starts a new round, like you.
- Updating the bots no longer touches your profile, saves or settings in the folder.

## Ready to play: which maps work (FTB098, 2026-11-16)

- The one-folder version is built from today's best bot build. Double-click Play FTB2, host in AD HOC, and up to 15 bots join.
- Maps where the bots were seen fighting today: Silent Canyon, Bad Habit, Getaway, Market Day, Siege, Rockslide; Surge and Cutoff work but are slow.
- Do not use Tripwire yet: the bots wander and never find each other. Frosty's Revenge, Rift and Thin Ice have not been tried.
- Changing map between games works: the bots follow the room to the next map.

## Map changes are safe (FTB092, 2026-11-16)

- When your room moves on to the next map in its rotation, every bot comes along. Before, some bots froze and dropped out right after the switch.

## Quicker trigger fingers (FTB090, 2026-11-16)

- In close and mid-range fights bots wait a little less between bursts, so duels end about as fast as they do against real players. Their aim is unchanged.
- A bot shot while running slides a shorter way before it lies still, closer to how players fall.

## Dead means dead until the next round (FTB101, 2026-11-16)

- In Demolition with respawn off, bots came back to life (and the living ones jumped back to their spawn) whenever a bomb was planted. Now a bot that dies stays down until the next round starts, the same as you.
- (FTB102) Also when one player comes back mid-round in a respawn game, the other bots no longer all reset with him.

## Back to how they fought before (FTB096, 2026-11-16)

- The "no shooting through walls" change was taken back out: it made bots hesitate in real fights more than it helped.

## Lighter test tools (FTB091, 2026-11-16)

- The tools that check the bots during test matches now read the game far less often and back off if it is busy, so they cannot slow or stall a test host. Nothing changes in your own games.
- (FTB093) They read even less now and judge the kill feed more fairly.
- (FTB097) And they no longer re-read the whole game memory while the room sits in the lobby.

## Fair rounds (FTB089, 2026-11-16)

- Scores on the scoreboard no longer drop back to zero for a moment at the start of each round.
- Nobody gets shot once a round is over, in the lobby or while the next game loads, and a stray bullet from the last round can no longer hurt you right as the new round starts.

## A fresh scoreboard each game (FTB087, 2026-11-16)

- When a match ends and the room goes back to the lobby, each bot's kills, deaths and score start from zero in the next game, as yours do.
- In Free For All every other player is an enemy, teammates included.
- After a new round starts, no bot is left standing in the planting pose from the round before.

## One folder, one double-click (FTB088, 2026-11-16)

- The one-folder version works end to end: double-click Play FTB2, host a game in AD HOC as always, and the bots find your room and join. Quit PPSSPP and everything stops; nothing is left running.
- A second match after the first one ends works: everyone goes back to the lobby and the next game starts with the same bots.
- After a match the bots leave one seat open in the lobby, so you can change map or mode before pressing START; that player comes back once the match starts.
- Your button mapping is copied from your own PPSSPP the first time (your PPSSPP itself is never changed).

## Bodies fall the way they should (FTB086, 2026-11-16)

- A bot shot while running tumbles a few steps and lies still; one caught by a grenade is thrown clear, the way players' bodies move.

## Bots play the bomb without forgetting to fight (FTB085, 2026-11-16)

- Bots go for the bomb, plant it at your base and defuse yours as part of their normal play, instead of standing on posts.

## Bots follow your room (FTB084, 2026-11-16)

- Host any map and mode in the game's own AD HOC menus: the bots read your room and load that map before they join. No picker, no setup.
- In the lobby the bots leave the last seat open, so the match starts when you press START, not by itself. The last bot joins once the match is running.
- Work started on the one-folder version: the folder is under 60 MB without the game and starts in about a second. Not ready to play yet.

## Bots spread out for real (FTB082, 2026-11-16)

- Teams keep several metres apart, the one behind lets the leader go first, and bots come at you down different lanes instead of one big group.

## Snipers find their perches (FTB081, 2026-11-16)

- Sniper and camper bots set up on real long sightlines on their side of the map.

## Bots know which map and mode you picked (FTB080, 2026-11-16)

- Bots read the map and game mode from your lobby and load the right map when the rotation moves on.

## Fewer failed joins (FTB078, 2026-11-16)

- A bot that gets no answer from the host while others are joining asks again instead of giving up.

## Firefights feel like before (FTB077, 2026-11-16)

- Bots go back to trading shots at mid range for a bit before rushing in, so gunfights last about as long as you liked them.

## Bots talk (FTB076, 2026-11-16)

- Bots now use the game's radio calls ("Cover me!", "Fire at will", taunts after a kill) and the odd typed message when dead or between rounds, a few at a time, never spam.

## Bots play Demolition (FTB075, 2026-11-16)

- Bots now grab the bomb, escort the carrier, plant it at your base, guard it, and rush to defuse yours, instead of only hunting.

## Fallen bots stay empty-handed (FTB073, 2026-11-16)

- A bot killed while pulling a grenade no longer pops its rifle back into its hands on the ground.

## Bots don't travel in a conga line (FTB072, 2026-11-16)

- Teams leave spawn at different moments and space out on the way, so one grenade no longer catches half a team.

## Fifteen bots for less (FTB071, 2026-11-16)

- A full room of bots now uses about a quarter less CPU than before (under a quarter of one core for all fifteen in testing), with far fewer stutters on the bot side.
- Practice matches no longer get cut short when the bots are updated: new bots take over a few at a time.

## Cooked grenades (FTB070, 2026-11-16)

- Some bots cook their frags so they go off the moment they land.

## Smoke, flashbangs and claymores (FTB069, 2026-11-16)

- Bots pop smoke to cover themselves and throw flashbangs before pushing. Smoke really blocks their view, a flashbang leaves them shooting wild for a few seconds, and your claymores and C4 now take them out.

## Grenade types worked out (FTB067, 2026-11-16)

- Smoke, flash and tear gas grenades travel exactly like frags; what makes them different is the item the thrower is holding, plus each one's own fuse. Bots can now be taught to throw them.
- Known limits: mines, C4, the medkit and weapon switching are only partly worked out.

## Bots spread out (FTB066, 2026-11-16)

- Bots no longer all run to the same gunshot in a pack; they come at a fight from different sides.

## Bots pull their sidearm and run from grenades (FTB065, 2026-11-16)

- A bot that runs dry up close switches to its secondary instead of reloading in your face.
- Bots that see a grenade land next to them scramble out of the way.

## Noobtubes are back (FTB064, 2026-11-16)

- Bots with an M203 or GL-36 now use it, some of them a lot, just like a 2013 lobby.

## Bots throw grenades (FTB063, 2026-11-16)

- Bots now cook off frag grenades at players hiding behind cover or bunched together, so camping in a group gets punished. Grenade kills show the grenade in the kill feed.

## Bots never overfill a room (FTB062, 2026-11-16)

- A bot will not take a seat in a full 16-player room, and every bot leaves cleanly if the host goes away.

## Livelier rounds (FTB061, 2026-11-16)

- Bots no longer trade shots forever from the same spot: they push in or swing around to a new angle. Campers move on after half a minute, and everyone pushes when the round clock runs low.

## Bots come to the sound of a fight (FTB060, 2026-11-16)

- Bots now hear gunfire and notice when a teammate goes down, and move in to help instead of wandering.

## Bots keep score on themselves (FTB059, 2026-11-16)

- Every practice match now records how each bot did: kills, deaths, accuracy, how long fights take, and where on the map bots get stuck or bunch up. These numbers are what the bots get tuned from.

## Bots keep shooting after they reload (FTB058, 2026-11-16)

- Bots used to run dry after one magazine and stop shooting until the next round. They now reload and fight on.

## Bots keep fight statistics (FTB057, 2026-11-16)

- Bots now record how often they see, shoot at and hit enemies, so matches can be tuned to feel busier.

## Bots can practise on their own (FTB056, 2026-11-16)

- A hidden test game can now run by itself with 15 bots playing each other, so fixes get tested without you having to host. Nothing changes in how you play.
- Found and fixed along the way: starting a match from the lobby with many bots waiting could crash the game. Bots now also keep playing when one of them hits an error.

## Every bot dresses differently (FTB055, 2026-11-16)

- Bots now pick their own outfit: hats, glasses, gear, faces and uniforms, from everything the game offers their side.

## Standing, not crouching, gets the tighter aim (FTB054, 2026-11-16)

- A check on live soldiers showed the game's aim numbers are labelled one step off: a standing soldier gets the tighter numbers and a crouched one the looser. The notes the bots use now say so, with the real share of head, body and limb hits measured in play.

## Bots hit where players hit (FTB053, 2026-11-16)

- Where a bot's shots land (head, body, arms and legs) now follows what real players' shots did; bots running and gunning hit the body, and headshots stay uncommon.

## Standing and crouched falls confirmed (FTB052, 2026-11-16)

- Real deaths in a match confirmed which falls the game plays for a standing and a crouched soldier, so the notes the bots use are now checked against play.

## Bot deaths and damage match the game (FTB051, 2026-11-16)

- A standing bot now falls with a standing death animation instead of a crouched one, and flinches the same way.
- Bots take damage like players: one shot to the head kills, and leg and arm hits hurt the body only once the limb is used up.
- Burst rifles fire in bursts like a player's default setting.

## Death animation table relabelled (FTB050, 2026-11-16)

- The table that says which fall a soldier plays is now labelled by the number the game uses, so a standing bot plays a standing fall.
- Known limits: whether standing or crouching gets the tighter aim in the game's own numbers is still being checked.

## Stance numbers corrected (FTB049, 2026-11-16)

- Fixed a mix-up in the notes about which number means standing and which means crouching in what the game sends. This keeps bots from being shown crouched when they stand.

## Bots stand like real players (FTB048, 2026-11-16)

- Bots no longer look crouched while standing and running; crouch and prone now show the right pose.

## Sniper spots mapped on every map (FTB047, 2026-11-16)

- Each map now has a list of sniping positions with cover close by and a long view over the main route, choke points or objectives, worked out from the game's own collision data.
- Known limits: the spots are computed, not hand placed, and have not been tried in a match yet.

## Reloads and grenade deaths look like a real player's (FTB046, 2026-11-16)

- A reloading bot plays the normal reload, and a bot killed by a grenade is thrown and lands the way a real player does.
- New behind-the-scenes check that watches every bot death on the host to confirm it shows properly.

## Bots can use the game's own voice lines; bomb timing known (FTB045, 2026-11-16)

- The game's preset team calls ("COVER ME.", "CLEAR THE AREA.") and each character's own kill taunts are on file with their ids, so bots can call them out like players do.
- Planting and defusing the bomb each take 5 seconds, and the pickup and action ranges are known.
- Each map now has a list of choke points and cover spots near objectives for the bots to use.
- Known limits: sniper spots are not mapped yet.

## Bots carry the right gun, reload properly and count their score (FTB044, 2026-11-16)

- Other players now see the gun a bot actually holds, in its real fire mode.
- Reloading bots no longer flash a falling pose.
- Bots fall away from grenade blasts and drop straight on bullet kills.
- Kills, deaths and points on the scoreboard now count for bots.
- SEAL bots no longer share the host's unit marker.

## How the bomb, flags and control points work under the hood (FTB043, 2026-11-16)

- Worked out how the game handles the Demolition bomb (pick up, drop, plant, defuse, 30 second fuse), flags and control points, so bots can be taught to play the objective.
- Found how a hosted game's map, rounds and round time are stored, as a first step toward setting them from a launcher.
- Known limits: how a round ends and is scored is not decoded yet.

## How the campaign enemies aim and take cover (FTB042, 2026-11-16)

- Worked out how the game's own enemies decide a hit: a chance per shot from each enemy's accuracy, lower while moving and against a prone target, plus their reaction time, sight range and view angle. These are on file for tuning the bots' skill levels.
- Corrected one note for the animation work: the "reload" state was really the falling state.
- Known limits: the enemies have no strafing behaviour to borrow; they move between cover points.

## Starting a match with several bots no longer crashes the host (FTB041, 2026-11-16)

- Bots now claim their own range of game object numbers the same way a real player's game does, so a lobby full of bots can start a match, take late joiners and play a second game.

## Looks, loadouts, deaths and the kill feed worked out from the game (FTB040, 2026-11-16)

- Every hat, face, uniform and piece of gear the game offers is now on file per character type, so bots can show up in random real outfits.
- The way the game sends a chosen loadout is decoded, so a bot can carry any gun, attachment and grenade set the game allows.
- Found why bot deaths looked wrong: the copied death was a grenade death, so every bot played the blast throw. The right fall for a bullet death, by head or body hit and stance, is now known, as is what makes the kill feed print the right killer and weapon.
- Real health numbers: one bullet to the head kills; the body takes 4 hits from an M4A1 or AK-47 and 10 from a 9mm SUB.
- Known limits: the campaign enemies' reaction and accuracy numbers are extracted but not fully labelled.

## A full 8v8 room in a real match (FTB036, 2026-11-16)

- Fifteen bots have now played in a real hosted match with you: 8v8, a full 16 player room. They fight you and each other, die, and come back on the next round.
- You can change how many bots are in the room while the match runs; new ones arrive one at a time, extra ones leave.
- A bot that joins in the middle of a round waits for the next round, like a real late joiner.
- Cost on the PC: under half of one CPU core and about 30 MB of memory for all fifteen.

## The game's real gun numbers are on file (FTB027, 2026-11-16)

- Every gun's real rate of fire, magazine size, damage, range and spread has been read from the game itself. Bot gunfire already uses the rate of fire, magazine and damage numbers.
- Also worked out and ready for the bots to use: the game's rule for where shots land (standing still hits the chest, running hits low, crouching or lying still earns headshots) and how the game picks death and flinch animations.
- Known limits: shotgun pellet counts and exact health per body part are still estimates.

## No ghost players when bots come and go (FTB021, 2026-11-16)

- A bot that leaves and a new one that joins right after no longer reuse the same network address, so your game will not keep a frozen ghost player from the one that left.

## A full room of bots (FTB019, 2026-11-16)

- Host an ad hoc game and one command can now fill it with up to 15 bots, each a different player with its own name, look, loadout and skill.
- They show up the way people do: one at a time with uneven gaps, sometimes two friends together, and they ready up at their own pace.
- Teams stay even: each new bot picks the side with fewer players, you included. You can also ask for a set size, like 4v4.
- Bots leave cleanly when you stop them.
- Known limit: so far tested with many bots against a stand-in host only. The first real game with two or more bots comes next.

## Bots see what you see (FTB018, 2026-11-16)

- Bots now judge whether they can see you from the map's real walls, rocks, floors and ceilings, the same shapes the game uses to stop players. No more being "hidden" behind a knee-high rock, and no more bots spotting you through a house wall or a ship deck.
- Crouching and going prone behind cover hides you for real; railings and wire fences do not.
- Known limit: bushes and tall grass do not hide you from a bot yet, and closed doors do not block its view.

## A bot shows up in your lobby (FTB012, 2026-11-16)

- Host an ad hoc game and a bot can now join it like a second PSP would: it appears in your Game Lobby under its own player name on the Mercenaries side and readies up.
- Early stage: it only walks a slow circle once the match starts. Fighting, aiming and playing the objective come next.

## Bots can read the game's traffic (FTB009, 2026-11-16)

- The bots' side can now read what FTB2 sends during a match: where each soldier is and which way they face, player names and teams, grenades, and how a player joins a game. This is what a bot will copy to look like a real player to your game. Nothing to see in game yet.

## Groundwork for bots joining a game (FTB008, 2026-11-16)

- Bots now have a way to sit on the same local ad hoc network as your PPSSPP, the way a second PSP would. Nothing to see in game yet; this is the plumbing they will use to join your room.

## Bots have minds, names and kit (FTB005, 2026-11-16)

- Every bot is its own player: a 2013 lobby style name (xXxSNIPERxXx, [KoS]Reaper13, tylerrr12), a character look, and a loadout picked from the weapons the game really offers its team.
- Ten play styles, from rushers and snipers to noobtubers, campers and brand new players, across a spread of skill so every room has a couple of sharks and a couple of beginners.
- They turn, aim and react at human speed: no snapping, misses on the first shots, slower reactions at the edge of view, hesitation and mistakes.
- They hunt, hold spots, check out gunfire, fight, and play the objective (bomb, intel, control points).
- They type like a real lobby ("gl hf", "nice tube noob", "gg") and only while dead or between rounds.
- Known limits: this is the mind only, not yet connected to the game. A few loadout details (secondary slot, which attachment fits which gun) are best readings until confirmed in game.

## Bots know the maps (FTB004, 2026-11-16)

- Bots can find their way around all 12 multiplayer maps: Border Town, Dam, Fort, Heroin Complex, Chile Neighborhood, Morocco Market, Morocco Rockslide, Poland Winter, Poppy Field, Soviet Base, Villa and Water Rig.
- They use the game's own map data, so they walk where players walk, take stairs, bridges and tunnels, and know the spawn points and objectives for every game mode.
- Known limit: what a bot can see is estimated from the ground shape. It may miss a view through a window or over a railing.

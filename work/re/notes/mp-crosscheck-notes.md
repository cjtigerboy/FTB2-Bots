# Multiplayer cross-check notes (FTB2 code)

Source: cross-check of SOCOM II symbols against FTB2's own functions (sender `FUN_088f6194`, receiver `FUN_088f6b1c`, creation `FUN_088f674c`), `docs\sp-data.md` sections 13-15, `work\sp\data\combat-model.json`. Confidence high unless marked.

## SealState (sender FUN_088f6194, receiver FUN_088f6b1c, creation FUN_088f674c)

See docs\net-interface.md 2c''. Extra notes:
- Field 7 (u16 @0x30) custom character type index, 0 for players. Field 22 always 255. Field 23 (@0x59) weapon state (2 ready, 1 busy/firing; low confidence).
- Field 33 (@0x63): the code calls it a kill counter (the receiver adds the change to a 1..10 value at body +0x32C); bots bump it per shot and gunfire showed (low confidence; check what it drives).
- Body state receiver rule (FUN_08a2bb60): a record whose state equals the pending state is ignored unless the state is 11, 18, 25 or 47. Pending 25 accepts only 25, 15, 11; pending 11 accepts 11 or 15; pending 15 accepts nothing.
- States: 1/2/3 stand/crouch/prone; 4/5/6 the same with a direction arg; 37, 38 crouch/prone variants; 9, 10 climb pair; 11 dead (arg FUN_08a68128 = part*24 + stance*8 + variant; specials 154-157, 157 fallback); 13 airborne/falling (FUN_08aaf6a8); 15 knocked down by an impact (arg FUN_08a2a51c = side | angle << 2); 25 hit reaction (arg = reaction code); 39 use/plant/defuse.
- Bullet deaths send [11] only. Explosions [15] then [11] after landing. Shotguns (items 81-90) may send [11] then [15] in the same frame. The push is pending only for blasts, melee and shotguns.
- Reload: byte 2 bit 2 while the reload animation plays, bit 3 variant (FUN_08a6f4d4); the state stays at the stance.
- Health (characters.json): multiplayer head 7, torso 140, each limb 21 points, no armor; damage 1.0 = 14 points; head/limb damage carries the excess to the torso (FUN_08a6e5f0); wire bytes = fraction x 255. A rule variant gives torso 70, limbs 14 (selector not traced).
- UpdateHealth (FUN_08a6d948) picks no animation for remotes: the fall comes only from the body state record.

## Kill feed (FUN_089e5350; kill handling FUN_08a6e9c4)

Built on every machine from the victim's fields 10 and 31. Setting 10 runs the line if 31 is not 255; setting 31 runs it if 10 is not 0xFFFF. Send both once in one FieldUpdate (weapon first). Special ids: 253 fell (killer name only), 252 killer and victim without weapon, 156 and 161 victim-only lines (161 works with no killer), killer 0xFFFE with 252 = victim-only. Kill handling runs once per killer: killer +1 kill +2 score unless same team, victim +1 death; an "enemy down" radio call plays if the killer is on the local player's team. Host kill feed text buffer: RAM 0x08D3C2B0, lines 0x114 apart (network thread, read-only RAM read 2026-11-16).

## Map, mode, round flow

- GameState field 13 (u8 @0x29) = index into the room's map rotation list (sent by the host at join); entry byte 0 = mission number (maps.json). The client reloads the mission when it changes: reload nav per round.
- Game Signal (20 bytes): +0 mission hash, +8 time, +0xC slot or reason, +0xE kind, +0xF side (1/2 team, 3 spectator, 4 refused), +0x10 rotation index.
- GameState: 0 round time s, 4 version (66), 6 major state (1 lobby, 2 loading, 3 in play), 7 start flag, 8 mode byte, 9/11/12 HUD counters (round number, wins).
- Mission = map base + 1 demo, +2 extraction, +3 FFA, +4 intel, +5 suppression, +7 target, +8 tug of war; Silent Canyon Demolition = 101 = 0x65. Game type codes: 2 demo, 3 target, 5 extraction, 6 suppression, 13 FFA, 14 control, 15 CTF. World id = 0x05040000 + world.
- Host match state at 0x08D02F80: +0x110 phase (3 = in play), +0xD8 round timer. Defaults 11 rounds, 6 min, respawn off. Round end and scoring run in the host's rules scripts.

## Objectives

- Bomb app message, 16 bytes, client to host only: f32 x, y, z; u16 sender seal obj; u8 request; pad (handler FUN_088ed754, sender FUN_088fabac). Requests: 1 drop (landing spot; state 2 and holder), 2 pick up (position zero; state 1), 3 plant (state 2 and holder), 4 defuse (state 3), 6 move the lying bomb. BombState field 1: 1 ground, 2 carried, 3 planted, 4 defused, 5 exploded; field 2 holder; field 3 defuser. Bomb item 154 (field 31 = 154 = killed by the bomb). A dying carrier sends request 1. Nothing is picked up by touch. Plant at the enemy MPBOMB point (range 15, elevation 15): state 39 for the plant time, then request 3; defuse: state 39, then request 4. Fuse 30 s, timed by the host. Plant/defuse durations and pickup radius not traced: measure first.
- MPFlag (FUN_088fac60), 16 bytes: f32 x, y, z; u16 seal obj; u8 state (2/3/4); u8 flag index.
- Control Point (FUN_088fadc4), 4 bytes: u16 point index, u8 team; host sets owner = 2 - team; MPCTRLPOINT range 15; CONTROL_POINT_OWNER_n / _PROGRESS_n replicated.
- Weapon pickup: PU May I / PU OK (not decoded). Suppression needs no objective messages.
- App message wire ids come from captures; net-interface's registration numbering is not the wire order (Chat = 10, Message = 9).

## Peers, rates, chat

- Bomb, pickup and Game Signal go to the host only. Never accept session master migration (SMMigrateOrder 23); leave if the host leaves.
- Rates: x/z when moved > 3 units (or > 0.03 with both sticks zero), at most every 100 ms; y at least every 5 s; receivers move the soldier from the sticks between sends. Fields 3, 5-9, 22-29, 32, 35, 36: 100 ms, on change, reliable. Fields 10, 12-17, 30, 31, 34: at once, on change, reliable. One body record per 100 ms at most.
- Chat app 10: u16 length, u16 scope (0 all, 1/2 teams), text, NUL; dead and alive can't read each other. Message app 9, 6 bytes: u16 seal obj, s16 audience (-1 all, -2/-3 teams), s16 message id (preset voice line).

## Campaign AI (characters.json block +0x3A8, merged per spawn FUN_08b02054)

Accuracy 0.4-0.9, courage, sight range 400-1000 units, view half-angle 45-90 degrees (x1.3), near-miss radius 70 units; likely reaction 0.1-0.5 s, aggression 0.5-1.0, awareness scale. Hit model: no aim cone; per shot hit chance = clamp(difficulty factor x accuracy), x0.7 shooter moving, x0.5 target prone (FUN_089f5b4c, FUN_08a85718); difficulty factors 0.5-1.25. The AI moves between nav cover points (FUN_08abb59c) and has no strafing routine.

## From the single-player data thread, FTB045 (docs\sp-data.md sections 16-18)

- Preset messages (app 9, FUN_088f9928): s16 sender obj, s16 target (-1 all, -2/-3 team, else a soldier obj), s16 line id; text per character type in work\sp\data\voice-lines.json. Lines: 3 FIRE AT WILL, 6 HOLD YOUR FIRE, 23 CLEAR THE AREA, 56 COVER ME, 57 DEFUSE BOMB, 59 I'VE GOT POINT, 82 DEFUSE SUCCESSFUL. 49 and 50 (enemy and grenade kill) play automatically on the killer: never send. Taunts 70-72 vary per type and are safe; avoid 65-69 (typed taunts).
- Bomb: plant and defuse both 5.0 s at the point, then the request. Pickup is the item pickup path (type 13 -> FUN_08a5e9a0 -> state 2). Ranges: item pickup 15, action 25, defuse 25 sideways / 25 vertical, plant points 15. Fuse 30 s: a defender must reach the bomb with 5 s left.
- MPFlag request states (likely): 1 back at base, 2 pick up (carried = 3), 4 drop at position (on ground = 5), 6 captured; pickup item types 11/12.
- work\sp\data\tactical.json: per map and mode, spawn centres, objectives, the route between spawns, up to 8 choke points, up to 10 cover cells 40-150 units from each objective (computed, untested). Sniper spots to come.

## From the captures (network thread, 2026-11-16)

- Reload: record bit 2 toggles with the counter unchanged.
- Blast deaths: [15, arg] then [11, 148 or 149] 0.4-0.5 s later (3 of 3). Bullet deaths: [11, code] alone (3 of 3).
- Every real spawn / round reset record is [2, 0, 0]; Clayton's host sat at state 2 almost all match. Conflicts with "1 stand, 2 crouch": needs a labelled capture.
- Host RAM: SealState copies by signature (0x80 bytes, two buffers 0x90 apart); soldier body vector begin/end at 0x08D58910 (body +0 object id, +0x18 xyz, +0xD8 team); kill feed text at 0x08D3C2B0.

## Stance on the wire: settled from the real players' traffic (FTB048, 2026-11-16)

Sources: every capture with a human soldier (Clayton's host soldier 4 in hunt-*/bot-* logs and the hands-20261116 host capture; the real client 102 in play-20261116-022802 and hands-20261116). Speed = distance between two position updates 0.08-0.4 s apart, binned by the soldier's last body state record.

| record state | position samples | time in state | speed p50 / p90 / p98 (units/s) | reading |
|---|---|---|---|---|
| 2 | 648 | 1868 s (94 % of live time) | 44 / 64 / 77 | standing: the only state at full run speed (measured forward run 58 u/s); every spawn and round reset of every real player is [2, 0, 0] |
| 1 | 5 | 80 s | 56 / 57 / 57 | crouch: mostly stationary (80 s with 5 moving samples), the moving samples are probably the instant before the state change reached the wire |
| 3 | 9 | 24 s | 7 / 18 / 18 | prone: crawl speed (0.2 x 58 = 12) |
| 25 | 22 | 60 s | 41 / 48 / 94 | hit reaction (stays set until the next record) |
| 39 | 12 | 50 s | 63 / 71 / 72 | use (bomb) |

Death codes do not follow the last record state (state 2 before codes 72 stand, 80/82 crouch, 88/89 prone, 8/9 head crouch), so the victim's game picks the death stance from the body, not from the record; not used as evidence.

Result: on the wire 2 = stand, 1 = crouch, 3 = prone (the cross-check's 1/2/3 order is off). Bots send [2, 0, 0] at spawn and reset exactly as the real clients did, then 1/2/3 with the counter. Remote soldiers are read the same way. To verify on the rig with state_watch: the host's copy of each standing bot shows 2, like the host's own soldier.

## Death and reaction codes use the animation index, not the stance name (FTB051)

FUN_08a24490 maps wire state 1 -> index 0, 2 -> 1, 3 -> 2; the death code (FUN_08a67f84 -> FUN_08a68128) and the hit reaction (FUN_08a7495c) use part x 24 + index x 8 + variant. Standing (state 2) = index 1: torso deaths 80-83, head 8-10; crouched (1) = index 0: torso 72-78, head 0-3; prone (3) = index 2: torso 88-89, head 16-18. anim-tables.json rows are in index order (its "stand" row is index 0).

Real deaths checked against the record state just before (fleet and host logs, play/hands captures): Clayton in state 2 sent 80, 82 (torso, index 1) and 9 (head, index 1); in state 1 sent 78 (index 0); the real client in state 2 sent 8 (head, index 1). Four state-2 deaths sent 72, 72, 88, 89 (index 0 and 2: the soldier probably changed stance in the same instant). A standing real player's flinch was 80. Bots before FTB051 sent 72-78 for standing deaths (the crouched set).

## Posture index and hit locations from real data (FTB053)

Posture index in RAM (soldier +0x620 >> 18 & 0x1F; flag 0x400000 at +0x324), read from the 2-player save states (match-2p-host/client.ppst, both soldiers standing still, record state 2): index 1, flag clear, for all four bodies. So standing = index 1: the designer names of the index-0/index-1 parameters are offset (the lock-on "crouching_shooter_base" 0.5 / 1.2-when-checked belongs to standing on the wire). Moving and crouched/prone reads still to come from a live host.

Hit body-part nibble of real players' Hits (737: Clayton's soldier 4 in the fleet/host logs, the real client 102 in play/hands captures), by the shooter's last stance record and movement (speed > 8 u/s in the last 0.6 s):

| shooter | Hits | head (0) | torso (3) | limbs (1 / 2 / 4 / 5) |
|---|---|---|---|---|
| standing (state 2), still | 676 | 121 (18 %) | 455 (67 %) | 25 / 30 / 29 / 16 (15 %) |
| standing, moving | 47 | 0 | 47 (100 %) | 0 |
| crouched (state 1), still | 10 | 1 | 6 | 3 (part 5) |
| crouched, moving | 4 | 0 | 3 | 1 |
| prone (state 3) | 0 | | | |

By range (all stances): under 15 m head 14 %, limbs 10 %; 15-30 m head 19 %, limbs 21 %; over 30 m head 20 %, limbs 19 %. Target moving vs still made little difference (head 16 vs 17 %, limbs 11 vs 15 %). The "hips" outcome credits one of the four limbs, roughly evenly (part 5 least).

Fits the lock-on rule with the offset names: standing still uses the low base (0.5, heads possible), standing and moving the high one (1.2, no heads), crouched the high one (fewer heads, more limbs). Bots now use this table (runner\bot_runner.py hit_part; head share x 0.5 and only with a settled aim, since a head hit kills).

## Equipment survey (network thread, 2026-11-16 05:46)

From work\sp\data\weapons.json (equipment, placed_explosive and grenade entries), the loadout codec and the captures:

| Item (id) | In bot loadouts today | Use on the wire | Status |
|---|---|---|---|
| M67 frag (121), HE (126) | yes | GrenadeState throw (decoded, FTB063) | done |
| AN-M8 smoke (122) | yes | same throw, no blast | throw not yet used by bots |
| MARK141 flash (123), tear gas (125), Stinger (129) | MARK141 yes | same throw (assumed), no blast damage | needs a capture of the effect on a victim |
| M203 / GL-36 frag (168 / 171), M203 HE (164), ZX25 (172), GS-1 (180) | as primary attachments | launcher round (decoded, FTB064) | done (frag and HE); M203 smoke (166) not used |
| CLAYMORE (153) | no | Clayton killed the client with one (hands-20261116, 133.86 s, field 31 = 153); no new object was created in that capture, only ValveState#1 (class 9) changed at the kill | placement and trigger not decoded: needs a capture of one placement |
| C4 (151), SATCHEL (152), PMN mine (158) | no | not seen | needs a capture |
| MEDKIT (214) | yes | not seen | needs a capture (self or teammate heal, if MP allows it) |
| double_ammo (195), BODY_ARMOR (219) | yes (passive) | none: passive kit (extra magazines; armor untraced in MP, bots use 0) | passive; extra magazines could raise the reserve |
| BINOCULARS (190), DIGICAM (213) | no | not seen | low value |
| MPBOMB (154), MPFLAG (218) | objective items | Bomb / MPFlag app messages (notes above) | objectives step |
| AIRSTRIKE (162), SUPPLYDROP (163) | no | not seen (likely single-player) | skip |

"All that jazz": knife/melee not found in the MP tables; leaning not found; ladders and vaulting are body states 9/10 (climb pair) needing nav ladder data; prone sniping exists (stance 3); weapon pickups are PU May I / PU OK (not decoded). One scripted-host capture covering a claymore placement and trigger, a C4 placement, a medkit use and a weapon pickup would decode all four.

## Lobby start and the human host

Bots press START 5-12 s after joining (manager --ready-min / --ready-max). The game starts the match by itself when the room is full (16), whatever the ready states (manager run 05:05: started at 16 with 8 bots ready). So a full room of 15 bots always starts without the host. For Clayton's flow (he starts the match): fill to at most 14 bots before he presses start, then let the 15th join mid-match, or join the fleet after his start (late joins work, PASS).

## Second game after the lobby: test plan

1. Fleet of 15 in a running match; host ends the game (or the round limit ends it) and the room goes back to the lobby.
2. Expect per bot: GameState major state 1 (lobby) seen, the bot drops its soldier (DeleteNetObject for the Seal) and stays connected with Persona and Blather; ready again after 5-12 s.
3. Host starts game 2: every bot spawns a Seal with the same id (block start + 2), no create refused or collision in the logs (ObjectTable), state_watch sees all 15 soldiers with unit id = seal + 32, kill feed and deaths pass as in game 1.
4. Repeat once more (game 3) to catch anything that only breaks the second time (counters, ids, timers that never reset).
Bot side today: the round reset handles new rounds; going back to the lobby has no handler yet (to add when the test shows what the host sends).

## Utility items (single-player data thread FTB067, docs\sp-data.md section 19)

- Every thrown or placed item is a GrenadeState (0x24 bytes: pos, vel, u16 thrower at +0x18, u8 state at +0x1A, 3 bits); no item type: the receiver builds the projectile from the thrower's current item (FUN_088eec00 -> FUN_08a7a9b4), so field 8 must show it before the create reaches everyone.
- Ids: M67 121, AN-M8 smoke 122, MARK141 flash 123, tear gas 125, HE 126, Stinger 129; C4 151, satchel 152, claymore 153, PMN 158; 156 "killed in an explosion". Fuses: 2.5 / 5.0 / 2.0 / 4.0 / 5.0 / 2.5 s; C4 and satchel 8.5 s. Effects (FUN_08a65fec): smoke 3 for 2 s, flash 0, gas 1, Stinger/M303 8, others 4 (blast stun); flash, gas and stun durations not traced.
- Blast: claymore 7.0 x 150 units, PMN 5.0 x 50, C4 40 x 70. Trigger logic and the C4 detonator not traced.
- Medkit 214 (5 uses); Player Revive (u16 reviver, u16 revived) only on dead soldiers in phase 3 with a rule flag; healing the living not traced. Body armor 219, effect unknown.
- App ids if they follow registration order (verify against captures first): 22 Team Switch, 23 All Switch, 24 Bomb, 25 MPFlag, 26 Alert, 27 Game Signal, 28 Control Point, 29 Support Effect, 30 Freeze Tag, 31 Player Revive, 32 Request Revive.


# Single-player and shared game data for the bots

What was mined from the game's data files and code, where it lives, and how sure each part is. Read only: nothing was changed in the ISO, the unpacked ISO or any PPSSPP install. Game: UCUS-98645 v1.00. Code addresses are Ghidra addresses (image base 0x08804000; runtime = +0x3A00).

## Files

All under `work\sp\`.

| File | Holds |
|---|---|
| `data\weapons.json` | 53 weapons, 39 ammo types, 19 attachments, 6 equipment items: ids, names, magazine, fire delay, fire modes, damage, blast, ranges, per-stance spread |
| `data\combat-model.json` | rules read from the code: damage and falloff, body parts, lock-on hit location, campaign AI trigger timing and under-fire model, animation choice, throw limits, preset chat lines |
| `data\ai-params.json` | `aisystem.rdr`, all of `dynamics.rdr`, `MISSION_AI_PARAMS` of the 14 campaign missions |
| `data\anim-tables.json` | death and hit reaction animation tables (body part x stance x variant) |
| `data\mp-actions.json` | objective actions per map and mode (plant bomb, control points) |
| `data\looks.json` | character customization: 8 character types with every headgear, eyewear, pack, face, torso and pants option, and the network layout |
| `data\characters.json` | character definitions: health per body part for the multiplayer types, health and AI tuning values of every campaign character |
| `data\voice-lines.json` | optional locally generated preset voice and message lines per multiplayer character type (via `scripts\extract_game_data.py --include-voice`; not tracked in git) |
| `data\tactical.json` | derived per-map hints: spawn centres, route, choke points, cover near objectives |
| `data\maps.json` | world numbers, mission numbers and game type codes for every map, with menu name, folder, short id and nav id |
| `tools\loadout.py` | packs and unpacks the 8-byte loadout the game sends; `looks.py`, `chars.py`, `maps.py` rebuild the three files above |
| `tools\weapons.py`, `settings.py`, `anims.py` | rebuild the files above from `PSP_GAME\USRDIR\RUN` |
| `tools\rdr.py`, `dump_all.py`, `survey.py`, `weapdump.py` | settings tree reader, bulk text dump of every settings chunk, chunk listing, raw record view |
| `scripts\DecompAll.java`, `tools\ghidra-run.bat`, `tools\fn.sh` | dump every decompiled function to `work\sp\decomp\` (not tracked), print one function |

Rebuild all tables locally from your own ISO via `python scripts\extract_game_data.py --iso <path-to-UCUS-98645.iso>`, or run the individual tools against an unpacked `PSP_GAME\USRDIR\RUN` folder:

```
python work\sp\tools\weapons.py PSP_GAME\USRDIR\RUN work\sp\data\weapons.json
python work\sp\tools\settings.py PSP_GAME\USRDIR\RUN work\sp\data
python work\sp\tools\anims.py PSP_GAME\USRDIR\RUN work\sp\data\anim-tables.json
```

The JSON files are plain data with no paths in them, so they can ship with the bots.

## Formats found

- **Settings trees (ZRDR, also VALV and APAL chunks):** the chunk starts with the root node itself. Node = u16 type (bit 7 is a flag), u16 count, u32 value; 1 int, 2 float, 3 string offset, 4 list. `work\nav\tools\zrdr.py` reads the root through a pointer and only handles one-child roots; `work\sp\tools\rdr.py` handles all 176 chunks.
- **Text table (STATES.ZDB, LOCZ):** u32 at 0x28 = offset of a sorted table of (CRC32 of the text key, string offset). Keys look like `_30547_ASSAULTRIFLE_UI_MSG`.
- **Weapon table (GLOBAL.ZDB, WEAP `weapons/wep_weapon.rdr`):** a memory image. The header is a row of vectors (begin, end, capacity, byte size), each a list of record offsets: 0x64 weapons, 0x74 ammo, 0x84 equipment, 0x94 attachments. Names are stored as CRC32 of the internal name. Unused bytes hold leftovers of the weapon source text, which gave the field names.
- **Animation set (AUX_GZAN.ZDB, ANMS):** offsets at +0x74, +0x78, +0x7C point to three int[6][3][8] tables.
- **Character definitions (CHAR):** vector of record offsets at +0x24, records of 0x4D4 bytes; fields in `tools\chars.py`. **Customization (CCCD)** and **mission list (MSNl):** see `tools\looks.py` and `tools\maps.py`. **Not decoded:** MSNd (mission scripts and per-spawn AI), ACTN.

## 1. Weapons

Item record header (all kinds): +0x0C name text key, +0x4C description key, +0x18C item id, +0x190 CRC32(internal name). A weapon's firing block is at the pointer in +0x19C:

| Offset | Field | Status |
|---|---|---|
| +0x04 | ammo type index | confirmed |
| +0x08, +0x0C | u16 damage scale x1000, campaign and multiplayer | confirmed |
| +0x0A, +0x0E | u16 explosion scale x1000, campaign and multiplayer | confirmed |
| +0x10 | bits 0-14 magazines, bits 15-30 rounds per magazine | confirmed |
| +0x14 | bits 0-3 fire modes (1 single, 2 two-round burst, 4 three-round burst, 8 auto), bit 4 flag, bits 6-13 multiplayer slowdown x100 | confirmed |
| +0x18 | u16 fire delay ms | confirmed |
| +0x1A | u16 reload time ms (0 = animation length) | from source text |
| +0x1C | u16 first shot scale x1000 | likely |
| +0x1E..0x23 | volume, recoil pct, accuracy, PSP accuracy, PSP accuracy min (each /255), slowdown x100 | from source text |
| +0x24..0x34 | cone dilation scale, max range, effective range, lock range, max speed cone multiplier | confirmed (ranges) |
| +0x64 | three 40-byte stance blocks: stand, crouch, prone | names from source text |

Ammo record: +0x19C/+0x1A0 blast damage x100 (campaign/multiplayer), +0x19E/+0x1A2 blast radius, +0x1A4 projectile speed, +0x1A8 bits 2-16 impact x100 (campaign), +0x1AC bits 1-15 impact x100 (multiplayer), +0x1B0 fuse ms, +0x1B2 value/1000 sent as byte 6 of the Hit message.

Default fire mode: three-round burst if present, else two-round, else auto, else single (FUN_08b1cb20).

Item class comes from the id range (FUN_08b1d188): 4-30 pistol (none in this game), 31-50 SMG, 51-80 assault rifle, 81-90 shotgun, 91-100 machine gun, 101-120 sniper (crossbows and the M1 sit here), 121-134 grenade, 135-142 grenade launcher, 143-150 rocket launcher, 151-163 placed explosive, 164-184 launcher attachment, 190-218 equipment.

Multiplayer values (damage 1.0 = 14 health points; ranges 10 units = 1 m):

| Id | Name | Shown as | Mags x rounds | Delay ms | Modes | Damage | Full / zero range |
|---|---|---|---|---|---|---|---|
| 54 | M4A1 | M4A1 | 10 x 30 | 74 | single, auto | 2.5 | 450 / 800 |
| 51 | M16A2 | M16A2 | 10 x 30 | 74 | single, burst3 | 2.5 | 450 / 800 |
| 58 | AK_47 | AK-47 | 10 x 30 | 99 | single, auto | 3.0 | 450 / 800 |
| 72 | SCAR_H | SFCR-HW | 10 x 20 | 99 | single, burst2, auto | 3.5 | 450 / 800 |
| 73 | SCAR_L | SFCR-LW | 10 x 30 | 99 | single, burst2, auto | 2.5 | 500 / 800 |
| 75 | SHORTY | ATS-86G | 10 x 30 | 79 | single, auto | 3.0 | 450 / 800 |
| 68 | STG_77 | STG 77 | 5 x 30 | 92 | single, auto | 2.8 | 500 / 800 |
| 74 | VEKTOR | SR-22 | 10 x 35 | 79 | single, burst2, auto | 2.5 | 450 / 800 |
| 69 | XM8 | M8 | 10 x 30 | 79 | single, burst2, auto | 2.5 | 450 / 800 |
| 95 | RPK74 | RTK-74 | 4 x 45 | 99 | single, auto | 2.5 | 500 / 800 |
| 91 | M60E3 | M60E3 | 3 x 100 | 109 | auto | 3.0 | 500 / 800 |
| 98 | BROWNING | M1918 | 10 x 20 | 92 | single, auto | 3.0 | 500 / 800 |
| 104 | SASR | SAS-R | 3 x 10 | 300 | single | 3.0 | 1000 / 1000 |
| 107 | L96A1 | L96AW | 5 x 5 | 1799 | single | 5.0 | 1000 / 1000 |
| 110 | M1_GARAND | M1 | 3 x 8 | 500 | single | 3.0 | 1000 / 1000 |
| 102 | M40A1 | M40A1 | 3 x 5 | 1500 | single | 3.0 | 1000 / 1000 |
| 103 | M87ELR | M87ELR | 3 x 10 | 2099 | single | 6.0 | 1000 / 1000 |
| 106 | SR_25 | SR-25 | 3 x 20 | 300 | single | 3.0 | 800 / 1000 |
| 111 | VINTOREZ | VSV-39 | 5 x 10 | 119 | single, auto | 2.0 | 800 / 1000 |
| 37 | 9MM_SUB | 9mm SUB | 8 x 20 | 63 | single, auto | 1.0 | 180 / 400 |
| 34 | F90 | F90 | 4 x 50 | 66 | single, auto | 1.0 | 180 / 400 |
| 31 | HK5 | HK5 | 8 x 15 | 74 | single, burst3, auto | 1.5 | 180 / 400 |
| 39 | MP7 | HK7 | 8 x 20 | 63 | single, auto | 1.0 | 180 / 400 |
| 36 | SKORPION | SK.61 | 5 x 30 | 70 | single, burst2, burst3, auto | 1.0 | 180 / 400 |
| 41 | THOMPSON | M1928 | 3 x 50 | 85 | single, auto | 1.0 | 180 / 400 |
| 40 | UMP | GMP | 5 x 20 | 85 | single, burst2, burst3, auto | 2.0 | 180 / 400 |
| 85 | SUPER90 | M4-90 | 5 x 8 | 699 | single | 3.0 per pellet | 100 / 300 |
| 87 | MAG7 | SG-7 | 5 x 5 | 699 | single | 3.0 per pellet | 80 / 240 |
| 89 | SPAS15 | SPZ-15 | 5 x 6 | 400 | single | 4.0 per pellet | 100 / 300 |
| 108 | CROSSBOW | Crossbow | 10 x 5 | 2000 | single | 4.0 | 300 / 400 |
| 109 | R_CROSSBOW | Repeating crossbow | 5 x 10 | 100 | single | 2.5 | 300 / 400 |

Explosives (blast damage x radius, multiplayer): M67 7.0 x 110 (fuse 2.5 s), HE 9.0 x 100, M203 frag 7.0 x 110, M203 HE 9.0 x 100, GL-36 frag 7.0 x 110, ZX25 airburst 7.0 x 120, GS-1 frag 6.0 x 80, MM-1 7.0 x 110 (12 rounds, 1000 ms), AT-4 and RPG-7 50 x 150 (2000 ms), Claymore 7.0 x 150, PMN 5.0 x 50, C4 40 x 70, satchel 100 x 150. Flash (Mark 141, id 123) radius 150, fuse 2.0 s. Smoke AN-M8 id 122, tear gas id 125, Stinger id 129. Pellet count per shotgun shell and blast falloff inside the radius were not traced.

Other ids: C4 151, satchel 152, Claymore 153, PMN 158, medkit 214, M203 HE 164, M203 smoke 166, M203 frag 168, GL-36 171, ZX25 172, M303 173, GS-1 180, M8-62 shotgun attachment 88, scopes 196-208, suppressors 203/204/206, laser 211.

Spread per stance (degrees; cone starts at base, each shot adds the step, capped at max, recovers per second):

| Weapon | Stand base / max | Crouch | Prone | Step per shot | Recovery |
|---|---|---|---|---|---|
| M4A1, AK-47 | 6 / 14 | 4 / 10 | 2 / 5 | 0.6 | 10 |
| 9mm SUB | 6 / 10 | 2 / 8 | 0 / 6 | 0.2 | 20 |
| M60E3 | 10 / 20 | 5 / 15 | 2 / 10 | 4, 2, 1 | 10, 15, 20 |
| M40A1 | 2 / 5 | 1 / 3 | 0 / 1 | 5, 3, 1 | 10 |
| M4-90 | 10 / 15 | 5 / 15 | 0 / 15 | 5 | 20 |

The field and column names come from the weapon source text. The game uses the column named Crouch for a standing soldier and the column named Stand for a crouched one (section 5). The use of each value in the fire code was not traced.

## 2. Damage and the Hit message

- Sender FUN_088f8738, handler FUN_088f8bd0. Bytes: u16 shooter, u16 victim, u8 weapon item id, u8 int(damage x 2), u8 int(ammo value x 20), u8 body part | flag << 4.
- Damage = weapon scale x ammo impact, with range falloff (FUN_08b0a4a8): full to the effective range, then scaled by (max^2 - d^2) / (max^2 - eff^2), zero past the max range. Attachments carry two range multipliers (all 1.0 in the shipped data).
- Victim (FUN_08a6e5f0, FUN_08b1070c): health lost = max(0, damage x 14 - armor x 0.99). Part 0 (head) and part 3 (torso) kill at zero; other parts have their own health (section 10).
- Campaign only: damage to the player's side is multiplied by 0.35 / 0.55 / 0.85 / 1.5 by difficulty.

## 3. Where a locked-on shot lands

FUN_08a697ec picks the bone a locked shot is aimed at from a score:

`score = (2 x min(1, dist / lock range) - 1) x range_mult + min(1, shooter speed / 6) x shooter_move_mult + min(1, target speed / 6) x target_move_mult + concealment x concealment_mult + stance base`

Head if score <= head max, chest if <= chest max, hips if <= hips max. Multiplayer values: head 0.4, chest 1.5, hips 3.0, range 0.2, shooter movement 1.5, target movement 0.3, concealment 0, stance base 1.2 stand / 0.5 crouch / 0.2 prone. A crouched shooter who is moving counts as standing.

What that means in a match, after the posture check in section 5: the base values are picked by posture index and their names are offset by one. A standing soldier is posture index 1 and gets the 0.5 value, a crouched soldier is index 0 and gets the 1.2 value, prone is index 2 with 0.2. So standing still gives head hits on targets inside a quarter of the lock range and chest hits beyond, crouching gives chest hits, and movement pushes hits down to the hips. Real hits measured by the network thread agree: standing still credits head 18%, torso 67%, limbs 15%; standing and moving credits the torso; crouched gives fewer heads and more limbs. A "hips" result credits a limb, weighted 25 / 30 / 29 / 16 percent for parts 1 / 2 / 4 / 5.

## 4. Campaign AI behaviour

Confirmed in code:

- **Trigger timing (FUN_08aab1a8).** After each burst the AI draws a pause, then holds the trigger for a drawn time. Automatic weapon with the target beyond 1.2 x effective range: single shots, pause 0.15-1.30 s, hold 0.15-0.25 s. Inside that range: pause 0.5-1.0 s, hold 0.5-1.0 s (enemies go full auto half of the time and burst mode otherwise; SEAL teammates use burst mode). Sniper class: pause 1-3 s, hold 0.15-0.5 s. Shotgun: pause 1-3 s, hold 0.25-0.5 s. Launchers: one shot every 8 s.
- **Under fire (FUN_089ef574, `aisystem.rdr`).** Each hit adds 2.5 to an under-fire level, each near miss adds 2.0 x (1 - distance / range). Above 1.5 the AI reacts and its courage drops. Cover search: travel up to 25 units when attacking, 30 when defending, enemies considered out to 200.
- **Mission tuning.** Every campaign mission sets stealth factor 0.40-0.65, respawn time 7 s, footfall noise 1.0, event range 1.0.
- **Throws.** Max 700 units standing, 600 crouched, 2.5 s hold for full distance, auto throw at 3.75 s.

From data only:

- AI aim error cone 0-24 degrees, SEAL teammates up to 13 (`dynamics.rdr`). The values are loaded but no reader was found, so they may be unused on PSP, where shots go through the lock-on score above.
- Accuracy additions: standing -0.1, crouching 0, prone +0.1, moving up to -0.25.
- Turn rates: max 1.5, factors 1.2 stand / 0.9 crouch / 0.6 prone.

Per-character accuracy, reaction time, sight and courage are in section 11. The AI's aim is a hit chance per shot, which is why the aim error cone values have no reader.

## 5. Death and hit animations

- The victim's own game picks the animation and sends it. Death (FUN_08a6d948 -> FUN_08a67f84 -> FUN_08a68128): index = body part x 24 + stance x 8 + random variant, read from the death table. Head has 4, 3 and 3 variants in posture rows 0, 1 and 2; torso has 7, 4 and 2; a limb hit uses the torso row. Fallbacks: torso row, then standing row. Valid codes: head 0-3 (row 0), 8-10 (row 1), 16-18 (row 2); torso 72-78, 80-83, 88-89.
- Hit reaction (FUN_08a7495c): same index formula on the hit reaction table, which holds a light and a heavy reaction per row; the heavy one is drawn with a per-character chance and always for explosions. Prone has a single reaction.
- Shot direction and weapon do not affect the choice. The variant is random (seed x 0x343FD + 0x269EC3).
- The index travels in SealState field 36, the action record (5 bytes at +0x54): `[state, arg, counter and flags, u16]`. State 11 = dead with arg = death index (FUN_08a716d8 -> FUN_08a65580); state 25 = hit reaction with arg = reaction index; state 15 = thrown by a push (FUN_08a2a51c, only when a push is pending; a push is set by explosions, melee and shotguns, item ids 81-90; arg packs direction and strength); 2 = stand, 1 = crouch, 3 = prone (from real player traffic measured by the network thread: state 2 at every spawn, 94% of play time and the only state at full run speed; an earlier version of this file had 1 and 2 the other way round from reading the receiver alone); 13 = airborne, falling (FUN_08aaf6a8, ground physics); 39 bomb. Reload is not a state: it is bit 2 of the third byte (bit 3 = variant, FUN_08a6f4d4) with the state left at the stance. The low 2 bits of that byte are the change counter.
- Receiver (FUN_08a245c8 -> FUN_08a2bb60): while the pending state is 15 nothing replaces it; while 11 only 11 or 15; while 25 only 25, 15 or 11. A repeated state id is ignored unless it is 11, 18, 25 or 47.
- A remote copy is killed when a health byte brings head or torso to zero (FUN_08a5d108 -> FUN_08a6d948), or silently by bit 0x40000000 of the status word at +0x10. Neither plays an animation on a remote copy; the fall comes only from state 11.
- The death and hit reaction code is body part x 24 + posture index x 8 + variant, and the posture index is the value the receiver derives from the body state: state 1 -> 0, state 2 -> 1, state 3 -> 2 (FUN_08a24490, FUN_08a2177c). With state 2 being the standing state in real traffic, a standing soldier's codes come from row 1: torso 80-83, head 8-10. Row 0 (torso 72-78, head 0-3) then belongs to state 1, crouch. `anim-tables.json` keys its rows by posture index 0, 1, 2 for that reason; the earlier stand and crouch row names were my assumption and are removed. Confirmed by real play (network thread): standing deaths sent codes 80, 82, 9 and 8, a standing flinch sent 80 and a crouched death sent 78.
- Settled by a posture read on live bodies (network thread): a standing soldier reads posture index 1 with flag 0x400000 clear. The game's data names are therefore offset by one. The weapon source text orders each gun's stance blocks STANCE_STAND, STANCE_CROUCH, STANCE_PRONE as blocks 0, 1, 2, and the lock-on rule names index 0's value standing, but the game picks both by posture index (FUN_08a2177c -> FUN_08b1c858), so a standing soldier uses the block and base value named crouch and a crouched soldier (index 0) the ones named stand. `weapons.json` keeps the source text names and says so in its `stance_blocks` note. Still unread on a live host: the indexes while moving, crouched and prone, and what sets flag 0x400000 (index 1 falls back to block 0 while it is set).
- FTB027 said the animation is chosen on every machine and not sent. That was wrong for remote soldiers and is corrected here.

## 6. Other

- **Objectives.** Demolition: `MPBOMB` actions at `terrorist_tent` and `seal_tent`, range 15, elevation 15, text PLANT BOMB. Control and Target modes: `MPCTRLPOINT`, range 15. 12 multiplayer maps, 149 actions in `mp-actions.json`.
- **Preset chat.** Taunts: "YOU COULDN'T HIT A BUS STUCK IN TRAFFIC.", "I'LL MAKE THIS AS PAINFUL AS POSSIBLE.", "YOU'RE GOING TO NEED A LOT MORE BACKUP." Team messages: CLEAR THE AREA, COVER ME, DEFUSE BOMB, PROTECT THE HOSTAGE, FIRE AT WILL, I'VE GOT POINT, HOLD YOUR FIRE. Announcements for bomb, intel and control point events are in STATES.ZDB.
- **Stun defaults.** Gas, Stinger, OC, flashbang and explosion stun durations are read from `dynamics.rdr` keys that the shipped file does not set; the code defaults were not read.

## 7. Looks (character customization)

- Source: CUSTOMCH.ZDB, chunk CCCD. Names resolve through STATES.ZDB.
- On the network the look is SealState field 35 (18 bytes at +0x34), nine u16: `[0]` character type index, `[1..5]` model option for slots 0-4 (headgear, eyewear, back, belt, pouches), `[6..8]` texture option for slots 0-2 (torso, pants, face). An index at or past the option count is ignored (FUN_08a44ac0). `docs\net-interface.md` called this field "kit"; it is the look.
- Character type index: 0 Heavy SEAL, 1 Normal SEAL, 2 Delta Female, 3 Ghillie SEAL, 4 Light Mercenary, 5 Normal Mercenary, 6 Female Mercenary, 7 Ghillie Mercenary (`terr_casual_mp`). This is not the order of the mission files.
- Option counts: normal and heavy types 60 headgear, 12-13 eyewear, 7 back, 10 belt, 7 pouches, 11-15 faces, 12-14 torsos, 11-14 pants. Female types have no back slot and 4-5 faces. Ghillie types have eyewear, 2 back options and 4 faces only. The "Empty" entry sits last for headgear and eyewear and first for back, belt and pouches.

## 8. Loadout encoding

- SealState field 34 (12 bytes at +0x48) is the loadout: 8 packed bytes, then a u16 character definition index that the receiver overwrites, then zero. `docs\net-interface.md` called this field "look".
- Two little-endian u32 (builder FUN_08b1afe0). Word 0: bits 0-4 primary index, 5-10 and 11-16 primary attachments, 17-22 and 23-28 secondary attachments. Word 1: bits 0-5, 6-11, 12-17 equipment, 18-21 secondary index.
- Indexes are positions in the weapon table: primaries 0-20, secondaries 0-12, equipment 0-18 (13 weapon-type items, then the 6 gear items), attachments 0-18. They are in `weapons.json` as `slot` and `loadout_index`. Empty attachment slots hold EMPTY_ATTACH_PRIM (17) or EMPTY_ATTACH_SECO (18); empty equipment holds EMPTY_EQUIP (18).
- The game's default loadouts sit in the weapon table header (`default_loadouts` in `weapons.json`): SEAL = M16A2 with M203 frag and low power scope, HK5 with light suppressor, M67, AN-M8, medkit. Mercenary = AK-47 with GL-36 frag and low power scope, 9mm SUB with suppressor, M67, AN-M8, medkit.
- On the owning machine the selected loadouts live in the character definition at +0x378 (four slots of 8 bytes) and in a per-team pair at 0x08D67950.

## 9. Kill feed and kill credit

- Two fields on the victim drive both: field 10 (u16 at +0x2E) killer object id, 0xFFFF while alive; field 31 (u8 at +0x61) killing weapon item id, 0xFF while alive.
- FUN_089e5350 prints a line whenever either field is written while both are valid: "$1 fragged $2 with $3" (killer, victim, weapon name), "$1 commits suicide with $2" when killer is the victim, "$1 was killed in an explosion" for weapon 0x9C, "$1 falls to their death" for 0xFD, "$1 ran over $2" for 0xFC.
- The weapon name is found by item id in the weapon list, then the attachment list; an unknown id prints an empty name.
- The owner writes the weapon first, then the killer (FUN_08a71ee0), and resets both on respawn (FUN_089e0f20). Without the reset the next death prints nothing (same values) or prints with the old weapon.
- FUN_08a6e9c4 counts the kill and the death from the same fields and ignores a repeat of the same killer id until the reset.
- Only the machine that owns the victim applies Hit damage (FUN_088f8bd0); every other machine applies zero.

## 10. Health per body part

- Multiplayer types, all eight alike: head 7, torso 140, each limb 21 points, no armor. With a rule variant on, the second set applies: head 7, torso 70, limbs 14 (which menu rule sets it was not traced; Elite Mode is the likely one).
- A hit on the head or a limb takes from that part first; what is left over goes to the torso (FUN_08a6e5f0). Head at zero is death, so any bullet to the head kills.
- Torso hits to kill at full damage: M4A1 and M16A2 4, AK-47 4, HK5 7, 9mm SUB 10, snipers at 3.0 damage 4, L96AW 2, M87ELR 2.
- Campaign enemies: head 7, limbs 7, torso 56-84 (some 140). SEAL teammates: head 42-70, torso 196-224.
- Health bytes on the network are fractions of the maximum: +0x47 head, +0x5B torso, +0x5C part 5, +0x5D part 4, +0x5E part 2, +0x5F part 1.

## 11. Campaign character AI values

Each character definition carries an AI parameter block at +0x3A8: a mask of which fields are set, then floats. Each spawn has the same block; FUN_08b02054 merges them and the spawn's value wins when its bit is set. Values per character are in `characters.json`.

| Offset | Name | Values | Status |
|---|---|---|---|
| +0x3AC | accuracy | 0.4-0.9 | confirmed: hit chance per shot (FUN_08a85718, FUN_089f5b4c) |
| +0x3B0 | courage | 0.6-2.0 | confirmed: starting courage (FUN_089ef520) |
| +0x3BC | awareness scale | 0.9-1.25 | likely; multiplied by a difficulty factor |
| +0x3C0 | sight range | 400-1000 units | confirmed |
| +0x3C4 | view half-angle | 45-90 degrees | confirmed (applied x 1.3) |
| +0x3D0 | aggression | 0.5-1.0 | likely: cover and peek timing (FUN_08abb59c) |
| +0x3D4 | near-miss radius | 70 | confirmed |
| +0x3DC | reaction time | 0.1-0.5 s | likely: time in view before a target counts as acquired (FUN_08a89688) |
| +0x3B4, +0x3B8, +0x3C8, +0x3CC, +0x3E0 | unknown | | |

- **Aim is a hit chance, not a cone.** Chance per shot = clamp(difficulty accuracy factor x accuracy, 0, 1), x 0.7 when the shooter is moving, x 0.5 when the target is prone; SEAL teammates use factor 1.5. Typical enemy: 0.45 accuracy x 0.5 = about 1 shot in 4.
- **Difficulty table** at 0x08CC4028: six rows of nine factors, row chosen by a mission value (default row 2). Column 0 accuracy (0.5 to 1.25), column 3 awareness, column 6 sight range (0.85 to 1.15). Full table in `combat-model.json`.
- **Cover and movement.** The campaign AI fights from cover points in the nav data (FUN_08abb59c). Extra time behind cover = (1 - aggression) x 2.0 s; how far it advances scales from 0.5 (timid) to 1.2 (aggressive). No strafing routine was found.
- Not located: where the per-spawn blocks are stored in the mission script data.

## 12. Map and mission ids

`maps.json` lists every world and mission. Multiplayer maps:

| World | Menu name | Folder | Short id | Nav id | Base mission |
|---|---|---|---|---|---|
| 21 | Bad Habit | HEROIN_COMPLEX_MP | MP53 | heroin-complex | 30 |
| 22 | Tripwire | WATER_RIG_MP | MP56 | water-rig | 40 |
| 23 | Siege | FORT_MP | MP58 | fort | 50 |
| 24 | Surge | DAM_MP | MP55 | dam | 60 |
| 25 | Cutoff | BORDER_TOWN_MP | MP60 | border-town | 70 |
| 26 | Frosty's Revenge | SOVIET_BASE_MP | MP59 | soviet-base | 80 |
| 27 | Silent Canyon | POPPY_FIELD_MP | MP52 | poppy-field | 100 |
| 28 | Getaway | VILLA_MP | MP54 | villa | 120 |
| 29 | Market Day | MP_MOROCCO_MARKET | PM11 | morocco-market | 130 |
| 30 | Rockslide | MP_MOROCCO_ROCKSLIDE | PM12 | morocco-rockslide | 140 |
| 36 | Rift | MP_CHILE_NEIGHBORHOOD | PM32 | chile-neighborhood | 210 |
| 38 | Thin Ice | MP_POLAND_WINTER | PM41 | poland-winter | 230 |

Mission number = base + 1 demolition, + 2 extraction, + 3 free for all, + 4 intel grab, + 5 suppression, + 7 target, + 8 tug of war. Game type codes: 2 demolition, 3 target, 5 extraction, 6 suppression, 13 free for all, 14 control (tug of war), 15 capture the flag (intel grab). The world id is 0x05040000 + world. Which of these numbers the lobby packets carry is not confirmed; the list has them all.

## 13. Objectives in code

**Demolition and Target (the bomb).** Confirmed in code.

- The host owns one bomb object, `BombObject` / BombState, 20 bytes: f32 x, y, z; u16 holder object id; u16 second soldier id (planter or defuser); u8 state. It is written by the host on every change (FUN_088ecab8).
- A client asks for a change with the "Bomb" app message, 16 bytes, sent to the host only (FUN_088fabac): f32 x, y, z; u16 the asking soldier's object id; u8 requested state. The host handles its own requests through the same function (FUN_088ed754).
- States and the rule the host applies to each request:

| Request | Meaning | Accepted when |
|---|---|---|
| 1 | dropped at position | bomb is carried (2) and the sender is the holder |
| 2 | picked up by sender | bomb is on the ground (1) |
| 3 | planted at position | bomb is carried (2) and the sender is the holder |
| 4 | defused by sender | bomb is planted (3) |
| 5 | exploded or target destroyed | Target mode only by request; in Demolition the host sets it itself when the bomb is planted and the fuse runs out |
| 6 | position update | bomb is on the ground (1) |
| 0 | reset to position | Target mode only |

- Who asks: pickup FUN_08a5e9a0 (walking onto the bomb; in game type 1 only a soldier of the carrying side), drop at death or on the DROP BOMB action (08a5.c, state 1), plant FUN_08a795a4 when the carrier finishes placing item 0x9A (154, MPBOMB) at an `MPBOMB` action point (range 15, elevation 15 units), defuse FUN_08a5eaa4.
- Fuse: 30 seconds by default (0x1E, set when the bomb object is created); the host starts the detonation timer at the plant.
- Plant and defuse times and ranges are in section 17. Not traced: the score and round-end step after the explosion or defuse (these run in the mode's rule script, `rules_demolition.rdr`).

**Intel grab / capture the flag.** "MPFlag" app message, 16 bytes (FUN_088fac60): f32 x, y, z; u16 soldier object id; u8 state; u8 flag index. States 2, 3 and 4 are handled (FUN_08901a30, FUN_08903284); their meanings were not traced. Flag nodes in the soldier model are `flag_seal` and `flag_terr`.

**Control points (tug of war, target-style capture).** "Control Point" app message, 4 bytes (FUN_088fadc4): u16 point index, u8 team. The host sets the owner value of that point to 2 - team and recounts (FUN_088c82f0). Points are `MPCTRLPOINT` actions, range 15 units. Owner and progress are replicated as values named `CONTROL_POINT_OWNER_n` and `CONTROL_POINT_PROGRESS_n`.

**Extraction, suppression, free for all.** No mode-specific app message was found. Suppression and free for all need none; extraction and hostages were not traced.

## 14. Game settings

- Setting names and their index (FUN_0889e184): 0 MissionNumber, 1 Respawn, 2 MaxRounds, 3 RealisticMode, 4 RoundTime, 5 TimeOfDay, 6 Weather, 7 SniperRifles, 8 Pistols, 9 Shotguns, 10 SubmachineGuns, 11 AssaultRifles, 12 RangedExplosives, 13 Grenades, 14 MachineGuns, 15 Mines, 16 FriendlyFire, 17 RespawnKillLimit, 18 RespawnTimeLimit, 19 ScoreType, 20 MaxPlayers.
- The map is chosen by mission number (section 12): Silent Canyon Demolition is 101.
- In the lobby's game record the settings are packed per map slot, 12 bytes each, starting at +0x1B4, with the current slot index in the byte at +0x1B1 (read by the lobby screen, FUN_08837ac4 and FUN_0883430c):

| Where | Bits | Setting | Status |
|---|---|---|---|
| byte 0 | all | mission number | confirmed |
| word 0 | 8-11 | max rounds | confirmed |
| word 0 | 12-13 | a 4-way choice (not identified) | |
| word 1 | 0-4 | round time, minutes | confirmed |
| word 1 | 7-8 | respawn style, 0 = off | confirmed |
| word 1 | 16 | friendly fire | likely |
| word 1 | 9-15, 17-19 | weapon classes allowed; all set = default weapon mode | likely |
| word 1 | 5 | not identified | |
| word 2 | | not identified | |

- Check against a capture: a default Silent Canyon Demolition game (11 rounds, 6 minutes, respawn off, friendly fire off, default weapons) should show the bytes `65 0B` at the start of the slot and `06` as the low byte of the next word.
- The "Game Signal" app message is 20 bytes; byte +0x0F is its type (1, 2, 3 = game phase signals, 4 = join refused with a reason in the u16 at +0x0C: 1 wrong password, 2 too many spectators, 3 full or locked, 4 closed clan game) and byte +0x10 carries the current map slot.
- Not traced: where this record travels on the wire, and the bit for each weapon class.

## 15. Round and match flow

Only partly traced.

- The match state object is at 0x08D02F80 (pointer): +0x110 phase (3 = round in play), +0xD8 round timer, +0xCC bomb detonation timer, +0xC0 fuse started. The bomb logic runs only in phase 3.
- Defaults: 11 rounds, 6 minute rounds, bomb fuse 30 seconds, respawn off.
- HUD texts: "STARTING ROUND %d OF %d", "PLAYING TIEBREAKER ROUND", "Respawn In %d".
- On respawn the owner's game resets health, the killer and weapon fields and the alive flag (FUN_089e0f20, section 9).
- Spawn points per team and map are in the nav data (`work\nav`, spawn records with side and group).
- Not traced: what ends a round, the reset trigger between rounds, and scoring. They run in the per-mode rule scripts (`rules_*.rdr`, compiled, not decoded).

## 16. Preset voice lines and the Message app message

- "Message" (app 9), 6 bytes (handler FUN_088f9928): s16 sender object id, s16 target, s16 line id. Target -1 = everyone, -2 and -3 = one team each, any other value = that soldier's object id. The receiver plays the line on the sender (FUN_08aa08dc -> FUN_08aa55bc) and prints "name : text".
- Lines come from the sender's character definition (vector at +0x4B8 of 20-byte records: line id, text key hash, sound hash). `work\sp\data\voice-lines.json` lists them for the eight multiplayer types (tool `voice.py`).
- Same on every type: 3 FIRE AT WILL, 6 HOLD YOUR FIRE, 23 CLEAR THE AREA, 54 WE'VE GOT CONTROL OF A HOSTAGE, 56 COVER ME, 57 DEFUSE BOMB, 58 PROTECT THE HOSTAGE, 59 I'VE GOT POINT, 82 DEFUSE SUCCESSFUL. 49 (ENEMY KILL) and 50 (GRENADE KILL) are played by the game on the killer after a kill.
- Taunts 70, 71, 72 differ per character type (for example Normal SEAL: "He's pushin' up daisys!", "Hooyah!", "How's the view from down there?").
- Line ids 65-69 are the player's own five taunt texts (the defaults include "YOU COULDN'T HIT A BUS STUCK IN TRAFFIC.").

## 17. Bomb timings, ranges and flag states

- Plant and defuse both run a 5.0 second countdown (set in FUN_08a3d54c, counted down in FUN_08a3cf84); at zero the game sends the plant (state 3) at an MPBOMB point or the defuse (state 4) when the bomb is planted.
- The bomb is picked up through the normal item pickup (pickup type 13 in the handler at 089d.c, which calls FUN_08a5e9a0). Ranges from `dynamics.rdr`: pickup 15 units, action 25 units, bomb defuse 25 units sideways and 25 up or down. Plant points have their own range of 15 units.
- Flags (intel grab), "MPFlag" request states (sender FUN_08901280): 1 back at its base, 2 picked up by the sender (the flag then reads as carried, 3), 4 dropped at a position (then on the ground, 5), 6 captured. Flags are picked up through the same item pickup (types 11 and 12).

## 18. Per-map tactical hints

The mission files hold no sniper, cover or choke data for multiplayer maps; they give spawns, objective points and zones, which the nav data already has. `work\sp\data\tactical.json` (tool `tactical.py`) derives, per map and mode: each side's spawn centre, the objectives, the walking route between the spawn centres and its length, the narrowest stretches of that route (choke points), and cover cells 40 to 150 units from each objective. It also lists up to 10 sniper spots per map and mode: cells next to an obstacle (cover at hand) that see at least three of the route samples, choke points and objectives at 300 to 1200 units, tested with the line of sight mesh in `work
av\los` (range floor 200 units on Market Day, Getaway and Tripwire, which have few long lines). Each spot has the count it sees, its longest sight line and the nearer side. All of these are computed hints, not game data, and are untested in play.

## 19. Grenades, placed explosives, medkit, weapon switch (partly traced)

**Thrown and placed items share one network object.** GrenadeState, 0x24 bytes: f32 position x, y, z; f32 velocity x, y, z; u16 thrower's soldier object id at +0x18; u8 state at +0x1A (3 bits, copied into the projectile's flags). Confirmed in code.

- The object carries no item type. On creation the receiver builds the projectile from the thrower's weapon holder (FUN_088eec00 -> FUN_08a7a9b4), so the type is whatever item the thrower holds at that moment: field 8 of the thrower must already be the grenade's item id. That is the only thing that separates a smoke, flash or gas grenade from a frag on the wire.
- Position and velocity updates move the receiver's copy; when the velocity falls under about 0.3 units the copy is set to rest (FUN_088eecc4). Deleting the object removes the receiver's copy (FUN_088eeea4 -> FUN_08b0f5c4).
- Fuse and blast come from the ammo table on every machine (`weapons.json`, `fuse_ms?` and blast fields): M67 2.5 s, Mark 141 flash 2.0 s, AN-M8 smoke 5.0 s, M7-A3 tear gas 4.0 s, Stinger 2.5 s, HE 5.0 s; C4 and satchel 8.5 s; claymore and PMN have no fuse (triggered).
- What the blast does to a soldier is chosen by the item id (FUN_08a65fec): 122 smoke = effect 3 for 2.0 s; 123 flash = effect 0; 125 tear gas = effect 1; 129 Stinger = effect 8; 173 M303 = effect 8; 174 = effect 9 for 20 s; other explosives = effect 4 (blast stun). Effect timers sit at soldier +0x9D8 (ten slots, cleared on respawn). The durations for flash, gas, Stinger, pepper and blast are read from `dynamics.rdr` keys the shipped file does not set, so their real length was not found.
- Kill feed ids are the item ids: M67 121, HE 126, C4 151, satchel 152, claymore 153, PMN 158, M203 frag 168, GL-36 171; 156 prints "was killed in an explosion".
- Not traced: how the claymore and PMN decide to fire, the C4 detonator, how blast damage reaches a remote victim, and what state values 1, 2, 3 mean beyond the network thread's "1 flying, 2 done".

**Medkit and revive.** The medkit is item 214 (5 uses). Two app messages exist: "Player Revive", 4 bytes (u16 reviver object id, u16 revived object id; FUN_088fb28c revives the named soldier on its owner when it is dead, only in round phase 3 and only when a rule flag is on), and "Request Revive" (u16 soldier, shows the request). Healing a living player and what the medkit sends for that were not traced.

**Body armor.** Equipment id 219, loadout index 17. Armor is a per-part point pool beside health (character definition +0x424; campaign characters carry up to 77 torso armor points, multiplayer types 0). What the item adds in multiplayer was not traced.

**Weapon switch.** Field 8 of SealState is the current item id; the receiver applies a change at once (FUN_08a77e50). `dynamics.rdr` has `min_running_chgweapon_speed` 2 and `min_running_reload_speed` 2. The timing of the switch animation and any body state used were not traced.

**App message ids.** If wire id = registration order (FUN_088fb4a8), the list ends: 22 Team Switch, 23 All Switch, 24 Bomb, 25 MPFlag, 26 Alert, 27 Game Signal, 28 Control Point, 29 Support Effect, 30 Freeze Tag, 31 Player Revive, 32 Request Revive. Check one against a capture (Bomb is the easy anchor). Layouts: MPFlag 16 bytes (f32 x, y, z; u16 soldier; u8 state; u8 flag index), states in section 17; Control Point 4 bytes (u16 point index, u8 team), section 13.

## Open items

Everything below is untraced or unconfirmed as of FTB067. Starting points are in brackets.

Explosives and items
- Claymore and PMN: what makes them fire (owner side proximity test, trip direction, arming delay). [item ids 153, 158; ammo flag bit 1 on PMN; projectile flags at +0x34]
- C4: the detonator action and what it sends. [item id 151, deploy type PLACE_WALL]
- How blast damage reaches a remote victim (a Hit per victim, or each owner computing its own). [FUN_08b08318 gives blast damage; FUN_08a2a51c is the push]
- Blast falloff inside the radius; pellets per shotgun shell.
- GrenadeState state values 1, 2, 3 beyond "1 flying, 2 done".
- Medkit: healing a living player, what is sent, how much it restores. [item 214, medkit_ammo; "Player Revive" and "Request Revive" are known]
- Body armor: how many armor points the item adds in multiplayer and to which parts. [equipment id 219; armor pool at character definition +0x424; rule in FUN_08b1070c]
- Weapon switch: animation time, any body state used, when field 8 changes relative to the animation. [FUN_08a77e50; `min_running_chgweapon_speed`]
- Effect durations for flash, tear gas, Stinger, pepper and blast stun: the `dynamics.rdr` keys are absent from the shipped file; measure in play. [FUN_08a65fec, timers at soldier +0x9D8]

Postures and aiming
- Posture indexes while moving, crouched and prone on a live host; what sets flag 0x400000 at soldier +0x324.
- Speed units in the lock-on score (`targetLockMovementSpeedFull` 6).
- Which limb each of parts 1, 2, 4, 5 is.
- Use of each per-stance spread value in the fire code.

Rules and settings
- Rule scripts (`rules_*.rdr`): round end, reset and scoring per mode. The coordinator set this aside because the host runs them.
- Where the game settings record travels on the wire; the weapon class bits; word 0 bits 12-13 and word 2.
- Which menu rule switches multiplayer to the second health set (torso 70).
- Extraction and hostages; MPFlag states are from call sites, not yet checked against a capture; app message ids by registration order need one capture as an anchor.

Campaign AI
- Five unnamed AI values, the storage of per-spawn AI blocks, the remaining difficulty table columns.

Data
- Names of 8 minor items and ammo types (hash not matched); they have ids and stats in `weapons.json`.
- `tactical.json` chokes, cover and sniper spots are computed and untested in play.

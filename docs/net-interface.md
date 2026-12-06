# FTB2 net interface

What a bot must send and receive to appear in an FTB2 (UCUS-98645) ad hoc game, and what the PPSSPP-level transport must provide.
Status markers: **KNOWN** (read from code), **LIKELY** (strong evidence, unconfirmed), **UNKNOWN** (needs capture).
Source notes: `work\re\notes\phase2-net.md`.

Last update: 2026-11-16, FTB009: the 2-player captures decoded field by field with work\bots\net\ftb2proto (section 2d is the reference now; 2a is the first reading).

## 0. Switches (brain\switches.py; switches.json next to the bots folder or FTB2_SWITCHES turns any off)

| Switch | Default | What it does | FTB |
|---|---|---|---|
| range_gate | on | no rounds past 0.85 x the weapon's max range | 120 (A) |
| long_taps | on | 2-4 round taps past 30 m for automatic weapons | 120 (A) |
| decks | on | walk under decks (a cell with floor only on another level) | 120 (A) |
| wall_slide | on | a blocked step slides along the wall | 120 (A) |
| stuck_recovery | on | stuck handling (the staged fail-safe when watchdog is on) | 120 (A) |
| wall_clearance | on | picked points keep 2 m from walls | 120 (A) |
| base_cap | on | at most 2 bots hold their own base | 120 (A) |
| short_holds | on | holds 10-20 s (campers and snipers 30-45 s) | 120 (A) |
| crouch_campers_only | on | outside fights only campers and snipers crouch | 120 (A) |
| keep_destination | on | a lost path is planned again, not a new destination | 120 (A) |
| stall_limit | on | guards take another angle every 15-40 s | 120 (A) |
| wall_rules | on | no rounds, Hits or live aim through the collision mesh; Hits claimed only with a clear line at the claim from the live eye AND from the eye other screens show (last sent position and stance), on a running target only with a position under 0.3 s old; no round in a stance not yet shown | 122, 150, 163 |
| plant_edge | on | plant from beside the tent | 121 (B) |
| refused_plant | on | 2 unanswered plants mark a spot bad | 121 (B) |
| diagonal_spells | off | diagonal moves in spells | 121 (B) |
| mesh_steps | on | no step into clutter the mesh has and the grid lacks, tested at the target floor (FTB151) | 123, 151 |
| watchdog | on | staged fail-safe for a bot wanting to move and making no progress | 123 |
| last_alive | on | the last bot alive on a team does not hold or camp | 123 |
| single_grabber | on | one bot per team goes for a lying bomb, one covers it within 10 m, hand-off after 8 s; one escort for a carried bomb | 131 |
| unfreeze | on | yields 1 s then 3 s without; easing never under the stick dead zone; the fail-safe counts a held move the sticks would push (not drifts, not yields: FTB151) | 131, 151 |
| steady_steer | on | the stick and heading contract (4a); slides end past corners (FTB156) | 132, 156 |
| mesh_paths | on | nav cells whose centre the mesh fills are out of both grids, slopes kept; a map the mask would cut keeps every cell (Bad Habit, Tripwire) | 151, 161, 164 |
| smooth_send | on (with FTB133) | the send beat and the body of 2l | 126, 133 |
| goal_progress | on | the fail-safe counts moving without the way left along the path getting shorter as not moving | 158 |
| site_reach | on | a carrier plants on any checked spot or inside the site's accepted reach; proven spots first; tent nodes in pockets are no spots; at most 3 places per carry | 160, 162 |
| smooth_height | on | floor height blended between joined cell centres (no sinking into slopes) | 165 |
| off_grid_exit | on | off the nav grid a bot walks straight to the nearest walkable cell centre first; a third brain reset at one place moves it onto that centre | 172 |
| mesh_edges | on | grid edges a body cannot cross leave the planner and the smoothing; edges that would cut anything off go back | 172 |
| slide_ends | on | a wall slide goes toward the side where the wanted way opens sooner | 172 |
| two_way_body | on | the mask keeps the main two-way body (directed links) whole: lost pieces of 30+ cells joined back both ways, smaller ones out | 172 |
| carrier_delivers | on | the bomb carrier only delivers (and the hostage walker only extracts); no defend or guard beside him | 173 |
| learned_mask | off | refusals learned by the fleet take cells out of the nav (off: counted only) | 166, 172 |
| lanes | off | routes across the map claimed per team | 124 |

Not switches: bots never type chat (app 10; FTB128); voice presets and taunts stay.

## 1. Transport requirements (for the ad hoc transport library)

| Item | Value | Status |
|---|---|---|
| Adhocctl product code | `UCUS98645`, product type 0 | KNOWN |
| Adhocctl group name | `SOCOMPSP` (exactly 8 bytes, no NUL) for gameplay | KNOWN |
| sceNetAdhocMatching | **not used** for gameplay (only Init/Term are called, by the PtpFtp helper). No hello/opt data, no matching mode, no maxnum | KNOWN |
| Gameplay socket type | PDP (UDP-like), nonblocking send/recv (flag 1), buffer 0xFFF3 | KNOWN |
| Gameplay PDP port | **3658** (0x0E4A). Seen live as UDP 127.0.0.1:13658 on PPSSPP (3658 + PortOffset 10000). Only PDP socket; already open at the Ad Hoc Login screen and kept through the briefing room and game lobby | KNOWN (live) |
| PTP | not used for gameplay. PTP port 1 (listen, backlog 1) and PDP port 777 belong to the Sony PtpFtp / Game Sharing helper only | KNOWN |
| Peer addressing | by 6-byte MAC; PdpSend takes dst MAC + port | KNOWN |
| adhocctl calls used | Init, AddHandler, Connect, Disconnect, DelHandler, Term, GetParameter. Never GetPeerList / GetNameByAddr | KNOWN |
| Who sends first | The **client**. On entering the Ad Hoc Lobby it opens PDP 3658 and broadcasts a 160-byte query to ff:ff:ff:ff:ff:ff:3658 about every 30 s; the host answers to the client's MAC and the game appears in the Join list. A host alone sends nothing | KNOWN (live) |
| Keepalive | client -> host `ab 82 02 00 02 20` every 0.5 s, host answers `20 83 02 00 02 20` | KNOWN (live) |
| Nickname source | adhocctl/system nickname; "UNKNOWN NICKNAME" fallback | LIKELY |

On PPSSPP with a 127.0.0.1 server: instance N is 127.0.0.N, MAC for N>1 is six bytes of N (first byte & 0xFC), host UDP port = game port + 10000 (PortOffset).

### Code layout in work\bots\net

The SCE-RT/DME layer (framing, crypto, game messages, bot session logic) does not know how bytes travel. It talks to a small carrier interface: send/recv datagrams to a peer id, and peer discovery. Today the only carrier is PPSSPP ad hoc PDP; an internet Medius/DME carrier could be added later without touching the message layer.

## 2a. Datagram framing seen live (2-player capture)

Plaintext (no encryption seen in ad hoc). Two channels, both on PDP 3658:

| Start | Meaning | Layout |
|---|---|---|
| `ab 82 <len u16 LE>` | unreliable channel (positions etc.) | header 4 B, then DME messages |
| `20 83 <len u16 LE>` | same channel, host -> client direction marker | header 4 B, then DME messages |
| `76 80 <len> <x> <seq u16 LE>` | reliable channel, data | then DME messages |
| `76 40 <n> 00 <seq u16>...` | reliable channel, ack of n sequence numbers | 4 + 2n B |
| `76 c0 ...` | data with piggy-backed ack | |
| `76 88 ...` | join/connect request (first reliable packet) | |
| `76 00 00 00 00 00` | reliable keepalive, every 3 s | |
| `c3 81 9c 00 ...` (160 B) | lobby discovery broadcast | |

DME message inside a channel: `[u8 len][u8 0x50][u8 kind: 0 = DME internal, 2 = app][u8 id][payload]`. Seen: id 03 FieldUpdate (`class u8, nFields u8, objIndex u16, then fieldIndex u8 + raw bytes`), id 04 ObjectUpdate (36-byte header with the object name string, e.g. "KProjectileObject", then all fields). This matches the SOCOM II DME layout (facts only, no code used).

## 2c''. SealState fields as FTB2's sender fills them (FTB044, cross-check of FTB2's code)

Source: cross-check of SOCOM II symbol names against FTB2's own functions (sender `FUN_088f6194`, receiver `FUN_088f6b1c`, creation `FUN_088f674c`), `work\re\notes\mp-crosscheck-notes.md`. Supersedes 2c' and FTB035/FTB039 where they differ. Implemented in `work\bots\net\runner\soldier_wire.py` and `ftb2proto\client.py`.

| Field | Meaning | Bots send |
|---|---|---|
| 3 | CRC32 of the character type name (seal_heavy_mp ...), found at creation | crc32 of the type in field 35 (client.character_crc) |
| 4 | session-wide mask (1 in captures) | 1 |
| 6 | controller net-state word; bit 30 = dead | 0 alive, 0x40000000 at death |
| 8 | current item id (gun in hands; 255 nothing) | primary's id (54 M4A1, 58 AK-47 ...); 255 at death |
| 9 | unit id = own SealObject id + 32 (not a team value) | seal + 32 (client.unit_id) |
| 10, 31 | killer seal obj / killing item id (0xFFFF / 255 none) | both in the one death FieldUpdate, 31 first |
| 12-14, 15-17 | deaths, kills, score of the round; same for the game (owner's values overwrite) | counted by the bot: +1 death, +1 kill and +2 score per enemy kill (from the victim's fields 10/31); round values reset at a round reset |
| 18, 20 | stick axes 0 and 1, value/127 | unchanged |
| 19 | stick axis 2 (turn), value/31 | |value| <= 37 (the real client sent -37) |
| 21 | vertical aim, value/128 | unchanged |
| 30 | net life 1 up, 2 down, 3 dead; 2/3 -> 1 rebuilds the soldier | unchanged |
| 32 | fire mode of the current item: 1 single, 2 burst2, 4 burst3, 8 auto, +16 launcher | primary's mode; 0 at death; never stance |
| 36 | body state record [state, arg, flags, ff, ff]; flags bits 0-1 counter mod 4, bit 2 reload playing, bit 3 reload variant | stance 2 stand, 1 crouch, 3 prone (from the real players' traffic, FTB048; spawn and reset [2, 0, 0]); reload = bit 2 on the stance state, no counter step; 11 dead; 15 knock-down; 25 flinch; at most one record per 100 ms |

State 13 is airborne/falling (requester FUN_08aaf6a8), not reload: bots no longer send it (FTB039 sent it on every reload, which showed a falling pose). FTB224: state 13 goes out when a bot leaves an edge, state 14 (arg 2) at a hard landing, state 22 for a climb or vault (arg = 30 per 0.1 m of the crest over 1.34 m, 0 below; start record, end record with arg 0 and the same counter, then the stance record); section 6.

**Death and reaction codes (FTB051):** part x 24 + animation index x 8 + variant, index = wire state 1 -> 0 (crouch), 2 -> 1 (stand), 3 -> 2 (prone): standing torso deaths 80-83, head 8-10; crouched 72-78, 0-3; prone 88-89, 16-18. Blast deaths end [11, 148/149].

**Death (receiver order):** one reliable FieldUpdate: health 24-29 = 0, 30 = 2, 31 = weapon, 10 = killer, 8 = 255, 32 = 0, 6 = dead flag, then 12-17. Then the record: bullets [11, part*24 + stance*8 + variant]; explosions [15, side | angle << 2] (side 2 = push from the front half, angle 0..63 = -90..+90 degrees lateral, from the blast position and the bot's facing), then [11] 0.5 s later (a pending 15 accepts nothing). A record due within 100 ms of the previous one waits. After 1 s, 30 = 3.

**Respawn (round reset):** one FieldUpdate with position, 6 = 0, 8 = primary, 10 = 0xFFFF, 11 heading, stats, health 255, 30 = 1, 31 = 255, 32 = fire mode, 36 = [1, 0, counter], then the full SealObject.

**Remote soldiers:** stance is read from their field 36 state (2 stand, 1/37 crouch, 3/38 prone), not field 32.

## 2c'. SealState field corrections (FTB039, from the single-player thread's code tracing)

These replace the earlier guesses in 2d, 2f and the stance/weapon notes:
| Field | Offset | Meaning | Source |
|---|---|---|---|
| 10 | +0x2E u16 | killer object id; 0xFFFF while alive | FUN_089e5350 |
| 24 | +0x47 u8 | head health (fraction of max, /255); 0 kills | FUN_088f6b1c |
| 25 | +0x5B u8 | torso health; 0 kills | FUN_088f6b1c |
| 26-29 | +0x5C..+0x5F | health of body parts 5, 4, 2, 1 | FUN_088f6b1c |
| 31 | +0x61 u8 | kill weapon item id (0xFF while alive; 0x9C explosion, 0xFD fall); printed by the kill feed. Was misread as a random "death kind" | FUN_089e5350 |
| 33 | +0x63 u8 | shot counter, bumped for every round fired | captures |
| 34 | +0x48 u8[12] | LOADOUT: two LE u32 (primary, attachments, secondary, equipment indexes from weapons.json), u16 character definition, 0. Was called "look" | FUN_08a44f60 / FUN_08b1afe0 |
| 35 | +0x34 u8[18] | LOOK: nine LE u16 (character type 0-3 SEAL, 4-7 Merc; model and texture options) | FUN_088f674c |
| 36 | +0x54 u8[5] | action record [state, arg, flags + change counter (low 2 bits), u16 ff ff]: 1/2/3 stand/crouch/prone, 11 dead (arg = death animation index), 13 reload, 15 thrown by a blast, 25 hit reaction, 39 plant/defuse | FUN_08a245c8 -> FUN_08a2bb60 |
Rules the bot follows: only the victim's owner applies a Hit (FUN_088f8bd0); a death writes the kill weapon (31) before the killer (10), sets head or torso health to 0 and sends [11, part*24 + stance*8 + variant] (explosive deaths [15, ...] first); a respawn resets 10 to 0xFFFF and 31 to 0xFF.

## 2d. Decoded wire format (FTB009, from the 2-player captures)

Decoder: `work\bots\net\ftb2proto` (pure Python). `python -m ftb2proto.timeline <capture.jsonl> [--inputs inputs.jsonl] [--all]` from work\bots\net prints a readable timeline; every datagram in every capture parses.

**Datagram header (2 bytes).**
| Bytes | Channel | Rest |
|---|---|---|
| `76 <flags>` | reliable | flags 0x40: `u8 n, u8 0, n x u16 seq` acks; flags 0x80: data blocks; 0x08: join request; 0x00: keepalive (`00 00 00 00`), every 3 s both ways |
| `<cookie> 81/82/83` | unreliable | `u16 len`, then messages. 0x81 lobby discovery (cookie C3), 0x82 from a client (cookie AB, sent to ff:ff:ff:ff:ff:ff), 0x83 from the host (cookie 20, sent to the client MAC) |

No Sony `EFF0CDAB` magic and no 12-byte rt_udp header: FTB2's ad hoc layer has its own small framing.
Reliable data block: `u16 word, u16 seq, payload`; length = `word & 0x0FFF`, block flags = `word >> 12` (7 on clock messages, 6 on most DME traffic, 4 on the join request and Game Signal). Each sender keeps its own seq counter; the receiver acks every block. Lost blocks are re-sent with the same seq (the grenade ObjectUpdate went out 3 times).

**Message (both channels):** `u8 len (whole message), u8 type, body`. Several per block/datagram.
| type | meaning |
|---|---|
| 0x50 | DME message: `u8 kind, u8 id, payload`. **This is the "0x50 byte".** kind 0 = Sony DME id, kind 2 = FTB2 app message |
| 0x78 | clock: client sends `u32 ms`; host replies `u32 client ms, u32 host ms`, every 3 s (reliable) |
| 0x20 | unreliable keepalive, empty, every 0.5 s while not in a match |
| 0x10, 0x00, 0x08 | connection set-up records during the join (peer table with MACs and port 3658) |

**DME ids seen:** 03 FieldUpdate, 04 ObjectUpdate, 09 AcceptClient (`u32 object block start` = 100 for the first client), 0A DeleteNetObject (`u16 obj`), 0F ClientUpdate (32 B), 10 ClientConnect (80 B, has the MAC), 15 ArbitrateJoin (`03 01 64 00`), 16 UpdateClientStatus (16 B), 17 SMMigrateOrder. App ids follow FTB2's registration order: Game Signal arrived as id 27 (20 B: `92 3b 52 34 ff ff ff ff 00 00 00 00 00 00 01 02 00 00 00 00`); id 34 (24 B of `00 01` pairs) arrives at round start and is past the 33 registered names.

**FieldUpdate (DME 03):** `u8 class, u8 nFields, u16 objIndex, nFields x (u8 fieldIndex, raw field bytes)`. Field sizes come from the registration table, so a parser needs the schema (ftb2proto\schema.py).
**ObjectUpdate (DME 04):** 36-byte header `u8 creator, u8 class, u8 flag, u8 b3, u8 status, u8 b5, s16 owner, u16 obj, 2 pad, u32, u32, char[16] object name`, then every field in order. Lengths check out for every class seen (Seal 141, Persona 107, Blather 178, Game 84, Bomb 57).

**Class ids (confirmed from the object names in ObjectUpdates):** 0 SealState "SealObject", 1 PersonaState "PersonaObject", 2 BlatherState "QBlatherObject", 4 GameState "GameObject", 5 BombState "BombObject", 9 ValveState "AValveObject" (48 field bytes, field table not read yet). 3 = GrenadeState "KProjectileObject" (seen live). Platform and Flag are 6-8, not seen.

**Object indexes:** the host's objects are 0..99 (GameState 0, Valve 1, host Persona 2, Blather 3, host Seal 4); the first client gets block 100 (AcceptClient): Persona 100, Blather 101, Seal 102, its grenades 103+.

### SealState (class 0), what each field did in the capture
| idx | off | type | name | evidence | status |
|---|---|---|---|---|---|
| 0,1,2 | 00,04,08 | f32 | x, y (up), z | walking forward moved z 50 units/s; y follows the ground; units are 10 per metre (as in the nav data) | confirmed |
| 3 | 14 | s32 | per-soldier id word | random-looking, fixed per soldier | guess |
| 4 | 18 | s32 | | 1 for both soldiers | |
| 5 | 0C | s32 | team mask | same value as PersonaState field 0 | confirmed |
| 6 | 10 | s32 | control word | 0 alive (SOCOM II: bit 30 = dead) | guess |
| 8 | 1E | u16 | action | 51/58 at spawn, 121 when Triangle was held before the grenade | likely |
| 9 | 2C | u16 | | 36 host / 134 client | |
| 10 | 2E | u16 | | 65535 | |
| 11 | 1C | s16 | heading | 65536 = 360 deg; full stick turn about 3200 per 0.1 s; turning right lowers it; +-32768 faces +z | confirmed |
| 18 | 32 | s8 | stick forward | 125 with the stick fully up, 0 released | confirmed |
| 19 | 33 | s8 | stick turn | -37 full right, +37 full left | confirmed |
| 20 | 46 | s8 | stick strafe | always 0 here (no strafe input happened) | likely |
| 21 | 5A | s8 | lean / body sway | drifts -17..71 while moving and turning, decays to 0 at rest | guess |
| 23 | 59 | u8 | hand state | 2 normal, 1 while throwing | guess |
| 30 | 60 | u8 | | 1 | |
| 32 | 62 | u8 | posture | 4 host / 8 client at spawn, 1 when Triangle was held | guess |
| 34 | 48 | u8[12] | look (character and customization) | SEAL `01 40 1e 09 04 c0 08 00 02 00 00 00`, Merc `80 40 1e 09 04 c0 00 00 05 00 00 00` | likely |
| 35 | 34 | u8[18] | kit | host all 0, client `04 00..` | guess |
| 36 | 54 | u8[5] | weapon state | `02 00 00 ff ff` at spawn, `27 07 01 ff ff` when the grenade left, `02 00 03 ff ff` after | likely |
| 7, 12-17, 22, 24-29, 31, 33 | | | | did not change in this capture | |

Stance, fire, aim, reload and weapon switch did not reach the wire in this capture: the scripted presses were dropped while the capture breakpoints held the emulator. A hands-on session (play-test.bat) records them next.

### PersonaState (class 1)
| idx | off | type | name | values seen |
|---|---|---|---|---|
| 0 | 00 | s32 | team mask | **0x40000001 SEALs** (host), **0x80000100 Mercenaries** (client) |
| 3 | 0C | u16 | blather object | 3 host, 101 client |
| 4 | 0E | char[32] | name | "host", "client" (the PSP profile name) |
| 5 | 2E | char[16] | clan | empty |
| 7 | 3F | u8 | ready state | 0, 1 in lobby, 2 and 3 as the match loads |
| 8 | 40 | u8 | game phase | 1 lobby, 2 when the player presses START (ready) and in play |
| 9 | 41 | u8 | | 32 |
| 10 | 42 | s8 | rank? | -1 / 0 |
BlatherState (class 2) is one 138-byte text: the player's taunt line (default "YOU COULDN'T HIT A BUS STUCK IN TRAFFIC.").
GameState (class 4): field 0 = 360 at round start (round time in seconds, 6 min), 1 = a ms clock stamp, 6 phase (1 lobby, 2 loading, 3 in play), 10 = 11 (round count). GrenadeState (class 3): pos vec3, vel vec3, state u8 (1 flying, 2 done), thrower object u16. BombState (class 5): pos vec3 then 3 small fields.

### Join sequence (client -> host, reliable)
1. Client: join request (flags 0x88) `05 00 0b 02 02 00 57 8f ab 02` (ab = its unreliable cookie).
2. Host: peer table (types 0x10, 0x00 with both MACs, port 3658). Client: 0x10, 0x08.
3. Both: ClientConnect, UpdateClientStatus. Host: Game Signal (app 27).
4. Client: ArbitrateJoin. Host: AcceptClient (object block 100), SMMigrateOrder.
5. Both: ClientUpdate; ObjectUpdate Persona + Blather (host also GameState and Valve).
6. Lobby: Persona field 7/8 changes as players ready up; at match start GameState and both SealObjects (full ObjectUpdate) and the BombObject.

### Per-tick send set for a bot soldier (what the client sent in play)
- Unreliable, to ff:ff:ff:ff:ff:ff, cookie AB type 0x82, FieldUpdate class 0 on its Seal object, only the fields that changed, 1-3 messages per datagram:
  - x, y, z (fields 0-2) while moving, each about every 0.2 s;
  - heading (11) about every 0.1 s while turning;
  - stick axes 18/19/20 on change, and all three again every 1.5 s as a heartbeat;
  - field 21 on change;
  - y alone every 5 s as a heartbeat when idle.
- Reliable: state changes (fields 8, 23, 32, 36 ...), grenade ObjectUpdate + DeleteNetObject, Persona changes.
- Grenade in flight: unreliable FieldUpdate class 3 pos/vel about every 0.1 s.
- Clock ping every 3 s, reliable keepalive every 3 s.
- Hit/death: none in this capture (nobody was hit). The 4-instance capture with a kill covers it.

## 2l. Smooth sending hooks (FTB126, switch smooth_send)

Two new files give the runner a steady send beat and a body whose sticks and positions always agree. Neither is called yet: the audit thread wires both into runner\bot_runner.py behind the switch smooth_send. Until then nothing changes on the wire.

**Why.** The other game moves a remote soldier from its sticks between position updates and corrects to each position. Measured on Clayton's session of 2026-11-16 (work\package\ftb2-bots\logs\session-20261116-124925, 88 bot-minutes) with rig\motion_audit.py: send timing was not the main cause (gap while the sticks were pushed p50 0.12 s, p95 0.14 s, p99 0.22 s; 4 fleet-wide stalls of 0.31 s in 6.8 minutes; no bursts). The cause was the pad: 50 % of all moving time was spent in seconds with 5 or more changes of stick direction, 61 axis reversals per moving minute against 3 to 4 on a real pad (capture play-20261116-022802), and under 1 m covered in such a second. That part is fixed in the steering (FTB132). The parts fixed here: after a late pass the body walked 0.1 s at most while the other screen kept running (a pull back of up to 58 units per second of lateness); a soldier pushing into a wall kept its sticks on full (10.6 pulls per bot-minute on rig run run-20261116-132821); slow movement went out as a 2-unit jump every few tenths of a second.

**Who decides what.** The runner decides the heading it sends first, works the pad out against that same heading, in one of the pad's eight directions, held 0.3 s (0.15 s in a fight), at run, walk or zero. motion_out.py adds no direction of its own and no smoothing: on free ground the sticks it gives back are the pad it was given. It adds the body (real elapsed time, speed build-up and run-down of 0.08 s each, about 2 units) and changes the sticks only at a wall. sendclock.py adds the beat.

**Hook 1, the send loop** (HuntBot.send_state). Once per soldier: `self.send_clock = SendClock()` (runner\sendclock.py), reset with `self.send_clock.reset(now)` at spawn, respawn and round start.

```python
if self.send_clock.due(now):                       # one slot every 0.12 s; one update after a late pass, never a burst
    fields = []
    if position_due((self.sent.get(0), self.sent.get(2)), (x, z), self.motion.moving()):
        fields += [(0, x), (2, z)]                 # every slot while moving, even by a fraction of a unit; once more at rest
    # y: rule unchanged
fwd, side = self.motion.sticks                     # fields 18 and 20: what the body really did, not self.stick
# heading (11) with turn (19) and aim (21): on its 0.1 s beat as now, and also in the same datagram as any
# change of 18/20 when the heading differs from the one sent (the pad was worked out against it)
turn = self.motion.turn(now, self.yaw)             # field 19; send one more (19, 0) when the heading stands still
                                                   # and the last 19 sent was not 0
```

**Hook 2, motion output** (HuntBot.integrate, after the heading turn, which stays as it is). Once per soldier: `self.motion = MotionOut()` (runner\motion_out.py), `self.motion.reset(now)` at spawn, respawn, round start and death.

```python
def try_step(dx, dz):                              # owns self.pos; returns the step that happened
    x, y, z = self.pos
    ny = LEVELS.step_height(self.nav, x, y, z, x + dx, z + dz, mesh)
    if ny is not None:
        self.pos = (x + dx, ny, z + dz)
        return dx, dz
    slid = LEVELS.slide_step(self.nav, x, y, z, dx, dz, mesh)
    if slid is not None:
        self.pos = slid
        return slid[0] - x, slid[2] - z
    return None                                    # blocked

self.motion.step(now, self.stick[0], self.stick[1], self.yaw, self.stance, try_step)
```

- No `min(0.1, dt)`: step() walks the real time since the last pass in slices of 0.1 s at most (each goes through try_step), up to 0.5 s; anything beyond is dropped and counted in `motion.stats["dropped_s"]`.
- The pad given in a pass counts from that pass on. The time that already passed is walked on the pad of the pass before, the one the other screen has.
- `self.stick` stays the pad the bot wants. The runner no longer sets it to (0, 0) at a wall: `motion.blocked` says so, and `motion.sticks` are released by themselves. After a slide `motion.sticks` are the nearest of the eight directions to the real movement, at run or walk, or released when the soldier only creeps (under 42 % of the direction's speed); the creep goes out as positions.
- `motion.vel` is the real velocity of the last pass (units/s); `motion.moving()` is true while the pad is held or the body runs down.
- Speeds are the measured ones (forward 58, sideways 38, back 40, forward diagonal 62 units/s; crouch x 0.5, prone x 0.2; half stick 83 %), in one place: `motion_out.direction_speed`, `stick_speed`. `motion_out.RUN` = 127, `WALK` = 64.

**Scoring.** `python rig\lowprio.py rig\motion_audit.py <run folder> [more] [--out file.json]` reads the bot logs only (no host reads) and prints per bot-minute: fleet-wide stalls, send gaps while pushed, bursts, speed spikes, pulls over 5 units by cause (stall, wall, turn, stick change, other), and the pad numbers (direction changes, reversals, line flips, thrash seconds). The human player's soldier, as the bots received it, is scored by the same model as a yardstick. Bars for a run with smooth_send on: no bursts, send gap p95 under 0.2 s, pulls under 1 per bot-minute with none from "wall" or "stall", reversals under 3 per bot-minute. The model the scorer uses for the other screen is the pad model with speed there at once (`motion_out.PadModel`); the real client's own stream scores a drift of p50 1.8 and p95 9 units in it, so it is a yardstick, not the game's exact code.

**Tests.** runner\tests\test_motion_clock.py, test_motion_out.py, test_motion_audit.py (35 tests): passes up to 150 ms late give no burst and no step beyond the speed; on a route recorded from the session (test_motion_data.py), steered as above and run among walls, the drift stays under 6 units on every update (p95 under 3) where the runner before pulled 13 to 33 times a minute.

## 2m. Gunfight feel (FTB125; switches burst_discipline, cover_reload, fire_mix, press, fight_peek, hit_react, press_hurt)

Clayton, 2026-11-16: "gunfights should just a tad bit more visceral, the gunplay and feel in combat is good but could be slightly better to emulate real play". A light pass on how a bot in a fight moves, holds the trigger, reloads and reacts. It must not make bots deadlier or harder to kill. Every switch lands OFF and goes on one at a time on the rig. Nothing new goes on the wire: only movement, stance, look direction, trigger timing and reloads the bots already send. Status markers as in the rest of this file; "today" means master fdc0b5f.

State: burst_discipline, cover_reload, fire_mix and press are written (brain\fightfeel.py, a hook in runner\firing.py, one-line hooks in the brain states) and off; fight_peek, hit_react and press_hurt are design only.

### Review (audit thread, 2026-11-16): approved, with these terms

- The hooks inside bot_runner.py are written by the audit thread as FTB154 (switch fight_move), after the smooth_send wiring; the runner will honour a backward wish. This side writes brain\ and the two additions to runner\firing.py. Names agreed: Trigger.rhythm (burst(trigger, dist_m, first), pause(trigger, dist_m, rounds)), Trigger.not_before, fightfeel.first_shot_delay(skill, rng, alert, off_centre, reacquire, gun_class), fightfeel.reload_threshold(persona, rng), fightfeel.rhythm_for(persona, gun, rng), fightfeel.attention_delay(skill, rng), brain.on_hit_landed(target_id, part, dist_m, now), Intent.fight_move = (world bearing in degrees, "run" / "walk" / "zero"), sight.can_stand(pos), sight.can_step(a, b), Intent.feedback.move_refused and stance_locked_until.
- Random numbers come from generators of our own, seeded from the bot's and a label without drawing from the bot's stream (fightfeel.own_rng, trait).
- Fight time is scored apart from routing: no direction held under 0.15 s, no more than two reversals in a row, under about 120 stick changes per fight minute.
- Lethality bars: open ground within 10 % of off; with cover, duel time may run up to 15 % longer than off, never shorter.
- Peek search under 1 ms per bot per second on average. Time hidden behind cover counts as a timed action for the stall rules; a peek series still ends at 12 s. peek_share starts at 0.4.
- Wire unknowns (flinch hold time, reload flag through a stance change or a run, shortest gap between stance records, real reload times) waited for captures (answers now under "Wire answers" below); until the runner's floors change: the crouch waits for the flinch to end, the 2.5 s stance floor stays, reload times are unchanged, the shot counter moves one step per packet.
- Every switch lands off and goes on one at a time on the rig, bursts first.

### What the code does today (read from fdc0b5f, land-C4 for the stick contract)

| Part | Today | Where |
|---|---|---|
| Trigger rhythm | Automatic guns: hold 0.5-1.0 s x persona factor at any range under 30 m (M4A1 7-13 rounds, AK-47 5-10, 9mm SUB 8-16), pause 0.35-0.75 s; 30 m to effective range taps of 2-4 with 0.35-0.8 s between (long_taps); past effective range single rounds 0.15-1.3 s apart. Guns whose default mode is a burst (M16A2, HK5, SK.61, GMP 3 rounds; SFCR, SR-22, M8 2 rounds) fire that burst with 0-1.15 s between. Snipers and shotguns one round, 1-3 s between. Measured from the code with the trigger held: M4A1 7.9 rounds a second under 30 m, 3.9 at 40 m, 1.3 at 60 m; AK-47 5.9 / 3.5 / 1.2; M60E3 5.1 / 3.3 / 1.2; 9mm SUB 9.2 under 18 m | runner\firing.py Trigger |
| Who owns the rhythm | The runner. The brain's own burst windows (brain\states\engage.py) are smoothed away: the runner keeps the trigger wish alive 0.7 s after any brain fire tick (1.5 s while locked on) | bot_runner.py decide |
| First shot | Two clocks, the earlier wins. Brain: notice after skill.reaction_time (0.21-0.62 s by skill) x 0.75 when alert x (1 + 0.9 x how far off centre), log-normal, floor 0.10 s, then the aim must settle. Runner: 0.35-0.9 s after sighting (0.25-0.5 s for the same enemy within 3 s), any bot alike, and the body within 12 degrees of the target (turn limit 150 degrees a second) | brain\perception.py, brain\difficulty.py, bot_runner.py return_fire |
| Fight movement | The brain strafes, keeps its range, backs off and takes new angles, but the runner replaces the sticks in every fight (combat_sticks): a strafe spell of 0.8-2.0 s at 60-75 % stick or a stand / advance spell of 0.6-1.8 s, share by persona (rusher 0.7 strafing, sniper 0.1). A backward wish is dropped. LIKELY consequence: the brain's "backing off" (health under 0.4) and its retreat while reloading do not reach the wire while the bot is locked on | brain\states\engage.py, bot_runner.py combat_sticks |
| Stance | Picked once per target by persona (crouch 0.1-0.75, prone 0-0.45 past 25 m); the runner allows one stance change per 2.5 s (STANCE_HOLD) | engage.py, bot_runner.py decide |
| Being hit | Health and death are the bot's own. Flinch record (state 25) at most once a second. The aim wobbles (brain\aim.py hit). The runner turns the body toward where the shooter stood in the same tick (no delay), at up to 150 degrees a second, and fires only with a clear line after the 0.35-0.9 s clock. Under 0.4 health a cautious bot looks for a hidden point within 14 m (eight random tries, else its own spawn) | bot_runner.py take_hit, return_fire; engage.py |
| Reload | Starts the instant the magazine is empty, wherever the bot stands (Trigger.want_shot). The brain also reloads when the target is lost with under 35 % left, and tops up in hold, hunt and objective. Times by class: SMG 2.0 s, rifle 2.4 s, sniper and shotgun 3.0 s, machine gun 5.0 s, x 0.95-1.15 (our guesses; the game uses the animation length). Primary dry with an enemy inside 15 m: swap to the secondary | firing.py, engage.py, bot_runner.py maybe_switch |
| Lost target | Linger 0.5-1.5 s x (0.6 + patience) plus hesitation, then chase with chance persona.chase (0.1-0.9), else hold or the role's default | engage.py _lost |
| What a bot knows of an enemy | Position, heading, stance, life, shot counter. It does not read enemy health bytes (fields 24-29), and must not start to | bot_runner.py Remote.apply |

How the scores are taken, which decides what can move them: duel time is first Hit on a victim to the kill credit (manager\stats.py), so the first-shot delay does not enter it. Head Hits come only from a standing, still, settled shooter (HIT_PART_SHARE, HEAD_SCALE 0.5), and a moving shooter's cone is 2.5 times wider, so the share of rounds fired while standing still is a lethality dial of its own.

### Per-bot variation

No new identity fields; all drawn once per bot at spawn from values it already has, and fixed for the match so a player can learn "that one sprays" or "that one always ducks back":

- reaction: skill.reaction_time (0.21-0.62 s).
- trigger hand: persona factor (firing.py PERSONA) x a per-bot 0.85-1.15 on hold length; pause ratio per bot 0.65-0.80 of the hold.
- nerve: persona caution and strafe decide how often a bot stands and trades or breaks its line.
- reload threshold: share of the magazine, newbie 0.10-0.20, tryhard 0.35-0.45, the rest 0.20-0.40.
- aggression: persona aggression (0.15-0.95), used the way the game's own AI uses it (extra time behind cover = (1 - aggression) x up to 0.8 s here; the campaign value is x 2.0 s, docs\sp-data.md 11).

### 1. burst_discipline (hand-back ftb125-1)

Automatic guns under 30 m get a range shape; the pause follows the burst so the rounds per second stay what they are today.

| Gun | Band | Hold today | Hold new | Pause new |
|---|---|---|---|---|
| Rifles and SMGs on auto, M1918 | close: under 12 m (SMG under 8 m) | 0.5-1.0 s | 0.5-1.0 s x the bot's hand (M4A1 6-15 rounds, AK-47 4-12): as today. A longer hold of 0.6-1.1 s was tried and put Hits per second at 5 m 4-11 % up over 1,800 duels | hold x pause ratio x 0.7-1.3, floor 0.15 s |
| | mid: to 30 m (SMG to 18 m) | 0.5-1.0 s | 0.25-0.55 s (M4A1 3-7, AK-47 3-6) | same rule |
| | 30 m to effective range | 2-4 rounds | unchanged (long_taps) | unchanged |
| | past effective range | single rounds | unchanged | unchanged |
| M60E3, RTK-74 | under 30 m | 0.5-1.0 s | 0.8-1.5 s (M60E3 7-14, RTK-74 8-15) | same rule |
| | 30 m to effective range | 2-4 rounds | 3-6 rounds | pause scaled by the same ratio |
| Burst-mode guns, snipers, shotguns, crossbows | all | as in the table above | unchanged apart from a per-bot 0.9-1.1 on the gap | |

- Today's duty is hold 0.75 s to pause 0.55 s, a ratio of 0.73; the per-bot ratio 0.65-0.80 centres on it. A shorter burst gets a shorter pause, a long one a longer pause, so rounds per second while the trigger works stay within 5 % of the "today" figures above in every band for rifles and machine guns, and never more than 5 % above for any gun; SMGs at mid range come out up to 8 % under (unit test runner\tests\test_feel_bursts.py; measured -4 to +2 % for the M4A1, AK-47, M60E3 and RTK-74, -7 to +3 % for the 9mm SUB).
- The first burst on a newly sighted enemy at mid range is a ranging burst: 0.6 x the drawn length, at least 2 rounds. Close in and for machine guns the first burst is a full one (a ranging burst at 5 m made those duels a sixth slower in the harness). The Trigger knows a new sighting by a new not_before value.
- Burst length must not buy accuracy. The Trigger starts every burst from a settled gun (recoil 0) and adds 0.15 to the cone factor per round, so a 3-7 round burst from a settled gun puts its average round much nearer the aim than the old 7-13 round burst did: the first version of this switch made 15 m duels about 15 % shorter (600 duels a cell). So under the rhythm a burst starts from Rhythm.settle(trigger, rounds) = 0.075 x (0.778 x rounds per second x burst_k - rounds), floor -0.5: a short burst starts a little unsettled (its pause was short too), a long one starts braced, and the average round flies as wide as under the old rhythm (unit test: within -6 to +16 % for every gun and persona, the wide end being the small-magazine guns whose old long bursts ran dry). With no rhythm object the Trigger starts from 0 as before.
- The trigger hand, pause ratio and gap factor are the bot's for the whole match and the same for both its guns.
- No pistols exist in multiplayer (item ids 4-30 are unused; every secondary is an SMG, shotgun or crossbow), so the brief's pistol row has nothing to act on. Shotgun and sniper pacing stays as it is: the 1-3 s gap is the game's own AI value and anything quicker is deadlier.
- One first-shot clock for both paths, kept in the Trigger as "no round before": delay = skill.reaction_time x log-normal spread (0.28) x 0.75 when alert x (1 + 0.5 x off-centre share at the sighting; 0.9, the brain's own factor, put the mean first round 0.12 s later than today in the harness, 0.5 puts it within 0.03 s on open ground). **Minimum 0.20 s** for a new enemy; **0.15 s** for the same enemy lost under 3 s ago and within 20 degrees of the aim; cap 1.5 s. Machine guns add 0.15-0.35 s (slower to start). The turn itself stays as now (150 degrees a second, body within 12 degrees before a round goes), so the delay grows with the turn needed twice: by the off-centre term and by the turn time. The runner's flat 0.35-0.9 s clock is replaced by this one.
- Expected shift: sharp bots lose the 0.10-0.20 s first shots they can get today; slow bots are no longer cut short by the runner's flat clock. Mean first-shot delay is to stay within 0.05 s of today's (measured in the duel harness before any switch goes on); if it does not, the reaction base is scaled, never the floor.
- Scores: burst length histogram per gun class and band matches the table; first-shot delay never under 0.20 / 0.15 s; rounds per kill within 10 % of off.

Measured in the duel harness on master edc7408 (off -> burst_discipline on; Silent Canyon, full magazines, the harness's stand-in runner hooks; 1,800 duels a cell at 5 and 15 m, 600 at 30 and 60 m; the bracket is the 90 % bootstrap interval of the change):

| Cell | Duel time, median s | Duel time, mean s | Hits per second, mean | Rounds per kill, mean |
|---|---|---|---|---|
| 5 m open | 0.49 -> 0.48 (-2 %, -12..+7) | 0.86 -> 0.82 (-5 %, -13..+3) | 6.03 -> 6.14 (+2 %, -1..+5) | 5.95 -> 5.80 (-3 %, -5..0) |
| 5 m cover | 0.52 -> 0.52 (0 %, -5..+4) | 1.69 -> 1.65 (-2 %, -12..+9) | 5.38 -> 5.47 (+2 %, -2..+5) | 6.69 -> 6.55 (-2 %, -6..+1) |
| 15 m open | 2.12 -> 1.96 (-8 %, -13..+1) | 3.72 -> 3.43 (-8 %, -15..0) | 2.00 -> 1.94 (-3 %, -9..+3) | 15.49 -> 15.03 (-3 %, -7..+1) |
| 15 m cover | 2.29 -> 2.37 (+4 %, -4..+12) | 4.59 -> 4.81 (+5 %, -2..+13) | 2.01 -> 1.94 (-4 %, -10..+2) | 15.14 -> 15.09 (0 %, -4..+3) |
| 30 m open | 7.32 -> 7.79 (+6 %, -2..+18) | 9.59 -> 9.96 (+4 %, -6..+13) | 0.76 -> 0.68 (-11 %, -24..+8) | 35.33 -> 37.03 (+5 %, -1..+12) |
| 30 m cover | 7.79 -> 7.25 (-7 %, -24..+8) | 10.30 -> 9.72 (-6 %, -14..+4) | 0.90 -> 0.91 (+1 %, -17..+24) | 31.92 -> 30.63 (-4 %, -10..+3) |
| 60 m open | 7.09 -> 7.90 (+11 %, -14..+30) | 10.16 -> 10.16 (0 %, -10..+11) | 1.38 -> 1.47 (+6 %, -12..+29) | 34.03 -> 36.77 (+8 %, +1..+16) |
| 60 m cover | 7.76 -> 7.51 (-3 %, -24..+15) | 9.86 -> 9.47 (-4 %, -13..+7) | 0.92 -> 1.08 (+18 %, -7..+44) | 37.42 -> 36.77 (-2 %, -8..+6) |

- Every duel-time mean, and every median at 5, 15 and 30 m, is within 10 % of off. The figures past 10 % (the 60 m open median; Hits per second at 30 m open and 60 m with cover) are 600-duel cells with intervals that span zero, two of them in the band where the rhythm is the same on and off: that is the size of the harness's own noise at 600 duels.
- The same code measured on the older master fdc0b5f (same sizes, same seeds; the bots under it differ, so it is a second sample): duel-time means 5 m 0.79 -> 0.80 and 1.48 -> 1.37, 15 m 3.21 -> 3.34 (+4 %) and 4.48 -> 4.23 (-6 %), 30 m 9.34 -> 9.17 and 8.74 -> 8.86, 60 m 9.79 -> 9.56 and 8.91 -> 9.47 (open, cover). No cell leans the same way in both: 15 m open is +4 % there and -8 % here (both samples together 3.47 -> 3.39 s, -2 %), 15 m with cover -6 % there and +5 % here.
- 15 m open is the cell nearest the bar here: -8 % with an interval that ends at zero, while Hits per second in it are 3 % down and rounds per kill 3 % down, so it is not more rounds landing. It is the number to watch when the switch goes on at the rig. The review's "never shorter with cover" bar was set for peeking; these bots do not use the cover yet.
- Head share of Hits 3.8-5.7 % against 3.5-5.0 % off at 5 and 15 m (6.0-8.0 % against 5.5-7.7 % at 30 and 60 m); share of rounds fired standing still 18-24 % against 17-22 % off (up 0 to 2 points in each cell; the bar is 5).
- First round after the duel starts, open ground: mean 0.70 s at 5 m and 0.71 s at 15 m against 0.68 s off (0.76 and 0.79 s against 0.72 and 0.74 s at 30 and 60 m; with cover 1.07 and 1.54 s against 1.01 and 1.44 s, where the line opens late); median 0.7 s and never under 0.3 s in either.
- What the first version did, for the record (600 duels a cell): 15 m duel time -16 % open and with cover, Hits per second +15 and +25 %; 5 m duel time +16 and +21 %. Causes and fixes are the three bullets above (settle, ranging at mid range only, close hold as today) and the smaller off-centre factor.

### 2. cover_reload (hand-back ftb125-1)

Written in ftb125-1: the threshold per bot, the moment after the line closes, the quiet spell before a top-up (fightfeel.wants_reload, called from engage, hunt, hold and objective in place of their fixed 35 / 50 / 70 / 40 %). Waiting for Intent.fight_move and the cover finder (ftb125-2): moving to cover with an empty gun and stepping behind cover to reload.

- Enemy in view and rounds left: no reload, as today.
- Target lost: reload when the magazine is at or under the bot's own threshold (today a fixed 35 %), started 0.2-0.8 s after the line closes. Out of contact: at or under the threshold at once; otherwise a top-up under the bot's own 50-65 % only once nothing has been seen or felt for its own 3-6 s (today hunt tops up under 50 % and hold under 70 % the moment the fight state is left, which is why bots reload in step after a fight).
- Empty with an enemy in view: the reload starts at once, as today (so the dry time does not change), but the bot moves while it reloads: to a cover point within 4 m if the finder (section 3) has one, else a strafe away from the line. The swap to the secondary inside 15 m stays as it is.
- Low (at or under the threshold) with an enemy in view, cover within 3 m, and its own burst just ended: a careful bot (chance 0.1 + 0.6 x caution, once per magazine) steps behind, reloads, and comes back out. This is a peek whose hidden time is the reload.
- Not in step: the thresholds differ per bot and each start carries the 0.2-0.8 s draw. No team bookkeeping.
- Wire: the reload is bit 2 of byte 2 of the body record with the stance state kept, one record per 100 ms, exactly as send_state does now. Reload times are not touched.
- Effect on lethality, as measured (brain sim, 4 maps x 9 seeds x 10 minutes, paired by seed): reload wishes per bot-minute 0.57 -> 0.45 (-21 %), reloads with an enemy in view and rounds left 0 in both, kills per minute 2.46 -> 2.46 (difference 0.00 +- 0.22). Duels with magazines as a match leaves them (300 a cell): no cell outside the noise.
- Fights begun under 25 % of a magazine: 267 of 8,695 (3.1 %) -> 450 of 8,293 (5.4 %), against what these notes expected. What they are (the same 72 matches, counted per fight):
  - 94 % of the 450 are bots at or under their own threshold, that is, bots that have decided to reload; only 26 are bots whose threshold lies under 25 % and who carry on by design.
  - 79 % begin within a second of the bot's last fight ending (78 % with the switch off): the same enemy back in view. 68 % begin with the bot already reloading (58 % off).
  - So the rise is mostly the 0.2-0.8 s moment before the reload: it ends later, and an enemy who steps back into view meets a bot still in it (155 -> 308 fights). Fights begun low by a bot that was not reloading: 112 -> 142, under one more a match.
  - The bound on "dies with an empty gun": deaths with an empty magazine 12 of 904 -> 11 of 896; deaths during a reload 51 -> 29 (5.6 % -> 3.2 % of deaths: fewer, because a bot no longer reloads the instant a target ducks out and no longer tops up with enemies about); a bot begun low dies in that fight in 9.3 % of cases against 9.2 % for every fight. The cost that is real: the gun runs dry inside a fight in 6.0 % of fights against 4.4 % (+1.6 +- 0.7 points), about three more dry guns under fire in a 10-minute match of 15 bots. Dials if the rig reads it as bots caught short too often: RELOAD_AFTER_S (0.2-0.8 s) for the moment, TOP_UP_QUIET_S (3-6 s) for the top-up.
- Standing still (sim only): time in spells of 30 s or more within 1.5 m, outside fights, as a share of alive time: Bad Habit 8.5 % -> 13.4 %, Getaway 4.3 % -> 5.5 %, Silent Canyon 7.8 % -> 5.3 %, Market Day 3.0 % -> 3.7 %; longest spell per match, mean of 9: Bad Habit 139 -> 291 s, Getaway 55 -> 95 s. The spells sit in the same few places with the switch on or off, and the bot in them has a full magazine, is not reloading and is in hunt with a destination it does not move toward: Bad Habit (96-97, 112-117, -3) (most often sim player 8; in the three matches looked at tick by tick the planner gave an empty path to every destination; 2.5 % -> 5.8 % of alive time by itself) and (28-32, 104-108); Getaway (-46 to -52, 60-64, -4) (a path but speed 0 in the matches looked at; 0.6 % -> 1.1 %) and (-40, 24). Away from the first spot on each map: Bad Habit 6.0 % -> 7.6 %, Getaway 3.7 % -> 4.4 %. wants_reload only sets the reload wish and moves nobody, so the reload rule has no way to hold a bot still; what differs between the runs is which bot ends up on such a spot and how long the round then lasts (Bad Habit had fewer kills in these nine seeds with the switch on). Nine seeds cannot show whether the rest of the difference is chance. The spots themselves are the sim's nav (or the brain's planner on that nav) and worth a look by whoever owns routing; positions are in the brain's map frame, metres.
- The same 72 matches again on master edc7408 (which changed re-planning and spawns): fights begun low 213 of 6,792 (3.1 %) -> 334 of 6,612 (5.1 %), 84 % within a second of the last fight, 72 % with the bot already reloading (126 -> 239 fights), begun low and not reloading 87 -> 95; deaths with an empty magazine 10 of 814 -> 12 of 767, during a reload 50 -> 36; the gun dry inside a fight 6.0 % -> 6.7 % of fights (paired +0.2 +- 0.9 points: the cost seen on fdc0b5f is not there); kills per minute 2.26 -> 2.13 (paired -0.13 +- 0.18). Standing still: Bad Habit 9.3 % -> 7.5 %, Getaway 10.1 % -> 12.4 %, Silent Canyon 15.9 % -> 17.8 %, Market Day 10.5 % -> 12.0 %, all 36 matches +1.0 +- 1.5 points paired, no map past its own spread. The Bad Habit rise on fdc0b5f does not repeat: the switch does not make bots stand still. (With everything off the sim's bots stand still more on edc7408 than on fdc0b5f: Silent Canyon 7.8 % -> 15.9 %, Market Day 3.0 % -> 10.5 %, Getaway 4.3 % -> 10.1 %. Sim only.)
- Scores: reloads started in the open with an enemy in view and rounds left = 0; share of fights started under 25 % of a magazine; reloads per bot-minute within 15 % of off.

### 3. fight_peek (hand-back ftb125-4)

**Cover finder** (new file; brain side asks only MapQuery.line_of_sight, which on the rig is the collision mesh, plus one new question "can a body stand here and step there", answered by runner\levels.py cluttered and step_height). Around the bot: 16 bearings x 3 radii (1.5, 2.5, 4 m). A point is a hide H when the lines from the enemy's last seen eye point to the bot's head and chest heights there are both blocked (standing 1.6 and 1.1 m; crouched 1.05 and 0.75 m). H needs an out point O 1.0-1.5 m to the side, across the enemy's bearing, with the line from O's eye to the enemy's head or chest open, and the step H to O allowed both ways. H and O are never mesh-blocked cells or pockets. At most one search a second per bot in a fight, cached per cell pair; cost under 1 ms per bot per second on average (the review's bar), measured before the switch goes on.

**When.** In a fight (enemy in view or lost under 3 s), enemy farther than 6 m, a pair H / O within 3 m of the bot (the game's own AI searches 2.5-3 m, docs\sp-data.md 4). Decided once per fight: chance peek_share x (0.15 + 0.5 x caution), peek_share starting at 0.4 (the review's value). Never the bomb carrier; never when the role or objective rules say push (last alive, losing on the clock); those rules win.

**One peek.**

| Step | Time | Sticks and look |
|---|---|---|
| hidden at H | 0.6-1.2 s + (1 - aggression) x 0.8 s, so 0.6-2.0 s; a reload in progress keeps the bot hidden until it ends | none; look held on the last seen point |
| step out H to O | 0.2-0.4 s | one direction, run, held to the end of the step (never under 0.15 s) |
| exposed at O | settle 0.15-0.30 s before the first round, then one burst (70 %) or two; exposed 0.5-1.6 s in all (bolt snipers 0.7-1.4 s: one round, then back to work the bolt; machine guns 0.9-2.0 s) | zero, or a walk drift across the opening in half of the peeks |
| step back O to H | 0.2-0.4 s | one direction, run |

- Enemy not in view on stepping out: wait 0.4-0.9 s, then back. Two empty peeks end the series.
- Next peek from the other side with chance 0.25 when the cover has a second out point within 3 m of H.
- Crouched: when the cover only hides a crouched body, or with chance 0.5 x persona crouch_fight at tall cover, the whole series is played crouched (one stance change in, one out, inside today's one change per 2.5 s). No stand-and-duck pop-ups: they would need stance changes faster than the runner allows and faster than we have seen a real client send.
- A series is 2-5 peeks and at most 12 s at one cover, then: push, another cover at least 5 m off, or the open fight. It ends 4 s after the last sighting. Time hidden counts as a timed action for the stall rules.
- No fire while the line is closed and no tracking through the cover: the look target while hidden is the last seen point (the existing wall rules; nothing here touches the line checks).

**Open ground** (no pair within 3 m): spells of 0.4-1.2 s replace the runner's 0.8-2.0 s strafes and 0.6-1.8 s stands. Kinds: strafe left or right at walk (today's strafe is 60-75 % stick, which is walk speed; run would make bots harder to hit), stand (0.4-0.9 s), advance or give ground on a diagonal when the range is wrong. No more than two reversals in a row. Share of standing spells per persona = 1 - today's STRAFE_CHANCE, so the share of rounds fired standing still does not move.

- Lethality: peeking cuts the time a bot can be hit, and firing from a standstill at O earns head Hits. Paid for by the settle before the first round, the drift in half of the peeks, the per-fight chance and peek_share, which the duel harness sets so that with cover the duel time is never shorter than off and at most 15 % longer, and Hits per second and head share of Hits stay within 10 % of off.
- Scores: exposed time per peek and hidden time inside the ranges above; steps into blocked cells = 0; rounds fired with the line closed = 0; share of rounds fired standing still within 5 points of off; stick changes per fight minute under about 120, no direction under 0.15 s, no more than two reversals in a row (scored apart from routing).

### 4. hit_react (hand-back ftb125-4)

- One reaction per volley: the first Hit after 1.5 s without one starts a clock of reaction x 0.8, kept inside 0.20-0.45 s. Further Hits inside 1.5-3 s do not restart it.
- Shooter in view (inside the view cone with a clear line): after the clock the bot either breaks its line with a side step spell of 0.3-0.6 s across the shooter's bearing (chance 0.3 + 0.5 x strafe), or stands and trades. A crouch drop instead of the step with chance 0.5 x crouch_fight, only if no stance change in the last 2.5 s.
- Shooter not in view: nothing happens before the clock runs out (today the body starts turning in the same tick). Then a side step or run of 0.4-0.8 s out of the line, and the turn toward where the shot came from, at the normal turn limit, to a bearing off by 15-35 degrees (the hit marker gives a rough direction), then a scan. Earliest time facing the shooter = clock + angle / 150 degrees a second. Firing needs sight and the first-shot clock, as for any new enemy. The shot-at-us memory still only turns attention.
- Badly hurt (health under 0.4, today's line, chance = caution as today) with a hide H within 4 m: go there at a run, stay hidden 1.0-2.6 s (1.0 + (1 - aggression) x 2.0 s, the game's own cover time), then peek or leave. The finder replaces today's eight random tries within 14 m and the walk home to the spawn. Not when last alive, carrying, planting or defusing.
- Wire: the flinch record (state 25) stays as sent today. Receivers accept only 25, 15 or 11 while a 25 is pending (FUN_08a2bb60), so a crouch record sent right after a flinch may be dropped on the other screens while the bot believes it crouched; the crouch drop therefore waits for the flinch to end. UNKNOWN: how long a state 25 holds on a receiver (see questions).
- Scores: no body turn toward an unseen shooter before the clock; time from Hit to facing the shooter never under clock + turn time; share of Hits followed by a line break; deaths within 2 s of the first Hit taken not lower than off (bots must not get harder to finish).

### 5. press_hurt (hand-back ftb125-4)

- A bot counts its own landed Hits per enemy (the runner already knows each one). It never reads the enemy's health bytes.
- Trigger: at least 2 Hits (rifle, machine gun), 3 (SMG) or 1 (sniper, shotgun) on one enemy in the last 3 s, and that enemy breaks sight for more than 0.4 s.
- Effect, a bias on what engage.py does now when a target is lost: chase chance = persona.chase + 0.25 (cap 0.9), linger cut to 0.3-0.9 s, the last 4 m to the last seen point taken at a walk with the look on the corner. Given up after 6-10 s without sight.
- Hurt itself (health under 0.5): the bias turns round: chase chance - 0.25, and the hurt-and-cover rule of section 4 applies.
- The role and objective rules win every time; this only shifts the odds inside what they allow.
- Scores: share of lost hurt targets pushed, time from sight break to push, share of pushes ending in the pusher's death; kills per minute and duel time within 10 % of off.

### 6. Playtest notes, 2026-11-16: fire_mix and press (hand-back ftb125-2)

"I think bots need to be a tiny bit more aggressive btw and having more varied firing patterns no necessarily be more accurate however". (He then asked for about 5 % more accuracy and withdrew it at 6:19 PM: "nevermind on the accuracy fix its okay as is". No accuracy dial is in this change; accuracy stays where it is.) Two switches, each off, each a dial of its own, so the rig can turn them on one at a time. fight_peek moves to hand-back 4 with hit_react (it needs Intent.fight_move from FTB154 either way).

**fire_mix** (needs burst_discipline; brain\fightfeel.py Rhythm.mix, _mixed). Under burst_discipline a bot fires one burst shape per range band. His own AK-47 in the capture went 9, 6, 9, 12, 4, 1. A real online player on film (\briefs\footage-xThWbVw1JlQ.md, one good player with an M8, Market Day): 14 rounds, 0.3 s, 5 rounds; 5, 0.3 s, 5; 10, 0.3 s, 5; 17 in one hold; 13 rounds in quick pulls of 1-2 at about four pulls a second while walking in at 6-8 m; a 3-round poke only as a follow-up; pulls of very different length inside one fight. With fire_mix a share of the bursts in the close and mid bands takes another shape:

| Shape | What | Who leans to it |
|---|---|---|
| long | the band's hold x 1.5-2.8 at mid range (up to about 1.8 s, 14-20 rounds), x 1.5-2.1 close in, machine guns x 1.2-1.5; never over 70 % of a magazine | sprayers (persona.spray), everybody close in, sprayers again from the third burst into one sighting, on a low magazine the careless |
| double | a burst of 0.6-1.0 x the hold, a breath of 0.2-0.4 s, a finish of 0.4-0.6 x the hold, then the pause both have earned less the breath (the film's 14 + 5 and 5 + 5 with 0.3 s between) | bold bots (persona.aggression) |
| tap (mid range) | 1-3 rounds | careful bots that do not spray; hardly ever with a machine gun; more on a low magazine for the careful |
| pulls (close in, in place of the tap) | a run of 4-8 quick pulls of 1-2 rounds, 0.07-0.15 s apart (the film's 13 rounds in 1.85 s), then the pause the rounds have earned less the breaths | bold bots; not machine guns |

- Shares for a middling bot at mid range: long 14 %, double 11 %, tap 9 %, each x the bot's own 0.5-1.6 (fixed for the match, the same for both its guns) x the persona and moment leanings; never more than 55 % of bursts off the band's shape. The first burst on a new enemy always keeps its shape (at mid range that is the short ranging burst: the film's 3-round poke at a second enemy), and a new enemy ends a double or a run of pulls.
- Measured shares of burst starts (12 bots a cell, 2 minutes of trigger each): M4A1, middling bot, 20 m: plain 68 %, double 13 %, long 11 %, tap 8 %; at 8 m: plain 64 %, long 18 %, double 13 %, pulls 6 %. Rusher at 8 m: plain 42 %, long 38 %, double 14 %, pulls 6 %. Sniper persona at 20 m: plain 73 %, tap 14 %, double 8 %, long 5 %. Spread of burst sizes (standard deviation, rounds; burst_discipline alone -> with fire_mix): M4A1 at 20 m 1.5 -> 2.6 (longest burst 8 -> 20 rounds), AK-47 at 20 m 1.1 -> 1.9 (6 -> 14), rusher M4A1 at 20 m 2.8 -> 4.6.
- Why it costs nothing in lethality: the pause follows the rounds fired (rounds per second unchanged) and Rhythm.settle sets the cone a burst starts from by its length (the average round as wide as before). Unit test over six guns and six personas: rounds per second of trigger time at most 5 % over burst_discipline alone and at most 7 % under (measured -5 to +3 %; a run of pulls takes its breaths), cone growth of the average round within -6 to +12 % (measured -4 to +10 %). A tap is not a sniper shot: it starts as unsettled as its length says.
- Not taken from the film: the whole magazine in one hold, twice running, at 20-25 m (58 rounds for one kill). A hold that runs the gun dry skips its pause and raises the rounds per second, so the long hold stops at 70 % of a magazine. MIX_LONG_MAG is the dial.
- Draws come from a generator of its own (label mix), so burst_discipline draws the same numbers with fire_mix on or off.
- Measured in the duel harness (burst_discipline alone -> burst_discipline + fire_mix; Silent Canyon, same seeds and spots; 1,800 duels a cell at 5 and 15 m, 600 at 30 and 60 m; 90 % bootstrap interval of the change):

| Cell | Duel time, median s | Duel time, mean s | Hits per second, mean | Rounds per kill, mean |
|---|---|---|---|---|
| 5 m open | 0.48 -> 0.48 (0 %, -10..+11) | 0.82 -> 0.82 (0 %, -7..+9) | 6.14 -> 6.13 (0 %, -3..+3) | 5.80 -> 5.76 (-1 %, -3..+2) |
| 5 m cover | 0.52 -> 0.52 (0 %, -4..+4) | 1.65 -> 1.68 (+2 %, -10..+15) | 5.47 -> 5.47 (0 %, -4..+4) | 6.55 -> 6.50 (-1 %, -4..+3) |
| 15 m open | 1.96 -> 1.92 (-2 %, -9..+3) | 3.43 -> 3.23 (-6 %, -12..+2) | 1.94 -> 1.99 (+3 %, -3..+8) | 15.03 -> 14.59 (-3 %, -6..+1) |
| 15 m cover | 2.37 -> 2.25 (-5 %, -12..+3) | 4.81 -> 4.75 (-1 %, -9..+5) | 1.94 -> 1.95 (+1 %, -6..+7) | 15.09 -> 14.91 (-1 %, -5..+2) |
| 30 m open | 7.79 -> 8.03 (+3 %, -8..+13) | 9.96 -> 10.01 (+1 %, -8..+9) | 0.68 -> 0.72 (+6 %, -11..+27) | 37.03 -> 36.88 (0 %, -6..+7) |
| 30 m cover | 7.25 -> 6.92 (-5 %, -19..+16) | 9.72 -> 9.84 (+1 %, -9..+11) | 0.91 -> 0.97 (+7 %, -12..+33) | 30.63 -> 30.31 (-1 %, -8..+5) |
| 60 m open | 7.90 -> 7.25 (-8 %, -24..+17) | 10.16 -> 9.92 (-2 %, -12..+9) | 1.47 -> 1.53 (+4 %, -16..+25) | 36.77 -> 35.45 (-4 %, -10..+4) |
| 60 m cover | 7.51 -> 7.78 (+4 %, -11..+22) | 9.47 -> 9.92 (+5 %, -7..+15) | 1.08 -> 1.02 (-5 %, -25..+22) | 36.77 -> 36.55 (-1 %, -7..+6) |

- Every cell is within 10 % of burst_discipline alone, every interval spans zero; head share and rounds fired standing still move by under one point. The one to keep an eye on is again 15 m open (-6 %), the cell where burst_discipline itself runs about 9.5 % shorter than off (section 1). Together they would be past the bar there; the mid-range dial proposed for burst_discipline is the place to take it back, not fire_mix.

**press** (brain\states\engage.py asks fightfeel.press_*; one number, fightfeel.PRESS = 0.25, 0 = today):

| Decision in the fight state | Today | With press at 0.25 |
|---|---|---|
| Pushes in from the first round | chance = aggression | + 0.075 x what is left to 1 |
| A fight going nowhere is changed after | 9-12 s | x 0.9 |
| ... and the change is a push (else a new angle) | 0.15 + 0.35 x aggression | + 0.15 |
| Our own Hits are landing: 2 on him inside 3 s (told by the runner, never his health) | nothing | pushes in, chance 0.3 x (0.5 + aggression), asked once per target, not under half health |
| Waits where it lost him | (0.5-1.5 s) x (0.6 + patience) + hesitation | x 0.85 |
| Goes after a lost target | chance = chase | + 0.15 x what is left to 1 |
| Settles into a hold after the fight | chance = patience | x 0.85 |

- A forward wish already reaches the wire in a fight (combat_sticks keeps it), so press needs no runner hook beyond brain.on_hit_landed for the fourth row. The first three and last three rows work on master as it is.
- The existing draws stay where they are in the bot's stream (the same number of draws, compared against a shifted value); the one new draw comes from a generator of its own (label press).
- This is the push half of press_hurt (section 5) brought forward. Its chase after a hurt enemy who breaks sight, and the turn-round when the bot itself is hurt, stay in hand-back 4.
- Role and objective rules win as before: press only shifts odds inside the fight state.
- Measured, brain sim (Silent Canyon, Market Day, Bad Habit, Getaway, 8 v 7 Suppression, 10 minutes, 9 seeds a map, paired by seed, off -> press on, master d739dcb): the share of fights the bot pushes 59.7 % -> 63.5 % (+3.8 +- 1.2 points), goes after a lost target 61.5 % -> 68.2 % (+6.6 +- 1.4), settles into a hold after a fight 23.0 % -> 17.7 % (-5.3 +- 1.1); fights per match 189 -> 218 (+29 +- 14: bots meet more often); kills per minute 2.21 -> 2.31 (+0.11 +- 0.20, no map past its own spread); Hits per round fired 0.121 -> 0.119; the gun dry inside a fight 6.8 % -> 5.3 %; longest still spell 162 -> 142 s; near-base share +2.6 points, bunched share +0.3. "A tiny bit more aggressive": more pushing and chasing, less waiting, the same accuracy and about the same lethality.
- Duel harness (1,200 duels a cell, 5 and 15 m, off -> press): duel time, Hits per second and rounds per kill all within 2 % (largest: 5 m cover duel-time mean -7 %, interval -21..+7). Two bots at fixed spots seldom reach the press rules, so this only shows that nothing in the trigger changed.
- The film agrees with the direction: both of the filmed player's close-range deaths were to a player running straight at him with the trigger held, and he himself walks in on an enemy at 6-8 m while firing. He also backs off behind a wall when hurt or empty; that half is hit_react and cover_reload's move to cover (hand-back 4). press never pushes a bot under half health.

### Hooks

- runner\firing.py Trigger (written): the optional rhythm object (burst, pause, and settle for the cone a burst starts from) and the not_before time; with rhythm None and not_before 0 the Trigger fires exactly as before (pinned shot timelines of fdc0b5f in runner\tests\test_feel_bursts.py). Line checks, range gate and Hit claims untouched.
- Brain states (written): engage, hunt, hold and objective ask fightfeel.wants_reload in place of their fixed reload share; with cover_reload off it returns the old comparison.
- bot_runner.py (FTB154, audit thread): the Trigger gets rhythm_for(...) where it is created; return_fire sets Trigger.not_before from first_shot_delay(...) at each new sighting in place of its flat clock; fight_move, on_hit_landed, can_stand / can_step and the feedback flags for the later hand-backs. Until then burst_discipline can only be measured in the duel harness, whose stand-in hooks (runner\tests\duel_harness.py feel_hooks) do the first two.

### Tests

- fire_mix and press: runner\tests\test_feel_mix.py (11), brain\tests\test_feel_press.py (5); the brain sim scorer counts pushes, chases, holds and the distance in a fight (brain\tests\feel_sim.py).
- Duel harness (runner\tests\duel_harness.py, runner level, no network): two real bots on Silent Canyon, 5 / 15 / 30 / 60 m, open ground and with cover, magazines full or mixed; all switches off, then each on. Medians of 600 duels a cell still move by 10-15 % on their own (the 60 m cells, where the rhythm is the same on and off, moved 15 %), so the cells that decide (5 and 15 m) are compared on 1,800 duels and by means with bootstrap intervals as well as medians. Duel time (first Hit to kill), first Hit to death, Hits per second on the target, rounds per kill, head share of Hits, share of rounds fired standing still: each within 10 % of off.
- Per switch, the unit tests in the brief, plus the FTB132 stick contract test with every switch on.
- Brain sim on Silent Canyon, Market Day, Bad Habit and Getaway (full teams, 10 minutes, three seeds) with the standing score table; kills per minute differ two- to threefold between seeds of one map, so a switch is judged on nine seeds, paired. The sim does not exercise the runner, so burst_discipline and the first-shot clock are judged by the harness and the rig.

### Wire answers (real-player captures, 2026-11-16; \briefs\ftb125-wire-facts.md)

- A hit reaction (state 25) lasts 0.53-0.60 s and does not restart while it plays; a stance record can follow from 0.6 s. hit_react: the crouch waits 0.6 s after the flinch starts.
- The reload flag lasts about 1.1 s for a moving soldier and 1.8 s for a standing one, and stays set through running and a knock-down. So a bot may move while it reloads (cover_reload's move to cover). No sample of a chosen stance change during a reload: none is made.
- A player changes stance as fast as 0.45 s (then 0.9-1.1 s, mostly 2-10 s). The runner's 2.5 s floor is far on the safe side; 1.0 s reads as a calm player. The floor is the runner's (FTB154); the brain reads Intent.feedback.stance_locked_until either way.
- The shot counter always steps by 1, one packet per round.
- Cadence inside a burst already matches the game: AK-47 606 rpm in the game table = 0.099-0.109 s a round in the Trigger against 0.100-0.112 s captured; 9mm SUB 952 rpm = 0.060-0.069 s against 0.060-0.067 s. (The 5.9 and 9.2 rounds a second in the table at the top of this section are averages over burst and pause.) Captured player AK-47 bursts: 9, 6, 9, 12, 4, 1 rounds with 0.94-1.27 s between, about 3.8 rounds a second of fight; the bots' pauses are 0.35-0.75 s. Nothing here asks for faster fire.
- Still unknown: reload time per weapon class beyond the two clusters, flinch arguments for crouched or prone victims.

### 7. Sniper rifles and full auto at arm's length (FTB145; switches sniper_pace, cqc_hold; hand-back ftb125-3)

Both live in runner\firing.py (the numbers in brain\fightfeel.py), so they work on the rig with no bot_runner hook, with or without burst_discipline. Both land off.

**sniper_pace.** Playtest feedback: snipers were scary at long range in good hands, much more accurate than rifles, never sprayed, a hit usually killed, nobody was cracked at it on PSP controls; the M1 fires slowly anyway, hits less hard, did a lot of damage up close and was mostly run close in with a laser sight. Today every sniper-class gun waits 1.0-3.0 s x the persona's pause factor (0.7-1.6) after its own cycle, at any range: a bolt gun fires every 2.2-6.6 s, an SR-25 or M1 every 1.0-5.3 s, at 5 m as at 80 m. Sniper bots land about one Hit per 20 s of sight and get 0.3-0.5 kills a 10-minute run against 3-6 for rifles. The aim side (a settled aim after about a second still and on target) is in `bot_runner.aim_error`. This is the rhythm side.

| Gun | Today, shot to shot | sniper_pace |
|---|---|---|
| bolt: M40A1 (cycle 1.5 s), L96AW (1.8 s), M87ELR (2.1 s), crossbow (2.0 s) | 2.2-6.6 s | cycle + 0.05-0.6 s back on the target, never over 2.6 s: 1.5-2.6 s |
| self-loading: M1 (cycle 0.5 s), SR-25 and SAS-R (0.3 s) | 1.0-5.3 s | aimed single shots, x the persona's factor: under 12 m 0.6-1.0 s (never under cycle + 0.1 s), 12-30 m 0.8-1.4 s, past 30 m 1.0-1.9 s (from 12 m out never under twice the cycle: the M1 1.0 s) |
| VSV-39 (the one automatic) | holds like a rifle | 2-4 rounds under 12 m, 2-3 to 30 m, 1-2 past it; pauses 0.5-1.0, 0.6-1.2, 0.9-1.6 s |

- The persona's pause factor is kept inside 0.8-1.3 for these guns (a sniper persona 1.3, a rusher 0.8). Draws come from a generator of its own (label sniper-pace); the old draw is still taken, so the bot's stream runs on as before (unit test).
- Never a spray: no sniper-class gun fires faster than the table; the repeating crossbow keeps its own 0.1 s cycle and the self-loading floor.
- "Slower for the M1" is read as slower than the SR-25 and SAS-R (twice its 0.5 s cycle from 12 m out, against 0.6 s for theirs), not slower than a bolt gun. The M1's lower damage per hit is in the game's own table and untouched.
- Close-range use: the pace is quickest close in; the personas that are not snipers already carry these guns into close fights.

Measured in the duel harness on d739dcb (the first bot armed with the gun, bare, against the lobby's mix of guns and personas; off -> on; share of decided duels the armed bot wins):

| Gun, cell | Duels | Rounds a second, armed bot | Wins |
|---|---|---|---|
| M1, 5 m open / cover | 300 | 0.54 -> 1.06 / 0.39 -> 0.62 | 5 % -> 10 % / 7 % -> 9 % |
| M1, 15 m open / cover | 300 | 0.39 -> 0.72 / 0.28 -> 0.46 | 7 % -> 15 % / 10 % -> 12 % |
| SR-25, 15 m open / cover | 200 | 0.41 -> 0.72 / 0.28 -> 0.45 | 11 % -> 14 % / 9 % -> 17 % |
| SR-25, 60 m open / cover | 200 | 0.27 -> 0.39 / 0.27 -> 0.43 | 6 % -> 14 % / 10 % -> 18 % |
| M40A1, 30 m open / cover | 200 | 0.23 -> 0.36 / 0.19 -> 0.30 | 5 % -> 10 % / 4 % -> 9 % |
| M40A1, 60 m open / cover | 200 | 0.20 -> 0.30 / 0.20 -> 0.30 | 5 % -> 8 % / 4 % -> 8 % |

- The rhythm alone roughly doubles a sniper bot's chance in a duel and leaves it well short of a rifle: about one duel in ten. What makes a sniper scary at range is the aim, which is the audit thread's rule. These numbers are the base that rule starts from: with both on, the duel harness should be run again at 30 and 60 m, aiming at a sniper bot winning about half its duels past 30 m and under a third inside 15 m ("capable but not OP").
- First round after sighting unchanged (0.65-0.71 s open, 0.8-1.4 s with cover).

**cqc_hold.** Inside 5 m a gun on automatic (not a sniper rifle, not a burst-mode gun such as the M16A2) is held down until the magazine is dry, the enemy is down or out of view, or he is past 7 m; then the finger comes off for 0.25 s and the bursts of today (or of burst_discipline) start again. From 7 m out nothing changes. The cone grows by the round as in any burst, so a hold is wider per round than a burst, never tighter; what rises is rounds per second, because there are no pauses. No draw is taken for it.

- The hold starts at 6 m eye to eye and ends past 8 m: "like 5 m" on the ground, and two bots set 5 m apart measure 5-6 m between them while they strafe (median 5.7 m at the rounds fired, 30 probe duels).

Measured in the duel harness on d739dcb (1,800 duels a cell, off -> cqc_hold on):

| Cell | Duel time, median s | Duel time, mean s | Hits per second, mean | Rounds per kill, mean |
|---|---|---|---|---|
| 3 m open | 0.40 -> 0.40 (0 %, -3..+2) | 0.68 -> 0.66 (-4 %, -11..+4) | 6.83 -> 6.91 (+1 %, -1..+4) | 5.03 -> 5.14 (+2 %, -1..+5) |
| 3 m cover | 0.42 -> 0.42 (0 %, -2..+5) | 1.21 -> 1.20 (0 %, -12..+14) | 6.36 -> 6.44 (+1 %, -2..+5) | 5.70 -> 5.87 (+3 %, -1..+8) |
| 5 m open | 0.43 -> 0.44 (+2 %, -2..+8) | 0.78 -> 0.75 (-4 %, -11..+6) | 6.16 -> 6.26 (+2 %, -1..+4) | 5.67 -> 5.82 (+3 %, 0..+5) |
| 5 m cover | 0.50 -> 0.50 (0 %, -6..+2) | 1.77 -> 1.67 (-6 %, -16..+7) | 5.49 -> 5.63 (+3 %, -1..+6) | 6.45 -> 6.49 (+1 %, -3..+4) |

- With burst_discipline on as well (burst_discipline alone -> both, 1,800 duels a cell): 5 m open duel-time mean 0.77 -> 0.75 s (-3 %, -10..+6), with cover 1.74 -> 1.65 s (-5 %, -15..+8); Hits per second +2 and +4 %. Against everything off: -4 % and -7 %, intervals across zero.
- How deadly close fights are does not move: every duel-time figure within 6 % with intervals across zero, Hits per second +1 to +3 %, rounds per kill +1 to +3 % (a hold sprays a little more per kill). Head share 3.8-4.4 % both ways.
- Why so little: most close fights were already over inside the first trigger pull of 0.5-1.0 s (78 % of 5 m duels on open ground end within a second of the first Hit). What changes is the fights that are not: no gaps in the fire, and fewer of them drag on (5 m open: duels lasting over a second 394 -> 299 of 1,800; with cover 554 -> 469). It is a change in how a close fight looks and sounds, which is what was asked, not in who wins.

### Future ideas

- One to three trailing rounds into a target that has just dropped, for bots with poor burst control (no Hits are claimed on a dead body).
- Switching the gun to single shot (field 32) past effective range.
- Staggering reloads between teammates from each other's reload flag.
- Blind fire and grenades from behind cover.

## 2n. Situational roles (FTB127, switches situational_roles, roles_push)

Clayton, 2026-11-16 13:18: "Would it be more intuitive if they could access all bot roles but dependent on the reasoning? Like smarter bots so they dont just get stuck camping or waiting". Until now the persona fixed how a bot played for the whole match. With the switch on every bot can play every role and picks by the situation; the persona is a lean. Code: work\bots\brain\roles.py (scoring, rules, the per-bot RoleMind) and work\bots\brain\role_table.py (one table per team, caps). Off by default until a rig run has tried it.

**Roles and what they run on.** No new behaviour states.

| role | state | what the role gives the state |
|---|---|---|
| rusher | hunt | lean: pushes, never takes a post, almost never sits (aggression 0.95, patience 0.02 at 75 % role, 25 % persona). While the enemy carries the bomb the two rushers nearest to the carrier get the task "stop carrier" (objective state); the others hunt |
| flanker | hunt | lean: hunt's flank option, few posts |
| support | hunt | lean: follows teammates (hunt's group option x4) |
| sniper | hunt and hold | lean: posts x3, long holds (30 to 45 s per spot, the existing cap), scoped |
| camper | hunt and hold | lean: posts x3, long holds, crouched |
| carrier | objective | task grab (bomb lying), deliver (carrying) |
| planter | objective | the carrier within 25 m of the plant site, task deliver |
| defuser | objective | task disarm |
| escort | objective | cover the lying bomb within 10 m, follow the carrier, follow the defuser |
| defender | objective | hold at the own base (task defend); guard our planted bomb |

Fighting (engage, investigate) stays the persona's. Stance on the wire stays the runner's rule (only camper and sniper personas crouch outside fights).

**When a role is looked at again.** On events only: round start, a teammate's death, an enemy's death, numbers changing, the bomb lying free, picked up, planted, gone, the bomb duty changing (see below), last alive, the clock passing 120 s and 60 s, health under 0.4, ammunition under 25 %, another primary weapon, the fail-safe's stage 3 (brain.forget_destination(unreachable=True)), the team shrinking under the bot's role, a trade (push dial). Each tick only compares a small tuple; no scoring without an event.

**Scores** (roles picked by score: rusher, flanker, support, defender, sniper, camper).

| input | values |
|---|---|
| base | rusher 0.50, flanker 0.42, support 0.40, defender 0.36, sniper 0.22, camper 0.20 |
| persona | rusher: rusher +0.30, flanker +0.12. flanker: flanker +0.30, rusher +0.12. sniper: sniper +0.30, camper +0.15. camper: camper +0.30, defender +0.18. sneaker: flanker +0.24, camper +0.10. noobtuber: support +0.18, rusher +0.10. objective: defender +0.15, support +0.10, rusher +0.08. support: support +0.30, defender +0.12. newbie: rusher +0.12. tryhard: rusher +0.14, flanker +0.14 |
| primary weapon | sniper rifle: sniper +0.45, camper +0.10, rusher -0.25, flanker -0.15. shotgun or SMG: rusher +0.20, flanker +0.10, sniper -0.40. machine gun: support +0.20, defender +0.15, camper +0.10, sniper -0.30. assault rifle: sniper -0.25. rifle: sniper -0.05. crossbow: flanker +0.10, sniper -0.30 |
| bomb | enemy carries it: defender +0.30, rusher +0.10, sniper +0.05, camper -0.10. lying free or ours: defender -0.10, rusher +0.05, flanker +0.05 |
| distance to the own base | defender +0.15 at the base, fading to 0 at 60 m |
| numbers | one or two more alive than the enemy: rusher +0.06 each, flanker +0.04 each. two or more fewer: defender +0.12, support +0.15, camper +0.08, rusher -0.10 |
| clock under 120 s | rusher +0.15, sniper -0.15, defender -0.10 |
| health under 0.4 | support +0.20, defender +0.10, rusher -0.25, flanker -0.10 |
| ammunition under 25 % | support +0.15, rusher -0.15 |
| team needs | nobody on the team plays it: rusher +0.15, flanker +0.06, support +0.04; nobody defends while the enemy carries the bomb: defender +0.15 |
| crowd | per teammate already in the role: rusher -0.03, others -0.06 |
| fail-safe stage 3 | the role held at that moment -0.5 for 30 s |
| per life | each role one roll of -0.05 to +0.05 at round start, so picks differ from round to round |

**Switching.** Another role must beat the current one by 0.15 and the current one must have lasted 15 s; after a hard event (round start, bomb planted or gone, last alive, clock under 60 s, three or more up, fail-safe stage 3, over the cap) 0.05 and 4 s. Outside hard events at most one switch per 10 s per bot. A role that is closed to the bot (banned, cap full, a bomb duty that ended) is left at once. A bot that comes off a bomb duty is scored afresh (going back to the role held before the duty was tried and cost plants in the sim: 0.35 against 0.51 a round over 11 seeds on Silent Canyon).

**The team table** (role_table.py, one per team, nothing crosses teams; human teammates and bots of another process count as alive, never as holders).

| role | cap for n alive |
|---|---|
| rusher | n |
| flanker, support | n // 3, at least 1; 0 for the last alive |
| sniper | 1, from six alive 2; 0 for the last alive |
| camper | n // 4; 0 at three or fewer |
| defender | 2 at most and n // 2 at most; 0 without a base or for the last alive; everyone left while our bomb is planted |
| carrier, planter, defuser | 1 while the bomb's state asks for it |
| escort | 1 while the bomb lies free, is carried by us or is planted at our base |

When the team shrinks under a role the newest holders go first.

**Hard rules** (they name the role outright, in this order).

1. The bot with the bomb is the carrier, the planter within 25 m of the site. It never holds, and its task is always "deliver": objectives.plan alone lets a patient persona guard its own tent with the bomb in hand (the far site, 20 / (1 + d / 30), scores under the near guard spot, (2 + 3 x patience) / (1 + d / 30)); with the roles on that pick is replaced by the nearest site.
2. Bomb lying free: the carrier is single_grabber's grabber (objectives.grab_role, unchanged: nearest, 5 m swap margin, stands down after 8 s inside 10 m without the pickup), the escort its cover. If no bot of the table is on the bomb for 1.5 s (a human is nearest and does not take it, or the nearest stood down) the nearest bot takes it. The last one alive takes it at once.
3. Enemy's bomb planted at our base: the nearest bot is the defuser (kept unless another is 5 m nearer), the bot nearest to him escorts, every other bot moves on the bomb (rusher, task "retake the bomb", within 10 m).
4. Our bomb planted: everyone left guards it (defender, task "guard the bomb"): a spot 4 to 14 m from it with a clear line to it and, when one exists, no line to the enemy's side, rather not within 7 m of a teammate; another spot every 15 to 40 s (8 to 14 s for the last one alive, who keeps moving); clear of the blast with 6 s of fuse left.
5. Last alive: never defender, sniper, camper, support or flanker. Carrier if the bomb lies free, else rusher (task "stop carrier" when the enemy carries it).
6. Losing on the clock (bomb free or ours, no plant, under 60 s; or, in a mode without a bomb, not ahead on players alive under 60 s): escort stays with the bomb, everyone else is a rusher whose only hunt destination is the enemy's site (within 10 m).
7. Three or more alive than the enemy: no defender, sniper or camper; nobody holds.
8. Camper is closed at three or fewer alive and under 120 s on the clock.
9. A teammate down beside the bot (the runner offers that job to one bot, FTB201, switch revives): the revive comes before any role job that is not urgent, as in objectives.plan. The carrier keeps walking; a defuse, a retake and the escort of the defuser are not dropped for it.

While a hard rule forbids holding (1, 5, 6, 7 and every bomb duty) a bot in the hold state gets up on the next tick and HoldState.enter ends a new hold at once.

**Bomb duty.** grab_role and escort_mine are asked every tick as before. A change of duty counts at once when the bomb itself changed, when another bot took the duty over or when the bomb has no carrier; otherwise only after it lasted 1.0 s, so two bots about as far from the bomb do not trade roles back and forth. The escort (of the lying bomb and of the carrier) keeps the job until a teammate is 5 m nearer to what he escorts (roles.ESCORT_SWAP_M); FTB131's nearest-teammate rule names him only when the job is open.

**Hooks** (each skipped while brain.roles is None, which is the case with the switch off).

| file | where | what |
|---|---|---|
| brain\brain.py | BotBrain.__init__ | `self.roles = roles.attach(self)` |
| brain\brain.py | tick, after perception | `self.roles.tick(self)` |
| brain\brain.py | forget_destination | `self.roles.note('watchdog_3')` when unreachable |
| brain\brain.py | plan_objective | the role's task in Demolition (`roles.plan`) instead of objectives.plan |
| brain\brain.py | wants_objective | in Demolition: true when the role has a task |
| brain\states\hunt.py | _pick_destination, update | `p = roles.lean`; `options = roles.hunt_options(ctx, options)` |
| brain\states\hold.py | enter | `p = roles.lean`; the hold ends at once when `roles.may_hold` says no |
| net\runner\bot_runner.py | after the "brain state: note" line | writes `brain.roles.lines()` to the bot's log |

Other modes with objectives (Control, Extraction, Intel) keep objectives.plan; there the role only leans hunt and hold.

**Log.** One line per role change in the bot's notes: `role <soldier> t=<brain time> <from> -> <to>: <reason> (<best role> <score>, <second> <score>)`. A rule's reason is its name ("nearest to the bomb", "last alive", "losing on the clock", "guards our planted bomb" ...); a scored change reads "on <event>". The first pick of a life reads `none -> <role>` and is not a change. For the audit: role changes per bot-minute (target 0.5 to 3; most are bomb duties handed on), changes by choice per bot-minute (both roles picked by score, reason "on <event>"; target under 1), share of time per role per team, time with no carrier while the bomb is free, campers alive at three or fewer (must be zero).

**Lanes** (FTB124, switch lanes; section Lanes below). On every role change `roles.take_lane(brain, role)` asks for the lane of the role's kind (roles.LANE_KIND): flanker `lanes.pick(map, team, other, 'outer')`, sniper and camper 'long_sight'; the other roles, rushers too, keep the lane of their spawn claim (rushers are a third of a team: pulling them onto the shortest lane bunched it, 12.7 % against 4.1 % in brain\tests\test_bunching.py with roles and lanes on). The move is `lanes.switch_for(brain, lane=<index>, reason='role <role>')`, so it shows in brain.lane_log and in lanes.table. The bot stays on its lane when the wanted lane is full (roles.lane_cap: lanes.cap_for(team size, lanes) where the lanes module has it, else 3), when the team has fewer bots than lanes (the lanes keep a thin team on the short lanes), or when it is the last walker of its lane on a team with a walker on every lane: the roles do not undo the spread. The role of a new life is picked on its first live tick, before the respawn state claims the bot's lane (lanes.claim_for); the request waits in RoleMind.lane_wish and is made on the first tick the bot has a lane (RoleMind._ask_lane). It is asked once per role change; a lane that frees up later is not asked for again. The push point itself comes from the lanes' own hunt hook (lanes.push_point), not from the roles. With the lanes switch off, or in a tree without brain\lanes.py, take_lane does nothing.

**Push dial** (switch roles_push, on by default, only with situational_roles on; Clayton, 2026-11-16 17:35: "bots need to be a tiny bit more aggressive ... not necessarily be more accurate"). roles.PUSH scales all of it (1.0 = a tiny bit, 0 = none); nothing in it touches aim, spread or fire.

| what | value at PUSH 1.0 |
|---|---|
| team even or ahead on players alive | rusher +0.06, flanker +0.04, defender -0.05, camper -0.05, sniper -0.03 |
| a trade (a teammate and an enemy dead within 6 s of each other, on the bot's own clock) | an event "trade" (not a hard one); for 20 s rusher +0.12, flanker +0.06 and hunt's push and heat options count double; a bot holding a spot gets up when the team is even or ahead. No new trade push for 25 s after one ends: respawn modes trade all the time, and a push that never ends bunches a lane |
| losing on the clock (attackers move on the site) | starts at 80 s left, not 60 |
| holds | a role's camp_seconds x 0.8 (the caps of short_holds still apply) |
| hunt | a role's aggression +0.05 (more push destinations, fewer posts) |

No single score term is larger than the switching margin, so the dial tips close calls and leaves clear ones alone (a camper persona with a sniper rifle still snipes or camps when even).

**Shut doors.** The nav points leftdoor1..5 exist on Frosty's Revenge and Thin Ice only, and the collision mesh has those doors shut. With the roles on, a hunt post within 4 m of one (roles.SHUT_POINTS, SHUT_M) is replaced by another point of interest, drawn on the role's own generator. Lane routes are the lanes module's.

**Random numbers.** The role code has its own generator, seeded from the bot's without drawing from it; it never draws from the brain's stream.

**Sim.** `python -m brain.sim.roles_sim --map poppy-field --seeds 1 2 3 [--roles off]` (from work\bots): round-based Demolition on the real maps with a round clock and the runner's staged fail-safe, one scorecard line per run. It reads switches.json or FTB2_SWITCHES like the bots do, so `{"lanes": true}` gives a run with roles and lanes together (the line carries "lanes": true).

## 2p. Taunts the way players used them (FTB241, switch taunt_moments)

Clayton, 2026-11-16 9:24 PM: "I like the taunts"; 9:26 PM: taunts were made "after round win or game win announcements, when someone killed another player sometimes or randomly throughout the match when getting into encounters and then having to hide or move position ... just to tease each other". Real online footage (\briefs\footage-xThWbVw1JlQ.md): about 12 taunts from 6 of about 11 players in 5 minutes, 3-7 s after a kill or a round win, some in the first seconds of a round before any contact, once from cover after healing; only menu taunts, no typed chat.

Today (FTB076, FTB128) a bot taunts only after a kill: a "taunter" (about one bot in five), at most every second kill, 45 s apart, 1.2-2.0 s after the game's own ENEMY KILL line. Typed chat is never sent.

With taunt_moments (runner\voice.py; the game's own lines 70-72, app 9, to everyone, as today):

| Moment | When | Chance for a bot that taunts |
|---|---|---|
| round won | still standing at the round-over announcement, 3-7 s after it (sent while the round is over, up to 10 s after) | 0.40 |
| match won | still standing when the match ends, 3-7 s after | 0.65 |
| a kill | 3-7 s after (the game's own ENEMY KILL line comes first) | 0.35 (x 1.4 grenade, x 1.5 on a third kill running) |
| an encounter broken off | contact for at least 1.5 s, then lost: 1.5-4 s later, behind cover or on the move | 0.14 |
| early in a round | 2-12 s after the start, before anyone has met | 0.20 |

- Each chance x (0.6 + 0.8 x the persona's taunting). Whether a bot taunts at all is its own draw: 0.30 + 0.50 x taunting, about half the room (noobtubers and newbies most, sneakers least). Quiet players included: a taunt is two button presses, not talk.
- Limits: one bot never twice within 30 s and never the same line within 60 s; the whole room never two taunts within 2 s and at most 4 a minute. Alive only: death drops a queued taunt, and nothing goes out while dead. Never typed.
- Draws come from a generator of its own (label taunts); with the switch off not one draw is taken and FTB076's kill taunt runs as before.
- Rate, synthetic 10-minute matches of 15 bots (20 matches; fights, kills and deaths at the brain sim's rates, rounds of 2.5 minutes): 1.5 taunts a minute in the room (9-20 a match), from about 6 of the 15 bots; by moment: encounters broken off 30 %, round won 22 %, kills 20 %, early in a round 19 %, match won 10 %. Off: 0.06 a minute (FTB076's kill taunt; about one bot in thirty ever taunts). The footage's room heard about 2.4 a minute from 11 players.
- Wire: needs one line in bot_runner.py (audit thread), where the GameState phase goes to 6 (match over): self.voice.match_end(self.clock()). Without it the match-won taunt never fires; the rest works on master as it is. Whether the game plays a Message sent during phase 4 (round over) is taken from the footage (taunts 3-7 s after a round win); the first rig run with the switch on should show them in the host's log.
- Scores for the rig: taunts per alive bot-minute and per room-minute (notes log "voice 70/71/72"), the share sent while the round is over, the gap between two taunts in the room (never under 2 s).

## 2o. Skill mix across the room (FTB240, switch skill_mix)

Clayton, 2026-11-16 21:20: a room like a real 2013 lobby, with a few great players, some average and some bad, varying aim, reaction time and decision quality per bot. It sits beside the roles and the push dial and changes neither.

| step | with skill_mix off (as before) | with skill_mix on (brain\skill_mix.py) |
|---|---|---|
| room levels (difficulty.lobby_levels, used by the manager for 16 seats and by make_lobby) | each seat drawn alone: 12 % shark, 15 % new kid, the rest around the difficulty | fixed tiers (skill_mix.counts): for 16 seats 3 great (0.82-0.95), 2 strong (difficulty +0.15..+0.25), 6 average (difficulty -0.08..+0.08), 2 weak (difficulty -0.24..-0.14), 3 bad (0.05-0.16); from 4 seats on at least one great and one bad |
| sides | make_lobby zips levels with shuffled sides | the levels come in pairs of neighbours in rank (seat 1 and 2, 3 and 4, ...), the pairs shuffled; the manager's roster fills the side with fewer players, so a pair lands on both sides; make_lobby splits the ranked levels across its sides in snake order (skill_mix.split) |
| persona skill_bias (newbie -0.25, tryhard +0.22) | added in full | a third of it (skill_mix.BIAS_SHARE), so a bot stays in its tier |
| the bot's Skill (identity.make_bot) | Skill.from_level(level) | three sub-levels around the level, one a strength and one a weakness 0.06 to 0.16 off it (skill_mix.profile): aim (aim_error_deg, flick_error_deg, settle_time, turn_speed_deg, turn_accel_deg, burst_control), reaction (reaction_time, fov_deg, view_distance, hearing_radius), decisions (memory_time, mistake_rate, hesitation, trigger_discipline). Skill.level is their mean; Skill.parts holds them |

Random numbers: skill_mix draws from its own generators, seeded from the caller's generator state (read, not advanced) and the label 'skill_mix'. The caller makes the same draws as with the switch off, so names, sides, looks, loadouts and seeds are the same either way; only the levels and the skills differ.

Where it shows: the runner reads Skill.level (scope steadiness, grenade reaction) and the brain the fields (perception, aim, engage, hunt, the mistakes in brain.py). The manager's bot line keeps "skill %.2f" (the mean). The brain sim's scorecard has kill_spread, top3_kill_share, net_by_tier and bots_by_tier.

## 2f. Hands-on session (Clayton, 2026-11-16 02:28-, client side logged)

Second session, played by hand: client window (Mercenaries, soldier obj 102) against a host window (SEALs, obj 4).

**Connection value.** The first header byte is not a fixed 0x76: byte 0 plus the low 2 bits of byte 1 form a 10-bit value per connection and direction that changes between sessions (first session reliable 0x076, client broadcast 0x2AB, host 0x320; this session 0x3D0, 0x112, 0x3CC; lobby discovery 0x1C3 in both). The join request ends with the client's broadcast value (`... ab 02` = 0x2AB, `... 12 01` = 0x112). Unreliable blocks are the same block format with block flags 0 and no seq. ftb2proto treats the value as opaque. How the reliable value is chosen is open (a bot needs it).

**Hit (app 1), 8 bytes:** `u16 shooter obj, u16 victim obj, u8 weapon (0x25 here), u8 damage (2), u8 (0x14), u8 part` (low nibble body part 1/3/5, bit 4 set). Sent reliable by the shooter's client, one per bullet that hits. The victim's game applies it and answers with its own SealState changes.

**Damage and death (SealState fields):**
| idx | off | meaning | values |
|---|---|---|---|
| 25-29 | 5B-5F | health of 5 body parts | 255 full, drops per Hit (230, 205, 179 ...), 0 dead |
| 30 | 60 | life state | 1 alive, 2 dead, 3 dead/spectating (about 2 s later) |
| 10 | 2E | killer object | 102 when the client killed the host; 255 when the client died on its own; 65535 alive |
| 8 | 1E | action | 255 at death; 121 while dead between rounds; 51/58 at spawn |
| 12 | 20 | | 1 at death, 0 at spawn |
| 31 | 61 | death kind / random | 37, 154, 171 |
| 32 | 62 | posture | 0 at death, 1 while dead |
| 15 | 26 | | host 1 after its first death, 2 after its second (deaths?) |
At a new round every soldier gets one reliable FieldUpdate with spawn position, heading, action 51/58, health 255, life state 1.

**Stance, weapon and action fields (inferred from the data; Clayton played freely, so no labels):**
| field | values and reading | status |
|---|---|---|
| 32 posture + 8 action | 8 + 58 standing, 1 + 121/122 crouched, 17 + 171 prone (they change together, at stance-key pace; 58/51 is also the spawn pose) | likely |
| 36 weapon_state u8[5] | an **event record**: `[event, arg, counter mod 8, ff, ff]`; the counter advances on every new event so repeats are seen. Events: 1, 2, 3 (between shots and grenades; likely weapon slot / switch and fire mode), 13 (once, after a grenade: likely reload), 39 with the bomb (plant/defuse), 25 with arg 80 when hit (flinch), 15 and 11 at death (weapon drops; matching Wep PU pickups follow) | likely layout, event names guesses |
| 23 hand_state | toggles 1/2 about once a second while fighting and around throws: weapon raised/aiming vs lowered | guess |
| 13 @22 | kills this round (1 after a kill) | likely |
| 14 @24 | round score: 2 per kill, 2 for the bomb, 7 at round end | likely |
| 16 @28, 17 @2A | rounds won, running total score (7, 14) | guess |
| 33 @63 | 35 once after a kill | |
Fire produces no message of its own: shots that land are Hit messages from the shooter; misses are not sent. The Hit format is the same in both directions (client->host and host->client both seen, 14 and 95 in this session), so a bot hit by a human receives Hit with victim = its own soldier object.

Also seen: grenades (GrenadeState objects 103+, deleted when done), Bomb app messages (bomb pickup and plant: `f32 x, y, z, u16 holder obj, u16 state`), weapon pickup handshake (Wep PU, Wep Ammo PU, PU May I -> PU OK from the host).

## 2h. Object ids and the never-send list (FTB041, 2026-11-16)

**Allocation rule (from the 2- and 4-instance captures).** The host owns ids below 100 (Persona 0, Blather 1, Seal 4, Game, Bomb ...). AcceptClient (DME 09) gives a joining client the u32 start of its block; the client owns [start, start + 100). It announces the block in every ClientUpdate (DME 0F, 32 bytes): `<client> <sub> <u16 object, 0x1000 = none> <u16 start> <u16 count = 100>`; after AcceptClient as `<client> 00 | 00 10 | start | 100`, at spawn as `<client> 2f | seal | start | 100`. Persona = start, Blather = start + 1, Seal = start + 2. The host's next AcceptClient is the highest id in use or announced + 1, so blocks come out 100 apart (100, 200, 300 ...).

**The lobby-start crash.** Up to FTB040 every bot copied the captured client's announcement (client byte 01, start 100, count 100) and the spawn update packed (seal, start, start). The host then computed blocks from ids in use only, gave the next client a block 2 ids above the previous one, and a Seal landed on the next client's Persona: two objects with one id and different classes, and the host crashed at lobby start with 2+ bots. Fixed in FTB041: each bot announces its own client index, block start and size 100 (ftb2proto\client.py client_update).

**Guard.** ftb2proto\objects.py ObjectTable lives on every Link (`link.objects`). It learns blocks and objects from everything received (AcceptClient, ClientUpdate, ObjectUpdate, DeleteNetObject) and from our own sends, logs "object id collision" notes when two clients' blocks overlap or an id changes owner or class, and the link drops (note "refused create") any ObjectUpdate we try to send that breaks the list below.

**Never send:**
1. An ObjectUpdate (create) before AcceptClient gave us a block.
2. An ObjectUpdate for an id outside our own block [start, start + 100), including the host's ids below 100.
3. An ObjectUpdate for an id inside another client's announced block, or already created by another client.
4. An ObjectUpdate that changes the class of an id that exists (re-creating our own Seal on respawn with the same id and class is fine).
5. A ClientUpdate announcing a start or count other than our own block (start from AcceptClient, count 100) or another client's index.
6. Another client's objects re-sent as ours (the peer mirror only forwards our own blocks).
7. An ArbitrateJoin into a full room: host plus 15 clients in the peer table (Bot.room_players() >= 16). The bot logs "room full" and exits (botlib code 5).
8. Anything after the host is gone: 15 s without a datagram from the host (code 4) or the ad hoc server dropping us (code 3) ends the bot after a clean leave; no automatic rejoin.

Tests: work\bots\net\runner\tests\test_lobby_ids.py (mock host with the host's allocation rule, 14 bots in the lobby, start, a 15th joins mid-match, back to the lobby, second start; guard unit tests).

## 2j. Hand grenade throw (FTB063, capture play-20261116-022802)

1. Reliable SealState: 8 = 121 (M67), 32 = 1, 23 = 2.
2. About 1.8 s later 23 = 1 and the GrenadeState ObjectUpdate: header creator / owner = client index, class 3, flag 0, b3 0, status 2, b5 0x26, obj = next free id in the thrower's block (103, 104, 105 ...), word 0x0C a millisecond count, name "KProjectileObje"; fields pos f32x3, vel f32x3 (units/s, y up), state u8 1, thrower u16 (own seal).
3. Unreliable FieldUpdates class 3 with pos and vel about every 0.1 s; bounces change vel; at rest only pos/vel alternate.
4. 2.46 s after the throw: reliable FieldUpdate [1: vel (0, 0, 0), 2: state 2] (detonation; every machine computes its own damage); 1.0 s later reliable DeleteNetObject.
5. Field 8 back to the gun (58) and 32 to its fire mode when the last grenade is gone from the hand.
Kill feed for an explosive kill: field 31 = the explosive's item id (121 M67, 168 M203, 171 GL-36), field 10 = the thrower.

Launcher round (FTB064, hunt-20261116-032502): SealState 8 = attachment id (168 M203 frag, 171 GL-36 frag), 32 = 17; the same GrenadeState object at about 425 units/s, nearly flat; it bursts on impact (state 2 about 0.4 s later). Kill feed weapon = the attachment id.

## 2k. Bomb (Demolition), FTB075

App message 24, 16 bytes `<f32 x, y, z><u16 sender seal><u8 request><u8 0>`, client to host only (Link.send_host). Requests: 1 drop (landing spot; state 2 and holder), 2 pick up (position zero; state 1; the real client asked from 33-35 units, bots from 15), 3 plant (own position, after 5 s standing still at the spot; state 2 and holder), 4 defuse (state 3), 6 move the lying bomb. BombState (class 5): 0 pos, 1 state (1 ground, 2 carried, 3 planted, 4 defused, 5 exploded), 2 holder, 3 defuser. After the host's state 3 the planter sends [39, 0, n] and +2 round score. Fuse about 30 s (host).

## 2i. Host-side audit tools (read-only, no window, no pause; FTB046)

Both read the host's RAM through the PPSSPP debugger's memory.read only (no pause, no writes, no breakpoints; they wait while someone else has the CPU paused). Run them beside a rig, with the host's debugger port:

    python work\bots\net\rig\feed_watch.py --port <port> --run work\bots\manager\logs\run-<stamp>
    python work\bots\net\rig\state_watch.py --port <port> --run work\bots\manager\logs\run-<stamp>

- feed_watch: the kill feed text buffer at 0x08D3C2B0 (lines 0x114 apart, "<killer> fragged <victim> with <weapon>"); every line is matched to the bots' "death sent" notes: complete / cut / missing / duplicated / wrong weapon, in <out>\feed-audit.json.
- state_watch: the host's copy of every SealObject's state (found by signature: team mask +0x0C, character CRC +0x14, unit id +0x2C = object + 32; two 0x80-byte buffers 0x90 apart) and the body list (begin/end pointers at 0x08D58910; body +0x00 object id, +0x18 drawn x, y, z, +0xD8 team). Per death: state 11 with a valid code within 1.5 s ([15] before [11] only), no state 13, head and torso health 0, item 255, fire mode 0, killer and weapon set, the drawn body within 5 units of the death spot after 1 s. Per respawn: stance record, health 255, item in hands, killer and weapon reset. Raw body bytes of the first 20 deaths go to <out>\bodies (for finding the playing-animation field next). Results in <out>\state-audit.json.

From the captures (play-20261116-022802, hands-20261116): a reload toggles record bit 2 with the counter unchanged (01 00 03 -> 01 00 07 -> 01 00 03), bots now do the same; every blast death sent [11, 148 or 149] after the [15]; bullet deaths sent [11] alone. Settled in FTB048 from the real players' speeds per state: 2 = stand, 1 = crouch, 3 = prone (evidence table in work\re\notes\mp-crosscheck-notes.md).

## Notes for the manager (multi-bot), 2026-11-16

**Update FTB033:** the host does not relay reliable traffic between clients (live 3-bot run). The library now keeps one reliable channel per peer (ftb2proto\link.py): connects to every client in the host's peer table, introduces its Persona/Blather/Seal to each new peer, and sends object traffic and game messages (Hits) to all peers as well as the host. Ownership is the exact set of objects the bot created. The manager's stopgaps (team/life copying, Hit hand-off, owns override) can be dropped.

**Update after the live single-bot sessions (FTB031):**
- Client index: the u32 at record offset +24 of our MAC's peer-table record (confirmed live: host 0, bots 1, a ghost of a stuck join 2). Object block: read it from AcceptClient; live it stayed 100 even for client index 2, so it is not 100 x index.
- Never reuse an address that just left: the host keeps the old session for a while and ignores a new join from the same IP (live: a bot on 127.0.1.1 three seconds after the previous one left never got an answer and left a ghost in the peer table). 127.0.1.1-127.0.1.9 are used up for Clayton's current host session; use 127.0.2.x for the fleet.
- ArbitrateJoin is retried every 5 s until AcceptClient arrives (the host does not answer while a round is ending).
- Loadouts: team defaults only for now (Mercenaries AK_47, SEALs M4A1, secondary 9MM_SUB): the soldier's kit bytes show the default, and the selected weapon's wire location is not decoded yet. HuntBot forces this; do not override the loadout.
- Bots only target soldiers whose team mask is known and different (a soldier first seen through an unreliable update has no team yet). Hits name the victim's object; each victim bot applies them. Our Hits go to the host only (unicast reliable); whether the host relays them to another bot, or bots must also send them to the victim's owner, is the first thing to check in a live 2-bot room.
- Suggested ramp in the live lobby: 3 bots, then 7, then 15, watching the host's frame rate and the PC's free RAM between steps.

1. **Client index.** Every capture so far (4 joins) has exactly one client and it is index 1: the client puts it in ClientConnect (`00 01 00 00 <mac>`) and ArbitrateJoin (`03 01 64 00`) before AcceptClient arrives, so the client must work it out from the host's peer table (Type00 records, sent right after the join request). Record layout (36 bytes with the `24 00` header): `+2 u16 0, +4 mac[6], +10 u16 0, +12 mac2[6] (host: its MAC again; client: zeros), +18 u16 0, +20 u16 port 0x0E4A, +22 u16 (host 0x0E4A, client 0), +24 u32 1, +28 u16 (2 or 3), +30 u16 (client: its conn id from the join request; host: absent, the host record is shifted), +32 u16 (2 or 3), +34 u16 1`. Offset 22 is a port field (0 for the client), not an index. Best guess until a 2-client capture: index = position of our MAC's record in the table (host 0, us 1, a second joiner 2). AcceptClient's object block is likely 100 x index (first client 100), so a second client should get 200: read it from AcceptClient, never assume.
2. **Connection values.** Two real clients used (conn id, reliable, broadcast) = (0x8F57, 0x076, 0x2AB) and (0x03D3, 0x3D0, 0x112); the host echoes our conn id in its own join record and talks back on our values. No derivation from the MAC was found; they look random per session. The host accepted reused values, so per-bot random values are fine: keep them unique per bot, 10-bit for the two connection values, and avoid 0x1C3 (lobby discovery).
3. **team_mask** stays an attribute on Bot/HuntBot (`self.team_mask`, set from the identity's team) and a `BotClient(..., team_mask=...)` override.
4. **Leaving.** No client leave was ever captured (no DME ClientLeaves, no reliable close flag; players closed windows). `HuntBot.leave()` (called by `BotClient.run` and `bot_runner` on shutdown) does a best effort: DeleteNetObject for its Seal, Blather and Persona (captured message format), then DME ClientLeaves 0x12 `[client index]` (Sony DME layout, unconfirmed for FTB2), waits up to 1 s for acks, then the adhocctl logout. To confirm in the next capture: what the host shows when a bot leaves.
5. **Remote soldiers** are tracked by ownership now: every SealObject outside our own object block (AcceptClient start .. +99), so bots see each other; team checks (field 5 team mask) keep teammates out of the target list.

## What the launcher needs from the bot library (network thread, 05:57)

- **Start a bot:** `BotClient(index, name=None, team="terr"|"seal", look=None, loadout=None, identity=None, map_id="poppy-field", difficulty=0.45, seed=None, log_dir=..., server=("127.0.0.1", 27312), on_event=cb, team_mask=None).run(stop_event)` in its own thread; index picks the fake PSP address (127.0.1.x / 127.0.2.x). `seed` makes name, persona, skill, look and loadout repeatable. `difficulty` is the one skill setting (0 new players ... 1 clan regulars); a launcher "easy / normal / hard" maps to about 0.25 / 0.45 / 0.7 (the accuracy guard bands in runner\tests\test_accuracy.py hold across that range).
- **After every match (lobby again):** the full-room auto-start applies again: with 15 bots and the host the room is at 16 and the next game would start by itself. The fleet (manager, which owns the first-game hold) must take one bot out cleanly when the room returns to the lobby (the same bot it holds back at the first start) and let it rejoin after the host's next START, so the host can change map or mode between games. The rejoining bot keeps its identity (name, look, team: same seed). A single leave in the lobby is not the "room left empty" case (that needs every client gone for about 13-15 s).
- **Joins:** start bots at least 2 s apart (the library enforces it inside one process; across processes the launcher must). The host handles one join handshake at a time; three in one second left one bot without ClientConnect.
- **Stop:** set the bot's stop_event; it deletes its objects, sends ClientLeaves and logs out. Stop a fleet staggered (bots 0.3-1 s apart) and never let the room drop under 2 players while the human host is in a match: a room left with one player ends the match by itself after about 13-15 s.
- **Exit codes** of run(): 0 stopped on request, 2 no host in the group, 3 the ad hoc server dropped us, 4 host silent for 15 s, 5 room full (16 with the host); none retries by itself.
- **Starting the match:** bots press START 5-12 s after joining; the game starts by itself when the room is full (16). For a human host who wants to press start, fill to at most 14 bots, then add the 15th after his start (late joins work).
- **Cost per bot:** about 2 MB and 1.5-2 % of one core each in one process (15 bots: 28-31 MB, 16-31 % of a core, loop p95 under 7 ms). The host PPSSPP needs about 200 MB; keep 1 GB free (the host vanished once near the floor).
- **Runtime files (relative to work\):** bots\net (library), bots\brain (behaviour) incl. bots\brain\data\game_catalog.json, nav (nav loader and data) and nav\los\data\<map>.json (collision mesh), sp\data\weapons.json, looks.json (and the other sp\data tables the brain reads). Python standard library only (no third-party packages at runtime).
- **Offline guards:** the ad hoc server must be 127.0.0.1 (rig\launch_instance.py refuses PS Rewired and public servers); no bot connects to anything else.
- **Logs:** one JSON-lines log per bot (bot.jsonl: every datagram and notes, "stats" every 30 s); rig\logcap.py keeps logs under 200 MB.

## Bot library API (work\bots\net\botlib.py)

Naming (FTB055): `loadout` = SealState field 34 (12 bytes, packed kit), `look` = field 35 (18 bytes: character type and options). BotClient(look=...) takes the 18-byte field 35; by default each bot draws a random team-legal look (runner\looks.py).

One bot = one `BotClient`. Several bots = several objects, each in its own thread (or process). No globals, no fixed paths, the address comes from `index`.

```python
import sys, threading
sys.path[:0] = [r"work\bots\net", r"work\bots"]          # net package + brain package
from botlib import BotClient
stop = threading.Event()
bot = BotClient(index=3, name="xXSniperXx", team="terr")   # fake PSP at 127.0.1.3, random MAC
t = threading.Thread(target=bot.run, args=(stop,), daemon=True); t.start()
...
stop.set(); t.join()                                      # logs out of the ad hoc server, closes sockets
```

| Constructor arg | Meaning | Default |
|---|---|---|
| `index` | 1..254, address 127.0.1.index (never collides with PPSSPP's 127.0.0.N) | required |
| `name` | player name (Persona field 4, max 31 chars; the brain's generator keeps it to 16) | generated 2013-style name |
| `team` | `"seal"` / `"terr"` or `brain.interface.Team` -> team mask 0x40000001 / 0x80000100 | `"terr"` |
| `identity` | a brain `BotIdentity` (name, team, persona, skill, appearance, loadout); built from the other args when omitted | built |
| `loadout` | a brain `Loadout` overriding the identity's (used for the fire rate class today; not yet sent on the wire) | identity's |
| `look` | 12 raw bytes for SealState field 34 (look); default is the captured SEAL or Merc look | per team |
| `brain` | any object with `tick(Snapshot) -> Intent`; default `identity.make_brain(map)` | BotBrain |
| `map_id` | nav map id (Silent Canyon = `poppy-field`); MapQuery from `brain.worldmap.load_map` (line of sight goes through MapQuery, so a new LOS backend plugs in there) | `poppy-field` |
| `difficulty`, `seed` | brain skill centre, RNG seed | 0.45, random |
| `log_dir` | where `bot.jsonl` (every datagram, timeline-readable) goes | `work\re\capture\hunt-<time>-<index>` |
| `server` | ad hoc server (host, port); loopback only | 127.0.0.1:27312 |
| `on_event(kind, text)` | callback from the bot thread: `"log"` lines, `"error"`, `"stopped"` | none |

Lifecycle of `run(stop_event, timeout=20)` (blocking, single thread, polls every 10 ms):
1. adhocctl login + join group SOCOMPSP, open PDP 3658; wait up to `timeout` for a peer (the host). Returns 2 if none.
2. Join handshake and lobby (2g steps 1-8); readies up 5 s after entering the lobby.
3. Match: on the host's SealObject it spawns at a nav DEM spawn of its side. The brain ticks at 10 Hz.
4. Returns 0 when `stop_event` is set or the ad hoc server drops; the bot's soldier simply disappears for the host (no leave message yet).
`bot.state` (connect / hello / connected / arbitrate / lobby / ready / match) and `bot.bot` (the `HuntBot`) can be read from another thread.

What the brain gets each tick (`Snapshot`, brain units: metres, x = game x / 10, y = game z / 10, z = game y / 10, yaw radians from the game heading):
- `me`: our soldier (position, yaw, pitch, stance, health 0..1, primary weapon with a simple magazine count).
- `players`: every remote soldier seen (SealState): object index as `player_id`, team from field 5, alive from field 30, stance from posture field 32, `visible=None` (the brain asks MapQuery).
- `match`: mode SUPPRESSION, phase LIVE, no objectives yet (the bot hunts; Demolition objectives come later).
- `events`: `spawned` (match start and round reset), `damage_taken` (Hit received, shooter position), `killed`.
What it must return: an `Intent`. Used today: `move` (walked at 4.6 / 2.3 / 0.9 m/s by stance along walkable nav cells, height from nav), `yaw`, `pitch`, `stance` (posture/action fields), `fire` (Hit messages when a shot passes the body cylinder with nav line of sight, fire rate by weapon class), `reload`. Ignored for now: `aim`, `alt_fire`, `switch_to`, `interact`, `taunt`, `chat`.

Open for many bots in one room: every bot claims client index 1 in ClientConnect/ArbitrateJoin (the only value seen so far). A second bot may need a different index; to be checked with two bots against a local host.

## 2g. Bot join and match sequence (as implemented in work\bots\net\bot_join.py, live-tested 2026-11-16)

Tested against a live FTB2 HOST window (Silent Canyon Demolition): the bot was listed on Mercenaries, readied, and its soldier walked in the match.

| Step | Bot sends | Trigger |
|---|---|---|
| 0 | adhocctl login as a fake PSP (127.0.1.N, random MAC, nickname = player name), join group SOCOMPSP, open PDP 3658; one lobby discovery broadcast (conn 0x1C3) | start |
| 1 | join request: reliable header flags 0x88, block flags 4, `05 00 0b 02 02 00 <conn id u16> <broadcast conn u16>` (re-sent every 1 s) | until the host answers |
| 2 | `04 10 00 09`, `02 08` (block flags 7, one per datagram) | host peer table (types 0x10/0x00) |
| 3 | ClientConnect (client 1, our MAC) + UpdateClientStatus(2) in one block | host ClientConnect |
| 4 | clock ping `06 78 <ms>` every 3 s; reliable keepalive every 3 s; unreliable keepalive `02 20` to broadcast every 0.5 s until the match | from step 3 |
| 5 | ArbitrateJoin `03 01 64 00` | 5 s after the host's Game Signal |
| 6 | UpdateClientStatus x2, `04 10 01 00`, ClientUpdate, ObjectUpdate Persona (obj base, name, team mask 0x80000100, blather obj), ObjectUpdate Blather (base+1, 3 taunt lines), Persona fields ready_state=1 game_phase=1 rank=-1 | AcceptClient (u32 object block, 100) |
| 7 | Persona game_phase=2 (= START, ready) | 5 s in the lobby (match stage) |
| 8 | Persona fields 7/8 copied from every host Persona change (lobby, loading, in play) | host Persona FieldUpdate |
| 9 | ClientUpdate `01 2f <seal obj> 64 00 64 00`, ObjectUpdate SealObject (base+2) at the Merc start (-33.26, -8.02, -511.07) with look/kit/weapon state of the captured client | host SealObject arrives (match start) |
| 10 | unreliable broadcast FieldUpdates on the Seal: x/z every 0.2 s, heading + turn stick every 0.1 s, sticks 18/19/20 every 1.5 s, y every 5 s | in play |
All received reliable blocks are acked at once; our reliable blocks are re-sent every 1 s until acked. The bot uses the connection values one real client used (conn id 0x8F57, reliable 0x076, broadcast 0x2AB); the host accepted them. Not handled yet: Hit received (damage, death, respawn), round reset positions, firing.

## 2e. Local player in RAM (step 2, from the match-2p save states)

The CWCheat pointer `0x08D05858` is 0 in our v1.00 (it is not a base-shift problem: +-0x3A00 are 0 too). Searching the decompressed save states for the decoded positions found the real one:

| Address (runtime) | Holds | Status |
|---|---|---|
| `0x08D06218` | pointer to the local player object (also copied at `0x08CB5710` and `0x08CC90EC`) | confirmed in both host and client states |
| player +0x00 | u32 = the player's SealObject net index (102 client, 4 host): links RAM to the wire | confirmed |
| player +0x18, +0x1C, +0x20 | f32 x, y, z = SealState fields 0-2 (same +0x18 offset as the cheat codes) | confirmed |
| player +0x64, +0x6C | f32 facing vector components (about 1.0 and -0.01) | likely |

The cheat database codes were probably made for another build: our pointer sits 0x9C0 higher. Save state RAM: zstd body after the 0xB0-byte header; PSP 0x08000000 is at offset 0x48 of the decompressed data.

## 2c. Net objects and app messages (from FTB2 registration code)

Full per-field tables: `work\re\notes\net-objects.md` (generated by `work\re\scripts
etreg_tables.py`). Field index = registration order = wire fieldIndex.

Structures, in registration order (likely class ids 0..8, to confirm against captures): SealState (0x80 B, 37 fields: f32 x,y,z at 0x00/0x04/0x08, then ints, s16/u16 posture/aim words, u8/s8 state bytes, arrays of 12, 18 and 5 bytes), PersonaState (11 fields), BlatherState (1), GrenadeState (4), GameState (16), BombState (4), Flag, PlatformState (6), ValveState.

App messages, registration order (likely wire id = order, kind 2): 0 Anim, 1 Hit, 2 Collision, 3 Action Anim, 4 Action Points, 5 Entity Ownership, 6 E3 Index, 7 Lights, 8 Reject, 9 Message, 10 Chat, 11 Wep PU, 12 Wep Ammo PU, 13 PU May I, 14 PU OK, 15 SeatAsk, 16 SeatAck, 17 ClimbAsk, 18 ClimbOK, 19 Names, 20 Voter, 21 Spec Vote, 22 Team Switch, 23 All Switch, 24 Bomb, 25 MPFlag, 26 Alert, 27 Game Signal, 28 Control Point, 29 Support Effect, 30 Freeze Tag, 31 Player Revive, 32 Request Revive (`FUN_088fb4a8`).

## 2. Protocol stack inside the PDP payload

FTB2 runs Sony SCE-RT networking: `rt_comm/rt_socket/rt_crypt 2.11.200608181200`, `medius client 2.11.17`, DME (game state engine). KNOWN.
- PDP payloads are SCE-RT/DME messages. SCE-RT messages are usually `[id u8][len u16 LE][payload]`, several per datagram. LIKELY, check against capture.
- `rt_crypt` exists, but ad hoc payloads are plaintext in the capture. KNOWN (live).
- Game state is replicated by DME objects; there is a `cam_net_pos_smooth` tuning value, so remote positions are interpolated. LIKELY.

## 2b. Game settings seen in the host menus (ad hoc)

| Setting | Values |
|---|---|
| Max Players | 2, 4, 6, 8, 10, 12, 14, 16 (default 16) |
| Score Type | Open (default for a new ad hoc game), Ranked |
| Game types | Demolition (default), Extract, Free For All, Intel Grab, Suppression, Target, Tug-of-war, Random |
| Maps (menu order) | Silent Canyon, Bad Habit, Getaway, Surge, Tripwire, Siege, Frosty's Revenge, Cutoff, Market Day, Rockslide, Rift, Thin Ice (12) |
| Per-map rules | Rule Variants (Elite Mode), Round Count (default 11), Round Time (default 6 min), Friendly Fire (Off), Respawn Style (Off), Weapon Mode (Default) |
| Game lobby tabs | Team View, Select Weapons, Select Character, Post Game Score; teams SEALs / Mercenaries |
| Customization (ad hoc lobby) | Select SEAL, Select Mercenary, Character Manager |

Wire ids for maps and modes, and the mapping to the nav ids (MP52..MP60, PM11, PM12, PM32, PM41): UNKNOWN until the game-info packets are captured. The menu has 12 maps and nav lists 13 ids, so one id is probably campaign-only.

## 3. Join handshake (bot -> host)

| Field | Units / range | Status |
|---|---|---|
| player name | string, length UNKNOWN (PSP nickname max is 128 bytes; SOCOM UIs show about 16) | UNKNOWN layout |
| clan tag/name | string; clan icon index (`clan_icon_%.2d.tif`, 2 digits) | UNKNOWN layout |
| character look | character type (`ChangeCharacterType`), head/face model (`Head_`, `Face_`, `TexFace_`) | UNKNOWN layout |
| loadout | `CustomLoadout`, `equipName`; stats track 12 weapon slots | UNKNOWN layout |
| team | SEALs / Mercenaries | UNKNOWN layout |
| version check | `MP_VERSION_NUMBER_ERROR` exists, so a version field is sent | UNKNOWN value |

## 4. Per-tick player state (bot <-> peers)

| Field | Units / range | Status |
|---|---|---|
| position x,y,z | float, world units | UNKNOWN |
| facing yaw, aim pitch | aim pitch/yaw clamps per stance (`min/max_aim_pitch`, `prone_*`, `*_zoom_*`) | UNKNOWN encoding |
| stance | stand / crouch / prone | UNKNOWN encoding |
| current weapon | slot index | UNKNOWN |
| fire event | `FIRE_WEAPON` | UNKNOWN |
| damage / hit | `WEAPON_DAMAGE_TOGGLE`, headshots tracked | UNKNOWN |
| death | | UNKNOWN |
| respawn | `RESPAWN_TIMER`, `RESPAWN_STYLE`, `RespawnKillLimit`, `RespawnTimeLimit`, `SpawnPointSelection` | UNKNOWN |
| tick rate | | UNKNOWN |

## 4a. Stick and heading contract (FTB132, switch steady_steer; smooth_send builds on it)

The motion a remote screen draws for a bot comes from its heading (SealState field 11), its sticks (fields 18 forward and 20 left, -127..127) and its positions (fields 0-2). Any output filter (smooth_send, the motion thread's FTB126) must keep these rules and must not re-derive sticks on its own.

- One heading per packet. Each main-loop pass first turns the body heading toward the wanted heading at most MAX_TURN (150 degrees a second, measured human p90), then works out the sticks from the wanted world direction relative to that turned heading, then moves the body with them, then sends heading and sticks together. Sticks are never computed against any other heading (not the brain's look direction, not last pass's heading).
- Sticks turned by the heading in the same packet point where the soldier actually moved, within 25 degrees, whenever it moved more than 0.2 units in that pass (runner\tests\test_steady.py, test_contract_sticks_match_motion).
- Eight directions, as a pad gives them: forward, forward-left, left, back-left, back, back-right, right, forward-right, each axis 0 or full (127). Hysteresis 12 degrees around each boundary; a direction (or neutral) is held at least 0.3 s outside fights. Fights keep their own strafe spells (combat_sticks) and grenade dodges.
- While routing (hunt, objective, investigate) the heading follows the way with slow sweeps of at most 15 degrees (period 2-4 s, per bot) and a discrete glance of 60-90 degrees for 0.4-1.0 s every 4-9 s, moving on the same way meanwhile: one stick change into a glance and one out.
- A refused step: when the slide finds a way, the sticks sent show the slide's direction and the slide owns them for 0.4-0.8 s; when nothing moves, neutral is sent and held 0.4 s (never run-neutral-run). Both feed the fail-safe's no-progress counter.
- Fail-safe stage 1 re-plans and steps to the open side (tested 1 m and 2 m out with the step rule, mesh included), never backwards while a side is open; the brain's path follower has no stuck sidestep of its own.

Who owns what (FTB132 with FTB126/FTB133): the runner decides the heading first and the pad's direction against it (8 directions, holds, slides, neutral holds, side steps); MotionOut owns only the speed ramp and the sticks it reports after the body moved; SendClock owns the beat. No layer smooths direction twice.

## 4a-1. The brain clock (FTB219, switch match_clock)

Snapshot.time is seconds since the FIRST bot of this process spawned into the host's match, the same value for every bot in it, whenever each one joined. Tables the brains share (the grab job in brain\objectives.py, the lanes' held lanes, the roles' table) may keep such times and compare them across bots. HuntBot.match_t0 is still the bot's own spawn (wall clock) and is what the wire side uses; HuntBot.brain_t0 is the start of its brain clock. A brain must not read Snapshot.time as "seconds since my own spawn": use the SPAWNED event's time for that.

## 4b. Related systems

- Lanes (FTB124): lanes by type (shortest, outer, long sight), a team lane table claimed at spawn, and a call the fail-safe can make for "another route" instead of another destination. Hooks only in shared files, behind switch lanes.
- Situational roles (FTB127): a role table per team with hard rules (one grabber, at most two at the base, the last alive never holds), roles changed by events, one log line per role change ("role: <old> -> <new> (<why>)"). Behind switch situational_roles.
- Gunfight feel (FTB125, FTB145): five switches; lethality must not change (first Hit to death and Hits per second on target stay within baseline bounds). Runner side (`FTB154`): Intent.fight_move steered through the FTB132 quantiser with the 0.15 s fight hold, backward honoured; Trigger.rhythm and Trigger.not_before; brain.on_hit_landed after each claimed bullet Hit; sight.can_stand and sight.can_step. Behind switch fight_move.

## 5. Next

Capture rig: two instances of the portable PPSSPP in `work\tools\ppsspp`, driven through the WebSocket debugger, with a UDP logging proxy on loopback between them. Breakpoint on 0x08B84350 (PdpSend wrapper) and 0x08B844C0 (PdpRecv) to dump payloads before encryption, if any.

### Weapon ranges (FTB107, 2026-11-16)

From work\sp\data\weapons.json (effective_range: full damage; max_range: damage falls to zero; world units, 10 per metre). A bot opens fire only inside 0.85 x max range (runner/firing.py ENGAGE_SHARE) and fires single shots or short taps past the effective range. No weapon needed a derived value.

| Class | Weapon | Effective (m) | Max (m) | Bot fires out to (m) |
|---|---|---|---|---|
| assault_rifle |  | 20 | 22 | 19 |
| assault_rifle | AK_47 | 45 | 80 | 68 |
| assault_rifle | FN303 | 50 | 80 | 68 |
| assault_rifle | M16A2 | 45 | 80 | 68 |
| assault_rifle | M4A1 | 45 | 80 | 68 |
| assault_rifle | SCAR_H | 45 | 80 | 68 |
| assault_rifle | SCAR_L | 50 | 80 | 68 |
| assault_rifle | SHORTY | 45 | 80 | 68 |
| assault_rifle | STG_77 | 50 | 80 | 68 |
| assault_rifle | VEKTOR | 45 | 80 | 68 |
| assault_rifle | XM8 | 45 | 80 | 68 |
| machine_gun | BROWNING | 50 | 80 | 68 |
| machine_gun | M60E3 | 50 | 80 | 68 |
| machine_gun | RPK74 | 50 | 80 | 68 |
| shotgun | MAG7 | 8 | 24 | 20 |
| shotgun | SPAS15 | 10 | 30 | 26 |
| shotgun | SUPER90 | 10 | 30 | 26 |
| smg | 9MM_SUB | 18 | 40 | 34 |
| smg | F90 | 18 | 40 | 34 |
| smg | HK5 | 18 | 40 | 34 |
| smg | MP7 | 18 | 40 | 34 |
| smg | SKORPION | 18 | 40 | 34 |
| smg | THOMPSON | 18 | 40 | 34 |
| smg | UMP | 18 | 40 | 34 |
| sniper | CROSSBOW | 30 | 40 | 34 |
| sniper | L96A1 | 100 | 100 | 85 |
| sniper | M1_GARAND | 100 | 100 | 85 |
| sniper | M40A1 | 100 | 100 | 85 |
| sniper | M87ELR | 100 | 100 | 85 |
| sniper | R_CROSSBOW | 30 | 40 | 34 |
| sniper | SASR | 100 | 100 | 85 |
| sniper | SR_25 | 80 | 100 | 85 |
| sniper | VINTOREZ | 80 | 100 | 85 |

## Lanes (FTB124, switches lanes and lane_guards)

Clayton, 2026-11-16: "They need to utilize all lanes of the map too." Each map has stored lanes between the two spawn areas; a team is dealt onto them at every round start and a bot keeps its lane for the round. This section is the contract for the parts that build on it (situational roles FTB127, the fail-safe's "another route" stage).

**What a lane is.** An ordered list of points 1 to 8 m apart (brain metres, z up) from the SEAL spawn area to the Mercenary one; the Mercenaries walk the same lanes the other way, so lane 1 is lane 1 for both teams. The lanes of a map are data: brain\data\lanes\<nav id>.json, one set per pair of spawn areas (modes with the same spawn areas share a set), built by `python -m brain.tools.make_lanes --map <nav id>` and checked with `--check` (brain\lane_data.py). The rules a stored lane passes: both ends inside the base areas (30 m around the middle of a spawn area); every point on a walkable cell the collision mesh does not fill, as mesh_paths (FTB151) masks the grid; every stretch between two points clear of the mesh at knee and chest height; any two lanes share less than 30 % of their length outside the bases; every stretch is walked both ways on the nav as the bots have it (the runner's floors, slides, joins and links of sections 6 to 9, then the mesh mask): the planner's own path from either point to the other is at most twice the stretch plus 4 m, so no lane goes over a slide, a drop or a ledge nobody climbs. A point is marked a stop when it has 2 m of nav clearance and stands in no clutter; bots are only ever sent to stop points (or to a point in clear reach of one), the other points only carry the lane through doors and alleys. A map without a file has no lanes and its bots play as with the switch off. Stored today, for Demolition and Suppression (one set, the spawn areas are the same): poppy-field (Silent Canyon) 3, morocco-market (Market Day) 3, heroin-complex (Bad Habit) 3, villa (Getaway) 3, fort (Siege) 2, dam (Surge) 3, border-town (Cutoff) 3, soviet-base (Frosty's Revenge) 2, morocco-rockslide (Rockslide) 3, chile-neighborhood (Rift) 2, poland-winter (Thin Ice) 4. water-rig (Tripwire) 2, since the rebuilt nav (docs\changes\FTB124.md, part 13; before it no way between its bases passed the check, part 4). Stored points are never more than 8 m apart. Free for all has no lanes.

**Who holds which lane.** One table per map, mode and team, shared by the team's bots in the process. In a round-based room the whole team is dealt at the round start (`lanes.deal`): no lane takes more than `lanes.cap_for(team size, lanes)` bots (about 40 % of the team, never less than an even split: 3 of 8 on three lanes), no lane stays empty while the team has as many bots as lanes, a thinner team takes the shortest lanes one bot each, and personas lean without being locked (rushers to the shortest lane, flankers to the outer ones, snipers to the longest views; the leaning counts 7 times in 10). The deal rolls on a seed made from the team's player ids and the round count; nothing draws from a bot's own random stream. In a room with respawns each life claims the least walked lane under the same cap. Claims of players who left the room, or made on an earlier match's clock, do not count.

**Keeping it.** A bot keeps its lane for the round. It changes only on these events, each logged in `brain.lane_log` with its reason: `'last alive'` (away from its lane: the lane it stands on), `'lane mates dead'` (the teammates dealt onto its lane are all dead, not moved: the nearest lane with living teammates), `'bomb'` (planted, or dropped somewhere new, more than 20 m from its lane: the lane nearest the bomb), `'carrier'` (it picked up the bomb: the lane with the most living teammates), `'lane clear'` (it reached the far end without meeting anyone: it sweeps back along the lane with the fewest teammates), `'failsafe'`, and whatever reason a role gives `switch_for`.

**What a lane changes.** Hooks, all no-ops for a bot without a lane:

| Hook | Where | What it does |
|---|---|---|
| `lanes.claim_for(brain)` | `BotBrain.on_spawn` | this life's lane |
| `lanes.shape(brain, kind, point, bad)` | hunt, `_pick_destination` | the travel goal moved onto the lane: "push" is the next 30 m, a post, a roam or a flank is a stop point 15 to 45 m ahead (hunt's own pick is kept when it lies within 12 m of the lane, ahead, in clear reach). Goals stay outside both base areas; the enemy base is entered only late in the round or with two or fewer enemies left. Old fights ("heat") and teammates ("group") stay free picks when `answers` says so |
| `lanes.answers(brain, pos)` | hunt, before it leaves for a noise | False when the noise is another lane's business: further than 30 m from the bot and from its lane, the bot not under fire, not the last one, the round not being finished |
| `lanes.in_base(brain)` | hunt, sneaking | a bot with a lane leaves its base area upright at full speed; sneaking starts at the base edge |
| `lanes.off_lane(brain)` | hold, `enter` | a bot more than 12 m off its lane does not camp there; it goes back |
| `lanes.guard_point(brain, task, spot)` | objective, the "defend" hold | the first defender of each lane stands on the lane's own stretch 32 to 70 m from the site, further ones hold the lane's middle (switch lane_guards) |
| `lanes.via(brain, task)` | objective, "goto" tasks | "deliver", "stop carrier" and "grab" run down the lane while the place is more than 45 m away and the lane leads nearer, then straight for it |

Fights are never shaped: engage, investigate once entered, and urgent objective tasks (disarm) go where they must. Steering (FTB132) owns how the points are walked.

**On the brain** (set at every spawn by `lanes.claim_for(brain)`):

| Name | Meaning |
|---|---|
| `brain.route` | the lane's points in the bot's walking direction, or None (lanes off, free for all, no lanes on this map) |
| `brain.lane_index` | its index in the map's lanes, or None |
| `brain.lane_dir` | 1 walking out, -1 sweeping back after the far end |
| `brain.lane_log` | the last 20 `(time, lane index, reason)`: 'spawn', then the event or the reason a switch gave |
| `brain.lane_rng` | the generator lanes draw from for this life (player id, life number, label) |

(`brain.lane()` is the older -1/0/1 side pick and still serves when a bot has no route. Do not reuse the name.)

**Calls** (all in brain\lanes.py; `map` is the brain's map, `team` and `other` are `Team` values):

| Call | Returns |
|---|---|
| `lanes.count(map, team, other)` | how many lanes the team has here (0 to 4) |
| `lanes.routes(map, team, other)` | the lanes themselves, a list of point lists in the team's walking direction |
| `lanes.table(map, team)` | `{player id: lane index}`, the team's lane table (a copy; read it, do not write it) |
| `lanes.coverage(map, team)` | `{lane index: walkers}` |
| `lanes.pick(map, team, other, kind)` | a lane index by type: `'shortest'` (rusher, point), `'outer'` (flanker: the lane furthest out to a side), `'long_sight'` (sniper, overwatch: the longest views down the lane); None when there are no lanes |
| `lanes.facts(map, team, other)` | per lane: `length` (m), `side` (m left (+) or right (-) of the straight line between the spawn areas), `sight` (m seen ahead down the lane, on average), `near` and `far` (the first and last point index outside the base areas), `own` (per point: no other lane within 9 m) |
| `lanes.cap_for(size, lanes)` | bots one lane may take in a team of that size |
| `lanes.switch_for(brain, kind=None, lane=None, reason='', force=False)` | moves this bot to another lane for the rest of its life: the lane of a type, a lane index, or with neither the least walked lane that is not its own. Refused (False) when the bot has no lane, the lane is its own, or the lane is at its cap (`force=True` overrides the cap; the free pick is never capped). True when the lane changed; the table, `brain.route`, `brain.lane_index` and `brain.lane_log` follow |
| `lanes.next_point(route, pos)` | the point 30 m further along a lane from the lane point nearest to `pos` |
| `lanes.reset()` | forgets routes, tables and facts (tests, sims that run match after match) |

**For roles (FTB127).** Ask for a lane by type with `lanes.switch_for(brain, kind='outer', reason='role flanker')` when a role change should move the bot, and read `lanes.table` / `lanes.coverage` for the team picture. Do not write the table. Treat False as "stay where you are": the lane is full. A role that must have the lane passes `force=True`. The per-lane cap is `lanes.cap_for(team size, lanes)`: an even split rounded up, or about 40 % of the team, whichever is more (2 in a team of four on three lanes). A role is picked on a life's first tick, before `claim_for` has run; ask again once `brain.lane_index` is set.

**Flank lanes (FTB124 part 11, switch flank_lanes, on from B3, FTB341).** A map's lane file may also hold wide outer lanes (`"kind": "flank"`, stored after the main lanes, so the main lanes keep their numbers either way), built by `python -m brain.tools.make_lanes --flanks [--map <nav id>]` through the biggest patches of playable ground that no main lane comes within 25 m of, at most 2.3 times the shortest way, passing the same check as every lane, and running beside each main lane for less than 60 % of their length. With the switch on they are loaded with the rest (`lanes.routes` and `lanes.count` include them; `lanes.flanks(map, team)` is the set of their indices, `lanes.facts(...)['flank']` one flag per lane). Who goes there: in a deal, a team of 4 or more may send one bot, two from 6 bots (`lanes.flank_most`), one per flank lane, and only while every main lane still gets a walker (flankers lean to them; otherwise one bot by chance, 35 %, and a second, 20 %). A claim outside a deal takes a flank lane only as a leaning, one bot per flank lane. `switch_for` without force refuses a flank lane that is taken or a team already at `flank_most`; the free "another route" pick, the 'bomb' and 'lane mates dead' events and the 'lane clear' sweep never pick one. `pick(..., 'outer')` is the outermost flank lane when the map has one ('shortest' and 'long_sight' are main lanes). Two forced moves onto a flank lane are logged with their reasons: 'sneak plant' (a carrier, 30 % on his lane generator, takes the flank lane nearest his site when it passes within 30 m of it) and 'counter-flank' (a second defender of a lane moves to a flank lane that reaches his site and that no living teammate guards yet, and guards it as its first). With the switch off, or on a map without flank lanes, the deal, the claims and every hook are as before.

**For the fail-safe's "another route" stage.** `lanes.switch_for(bot.brain, reason='failsafe')` gives the bot the least walked other lane; the brain's next travel goal follows it. One line in the runner where stage 2 asks for another goal; not wired yet (the runner is the audit thread's).

**Sim and scoring.** `python -m brain.sim.lane_sim --map morocco-market --mode DEMOLITION --seed 1 --seconds 600 [--lanes on|off] [--off <switch>] [--json]` (from work\bots): a round-based 8 v 8 match with a five-minute round clock on the real nav and mesh. It reports the share of living time within 30 m of the bases, the share by lane outside them (within 8 m of one lane only; "shared" where lanes run together; "off" otherwise), traffic by lane (the same, with a shared stretch counted for the lane the bot came off or goes onto next), lanes used per team per round, bunched share, time to the first shot, kills a minute and per bot-minute alive, pickups, plants, defuses. Brain only: the runner's movement rules and fail-safe are not in it, so steady_steer is switched off inside the sim (it leaves stuck recovery to the runner); the nav the brains plan on carries the runner's floors, slides, joins and links. For a rig run or a session folder, `python rig\lane_audit.py <run dir>` (from work\bots\net) gives the same shares, traffic and lanes used per round from the bots' 1 Hz position notes, with the time until the first bot of each team passes the middle of each lane and the time each bot spends within 30 m of where it started the round. `python rig\coverage_audit.py <run dir> [...]` gives map coverage from the same notes: the share of the reachable ground (the bots' nav, in 5 m tiles) the bots visited, by team, and the dead regions and zones nobody visited, with game-unit places (docs\changes\FTB124.md, part 8).

## 6. Climbs, ladders and drops (FTB146, switch climb_moves; step test along the move, switch sweep_steps)

How the game's own soldiers get over ledges, read from SOCOMPSP.PRX and the map data (no extra waypoint data exists: the campaign AI uses the same AIMi grids and AIMm links as work\nav).

- The game's path search has no height test. A cell is passable when its kind is not 0, 8, 9 or 10 and its openness (cell bits 27 to 30) is at least the soldier's width (0x08C7289C). Costs (0x08AE00FC): 1.0 a cell, x1.3 diagonal, 2.5 into kind 6, 3.0 into kind 2, 25 into kind 13, 10 uphill through kind 11, 50 into a cell another soldier holds.
- Real heights come from the collision physics (dynamics.rdr, in work\sp\data\ai-params.json): step height 6.5 units, slope up to 40 degrees, movement sphere radius 5, gravity 235 units/s2, climb heights low 13, medium 21.5 and high 26.5 units.
- Cell kind 6 is "climb": it sits on both sides of every ledge of 1.2 to 2.65 m. A soldier crosses it with the CLIMB action. Kind 7 is stairs or a floor change. (docs\nav-formats.md calls both "stairs or steep"; kind 6 is not stairs.)
- A floor link whose two cells differ by 2 m or more is a ladder (campaign follower 0x089FE808: link record type 4, climb when the height differs by 20 units or more).
- No net message carries a climb. ClimbAsk and ClimbOK are registered (0x088FB780, 0x088FB7A0) but their handlers only return a size (6 and 4 bytes, 0x088FA714 and 0x088FA71C) and no code reads their ids, so nothing sends them; "_1888_LADDERPOSITION_MSG" is a clan ranking label. Other players see a climb only through the climber's own state packets: its positions, and its body state for the animation. Which state value shows the climb animation is not known yet (FTB148, needs a capture of a real client climbing).

What the runner does (runner\climb.py):

- bot_runner.integrate calls climb.advance first on every pass and climb.begin when the step rule refuses a step.
- begin: the cell ahead is the next cell, differs by more than 6.5 and at most 27.5 units, one of the two cells is kind 6, and the bot's own path goes to that level within its next three waypoints: a climb. An unmarked step down of at most 30 units that the nav has as a one-way link: a drop. Anything else: the step stays refused, as before.
- advance: standing within 0.7 m of the centre of a cell with a vertical link of 1.2 to 9 m, the path's next two waypoints on the other end: a ladder (looked for every 0.2 s).
- A move is timed: climb 0.7 s + 0.05 s per unit of height (1.3 m: 1.35 s, 2.65 m: 2.0 s; down x0.8), ladder 0.6 s + 1 s per 1.5 m, drop 0.15 s + the free fall time. Going up the height comes first and the step onto the ledge last; going down the step off comes first. The move ends at the centre of the other cell.
- During a move the sticks are neutral, the bot does not fire or raise its weapon, the heading does not turn, and the fail-safe is not counting. Dying, a respawn or any outside change of position ends the move at once.
- One log line per move: "climb up 2.2 m in 1.8 s at (x, y, z)"; counters climb_climb, climb_ladder, climb_drop.
- The positions sent are the move itself, as a climbing player's are. The body state is left as it was, so other players see the bot rise and step over without the climb animation, until FTB148. During the move the bot moves with neutral sticks (up to about 1 m/s sideways in the last third of a climb): this is outside the letter of the stick contract in 4a and is deliberate.
- FTB224 (switch climb_states, on) answers FTB148 from a real client's own climbs and falls (docs\changes\FTB224.md): a climb sends state 22 with the arg for its crest, rises on the captured steps (foot of the ledge for 0.2 s, top at 1.08 s), sends the end record at 1.2 s and the stance record at 1.4 s; a ledge under 1.34 m is one record and 0.63 s; going down is a fall (state 13 at the edge, free fall, stance at the landing; 2.75 m or more: state 14 and half a second still). With the switch on the times in the line "A move is timed" hold for ladders only. The stance record waits while a move with states runs.

Step test along the move (runner\sweep.py, switch sweep_steps, on since FTB233, section 11; what follows is how it was left in FTB146): instead of two knee-height rays through the centre of the 1 m target cell, the collision mesh is asked along the step itself, the way the game's sphere moves: a line 7 units above the mesh ground from the bot to 5 units past the step, in pieces of 2.5 units, following the mesh ground up and down by at most 6.5 units a piece. Anything on that line is taller than a step. It is off because it is right about windows: Cutoff has two openings in the wall at x = 685 to 695 (z = -335 and -365) with a sill 1.0 to 1.5 m up; the grid has them as plain open cells (by their shape windows a soldier climbs through; the game has a "window" link type, not decoded), and the bots have no move for them yet, so with the test on the routes through them stop there. With the test off the bots pass through the sill, as they do on master.

With sweep_steps on, climb.begin also reads the mesh where the grid gives no usable edge (climb.over): a ledge or parapet on the game's climb cells is climbed over its crest (the grid smooths such a ledge into a ramp of small steps and has no parapets), and a window (closed at body height, open over a sill of at most 2.15 m, 0.8 m or more wide, wall on both sides, floor on the grid beyond) is climbed through at the middle of the opening. Open space beside the obstacle means a crate or a low wall: no move. Both need a waypoint of the bot's own path beyond the landing.

Slides (switch slide_ledges): ground a soldier comes down and cannot go up. Ground steeper than the game's 40 degree walk limit is a slide: work\nav\data\slides.json lists its cells per map ("down"; Rockslide, the slope under the rock arch, 13 cells of 41 to 64 degrees), and runner\slides.py closes every step that enters a listed cell from a cell more than 0.2 m below it, when a nav is first used, after the floors of section 7 and before the mesh mask. It does so by wrapping the nav object's neighbours and straight-line test, as master's mesh_edges does for its cut edges; nav\navmap.py is not touched. The same module closes the step up every marked ledge taller than the high climb (2.65 m; Bad Habit has two of 3.2 m), which the runner drops down (climb.TALL_DROP, 3.5 m) and cannot climb. A ledge and a slide are told apart by the ground: a ledge is a face between two places to stand and carries the game's climb cells (Rockslide's little wall on the SEAL side of the arch is one, and is climbed); a slide is a slope over the walk limit. The file's other key, "cells", turns a marked ledge into a plain drop for a ledge nobody climbs in a match; no map lists one.

Offline route check (work\nav\tools\route_check.py): walks spawn and objective pairs with the brain's path follower and the runner's step rule, slide, climb moves and a stand-in for the fail-safe, and counts the routes that arrive. Numbers are in docs\changes\FTB146.md.

## 7. Ground under arches, gateways and decks; ramps the grid keeps flat (FTB147, switch mesh_floors)

A nav grid stores one height for a cell. Where the ground passes under something the game's grid holds the height of the top (a rock arch, the wall over a gateway, a deck), with a rim of in-between heights round it. The game does not care: its path search has no height test and its soldiers are carried by the collision mesh. Our nav reads heights, so there a path either does not exist or goes up a "steep run" that is only the rim (Rockslide, the arch at (1300, 830): cells at 69 to 73 over ground at -20 to 7).

- work\nav\tools\build_floors.py (a development tool, run when map data changes) finds those places. It walks out from the spawn and objective points over the cells whose grid height the mesh agrees with (within 0.6 m; steps past the plain 1.2 m limit count only between two such cells), then carries on over the mesh itself: a neighbouring walkable cell is entered on the mesh floor within a step of where the walk stands, with 1.8 m of room over it and the step test along the move (runner\sweep.py) free both ways. A floor is a face that looks up; a face that looks down under one that looks up is the underside of the same rock or slab.
- Cells entered that way are grouped into patches. A patch is kept when the walk passes at least 1.8 m under what the grid stores in two cells or more, no other grid of the map has that floor already, it joins two places that had no walk between them or one more than twice as long, and the route walker (route_check.py: the brain's path follower with the runner's step rule) crosses it both ways.
- The result is work\nav\data\<map>.floors.json: "cells" is a flat list of node, height pairs (the patch cells and the rim cells within two cells of it that stand on a mesh floor of their own); "patches" says where each patch is and whether it is used.
- runner\floors.py apply() writes the heights into a nav object once (the runner's and the brain's, from bot_runner.mask_paths before the mesh mask), takes the "steep run" mark off those cells and their neighbours (it was worked out from the old heights and would still lead up to the top), and has the nav work out its connected areas again. With the switch off, or without a file, the nav is as it was.
- Ramps the grid keeps flat (same tool, same list): floor-change cells (kind 7) are sometimes stored at the height of the ground a ramp rises from, with the ramp's upper half on another grid and a link between the two at one cell (Thin Ice, the ramp at the Mercenary spawn, x 814 to 874, z 242 to 282: grid -1, ramp 6 to 23). build_floors.py raised() takes such a cell when the mesh has no room to stand at its stored height and a floor up to 3 m over it, and from there the floor-change neighbours whose floor carries on within a step; a patch needs a cell outside it at both ends and the route walker both ways. A list that holds only such cells is used when the map's routes are not worse with it. floors.write gives the links of re-heighted cells their new height difference; one whose ends are now within 0.65 m is a level join (it was a ladder for climb.py only because of the stored height).
- A stair kept at no floor at all (same rule, sp-nav-3 second hand-in): floor-change cells stored at a height where the mesh has no floor at or under them take the lowest floor over them, up to 12 m (Thin Ice, the SEAL side stair down to the low floor the bomb lies on, 20 cells stored at -79 under a stair from -26 to 27; its top link was a 10.6 m ladder by the stored heights and is a level join now).
- A stair two grids have (same rule, sp-nav-3 second hand-in): where the upper floor's grid carries the stair and the lower floor's grid has floor-change cells at its own height under it, a body at the lower height keeps the lower floor and walks in under the stair (Getaway, the Mercenary base, z -553). The lowest cells have no room to stand and are taken by the rule; from there the floor carries on a step at a time up to 6 m over the stored height, and the patch's top end may be the other grid's cell beside it. The 18 cells are written onto the stair, so no floor is left under it at the foot's height.
- The top of an arch stays in the grid as cells of its own area with no way up; random picks of a place to go stay inside the bot's own area (nav.random_node_near), so nothing is sent there.

## 8. Joins between nav grids (FTB149, switch wide_seams, off by default)

A map's nav is one to six grids (ground, upper floors, ships). The game's link records (AIMm) join two grids at single cells; work\nav turns each into a hop between two cells. The game itself changes grid by position alone (work\nav\tools\build_nav.py resolve_link), so where two grids overlap, every cell of the overlap is a way across for its soldiers.

- runner\seams.py twins(): the walkable cells two grids have at the same place with heights within 6.5 units (the grids of a map sit on one lattice of 1 m cells). wider(): those cells grouped into overlaps (neighbouring cells of one grid pair); an overlap counts when one of its cells is an end of a link the data has between the two grids.
- apply(): each cell pair of such an overlap gets a hop both ways (not vertical, height difference as the grids have it), once per nav object, and the nav works out its connected areas again. Called from bot_runner.mask_paths for the runner's and the brain's nav, after the floors of section 7 and before the mesh mask.
- A hop costs what the nav's link costs (5 units and twice the height difference), so the path search takes the cell nearest its line. A straight shortcut still never crosses grids (navmap._walk_line): every path keeps a waypoint on the overlap, now on the cell that suits it.
- Overlaps that hold no link of the data are not joined: two cells at one place on two grids are not proof of an opening (a floor over a room).

## 9. Ledges at links and hand-made links (FTB230, switch link_climbs)

Two things the game's nav data says or leaves out about ways between levels, read from Thin Ice's house (the house's own grid, x 1104 to 1294, z 872 to 1152).

Ledges at links. A link of the data joins two cells; work\nav plans over it as a hop. Where the two cells are a step apart the runner's step rule carries the body across. Where they are more than a step (6.5 units) and no more than a climb (26.5) apart, and the floor the step rule finds at the far end from the bot's own height is not the far cell's, the link is a ledge: the far cell lies over or under ground of the bot's own level and the body kept its level. On Thin Ice the sloped roof on the SEAL side of the house starts 1.1 m over the ground at (1174, 1152) and (1244, 1152), the ground carries on under it, and the data joins ground and roof edge at those two cells. The planner went up the roof; the body walked in under it.

- runner\climb.py ledge_links(): the links of a cell that are such ledges. A stair's first tread (Thin Ice dock stair, 0.8 m, where the step rule's floor is the tread) is not one; a ladder (vertical link) is not one. _ledges() lists them once per nav object, after the floors of section 7 and the hand-made links below are in: three on Thin Ice (the west link both ways, the east link up; down at the east link the step rule's floor is the ground beside the roof's edge), none on the other eleven maps.
- _try_ledge(), on every pass of a bot whose nav has such a ledge: the bot is on the link's cell (anywhere on its 1 m square, at its height), or has walked on at its own level to where the far cell is (the east link's two cells are diagonal neighbours and the body is under the roof's edge when the path turns up), and its path goes on to the far cell's level: it climbs onto the far cell (the climb move of section 6, 1.25 s for 1.1 m). The follower has both ends of the link behind it by the time the body is there when they share one place, so what tells is the height of the path ahead and not the next waypoint. A bot whose path stays on the ground walks on under the roof.

Hand-made links. work\nav\data\links.json lists, per map, ways a player has that the cells cannot carry: "from" and "to" name two cells by position, "kind" says how the body crosses ("window" with "top", the sill's height: up to the sill, through the opening, down on the far side), and "closed" lists the grid steps the link replaces as pairs of cell positions.

- runner\links.py apply(): once per nav object the link is added both ways (nav.links) and remembered with its kind (nav._link_moves); the closed steps are left out of the planner's neighbours and of the smoothing's straight lines, both ways, by wrapping the two functions on the nav object as slides.py does. An entry with a position that names no cell (within 0.6 m of height) is left out whole. A missing or broken file changes nothing. Called from bot_runner.mask_paths for the runner's and the brain's nav, before the mesh mask.
- runner\climb.py made_links() and _try_made_link(): standing on the link's cell with the path going on beyond the far end, the bot makes the move: time of a climb to the sill plus 0.3 s, position by climb.place() with a top (up, across at the sill's height, down).
- Thin Ice, the second-story window. The grid has two pairs of climb cells in the wall line, at x 1174 and x 1184, and steps of 0.5 m between them, so a path crossed the wall anywhere in a 2 m band; the collision mesh has the opening at x 1176 to 1190 (1.4 m), sill at 93, lintel at 117, in a wall 0.4 m thick at z 1053 to 1057, and x 1174 is the jamb. One link at x 1184 from the roof cell (1184, 83, 1062) to the room cell (1184, 86, 1042), and the four grid steps across the wall line closed. The rest of the way is the game's own data: the second story at 86, the right-angle staircase (x 1214 to 1264 along z 922 to 952, then x 1274 to 1294) down to the main floor at 30 and the door at (1294, 872).
- How a hand-made link is justified: a player's report of the way, and the opening measured in the collision mesh (a test casts lines through it at three heights and through the jamb beside it). Nothing is listed from a guess.

## 9a. Windows that are climb cells with a plain step (FTB232, switch sill_windows)

Silent Canyon, the building by the SEAL side (floor at -16, the ground outside at -18.2). The game marks its three windows with climb cells (kind 6) just inside the wall: (-43, 469) and (-43, 479), (-43, 549) and (-43, 559), (-83 to -63, 579). Their stored heights are -12.6 to -14.8, a plain step from the ground cell outside, and the game's follower starts its climb there. For work\nav and the runner they were a walked step.

- The cells are 1 m squares that reach to x -38.3 and z 583.9; the east wall is a slab at x -40 to -38 from floor to roof (the north wall at z 581.7 to 583.7), so each cell holds 0.2 m of wall. The openings in the collision mesh are z 468.1 to 479.7 and z 550.8 to 564.0 in the east wall and x -79.4 to -64.4 in the north wall, each with a sill slab 0.3 m wider than the wall, top at -7.1 (1.1 m over the ground, 0.9 m over the floor), and the lintel at 7.8.
- The valve. levels.step_height makes no clutter test for a step into a stair or climb cell (on_stairs: a knee-high ray hits the next tread or the ledge's face). Into the window's cell from outside the floor rule finds a plain step, and the body went in through the wall slab anywhere along the cell, at the opening or beside it. Out again, the target is a plain cell, the clutter test is made on the line between the two cell centres at knee height, that line meets the sill, and the step is refused. A bot whose path went out by the window stood in the slab, was put back on its cell by the watchdog and walked into the slab again.
- nav\data\links.json lists the windows as hand-made links of section 9, between a climb cell and the ground cell outside it, with "switch" (the entry is read only with that switch on) and "through" (x, z of the opening's middle on the wall's line), and closes every grid step between a window's climb cells and the cells outside, 21 steps, the two the links themselves replace among them. The south-east opening has a link from each of its two cells (the cells' border is its middle); the north-east opening and the north wall's opening have one, at the cell that lies in the opening.
- runner\links.py: a closed step that is also a link stays in the planner's neighbours, so a plan has the link's two cells one after the other and the smoothing, which leaves closed steps out of its straight lines, keeps both as corners. step_closed(nav, x, y, z, nx, nz): the step goes from one cell to another over a closed step. levels.step_height asks it first and refuses the step. Before this only the planner left closed steps out, and the body could walk one when it was pushed off its path or slid along a wall.
- runner\climb.py _through(): for a link with "through" the move runs on the line through that place along the axis of the two cells: the first 0.4 of the time the body rises and moves sideways in front of the opening, from 0.45 to 0.8 it goes straight through at the sill's height, then it comes down. It lands on that line, up to 0.5 m from the far cell's centre. The trigger is section 9's: on the link's cell, with the path going on beyond the far end; a body in the wall slab is on the link's cell.
- How these entries are justified: the game's climb cells at the place, and the opening measured in the collision mesh (the test casts lines through each opening at three heights, through both jambs, under the sill and over the lintel).
- Not done here: the same test for every climb cell. 486 climb cells on the 12 maps have a walked step the mesh blocks at knee height, most of them ledges the grid smooths into steps the body walks; telling a sill from those is the mesh profile of section 6 (climb.over), which runs with sweep_steps.

## 10. Steep runs the collision mesh does not carry; cells stored where there is no floor (FTB231, switch mesh_runs)

The steep run. work\nav\tools\build_nav.py marks a cell when the grid's height changes by 0.8 m or more on both sides of it along an axis, the same way, and navmap.neighbors then takes a straight step of up to 8 m (MAX_STEP_RUN) between two cells when either has the mark; such a step counts as a climb. It was written for ship ladders and steep stairs. What the game's grids hold is something else: a cell has one height, so at the edge of a deck, a container stack or an upper floor the grid goes ground, top, next top, and the wall between is a run. The game does not mind, its path search has no height test. Ours planned up the wall, and the runner's body, which takes 1.2 m a step and climbs only marked ledges, stood at its foot.

- Counted on the 12 maps: 1,068 steps that only a run mark opens; the collision mesh carries 6 of them (the top of three stairs, 1.3 to 1.5 m a cell). Tripwire 461, Bad Habit 361, Surge 86, Cutoff 48, Market Day 42, Thin Ice 24, Rockslide 16, Frosty's Revenge 15, Getaway 12, Silent Canyon 3, Siege and Rift none.
- runner\runs.py carried(): a run step is real when the mesh's ground can be followed from the lower cell's floor to the upper cell in four pieces, each rising or falling by no more than the game's step (6.5 units) with the line 0.7 m over it free, and ends within a step of the upper cell's grid height. run_steps() lists the steps as navmap.neighbors reads them; false_marks() gives the marks to take off (a cell on a carried step keeps its mark along that axis).
- work\nav\tools\build_runs.py writes work\nav\data\runs.json: per map the cells whose mark along x and along z goes. It applies the floors of section 7 first, as the runner does, and those take many runs away by themselves (a re-heighted cell loses its marks).
- runs.apply(): clears the listed marks on the nav object, once, and the nav works out its reach again. No wrapper and no cost in the path search: with no mark, navmap's own rules take a step past the plain limit only downward and only up to 3 m, as a drop. Called from bot_runner.mask_paths after the floors and before the slides, for the runner's and the brain's nav.
- Left in: a false step that shares a cell with a carried one (the mark is the cell's): 3 on Tripwire, 2 on Bad Habit.

What the runs stood in for. With the marks off, some places had no plan at all, because the only way the planner had was up or down such a wall while the body walked under the deck at its own height (levels.py, the decks rule). Those ways are now floors (section 7), found by the same tool with three changes:

- build_floors.py takes the false marks off before its walk and does not start on a cell stored where there is no floor, so the ground under a deck is looked for instead of being "reached" up the deck's edge. Tripwire: the SEAL spawn's ways out under the decks, the landing of the east stair under the deck at 70 (x 1583 to 1613, z 388 to 408, floor 35).
- Rim cells go onto the mesh from 0.3 m off (was 0.6). The runner's clutter test casts a knee ray at the grid height plus 0.6 m; into a cell stored under its floor the ray hits the floor and the step is refused. Tripwire, the foot of the east ramp: grid 31.0, mesh 37.1, and that was the pile at (1550, 400).
- A new kind of patch, "nowhere": cells whose stored height is no floor at all (nothing to stand on within 1.4 m of it) and that the mesh walk enters on a floor carrying on from a neighbour's. These are the in-between heights at edges and at the join of two grids. Tripwire, where two deck grids meet at x 203, z 508 to 528: three cells at 31 between deck cells at 70. They have no walk of their own to test; the map's 80 routes judge the list.
- A new kind of patch, "sunk": plain cells the grid stores under the only floor there is. The mesh has nothing to stand on at the stored height or under it and a floor up to 3 m over it. Taken only as patches of 12 cells or more that are 3 cells across both ways (a single row of such cells is a kerb or a wall's top under the cell centres: 982 cells on the 12 maps fit the first test, most of them in rows), and only when the route walker gets from outside the patch to its far cell and back with the heights written in. Siege, the round building with the bomb (x 543 to 613, z 978 to 1048): every cell at 61, the mesh floor a ramp from the door at 61 up to 75.3 over most of the room. The runner's knee ray at 67 met the ramp along a diagonal band, the mask took two of the band's cells out, the plan squeezed past them at (583, 978) and the body was refused there, 27 units from the bomb: no bot ever picked it up. With the 49 cells on the mesh floor (and five rim cells) the body walks from the door to the bomb's cell. The same rule finds Thin Ice's field at x 1034 to 1194, z 242 to 332 (103 cells stored 0.5 to 0.9 m under the snow), three patches on Getaway, two on Rockslide and one on Bad Habit, each walked both ways.
- The judge: a map's list is used when more of its 80 routes are walked with it, or as many with fewer left without a plan; where the ways under things gain nothing, the raised ramps and the sunk floors stay when the routes are not worse with them.

The route check starts and ends a route on the point's own cell at the height the nav now has (a spawn's stored height is its cell's: Market Day has a spawn on a cell that was stored at 69 between the ground at 14 and a roof).

## 11. The step test along the move on; neighbour steps through a wall (FTB233, switches sweep_steps and wall_cuts)

sweep_steps (section 6) is on. The step rule asks the collision mesh along the step itself: a line 7 units over the mesh ground from the feet to the step and past it, in pieces of 2.5 units, following the ground by at most a step (6.5) a piece. Two changes to it:

- A top between a step and the line (a crate 6.6 high) passed under the line. sweep.blocked looks for the ground up to the line's height and closes the step where it rises more than a step in one piece.
- From a place where the knee-high cross already touches clutter, the refusal was dropped as if the body stood in a solid cell, and the cell test was skipped: a body beside a crate face walked into it (Market Day, (726, 46, 1369), 1 unit inside the face at z 1368.3). levels._sweep_refuses: from open ground the sweep's refusal holds; out of a pocket, off the nav or out of a cell no body can be in (levels._out_of_solid, cell_solid) the step is allowed (FTB169); from a cell the cross only touches the step is refused when the sweep meets something within 2.5 units past it (sweep.CLOSE, blocked's margin) and the way back is free; else the cell test decides, as with the switch off. The margin is the reach past the step; the plain sweep keeps the sphere's 5.

Walls the planner steps through. A cell has one height and the grid joins neighbours within a step's height, so a wall thinner than a cell has walkable cells on both sides and a planned step through it. The old cell test let the body walk into such a wall; the sweep stops it there. runner\walls.py closes the listed steps for navmap's neighbours and the straight-line test (both ways, once per nav, then the nav's reach is worked out again: nav._comp = None). Called from bot_runner.mask_paths after the links, for the runner's and the brain's nav; route_check applies it the same way.

- work\nav\tools\build_walls.py writes work\nav\data\walls.json: per map the pairs of node numbers whose step the sweep (margin 0: from cell centre to cell centre) finds closed either way, among same-grid neighbours within a step's height and not the move of a hand-made link (section 9). It builds the nav as the runner does (floors, runs, slides, seams, links).
- Guard: a step that is the only way between two parts of the nav (strongly connected parts, cut apart by the list) is given back, one step per pair of parts, until nothing more is cut apart; the same again after the mesh mask, for steps touching a cell the main part lost. The main part never loses a cell (FTB233.md has the counts per map).
- Frosty's Revenge, the building at x 1196 to 1240, z 624 to 660: the plan out crossed its south wall (z 621.3 to 624.2, floor to roof). With the list the plan goes out by the door.


## 12. The Join list and fake rooms (FTB242, switch fake_lobbies, off by default)

- The Ad Hoc Lobby's Join Game list is built from answers to the discovery query: the joining PSP broadcasts record 0x19 (connection 0x1C3, PDP 3658, 160 bytes) about every 32 s and on Refresh List; each host answers by unicast with its lobby record (0x1A, 472 bytes, frame `c3 81 d8 01`). No answer at the next query and the room is gone. The list sorts by name.
- Record fields the list shows (live, FTB242): +0x6C host MAC; +0xCC u16 NUM PLAYERS; +0xD4 u32 mission number (MAP NAME, GAME TYPE); +0x10C room name, UTF-8, first of six NUL-separated strings in 0x40 bytes; slot 0 at +0x154 gives NUM ROUNDS (word 0 bits 8-11), ROUND TIME (word 1 bits 0-4) and RESPAWN STYLE (word 1 bits 7-8). MAX is 16 from somewhere else. Joining a room that does not answer the join gives "Connect timeout failure".
- Names in the list, the game lobby and the scoreboard are plain text in one colour; "#C" colour codes are printed as is. Font: printable ASCII but $ { }, plus ¡ © « ® ° » ¿ À-Ï Ñ-Ö Ø-Ü ß à-ï ñ-ö ø-ü ÿ ™ € (lobbies\room_names.py DRAWABLE). A string starting with "_" is looked up as a text id.
- work\bots\net\lobbies runs fake rooms on 127.0.3.x that answer PPSSPP instances (127.0.0.x) only, and stand down when a PPSSPP instance answers their own query (a game is hosted). See docs\changes\FTB242.md.

## 11a. Rooms the game spawns players in and the nav has no cells for (FTB234, switch spawn_rooms)

A nav cell has one height. Where a room lies under a floor the nav has (Tripwire: the oil-rig room at 55 under the ship's deck at 71, where two Merc spawns are), node_at gives the cell over the body, no step is taken (no cell at the body's height) and the bot stands at its spawn.

- work\nav\tools\build_rooms.py walks the collision mesh from each Demolition spawn whose floor has no nav cell within 13 units, on a 2.5-unit lattice: a step to a 4-neighbour when sweep.blocked (reach sweep.CLOSE) is clear and the mesh floor there is within a step (6.5). It does not walk where the nav has a cell within 13 units of the floor, and stops at cells the nav has within 3 units of the walked height; those on the main two-way part of the runner's nav are the exits. Each cell gets its number of walked steps to the nearest exit. A walk that finds no exit, or a spawn 4 steps or less from one (FTB172's business), is left out.
- work\nav\data\rooms.json: format 1, per map a list of rooms (lattice origin and size, heights, steps out as base64 of zlib of 16-bit numbers, 65535 for no way out, exits as [cell offset, nav node]). Today Tripwire only.
- runner\rooms.py: exit_point(nav, x, y, z) gives, while the body is on a walked cell within a step of its height (or next to one, a step overshooting a corner), the centre of the next cell toward the exit, or on an exit cell the nav node's place; else None. exit_step(nav, x, y, z, to, nx, nz, mesh) gives the step's height when the step gets closer to `to` (or ends within 2.5 of it) and lands on a walked cell or on a nav cell within 3.5 of its height; else None (the step is not taken).
- bot_runner.integrate asks room_exit() first; when it gives a place the body steps toward it by exit_step instead of the plan, and FTB172's off-grid walk is not asked. One log line per visit, "in a room the nav does not have at (x, y, z): walking out", stat room_exit; the watchdog does not count the walk out as stuck. Off the room the plan takes over as before.
- nav\tools\route_check.py's walker does the same before its plan step (stat room_steps).
## 11b. A standing body keeps a body's width from walls (FTB235, switch push_out)

The game pushes a real player's body (sphere radius 5, sweep.SPHERE) out of walls; a bot's body is where the runner puts it. runner\push_out.standing(bot, now) is called in integrate's standing branch (no stick). At most every 0.25 s it asks the mesh at knee (6) and chest (11) height in 16 directions out to 5 units (push_out.hits), sums the pushes away from each hit by what it lacks of 5, and moves the body that way by at most 2.5 units when levels.step_height takes the step, the floor changes by 3 or less, the cell is not cell_solid (unless the body was in one) and the nearest wall is then farther. Walls on both sides of a passage narrower than a body cancel out. No push while the objective goal is busy, plant, defuse or use, or within 30 units of a "move" goal's point. Stat push_out per push.

## 11c. Market Day's closed tents are out of the nav (FTB236, switch closed_stalls)

Some boxes the collision mesh closes on every side at body height still hold walkable nav cells. work\nav\data\stalls.json lists them per map as x, y and z ranges (format 1); runner\stalls.apply(nav) takes the walkable cells inside them out of the nav, once per nav object, for the runner's and the brain's nav (bot_runner.mask_paths, before the mesh mask; route_check does the same). levels.mask_mesh_blocked keeps no cell of its own for a spawn or objective point inside a box (stalls.closed), so nearest_node gives the nearest cell the nav keeps, outside, and a plan to the point goes there. Listed now: Market Day's SEAL tent (seal_tent, x 668 to 729, z 1371 to 1397, floor 46) and Mercenary tent (terrorist_tent, x 1206 to 1276, z 112 to 141, floor 32): 18 and 21 cells. build_walls.runner_nav applies the boxes before the mask too, as the runner does (walls.json unchanged). Sight and shots are not touched (FTB217 open_stalls). Plant stand points at the crates (plant_at_target) lie outside both boxes and stay on the main two-way part.

## 11d. Rockslide's cell on a rock lip (FTB238, switch closed_stalls)

The cell (829, 13.1, 889) is stored at the height of a rock crossing its east half, over a floor at 7, and joined only by two 7-unit steps down. A box in nav\data\stalls.json (x 824 to 834, y 10 to 16, z 884 to 894) takes it out of the nav with the closed boxes of section 11c. No other cell of the main two-way part is lost.

## 11e. The inside of each base's tent is out of the nav (FTB237, switch closed_tents)

The mesh mask keeps each tent node's own cell and gives back a corridor of filled cells to it, so the walkable cells inside the tent stay joined to the floor. nav\tools\build_tents.py lists per map the cells inside each tent's outline (runner\targets.find_structure, 2 units out, within 25 of the node's height) that leave the main two-way part when no point inside the outline keeps a cell, and judges the list (plant stand points the same, route check not worse and none without a plan, no cover spot, tent node or plant stand point made worse, no Demolition spawn on a listed cell); nav\data\tents.json holds the cells and the judge, "use" only where the judge passed. runner\tents.apply(nav) takes the cells out of the runner's and the brain's nav before the mask (bot_runner.mask_paths; route_check and build_walls do the same); levels.mask_mesh_blocked keeps no cell for a point within 5 units across and 12 up or down of a listed cell (tents.closed). Used on Cutoff, Surge, Siege, Rockslide, Silent Canyon and Tripwire.

## 11f. A step never crosses a wall inside one nav cell (FTB239, switch corner_steps)

FTB233's step rule (levels._sweep_refuses) leaves a step to the cell test when the sweep finds something right ahead and right behind the body (a gap between two crate stacks). In a corner both hold, and a step inside one nav cell passed through a wall (Market Day, the closed box at x 900 to 912, z 894 to 903, in the cell (901, 10, 907)). runner\corner_steps.refuses(nav, mesh, x, y, z, nx, nz) is true when both ends are in one nav cell and the straight line from the feet to the step's end is blocked at knee (6) and chest (11) height, or the sweep along the step with no reach past it is blocked. levels asks it in both "cell test decides" branches of _sweep_refuses, and in step_height when the sweep reads the step as free (the sweep follows the highest ground within two steps over the feet; beside Rockslide's Mercenary tent that is a top 12.8 over them). Out of clutter stays allowed as in FTB169/FTB233. nav\data\stalls.json gets one Siege box (the crate stack at the SEAL tent, x 1401 to 1411, z 2055 to 2071), whose two inside cells were joined only through its east wall.

## 11g. A body walking out of a spawn room stays on the walked floor (FTB290, switch room_floor)

FTB234's room walk (runner\rooms.py, nav\data\rooms.json) on Tripwire climbs a steep face at x 148 to 160, z 1485 to 1516. Where the mesh had no floor within a step, exit_step eased the height toward the next place and Room.at took a neighbour cell within a step, so a body could stand in the air (64 over a walked cell at about 48), on no walked cell and on no floor of the nav (the deck's cell 7 over it): no way on (sweep card run-20261117-155446, 32 s). runner\room_floor.py: exit_step takes the walked cell's own height when the mesh has no floor within a step (cell_height: up to a step over, down to 13; down to 30 for a body off the walked floor), and keeps the eased height only for a step onto the nav's floor; exit_point, finding no room cell, gives back_to_floor: for a body on no floor of the nav, the nearest walked cell within 10 units, from a step over it to 30 under it. The walked steep faces stay: without climbs over 40 degrees the room has no way out (the stairs' collision is sloped).

## 11h. A way out from under a low top (FTB291, switch low_tops)

The sweep (runner\sweep.py) follows the highest ground within two steps (13) over the feet. Under a top more than a step over the floor and within that reach it reads the top as the ground, its rays run into whatever is around the top, and every step is refused. Market Day, sweep card run-20261117-171751: the awning along the west wall of the closed box at x 900 to 912, z 894 to 903 (a sloped sheet 11.7 over the floor at the wall), 44 and 16 alive seconds by two bots at (900, 10, 902); a step in passed under the sweep's ray. runner\low_tops.judge(nav, mesh, x, y, z, nx, nz, ny), asked by levels.step_height before the sweep: for a body under such a top (headroom(): the lowest top more than a step over the mesh floor and within the sweep's reach over the body's height), a step to as much room or more, the floor within a step, with the straight lines from the floor at knee (6) and chest (11) height to 2.5 past the step's end clear, is free (it stands for the sweep's answer; FTB239's corner lines still apply). Otherwise no say. A step in under a low top is not refused (Rockslide's Mercenary tent: the nav's way from the tent's cell runs under the eaves).

## 11i. No walking off a ledge into the air (FTB293, switch air_steps)

levels.step_height's deck rule (switch decks) keeps a body at its height where the cell under the step's end is on another level and the nav's floor at that height carries on within LOOK (8 m) ahead: a walkway under a deck the nav has over it. Past the end of a walkway the cell under the body can be the lower floor, and with the walkway's floor carrying on further ahead the body walked on in the air (Siege, sweep card run-20261117-173022: bot 09 34 s at (612, 82, 977) over the floor at 60, off the walkway's end at (606, 952)). runner\air_steps.refuses(nav, mesh, nx, y, nz), asked before the deck rule: the cell under (nx, nz) is more than STEP_UP (12) under y and the collision mesh has no floor there from 6.5 over y to 6.5 under it. A deck over the body and a floor the mesh has at its height stay as before; the climb moves take the drop when the plan goes down.

## 11j. A plan starts on the main nav, not in a pocket the body is not in (FTB294, switch plan_start)

navmap.find_path starts a plan at the nearest walkable cell (3D distance). Where the nav stores a roof over ground it has no cells for, the nearest cell to a body on that ground can be a small pocket with no way to the rest of the nav, and every plan fails (Tripwire, under the roof at 109 north of the SEAL spawn: the pocket at (1673, 8, 938 to 948); sweep cards run-20261117-155446 and run-20261117-180850, a SEAL hunter 114 to 178 s within 3 m of (1651, 967)). runner\plan_start.apply(nav), from levels.mask_mesh_blocked after _guard_paths, wraps nav.find_path: start_node() is the nearest cell, unless that cell is off the main part (the largest component of nav._comp) and the body is not on it (node_at and within STEP_UP of its height); then the nearest main cell within the same reach (nearest_on, navmap's search with a test). The goal snaps as before.

## 11k. Thin Ice's and Rift's tent lists are used (FTB292, switch closed_tents)

FTB237's judge (work\nav\tools\build_tents.py) now takes plant stand points as the same when each site has as many and each is within SAME (1 unit) of its own (_same_spots; Thin Ice: one point moved 0.4), and a Demolition spawn on a listed cell as fine when a main cell at its level (within TENTS.NEAR_Y) is within OUT (12 units), the body walking there first (_out_near; Rift's spawn at (2165, -44, 3135), the main cell (2165, 3125) 10 units south). nav\data\tents.json: poland-winter (28 cells) and chile-neighborhood (32 cells) used; villa (plant points lost) and soviet-base (routes 61 to 59) still out.

## 11l. No plan up a ledge the body can never step up (FTB295, switch up_edges)

The nav grid joins neighbour cells over rises of 12 (navmap MAX_STEP; 12.8 at the Frosty fence after the runner's floor passes), and the smoothing's straight lines allow up to that times the square root of two; the runner's step rule takes 6.5 (the game's step) and 12 at most, and the climb moves start only at climb-marked cells or where the mesh shows a ledge or window (climb.over). Frosty's Revenge, route check on e0e296d: the plan from (373, 3, 1198) went up 12.8 onto (363, 15, 1208) by the fence at (372 to 391, 1185 to 1204), and the body stood at its foot. runner\up_edges.apply(nav, mesh), from the end of levels.mask_mesh_blocked before nav._comp is built: cuts() walks each plain step up between plain cells (kind 1), over 6.5 and up to 20, not in nav._link_moves, from cell centre to cell centre in 1.9-unit steps of levels.step_height, asking climb.over where a step is refused; the steps the body makes neither way leave the planner's neighbours one way (up), less those that part two strongly connected parts that reached each other (walls._labels, one per pair, again until none). close() also refuses a straight line that leaves the foot of a cut step for a cell more than 6.5 higher by a cut step or a step the grid does not join. nav._up_cuts holds the cut steps.

## 11m. In a pocket with the goal out of it, a plan starts on the main nav (FTB296, switch pocket_exit)

FTB294's start_node kept a body standing on the pocket cell (node_at, within STEP_UP of its height) in the pocket. Tripwire, sweep card run-20261117-201059: bot 05 stood 180 s at (1670, 8, 933) on the pocket cell (1673, 8, 938), plan_skip 9 to 153. start_node(nav, x, y, z, max_snap, goal) now keeps the body's pocket cell only when goal (the goal's node; find_path snaps it first) is in the same component (nav._comp, undirected) or is not given; otherwise the nearest main cell, as FTB294.

## 11n. A pocket of the nav the body walks out of is joined to the main part (FTB297, switch pocket_joins)

Where the game's grid stores a deck over a doorway, the floor on one side can be a piece of the nav of its own (Tripwire's oil-rig room: 46 cells at 10, x 20 to 60, z 1400 to 1530, the deck at 110 over x 60 to 80, z 1410 to 1450; sweep card run-20261117-201139, bot 04 160 s at (58, 1496)). runner\pocket_joins.apply(nav, mesh), from the end of levels.mask_mesh_blocked after up_edges: joins() takes the pieces of levels._roots (undirected) other than the largest, of POCKET (400) cells or fewer; for each edge cell (a 4-neighbour outside the piece), the TRIES (12) nearest main cells within REACH (60, 3D) in order; the first that walks() both ways (levels.step_height in 1.9-unit steps, arriving within 6.5 of the far cell's height) is that cell's join. Per pocket the shortest join, then others at least SPREAD (30) from the taken ones, JOINS (3) at most, go into nav.links both ways (not vertical), so navmap.neighbors offers them with its link cost. nav._pocket_joins holds them.

## 11o. The path smoothing's straight lines are walked by the body (FTB298, switches body_lines, slide_lines)

navmap.smooth joins two path cells by one straight line when nav._walk_line (the grid: every crossed cell walkable, heights within a grid step) allows it; posts, rails and wall corners thinner than a cell are not in the grid (Frosty's Revenge on d0b032a: 301 of 848 smoothing lines are refused by the body). runner\body_lines.apply(nav, mesh), from the end of levels.mask_mesh_blocked after pocket_joins, wraps nav._walk_line once per nav: the grid's test first, then walks(nav, mesh, pos(a), pos(b)), levels.step_height in STRIDE (1.9) unit steps from cell centre to cell centre, arriving within STEP (6.5) of the far cell's height, MAX_STEPS 400. With slide_lines a refused step is levels.slide_step's slid step, taken while it keeps within SLACK (4) of the line and nearer the far cell. Each (a, b) answer is kept in nav._body_lines; an exception counts as the grid's answer.

## 11p. A bot keeps to its path's line and walks to the corners it cuts (FTB299, switch line_steer)

With steady_steer, PathFollower.steer returns brain\line_steer.adjust(follower, pos, now, steady direction, index before the steady step). _unreach: a level waypoint (within LEVEL_M 0.65 m) the steady step passed this tick from within REACH_M (1.5 m) and farther than BACK_M (0.4 m), with the knee (0.45 m) and chest (1.0 m) lines to it blocked at the body's middle or a side (SIDE_M 0.25 m), the knee line along the path's leg to it clear, and the body 0.3 m or more off that leg: the index goes back to it and the bot walks to it, until it makes no way for NO_WAY_S (0.6 s) or REACH_S (3 s) pass. On a level leg off the line by OFF_M (0.3 m), with chest and knee lines to the point LOOK_AHEAD along the path from the body's foot on the leg clear, the bot aims there; no way for 0.6 s on that leg: back to the leg's start, then the steady aim. No way for 0.6 s on a level leg: path[index - 1] and path[index] (not the last) go back to map.nearest_walkable once. A stair, slope or climb leg: the steady aim; off the leg with no way for 0.6 s, back to the leg's start once.

## 11q. A climb, drop or window lands the body where it can step on (FTB300, switch free_landing)

climb._start (every climb, drop and window move; not ladders) passes its landing through runner\free_landing.fix(bot, target): ways(nav, mesh, x, y, z) counts the WAYS (8) steps of STRIDE (1.9) that levels.step_height takes from a point; a landing with fewer than MIN_WAYS (3) moves to the point, on rings of RING (1) units out to REACH (5) with 16 points each, whose levels.floor_at is within LIFT (1) of the landing's height and which takes the most steps (at least MIN_WAYS, more than the landing), nearest ring first; none found, the landing is kept. The bot's stat free_landing counts the moves. Never raises.

## 11r. Rooms of the map the body never walks into are taken out (FTB301, switch sealed_rooms)

work\nav\data\sealed.json (format 1): maps[map id].rooms = [{cells: [node], spawn_modes: [nav key]}], made by work\nav\tools\build_sealed.py on the nav as build_walls.runner_nav has it before the mask: the parts of the nav with every wall step (walls.wall_steps) closed, of POCKET (400) cells or fewer, without climb (6) or stair (7) cells or link ends, that walls.wall_steps alone cut from cells they reached, and into which no joining wall step is walked (up_edges._passes: the step rule in 1.9-unit steps, or climb.over where it refuses) from the outside cell's centre to the inside one's, on the centre line or OFFSETS (2 and 4 units) to either side. runner\sealed_rooms.apply(nav, mode): the cells of every room whose spawn_modes lack mode stop being walkable (g.walk 0, nav._sealed_cells, nav._comp reset); once per nav. apply_bot(bot) runs it on the runner's and the brain's nav with maps.NAV_KEYS of the match's mode (DEM when not known), from bot_runner.mask_paths after closed_tents.

## 11s. A wall slide keeps its side while its spell runs (FTB303, switch slide_keep)

bot_runner.integrate, under steady_steer, passes the slide levels.slide_step gives for a refused step through runner\slide_keep.keep(bot, now, slid, mesh): when bot.slide is a running spell of kind "slide" (now before its end) and the new slide's direction is more than FLIP_DEG (90) off the spell's direction, the step of the same length along the spell's direction is asked of levels.step_height; when taken, that step is the slide (stat slide_keep). Otherwise slid is returned unchanged. Never raises. brain\line_steer (FTB299): a walk back to a leg's start (_ls_back) goes on only while _back_way holds: under BACK_S (3 s) since it began and 0.3 m of way made within NO_WAY_S (0.6 s).

## 11t. A step out of a wall or a taken cell lands where the body has a way on (FTB302, switch clutter_exit)

levels.step_height: a step that _sweep_refuses lets out of clutter (False: enclosed, off the nav, or in a solid cell), or a step whose start is in a taken cell (masked_at at the start), that lands on floor (h not None) is refused when runner\clutter_exit.traps(nav, mesh, x, y, z, nx, h, nz, step_height) is true: of WAYS (8) steps of STRIDE (1.9) round (nx, h, nz), leaving out those within BACK_DEG (60) of the direction back to (x, z), fewer than MIN_WAYS (1) are taken by step_height. The steps round the landing are asked with the test off (a re-entry guard), so the look goes one step further only. Never raises (an error counts as no trap).

## 11u. A corner cut short of a fence's or a wall's end is walked to (FTB304, switch corner_reach)

brain\line_steer._unreach (FTB299), for a waypoint w = path[i0] steady_steer counted as reached this tick (level within LEVEL_M, within REACH_M, not within BACK_M), now also acts when the body's lines to w are clear: when _corner_short(f, pos, w, i0) holds: the next waypoint n = path[i0 + 1] is level (LEVEL_M), the body's lines to n (_body_clear at the knee and at CHEST_M, middle and SIDE_M either side) are both not clear, and the knee line from w to n is clear. The off-the-leg test, the NO_WAY_S and REACH_S limits and the walk to w are FTB299's.

## 11y. Demolition route check (FTB305, dev tool, no switch)

work\nav\tools\dem_check.py walks only the routes a Demolition round asks for, with route_check.py's walker and the nav prepared as route_check prepares it: round-start spawns (two far apart per side) to StartBomb, to the other side's plant spots and to the own side's first spot; StartBomb to every plant spot; respawn groups 1 and 2 to StartBomb and to an enemy spot; and 6 random hunt cells per map (spawn to cell, cell to a spot or StartBomb, cell to cell). Plant spots are the runner's own (runner.objectives.Sites.from_nav). Each route is walked on walker seeds 1 and 2 (--seeds, or WALK_SEED), each as a match starts. The headline is "Demolition points N of M on every seed": the fixed-point routes that pass on both seeds. Usage: python dem_check.py [--seeds 1,2] [--hunt 6] [--list] [map_id ...]; about 30 s a map.

## 11v. No plan down a drop the body never makes (FTB313, switch drop_edges)

runner\drop_edges.apply(nav, mesh), from levels.mask_mesh_blocked after up_edges.apply: cuts() takes every neighbour pair (a, b) of walkable cells within NEAR (15) in x and z, b lower than a by more than 12 (navmap.MAX_STEP) and at most DROP (30, navmap.MAX_DROP), not in nav._link_moves, and walks it with _makes (the step rule in 1.9-unit steps; where it refuses, climb.edge's drop or climb lands the walk on that cell's centre, else up_edges._passes from there; made when the walk ends within a step of b's height). Pairs not made are cut, less those up_edges._keep gives back (a cut that parts two parts of the nav that reached each other). close() wraps nav.neighbors to leave the cut pairs out (one way) and keeps them as nav._drop_cuts; once per nav (nav._drop_applied). Never raises.

## 11x. A climb or a drop lands on the floor the mesh has there (FTB314, switch climb_floors)

runner\climb_floors.apply(nav, mesh), first in levels.mask_mesh_blocked (after its once-per-nav check, before any cell is masked): landings(nav) takes every walkable cell b that climb.edge returns for a step from a neighbour a (more than climb.STEP apart, within 10.5 in x and z). floor_for(mesh, x, h, z) at b's centre: 'ok' when an upward face lies within FLOOR_OK (3.5) of the stored height h; else the face within REACH (13) nearest h with nothing over it for HEADROOM (15) and the same face (within SAME, 2) under at least SAME_OF (2) of the four points QUARTER (3) off the centre is 'floor'; 'void' when no face lies within REACH at the centre or the quarter points; else 'keep'. A 'floor' cell of kind 6 takes that height (g.h), and floors._relink gives its links the new height; the steps (a, b) into a 'void' cell of any kind are closed one way with walls.close and added to nav._wall_steps, less those up_edges._keep gives back (a close that parts two parts of the nav that reached each other) and those touching cells the close would take out of the main two-way body (levels._main_scc, FTB172). Kept as nav._climb_floors (cells, steps) and nav._climb_floor_cells. Never changes kinds or walk flags.

## 11aa. A mesh landing off the nav's height is still moved (FTB315, switch landing_level)

free_landing.fix (FTB300, section 11q): when the landing has fewer than MIN_WAYS steps out and levels.floor_at under it lies more than LIFT from the landing's own height (a landing climb.over took from the mesh), the ring points are also taken where their floor_at is within LIFT of that nav floor; a point taken that way keeps the landing's height offset from the nav floor (y + (py - floor_at(landing))). Landings within LIFT of the nav floor are judged as before.

## 11ac. No walking out over a ledge's edge inside a cell that straddles it (FTB320, switch edge_air)

runner\edge_air.refuses(nav, mesh, x, y, z, nx, h, nz), from levels.step_height where a step has a height h (after the FTB302 clutter-exit test): the step is refused when the mesh has no upward face within STEP (6.5) of h at (nx, nz) but has one more than STEP_UP (12) under h within DEEP (60), and the body's own point (x, y, z) has a face within STEP of y (a body already over the drop steps on). Kinds are cached per 1-unit cell and height. edge_air.begin(bot, now, nx, nz), from climb.begin when climb.edge finds no climb or drop (the step stays inside one cell): the refused step's point PAST (3) beyond it over the drop, when the lower face there is within DROP_MAX (30), the nav has a walkable cell within STEP of it and climb._wants_level holds, is a drop move (climb._start, kind "drop", climb.drop_seconds), counted in the bot's stat edge_drop. Never raises.

## 11z. Floor the body walks that the nav has at a wrong height or not at all (FTB306, switch fill_cells)

work\nav\tools\build_fill.py (python build_fill.py [--write] [map ...], about 1 s a map) works on the nav as the runner has it after closed_tents and before sealed_rooms and the mesh mask. A walkable cell's stored height is right when the collision mesh has floor within 6 of it. From those cells it walks (4 neighbours, at most 4 cells out) into walkable cells whose height is not right: the body enters on mesh floor within a step (6.5) of where it stands, the sweep (runner\sweep.py, no reach past) is clear both ways, the cell is a place to stand (levels.cluttered) and not in a closed tent or stall. It also fills holes: straight runs (x or z) of 1 to 3 non-walkable cells between two kept cells that the body walks through step by step both ways. Climb and floor-change cells (kinds 6, 7) are not changed. For every changed cell, each plain join to a neighbour within the nav's step (12, diagonal 18) that the sweep does not walk both ways goes into the map's cuts. runner\fill_cells.py applies work\nav\data\fill.json ({"format": 1, "maps": {map: {"use", "cells": [[grid, lx, lz, y]], "cuts": [[grid, lx, lz, lx2, lz2]]}}}) once per nav from bot_runner.mask_paths, route_check.check_map and dem_check.prepare (not build_walls: walls.json stays built without it, as the runner closes wall steps first, and fill.json carries its own cuts); lane_data.dress() should apply it at the same point.
FTB307: a stored height is right only with floor from 6 under to 2 over it (cells under their floor are raised by the same walk test). New "air" list (switch air_cells): walkable cells, not kinds 6 or 7 and not put right, with no floor from 2 under to 6 over their height at the centre or 3 units each way, and floor 4 to 40 under the centre, are made not walkable and lose their links.
FTB308: new "climb" list (switch climb_heights): a walkable climb or floor-change cell (kinds 6, 7) whose stored height is more than 2 from every collision floor at its centre is put on the nearest floor there within 8 (the grid stores parapets and stair ends between the floors round them: Frosty's parapet cells at 24 to 25.3 over a deck at 22.5). The kind and the steep-run marks stay; links of the cell are given its new height.
FTB316: new "void" list (switch void_cells): walkable cells, not kinds 6 or 7, not put right and not air, with no floor from 2 under to 6 over their height at the centre or 3 units each way, no collision floor within 40 under the centre and not in water, are made not walkable and lose their links, as the air list.
FTB317: new "land" list (switch land_heights), applied with the climb list: (a) a climb or floor-change cell with no floor within 8 of its height goes to the nearest floor within 16 that is level (within 1) with at least two of its walkable 4 neighbours; (b) a plain cell that climb.edge lands on from a neighbour (a climb or a drop), more than 3 off every floor within 6 of its height at its centre, goes to the nearest of them. FTB318: the landing test runs on the grid as fill_cells leaves it (the cells, hole and climb heights written, air and void cells out), and a plain landing cell with no floor within 6 goes to a floor within 16 level (within 1) with at least two of its walkable 8 neighbours.

FTB319: one more list (switch over_floor), written with the cells list (heights, run marks off, links relinked): "settle" [grid, lx, lz, y], plain cells the height test calls right (not climb cells, not air cells) but stored more than 3 over the floor at their centre and more than 1.5 over every floor at 8 footprint points, where a body can stand on the centre's floor, go onto that floor (a ramp's foot keeps its height, since its footprint finds the ramp). "settle_cuts" [grid, lx, lz, lx2, lz2] are the joins to or from those cells the sweep does not walk both ways at the new height, closed with the cuts. Air cells (FTB307) stay out: putting them on their floor opened a pocket beside the ramp at Frosty's (403, 1378). Off: the heights stay as stored, as before.

## 11w. The look-ahead aim and the waypoints keep to floor (FTB309, switches aim_floor, line_rise)

brain\aim_floor.ok(map, a, b): every 3 units along the line from a to b (heights on the line), map.mesh.ground_y(x, z, y, reach=6.5, depth=13) has floor; True without a mesh or with aim_floor off. With steady_steer, PathFollower._steer_steady takes the look-ahead aim only when ok(map, pos, ahead) also holds, and a waypoint (not the last) inside REACH_STEADY and not yet passed is not counted reached while the next waypoint is level with the body (within 0.65 m) and ok(map, pos, next) fails. After _nudge, aim_floor.keep(map, path, nudged) puts back a moved waypoint whose leg to a neighbour fails ok() where the planner's own leg passes. runner\body_lines.walks (switch line_rise): a stride whose step_height rises more than STEP (6.5) over the body's height refuses the line (the step rule lets a body inside a ramp's side out onto its top).

## 11ab. A climb or drop is not undone by the next plan (FTB321, switches over_level, climb_hold)

runner\climb_hold.py, called from runner\climb.py. over_refuses(bot, y, land_y, levels) (switch over_level): in _begin_over (the mesh climb, for ledges the grid cannot show), a move from y to land_y more than STEP (6.5) apart is refused when none of the next waypoints (climb._path_levels) is nearer land_y than y; a move on one level is never refused. started(bot, now, frm, to, seconds), from _start: bot.climb_last = (end time, frm, to, the goal's height). holds(bot, now, frm, to) (switch climb_hold), in begin, _begin_over, _try_ladder, _try_ledge and _try_made_link: True when, within HOLD_S (4.0 s) of the last move's end, a level change lands within BACK (15 units) across and STEP up or down of where the last move started and starts within BACK and STEP of where it landed, unless nav.goal's height changed by GOAL_LEVEL (12 units) or more since then. The first hold of a move counts stat climb_held and notes "climb hold: no move back over (x, y, z) for N s". Off (each switch): as before.

## 11ad. No move straight back off the last one's landing (FTB342, switch link_back)

runner\link_back.py, called from runner\climb.advance. ended(bot, now), when a move ends: bot._link_end = (now, brain.nav.path, brain.nav.index). holds(bot, now), before advance tries a hand-made link, a ledge at a link or a ladder on its own: True while now is within HOLD_S (0.6 s) of the end and the path follower still has the same path object and index; otherwise the mark is dropped and False. climb.begin (a climb or drop from a refused step) is not held. Off: as before.

## 11ae. A body on a floor the nav has a cell for is not sent back into a spawn room (FTB343, switch room_level)

runner\room_level.on_level(nav, x, y, z): True when a cell of any of nav.grids at (x, z), walkable or not, has its height within NEAR (3.5) of y; False with the switch off or a nav without grids. runner\room_floor.back_to_floor returns None for such a body before it looks for a walked room cell, so rooms.exit_point gives None there and the plan and fail-safes move the body. Off: as before.

## 11af. No walking into a block's corner inside a cell that straddles its edge (FTB344, switch edge_solid)

runner\edge_solid.refuses(nav, mesh, x, y, z, nx, h, nz), from levels.step_height right after edge_air.refuses where a step has a height h: the step is refused when edge_air's kind at (nx, h, nz) is "none" (no upward face within STEP (6.5) of h, no drop under it), mesh.ground_y(nx, nz, h + HEAD, reach=0, depth=HEAD - STEP) finds a face from STEP to HEAD (25) over h, edge_air's kind at the body's own point is "floor", and h is at least y - LEVEL (1; a step down into a ramp's side is left to line_rise, FTB309). Cached per 1-unit cell and height. Never raises. Off: as before.

## 11ag. A body in the air off a spawn room's walked floor comes back down onto it (FTB340, switch room_air)

runner\room_air.step(nav, rooms, mesh, x, y, z, to, left, after, nav_floor), from rooms.exit_step at its two refusals after the closeness test (the FTB290 eased-height refusal and the last one): when the body has no walked cell of its own under (x, z), mesh.ground_y(x, z, y, reach=STEP, depth=2 STEP) is None and nav_floor(nav, x, y, z) is False, a step that gets closer to `to` (after < left) takes y eased toward to[1] by (left - after) / left. Else None, as before. Never raises. Off: as before.

## 11ah. Nav cells the live game finds inside an object or over no floor are taken out (FTB359, switch probe_cells)

runner\probe_cells.cells(nav, data_dir=None): the walkable nodes of the map's "solid" and "void" records ([grid, lx, lz]) in work\nav\data\probe.json (format 1, maps.<map id>.use true), or an empty set when the switch is off, the map has no entry or anything fails. Never raises. levels.mask_mesh_blocked adds them to the cells the mesh fills, before the spawn and objective cells are exempted and the corridors are given back (FTB169). work\nav\tools\build_probe.py [--write] [--dir notes\floorprobe] builds the file from the floor probe's <map id>*.jsonl lines ({x, z, nav_y, y, dx, result}): solid = every usable drop (dx < 1, "higher" or "lower") lands more than OVER (7.5) over the cell, not within 1 of DROP (20), with no mesh floor from STEP over the cell to 2 over the landing; void = every usable drop lands more than OVER under it; any "ok" drop or a disagreement keeps the cell. Off: as before.

## 11ai. A prone player in tall grass is seen only from close by (FTB506, switch grass_hide)

brain\grass_hide.hidden(map_query, p): True when p is prone, not firing and grass_hide is on, and in_grass(map_query, p.pos). in_grass looks up the inner map's nav (map_query._m.nav, or map_query.nav), takes to_game(pos), and returns nav.kind(nav.nearest_node(x, y, z)) == 12, cached per 5-unit square; False when there is no nav or anything fails. Never raises. Perception._can_see, after the prone factor (0.55, not when tracking), caps reach at NEAR_M (12 m) when hidden() is True. Off: as before.

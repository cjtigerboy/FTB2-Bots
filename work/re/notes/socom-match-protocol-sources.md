# SOCOM in-match protocol: open sources and what they give FTB2

Research date: 2026-11-16 (Pacific). Read-only survey of public repositories and cheat databases. Nothing here was
run against a live server and no game server was contacted.

## 1. Bottom line

- **No public work decodes Fireteam Bravo 1, 2 or 3, or Tactical Strike, at the in-match level.** Searches of GitHub,
  GitLab, the CWCheat database and the usual forums found no PSP SOCOM decomp, dissector, symbol file or bot
  project. RetroReversing lists the Aug 2005 FTB1 prototype as having no symbols.
- **The best source by far is `DabDavis/socom2-decomp`, a byte-exact matching decomp of SOCOM II (PS2, SCUS-97275
  r0001), updated today.** It reconstructs the game's whole DME layer and every network object and message SOCOM II
  sends in a match: player state (position, heading, stance, aim, health, death, killer, kills, team, current
  weapon, character type, packed loadout), persona (name, clan, team, rank, ready state), game state, hits,
  grenades, bomb, chat and the session master's game signals. It also reconstructs Sony's DME client library itself
  (object registration, field updates, full updates, client join messages, fragments).
- **What carries over to FTB2:** the DME library is Sony's prebuilt SCE-RT code, so its wire formats and message ids
  should match FTB2's closely (high confidence; the ids are cross-checked against Horizon below). The game layer on
  top (which objects, which fields, in what order) is Zipper's code. FTB2 is a later branch of the same engine, so
  expect the same design with different field lists (medium confidence until checked).
- **Test that decides it:** look for these strings in `SOCOMPSP.PRX`: `SealState`, `PersonaState`, `GameState`,
  `BlatherState`, `GrenadeState`, `BombState`, `SealObject`, `PersonaObject`, `Push Blend`, `E3 Index`,
  `Game Signal`, `PU May I`. If they are there, the function that references them makes the registration calls that
  define FTB2's exact field lists (section 4.1). Reading those calls in Ghidra gives the FTB2 schema directly, which
  is much faster than decoding captures blind.
- **Licences:** socom2-decomp has no licence (all rights reserved). Use it as a reference for facts and layouts, and
  copy none of its code. The openly licensed code worth reusing is Horizon (MIT), medius-wireshark (MIT),
  socom-unzipped and socom-legacy (GPL-3.0). socom-legacy also has a working SOCOM II bot stack in TypeScript.

## 2. Sources found

| # | Source | Licence | What it covers | Game / build | Fit to FTB2 |
|---|---|---|---|---|---|
| 1 | [DabDavis/socom2-decomp](https://github.com/DabDavis/socom2-decomp) @ d49fba5 (2026-11-16) | **None** (reference only) | Matching decomp. `src/lib/medius/` holds Sony's DME/RT client (dme.c, dmelocal.c, dmemessage.c, rt_udp.c, rt_p2p.c, rt_crypt.c...). `src/gamez/zfts/fts_net_*.cpp` and `fts_remote.cpp` hold every network object and app message. `src/gamez/znet/` holds the CZNetwork glue | SOCOM II r0001 (PS2, Oct 2003; DME build "Oct 9 2003") | DME layer: high. Object and field schema: medium, confirm by the string test |
| 2 | [Horizon-Private-Server/horizon-server](https://github.com/Horizon-Private-Server/horizon-server) @ a262a79 | MIT | Medius/DME server: RT framing, crypto, lobby. DME models: ServerVersion, ClientConnects, PacketFragment, UpdateClientStatus | Ratchet titles, Sony RT generic | Already in use on the PC |
| 3 | [Jump-Suit/horizon-server-public-extended](https://github.com/Jump-Suit/horizon-server-public-extended) @ 1d0da71 (2024) | MIT | Horizon fork with a fuller `MediusDmeMessageIds` enum and DME models: AcceptClient, ClientUpdate, ClientConnect, UpdateClientStatus, SMMigrateOrder, Ping, PacketFragment. Has SOCOM 1/2 lobby special cases | Many Medius titles | DME ids: high (they match the decomp, section 3.2) |
| 4 | [Scotho/socom-unzipped](https://github.com/Scotho/socom-unzipped) @ ef8b1bc | GPL-3.0 | SOCOM II static recompilation with online play on Horizon. `docs/research/` has 90 notes; research 19 gives player struct offsets, research 02 the online topology | SOCOM II r0001/r0004 | Method and context; offsets are PS2-only |
| 5 | [Scotho/socom-legacy](https://github.com/Scotho/socom-legacy) @ 1ac0b35 | GPL-3.0 | Browser re-implementation of SOCOM II with an authoritative match server **and authored bots** (`packages/match/src/bots/`: navigation, A* planner, squads, team tactics, armory, bot profiles). Readers for ZDB, ZAR/ZED, `.rdr` and `AIMAPS.MPS` (`packages/archive`, `packages/scene/src/aimaps.ts`, research 75) | SOCOM II | Not the wire protocol. Useful to the nav and brain threads, and its ZDB reader may read FTB2's ZDBs (untested) |
| 6 | [NotEnoughPhotons/reCOM](https://github.com/NotEnoughPhotons/reCOM) @ 5b05af1 | None | Partial SOCOM 1 decomp. `znet.h`: CZNetwork, CZNetGame, `MP_MAJOR_GAME_STATE`; `zseal.h`: seal fields, death types | SOCOM 1 (SCUS_972.05 demo) | Names and enums only |
| 7 | [Zero1UP/Socom2StreamData](https://github.com/Zero1UP/Socom2StreamData) | None | Live memory reader. Player offsets: name ptr +0x14, team +0xC8, health float +0x1044, alive byte +0xF7A, weapon ptrs +0x6C4..0x6D8 | SOCOM II r0004 (PCSX2) | PS2 offsets; no FTB2 value |
| 8 | [NightFyre/SOCOM-ARCHIVES](https://github.com/NightFyre/SOCOM-ARCHIVES) | None | r0001 aimbot (`Helper.h`): player pos +0x1C, team +0xC8, health +0x1044 | SOCOM II r0001 | PS2 only |
| 9 | [hashsploit/medius-wireshark](https://github.com/hashsploit/medius-wireshark) | MIT | Lua Wireshark dissector for RT/Medius framing | Generic Medius | Handy for reading captures; no game payloads |
| 10 | [hashsploit/clank](https://github.com/hashsploit/clank), [hashsploit/packet-captures](https://github.com/hashsploit/packet-captures) | MIT / GPL-3.0 | Java Medius server; captures for Ratchet, BF2 MC (no SOCOM) | Medius 1.5-1.8 | Low |
| 11 | [GitHubProUser67/MultiServer3](https://github.com/GitHubProUser67/MultiServer3) | GPL-3.0 | Server suite; lists FTB1 beta and FTB2 among games, but has no FTB2 game-payload code (only an SVO file for Confrontation) | Many | Low |
| 12 | [Saramagrean/CWCheat-Database-Plus-](https://github.com/Saramagrean/CWCheat-Database-Plus-) `cheat.db`, section `_S UCUS-98645` | None (community codes) | 170 FTB2 US codes. A few reveal the local player pointer and the position offsets (section 5) | FTB2 US, build not stated | **The only FTB2-specific memory facts found.** Medium |
| 13 | [PSRewired/Game-Information](https://github.com/PSRewired/Game-Information) | None | DNAS bypass addresses for SOCOM 1/2/3/CA (PS2). No PSP entries | PS2 | None |

Searched with no useful result: FTB/FTB2/FTB3/Tactical Strike repos (none exist), NitePR and MKULTRA source (not
public), gamehacking.org (forum pages refuse automated reads), SOCOM 3 and Combined Assault network work (only DNAS
bypasses), a SOCOM 1 network dissector (none).

## 3. The DME layer (Sony library code; expected to match FTB2)

All from socom2-decomp `src/lib/medius/` unless marked. Little-endian, as on PSP and PS2.

### 3.1 How a message is sent

`NetSendMessage` (0x6158F8) builds `[u8 kind][u8 msgId][payload]` where kind 0 = DME internal and kind 2 =
application (the game's). Payloads up to 510 bytes go whole. Longer ones are split into 490-byte pieces sent as DME
message 0x02 (PacketFragment). Over UDP the peer layer (`rt_p2p.c`) carries it. Its own control messages start with
the magic `0xEFF0CDAB`; any other datagram is passed up as data. Under it, `rt_udp.c`'s 12-byte header is:

| Off | Type | Field |
|---|---|---|
| 0x00 | u8 | flags: 0x02 sequenced, 0x04 reliable, 0x08 keep-alive, 0x10 close, 0x20 ack |
| 0x01 | u8 | shared-channel slot |
| 0x02 | u16 | length |
| 0x04 | i32 | id |
| 0x08 | i32 | sequence |

The PC thread found FTB2's ad hoc traffic goes over plain PDP. Which of these UDP layers FTB2 keeps on ad hoc is
open (medium confidence). Check it against the first captured datagrams: the magic and the 12-byte header can be
recognised directly.

### 3.2 DME internal message ids

These come from registration order in `func_0061FBC8`. Each registration takes the next id, even when it has no
handler. The result agrees exactly with the Horizon extended fork's enum, which was built independently:

| Id | Name (Horizon) | Decomp handler | Payload |
|---|---|---|---|
| 0x00 | ServerVersion | ServerVersionPacketHandler | char[16] |
| 0x01 | Ping | 0x61E300 | 8 bytes: u32 time, u8 instance, u8 echo, pad2 |
| 0x02 | PacketFragment | 0x61E510 | see Horizon `TypePacketFragment` |
| 0x03 | FieldUpdate | 0x61ED48 | **object field update**, 3.3 |
| 0x04 | ObjectUpdate | 0x61E8B8 | **object full update / creation**, 3.4 |
| 0x05 | DataStreamEnd | 0x61F2B8 | |
| 0x06-0x08 | (none) | (none) | |
| 0x09 | AcceptClient | 0x61E128 | 8: i32 session time, u16 object block start, u16 stream block start |
| 0x0A | DeleteNetObject | 0x61E6A8 | 2: u16 object |
| 0x0B | RequestOwnership | RequestOwnershipPacketHandler | 2: u16 object |
| 0x0C | GrantOwnership | 0x61E7F0 | 4: u8 client, pad, u16 object |
| 0x0D | ReleaseOwnership | 0x61E858 | 2 |
| 0x0E | DataStreamUpdate | 0x61EFB0 | |
| 0x0F | ClientUpdate | ClientUpdatePacketHandler | 36 bytes, 3.5 |
| 0x10 | ClientConnect | ClientConnectsPacketHandler | 72: i8 same-world, u8 client, u8 ip[4], pad2, RSA key[64] |
| 0x12 | ClientLeaves | ClientLeavesPacketHandler | 1 |
| 0x13 | RequestServers | | 4 |
| 0x14 | ServerResponse | | 8: i32 port, u8 ip[4] |
| 0x15 | ArbitrateJoin | 0x61F410 | 4 |
| 0x16 | UpdateClientStatus | 0x61F518 | Horizon `TypeUpdateClientStatus` |
| 0x17 | SMMigrateOrder | 0x61F7B0 | 4 |
| 0x18 | (unnamed) | 0x61F8A0 | |

Application message ids are handed out the same way, in a separate table (row 2), in the order the game registers
its messages. They therefore depend on that order (section 4.3) and must be read from FTB2's own registration or a
capture.

### 3.3 Field update (DME 0x03)

Sent by `func_0061A6D8`, read by `func_0061ED48`:

```
u8  class        object structure index (4.1)
u8  nFields      number of fields that follow
u16 objectIndex  0..4095
repeat nFields:
    u8  fieldIndex                   index within the structure (registration order)
    u8  data[size * count]           raw bytes of that field
```

The receiver copies each field into the object's data at the structure's offset for that field and calls the game's
update callback once per field. A bot only has to send the fields that changed.

### 3.4 Full update / object creation (DME 0x04)

`func_0061E8B8`. A 36-byte header, then every field of the structure in field order:

| Off | Type | Field |
|---|---|---|
| 0x00 | u8 | creator client |
| 0x01 | u8 | class (structure index) |
| 0x02 | u8 | flag (object's +0x01, picks a target filter when set) |
| 0x03 | u8 | (object's +0x03) |
| 0x04 | u8 | status |
| 0x06 | s16 | owner client (-1 none) |
| 0x08 | u16 | object index |
| 0x0C | i32 | lifespan / ownership words (passed to NetCreateObject) |
| 0x10 | i32 | |
| 0x14 | char[16] | object name, e.g. `SealObject`, `PersonaObject` |

The first full update for an unknown index creates the object on the receiver and fires the game's creation
callback. Later ones fire the update callback with field -1, meaning all fields.

### 3.5 Client update (DME 0x0F), a version conflict to check

The decomp's SOCOM II reader is: u8 client, pad 7, u16[5] at 0x08 (written to the client record +4..+12), name at
0x16, 36 bytes total. Horizon's model is: u8 client, u8 connection, then u16 ClientObjectIndex, ObjectBufferStart,
ObjectBufferCount, StreamStart, StreamCount, u32 connect time, 4 unused, name. The two differ in where the shorts
start. Pick the layout from a capture of FTB2's own join.

### 3.6 Object registration API (how the game defines its schema)

```
NetRegisterObjectStart()
NetObjectField(&fieldId, offset, size, typeCode, count, schedule)   // repeat; fieldId = 0,1,2...
NetRegisterStructure(&classIndex, "SealState", sizeof(struct))      // classIndex = 0,1,2... in call order
NetRegisterRemoteObjectCallback(classIndex, create, update, postupdate, destroy)
NetCreateObject(&objIndex, ownership, lifespan, ..., data, "SealObject", classIndex)
```

The field data on the wire is the raw struct bytes at each field's offset. Limits: 16 structures, 64 fields each,
under 475 bytes of fields per structure, 4,096 objects. The schedule argument is the game's per-field send rate and
change threshold (4.4).

## 4. SOCOM II's match schema (Zipper game layer; expected to resemble FTB2)

### 4.1 Object classes, in registration order (`func_002B8660`)

| Class | Structure | Object name | Size | What it is |
|---|---|---|---|---|
| 0 | SealState | SealObject | 0x90 | one per soldier: the player-state stream |
| 1 | PersonaState | PersonaObject | 0x4C (0x44 sent) | one per client: name, clan, team, lobby state |
| 2 | BlatherState | BlatherObject | 460 | one per client: 5 SOP lines + 5 taunts, 46 chars each |
| 3 | GrenadeState | KProjectileObject | 0x24 | per thrown grenade |
| 4 | GameState | GameObject | 92 | one, from the session master |
| 5 | BombState | BombObject | 0x11 | demolition bomb |
| 6 | PlatformState | TurretObject | | emplaced guns |

### 4.2 SealState fields (`zNetRegisterSeal`, field index = call order)

| Field | Off | Size | Meaning (sender `UpdateLocalSeal` 0x2BD640, receiver `IncrementalUpdateRemoteSeal` 0x2BE150) |
|---|---|---|---|
| 0, 1, 2 | 0x00, 0x04, 0x08 | f32 | position x, y, z |
| 3 | 0x64 | u16 | heading: `(short)(10430.06 * atan2(dir.x, dir.z))` (65536 = 2π) |
| 4-9 | 0x68-0x72 | s16 ×6 | body shorts (posture and animation state, copied to body +0x59E, +0x598, +0x5C8, +0x556, +0x550, +0x580) |
| 10, 11, 12 | 0x7A, 0x7B, 0x7C | s8 | movement control axes 0, 2, 1: value × 127, in -1..1 |
| 13 | 0x7E | u8 | weapon state |
| 14 | 0x7F | u8 | desired state |
| 15 | 0x80 | u8 | desired stance |
| 16 | 0x81 | u8 | controller flag |
| 17-22 | 0x82-0x87 | u8 ×6 | six body-part values as fractions of full (×255, rounded up). These are most likely the limb health pairs reCOM names |
| 23 | 0x88 | u8 | net life (1 = alive) |
| 24 | 0x76 | u16 | last killer id |
| 25 | 0x89 | u8 | death kind (0..255) |
| 26 | 0x8A | u8 | fire mode |
| 27 | 0x66 | u16 | current item (255 = none) |
| 28 | 0x74 | u16 | unit id (team number + 32; 17 = hostages) |
| 29 | 0x0C | u32 | entity flags / team mask |
| 30 | 0x10 | u32 | controller word; **bit 30 = dead** (the receiver zeroes health when it sees it) |
| 31 | 0x7D | s8 | vertical aim × 128 |
| 32 | 0x8B | u8 | kill count |
| 33 | 0x78 | u16 | custom character type index (0 = the persona's own soldier) |
| 34 | 0x14 | char[32] | character name (the base name of the character type) |
| 35, 36 | 0x34 | u8[48] | packed weapons: the loadout (registered twice) |
| (none) | 0x8C | ptr | local body pointer, never sent |

A remote soldier is created with `CreateRemoteSeal(owner, object, personaName, chartype, charName@0x14,
flags@0x0C, weapons@0x34)`. Name, customization and loadout therefore all come from this object plus the client's
PersonaState name.

### 4.3 App messages (registration order; ids follow this order plus any earlier ones)

Registered by `func_002B8660`. On a LAN game, `func_0030CB90` also registers two LAN game-info types.

| Order | Name | Bytes | Layout |
|---|---|---|---|
| 1 | Hit | 8 | u16 shooter object, u16 victim object, u8 c (weapon/kind), u8 damage (0-255), u8 g (=20×second value), u8 bits 0-3 body part, bit 4 flag |
| 2 | Anim | 8 | i32, u16, u16 |
| 3 | Push Blend | 8 | u16 object, u16 anim, u16 time, u8 slot, u8 on |
| 4 | Action Anim | 10 | u16, u16, u16, pad2, u16 |
| 5 | Action Points | 4 | u16, u16 |
| 6 | AI Orders | 5 | u16 object, pad2, u8 order |
| 7 | E3 Index | 5 | i32, u8: the master's slot assignment or refusal (index 4, reason 5) |
| 8 | Reject | 4 | i32 |
| 9 | Message | 6 | u16, pad2, u16 (radio messages) |
| 10 | Chat | 5+ | u16, u16, u8, then text |
| 11 | Wep PU | 22 | i32 ×5, u16 (weapon pickup) |
| 12 | Wep Ammo PU | 49 | i32, u16[8], u16[8], i32 ×3, u8 |
| 13 | PU May I | 23 | i32, u16[8], u16, u8 |
| 14 | PU OK | 8 | i32, u16, u8, u8 |
| 15 | ClimbAsk | 6 | u16 ×3 |
| 16 | ClimbOK | 4 | u16 ×2 |
| 17 | Names | 6+ | u16, u8 ×4, then names |
| 18 | Voter | 3 | u16, u8 |
| 19 | Spec Vote | 3 | u16, u8 |
| 20 | Team Switch | 4 | i32 |
| 21 | All Switch | 4 | i32 |
| 22 | Bomb | 15 | f32 x, y, z, u16 who, u8 state |
| 23 | Alert | 12 | i32 ×3 |
| 24 | Game Signal | 20 | char[8] map database, i32 arg @8, u8 a, u8 side @0xD (1 terrorists, 2 SEALs, 3 spectator, 4 refused), u8 c, u8 game type @0xF, u8 flag @0x10 |

Damage model (from `SendHitMessage` / `HitPacketHandler`): **the shooter's client decides the hit and broadcasts
Hit. Each receiver applies the damage only if the victim is its own soldier, and only while the major game state is
3 (in play).** For bots this means:

- When a bot shoots the human, it sends Hit, and the human's game applies the damage.
- When the human shoots a bot, the bot receives Hit, lowers its own health, and reports the death through
  SealState fields 23, 24, 25 and 30 (bit 30) and the killer's kill count.

### 4.4 Send rates (broadcast schedules, `fts_remote.cpp`)

| Schedule | Online | LAN | Used for |
|---|---|---|---|
| position | 100 ms, change > 2.0 (custom compare: > 4.0, or any change while the stick axes 10 and 12 read 0) | 200 ms | fields 0-2 |
| rotation | 50 ms, > 0.05 | 100 ms | turrets |
| flags | 100 ms, any change | 200 ms | heading, stick axes, states |
| flags (bit 64) | 100 ms | 200 ms | limbs, team, unit, char data |
| "flash" | 0 ms (immediate), any change | 50 ms | life, kills, killer, loadout, persona |
| grenade pos / vel | 50 ms (> 5.0 / > 0.1) | 100 ms | grenades |

A local game uses the LAN rates. FTB2 ad hoc likely does the same.

### 4.5 PersonaState fields

0 team mask u32 @0x00, 1 account id @0x04, 2 lobby word @0x08, 3 blather object u16 @0x0C, 4 name char[32] @0x0E,
5 clan char[16] @0x2E, 6 slot s8 @0x3E, 7 u8 @0x3F, 8 major game state @0x40, 9 minor state @0x41, 10 rank level
@0x42, 11 s8 @0x43. The default name when none is set is `Player<n>`, cut at 30 characters; the clan tag is cut at
15.

Team masks conflict between sources. The decomp names `0x80000100` SEALs and `0x40000001` terrorists.
Socom2StreamData reads them the other way round. `0x10000` is spectator in both. Settle it in a capture.

### 4.6 GameState, grenade, bomb

- GameState (92 bytes): u8[5] @0 (map code), i32 @8, u32 clock seconds @0xC, i32 @0x10, u16 version @0x14 (71/2071),
  u16 @0x16, flag word @0x18, six u8 @0x1C-0x21, u8[32] @0x22, u8[24] @0x42. The flag word's bits: 0 one game flag,
  1-2 start flag, 3-6 major game state, 7 one flag, 8-10 game type, 13 friendly fire, 14 locked game, 15-16 two
  valves, 17-20 and 21-24 the two teams' counters, 25-27 equipment limit, 28 sides swapped.
- Major game state values (reCOM): 0 unknown, 1 menus, 2 loading, 3 in play, 4 round over, 5 new round, 6 game over,
  7 play, 8 game lobby, 9 ghost.
- Grenade: vec3 pos, vec3 vel, s16 thrower object, u8 state. Bomb: vec3 pos, u16 holder, u16 defuser, u8 state.

### 4.7 LAN game announcement (candidate for FTB2's ad hoc game listing)

`LanGameInfo`, 400 bytes: char name[21], i32 @0x18, i32 @0x1C, s16 ×3 @0x20, i32[8] @0x28, i32 @0x48, char
desc[64] @0x4C, char text[256] @0x8C, u8 @0x18C. It is answered to an 8-byte request (two i32). This is SOCOM II's
own LAN game listing and the closest analogue to how an FTB2 ad hoc host advertises a game.

### 4.8 Join sequence (SOCOM II)

1. Each client creates its PersonaObject (`CreateLocalPersona`) and BlatherObject.
2. The session master checks the client's pending slot and team. If it is not acceptable, the master sends E3 Index
   (4, 5) and the client is refused.
3. The master's Game Signal carries the map database, game type and side.
4. On load, each client creates its SealObject (`CreateLocalSeal`). A remote seal that arrives before the mission is
   ready is queued until it is.
5. In play, SealState updates stream at the schedule rates. Hits and deaths follow 4.3.

The session master is the host. If the human hosts, the bots join as clients and the human's game assigns their
sides. If a bot hosts, the bot code must do the master's job: send Game Signal, E3 Index and GameState.

## 5. FTB2-specific memory facts (CWCheat database, UCUS-98645)

Disassembled from the codes; addresses are PSP runtime addresses (0x08800000 + cheat offset). The database does not
say which game version each code targets, and codes marked "(v1.60)" are for a patched build. Check the instruction
bytes at each address in Clayton's v1.00 before trusting a code.

| Address / offset | Meaning | From code |
|---|---|---|
| `*(u32*)0x08D05858` | local player object pointer | Real Fly, Teleport Knife, Teleport To Nearest Player |
| player +0x18, +0x1C, +0x20 | position x, y, z (f32) | Teleport To Nearest Player copies another player's position here |
| 0x08D32100 / 0x08D32104 / 0x08D32108 | a position triple of another entity (that code's "nearest player") | same |
| player +0x630 | action/animation state word (0x0C jump/fly, 0x17, 0x1C) | Real Fly, Skywalker, Teleport Knife |
| player +0x624, +0x62C, +0x638 | related state words | Skywalker, Teleport Knife |
| `*(u32*)0x08CC88F4` | second player-like pointer (Skywalker uses it the same way) | Skywalker [Press X+L+R] |
| `(s16)0x09A7E1E4` | pad button state the codes test | several |
| 0x08C75240 (str) / 0x08C985C8 | own name strings in two places (32-byte areas) | Imposter codes |
| 0x08A70EF0 area, 0x08A72818, 0x08A78A4C/0x08A78AD0 | health/damage functions (patched to `jr ra` for god mode) | Inf. Health variants |

FTB2's player position sits at +0x18, while SOCOM II's is at +0x1C, so **the PS2 memory offsets do not carry
over**. Only the network schema in section 4 might.

## 6. What to reuse and how

| Use | Source | Licence | How |
|---|---|---|---|
| RT framing, crypto, Medius/DME message models | Horizon + extended fork | MIT | Reuse code freely. Keep the MIT notice in the bundled folder |
| DME ids and wire layouts (sections 3, 4) | socom2-decomp | none | Facts only: re-implement from this doc, copy no code |
| Wireshark dissector for the RT layer | medius-wireshark | MIT | Use as a tool on captures |
| Bot navigation, planner, squad and tactics design; ZDB/ZAR/AIMAPS readers | socom-legacy | GPL-3.0 | Reading and learning from it is free. Copying code is allowed, but the bot code must then be GPL-3.0 if the folder is ever given to anyone. Fine for private use |
| Player offsets | CWCheat db | none | Facts; verify on v1.00 |

## 7. Suggested next steps for the network thread (on the PC)

1. Grep `SOCOMPSP.PRX` for the strings in section 1. If they are found, follow the references in Ghidra to
   NetObjectField/NetRegisterStructure and write down FTB2's field table in the 4.2 format. That table is the bot's
   send/receive schema.
2. Find FTB2's app message registration (strings such as `Hit`, `Game Signal`) to get the app message order and
   therefore the ids.
3. Confirm in the first capture: whether the `0xEFF0CDAB` magic and the 12-byte rt_udp header appear; DME
   0x03/0x04 framing for a SealObject; the ClientUpdate layout (3.5); and the team masks (4.5).
4. Verify the CWCheat player pointer `0x08D05858` on v1.00 with the PPSSPP debugger (instance memory read), then use
   +0x18 to check that decoded SealState positions match the soldier on screen.

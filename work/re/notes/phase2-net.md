# Phase 2: FTB2 network layer (static pass)

Binary: `work\re\SOCOMPSP.PRX` (unencrypted ELF, 6,273,904 bytes, sha256 4C12C29F...1A92D98A).
Module `APP_APPLICATION_NAME`, loaded at 0x08804000 (same as PPSSPP runtime).
Ghidra 12.2 + ghidra-allegrex v21.6, project `work\re\ghidra\FTB2.gpr`, full auto-analysis done.

Sections (runtime addresses): .text 0x08804000 (4,726,848 B), .lib.stub 0x08C869F4,
.rodata 0x08C87410, .data 0x08CACF10, .bss 0x08CE36C0.

Raw data produced here:
- `imports.json` all 33 import libs / 307 functions, NIDs resolved from PPSSPP v1.20.4 HLE tables (0 unknown), stub address, raw `jal` call sites.
- `stubs.tsv` stub address -> name (applied as labels in the Ghidra project).
- `net_calls.tsv` every net/wlan/utility import call site with decompiler-recovered arguments.
- `calltree-pdp.txt` caller chains for the PDP and socket wrappers.
- `decomp\*.c` decompiled C for every net-related function.
- `strings_all.tsv` / `strings_keyword.tsv` every defined string with the functions that reference it.

## 1. Middleware: SCE-RT (Medius / DME), not sceNetAdhocMatching

- `SVO_client_version: 2.11.0768 - 00001454 Wed Sep 27 14:49:16 2006` (0x08C89778)
- `rt_comm ReleaseVersion 2.11.200608181200` (0x08C9F57C), `rt_socket ...` (0x08C9F704), `rt_crypt ...` (0x08C9F99C)
- `medius client version: 2.11.17` (0x08C9FBC0), Medius error strings 0x08C9FC18..0x08CA0184
- `DMEInit` 0x08C91684, `MediusInit` 0x08C9168C, `dmeGameID` 0x08C89FB0 / 0x08C8B45C, `scertGameID` 0x08C89528
- `UDP Interface not enabled!` 0x08C9F428

The game's networking runs through SCE-RT's own transport abstraction. Ad hoc and infrastructure play are two
backends behind one function-pointer table:
- ad hoc (PDP) backend vtable built in `FUN_08b83e78`: create `FUN_08b84194`, send `FUN_08b842bc` / `FUN_08b8438c`, recv `FUN_08b8446c`, stat `FUN_08b8459c`
- inet (UDP/TCP sockets) backend vtable built in `FUN_08b84718` -> `FUN_08b84aac`
- both registered from `FUN_088e7a84` (via `FUN_08b83e58` and `FUN_08b846f8`)

**sceNetAdhocMatching is imported but only Init/Term are called** (`sceNetAdhocMatchingInit(0x20000)` at 0x08ADD7F4, in the
PtpFtp path, only when DAT_08d54aec==1). No MatchingCreate/Start/SetHelloOpt/SendData. So there is no matching hello/opt
data in FTB2: discovery and join go through adhocctl + DME packets over PDP.

## 2. Imported ad hoc functions (all)

sceNetAdhoc (15): PtpClose, PtpSend, PdpCreate, PdpDelete, PtpOpen, PtpRecv, PtpFlush, PtpAccept, Term, PdpSend,
GetPdpStat, PdpRecv, PtpListen, Init, PtpConnect.
sceNetAdhocctl (9): Connect, AddHandler, Disconnect, DelHandler, GetNameByAddr, Term, GetParameter, GetPeerList, Init.
sceNetAdhocMatching (2): Init, Term.
Also sceNet (Init/Term/GetLocalEtherAddr/EtherNtostr/EtherStrton), sceWlanDrv (GetEtherAddr/GetSwitchState),
sceNetApctl/Inet/Resolver (infrastructure mode), sceUtilityGameSharing*, sceUtilityNetconf*.

Not called directly anywhere (no jal and no xref): PtpOpen, PtpConnect, GetNameByAddr, GetPeerList.

## 3. Call sites

### Gameplay session (SCE-RT ad hoc backend)
| API | call site | in function | args |
|---|---|---|---|
| sceNetInit | 0x089C91C4 | FUN_089c9178 | (0x80000, 0x13, 0x1000, 0x13, 0x1000) |
| sceNetAdhocInit | 0x089C91E4 | FUN_089c9178 | () |
| sceNetAdhocctlInit | 0x089C9238 | FUN_089c9178 | (stack 0x8000, prio 0x14, product {type 0, "UCUS98645"}) |
| sceNetAdhocctlAddHandler | 0x089C9270 | FUN_089c9178 | (handler 0x089C90E0, 0) |
| sceNetAdhocctlConnect | 0x089C92B0 | FUN_089c9178 | group name **"SOCOMPSP"** (8 bytes, no NUL) |
| sceNetGetLocalEtherAddr | 0x089C92D4 | FUN_089c9178 | -> string copy at 0x08CC3D71 |
| sceNetAdhocPdpCreate | 0x08B8421C | FUN_08b84194 | (mac = local or 0x08CFCF54, **port = caller-supplied (0 = let stack pick, then read back via GetPdpStat)**, bufsize 0xFFF3, 0) |
| sceNetAdhocPdpSend | 0x08B84350 | FUN_08b842bc | (id, dstmac, dport, data, len, timeout 0, flag 1 = nonblocking) |
| sceNetAdhocPdpRecv | 0x08B844C0 | FUN_08b8446c | (id, srcmac, &port, buf, &len, 0, flag 1 = nonblocking) |
| sceNetAdhocGetPdpStat | 0x08B845CC | FUN_08b8459c | (&size, 0x08CFCEFC) |
| sceNetAdhocPdpDelete | 0x08B842A8 | (unanalysed code) | |
| teardown | 0x089C9434 | FUN_089c9434 | Disconnect / DelHandler / Term / AdhocTerm |

Entry chain: `FUN_08949988` -> `FUN_089c9bd0` -> `FUN_089c9178`. `FUN_089c9bd0` also references "UNKNOWN NICKNAME" (0x08C96BA0).

### PtpFtp / Game Sharing (data transfer, not gameplay)
Separate Sony "PSPNET_PtpFtp" helper (semaphore "PSPNET_PtpFtp_main_sema"), cluster 0x08ADC1D4..0x08ADE0xx:
| API | call site | function | args |
|---|---|---|---|
| sceNetAdhocctlInit | 0x08ADC250 | FUN_08adc1d4 | (0x1000, 0x30, param+0x200) |
| sceNetAdhocctlConnect | 0x08ADC29C | FUN_08adc1d4 | empty 8-byte group name |
| sceNetAdhocctlInit | 0x08ADD790 / 0x08ADD7A8 | FUN_08add734 | (0x2000, 0x30, 0x08CC5D58 / 0x08CC5D68) |
| sceNetAdhocMatchingInit | 0x08ADD7F4 | FUN_08add734 | (0x20000) |
| sceNetAdhocPdpCreate | 0x08ADD284 | FUN_08add25c | (local mac 0x08CF2A84, **port 0x309 = 777**, bufsize 0x400, 0) |
| sceNetAdhocPtpListen | 0x08ADC6F8 | FUN_08adc6a4 | (local mac, **port 1**, bufsize 0x5A40, rexmt 200000 us, rexmt_cnt 50, backlog 1, 0) |
| sceNetAdhocPtpAccept | 0x08ADC730 | FUN_08adc6a4 | |
| sceNetAdhocPtpSend | 0x08ADCC14, 0x08ADCC74, 0x08ADCCD0, 0x08ADCDA8, 0x08ADCF3C, 0x08ADD004 | FUN_08adcacc | |
| sceNetAdhocPtpRecv | 0x08ADC988 | FUN_08adc940 | |
| sceNetAdhocPtpFlush / Close | 0x08ADC414, 0x08ADC788 / 0x08ADC798, 0x08ADC7AC | | |
| sceUtilityGameSharingInitStart | 0x08ADDFC0 | FUN_08adde98 | (params 0x08CF2D1C) |

## 4. Strings of interest (address: string, referencing function)

Players, clan, character:
- 0x08C96BA0 "UNKNOWN NICKNAME" (FUN_089c9bd0, net session setup)
- 0x08C95B5C "MEDIUS_LOBBY_NAME" (FUN_089b0348, FUN_089af628)
- 0x08C917C8 "CharacterProfile", 0x08C91394 "ChangeCharacterType", 0x08C92638 "UnlockCustomCharacter" (script binding table FUN_089520b8 / FUN_089506ac)
- 0x08C96F84 "Head_", 0x08C96F8C "Face_", 0x08C96FC0 "TexFace_" (FUN_089d44bc, model part / face texture names)
- 0x08C9DF80..0x08C9DFD4 "Crosstalk_PSP_MP_Character1..4" (FUN_08b61ef8), 0x08C9E654 "Crosstalk_PSP332_PhotoGasMasks"
- 0x08C8E9C8 "CREATE_CHARACTER", 0x08C8E9F0 "CHARACTER_CAMERA", 0x08C8EA04 "CHARACTER_WEAPON", 0x08C8EA18 "CHARACTER_PARAMS" (FUN_088c3b10)
- clan: 0x08C888A4 "clan_icon_%.2d.tif", 0x08C88EAC "+Clan - %s", 0x08C888B8 "MEDIUS_LOBBY_CLAN", clan script calls 0x08C91254..0x08C91DA0

Loadout / weapons:
- 0x08C87498 "equipName", 0x08C875F4 "invalidLoadoutString" (FUN_08809cf4)
- 0x08C9DE24 "CustomLoadout" (FUN_08b5cbf0)
- 0x08C943B4 "weaponselection.swf", 0x08C943C8 "weaponSelection" (FUN_0898be34, FUN_0898c9dc)
- 0x08C88BD4 "Equipment_Modes_var" (FUN_08837ac4)
- 0x08C89888.. "weapon1Hits".."weapon12Kills" (stats, FUN_08849f2c) -> 12 weapon slots in stats

Round / respawn:
- 0x08C88BB4 "Respawn_var" (FUN_08837ac4), 0x08C88FCC "RESPAWN_TIMER", 0x08C88FE8 "RESPAWN_STYLE" (FUN_08841058)
- 0x08C8D78C "RespawnKillLimit", 0x08C8D7A0 "RespawnTimeLimit" (FUN_0889e184), 0x08C94F7C "Respawn In %d"
- 0x08C919C0 "SpawnPointSelection", 0x08C90D88 "FIRE_WEAPON", 0x08C90D94 "WEAPON_DAMAGE_TOGGLE"

Movement tuning (FUN_08a55414): stance, crouch/prone turn factors, min/max aim pitch/yaw, **"cam_net_pos_smooth" (0x08C9AC4C)** = network position smoothing.

## 5. PPSSPP multi-instance (from v1.20.4 source)
- Instance N (shared-memory counter "PPSSPP_ID") gets loopback IP 127.0.0.N (`InitLocalhostIP`, sceNet.cpp).
- Instance 1 uses the configured MAC; instance N>1 uses MAC bytes all = N with byte0 &= 0xFC (`getLocalMac`, proAdhoc.cpp).
- Built-in ad hoc server: TCP 27312. The first instance with EnableAdhocServer binds it; later ones see the port in use and only connect.
- When the server is loopback, each instance binds its metasocket to its own 127.0.0.N.
- Real host ports = game port + PortOffset (10000) for private/loopback peers.
- Instances N>1 have audio silenced automatically.
- WebSocket debugger: listens on RemoteISOPort (0 = random), port saved back into the shared ini, so instances must get
  distinct ports (use `--appendconfig=<file>` per instance). It also calls report.ppsspp.org/match/update every 540 s
  (not a game server; can't be turned off from the ini).

## Open
- Gameplay PDP port: passed in from SCE-RT config, may be 0 (auto). Get it at runtime (capture or debugger breakpoint on 0x08B8421C).
- DME payload layout: needs capture.

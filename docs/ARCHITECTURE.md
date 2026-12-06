# FTB2-Bots Architecture

Created by **Clayton Collins ([@cjtigerboy](https://github.com/cjtigerboy))** — [github.com/cjtigerboy/FTB2-Bots](https://github.com/cjtigerboy/FTB2-Bots).

FTB2-Bots emulates up to 15 PSP network players over PPSSPP's local Ad Hoc protocol so a human player can host a standard *SOCOM: U.S. Navy SEALs Fireteam Bravo 2* (`UCUS-98645`) Ad Hoc Demolition match completely offline.

---

## End-to-End Runtime Flow

```
FTB2 Bots.exe (work/app-shell/, Windows C# WinForms)
  ├── --settings   -> SettingsForm (data/settings.json, controller preset)
  ├── First run    -> SetupForm -> data/app/isotools/isosetup.py (validates & patches private ISO copy)
  ├── LogTrim + Crash Guard (F9 -> data/logs/marks.jsonl)
  └── Launches: data/runtime/pythonw.exe -I -B -m ftb2bots
        │
        ▼
Session Launcher (work/launcher/ftb2bots/)
  ├── Single-instance mutex & Windows Job Object kill-on-close
  ├── Portable & offline guards on ppsspp.ini (127.0.0.1 Ad Hoc & DNS, UPnP off)
  ├── Optional in-place camera/FOV tweaks (plugin/view_tune.py) on private ISO copy
  ├── Starts MockAdhocServer (127.0.0.1:27312) BEFORE PPSSPP starts
  ├── Starts PPSSPPWindows64.exe (with private data/iso/FTB2.iso)
  ├── Starts PluginHost (work/bots/plugin/host.py)
  └── Starts BotManager fleet (work/bots/manager/) + optional fake Join-list lobbies
```

---

## Subsystems

### 1. App Shell (`work/app-shell/`)
- **C# 5 / .NET 4 WinForms** (`shell.cs`, `setup.cs`, `appsettings.cs`, `guard.cs`, `pad.cs`).
- Compiles into `FTB2 Bots.exe` using Windows's built-in `csc.exe` (no external .NET SDK needed).
- Reads `data/app/` directly, handles first-run ISO validation/copying (`isosetup.py`), offers `--settings` (with keyboard + XInput/DirectInput gamepad support), monitors PPSSPP health (`guard.cs`), and maps global `F9` to write position/map bookmarks (`data/logs/marks.jsonl`).

### 2. Launcher (`work/launcher/ftb2bots/`)
- Enforces portable-mode isolation (`installed.txt` removed, writable memstick verified, system `Documents/PPSSPP` never modified).
- Forces PPSSPP offline settings (`proAdhocServer = 127.0.0.1`, `PrimaryDNSServer = 127.0.0.1`, `InfrastructureAutoDNS = False`, `EnableUPnP = False`, `PortOffset = 10000`) and aborts if any guard fails.
- Coordinates startup/shutdown of the Ad Hoc server, PPSSPP, `PluginHost`, and `BotManager`.

### 3. Ad Hoc Transport & FTB2 Wire Protocol (`work/bots/net/`)
- **`adhoc/`**: Pure-Python implementation of PPSSPP v1.20.4's Ad Hoc control server (`127.0.0.1:27312`) and PDP/PTP UDP sockets (`3658` + `PortOffset`). Every bot binds a distinct loopback IP (`127.0.2.x`) and synthetic MAC; all sockets enforce `require_loopback()`.
- **`ftb2proto/`**: Encoder/decoder for FTB2's Ad Hoc framing and Sony DME messages (`FieldUpdate`, `ObjectUpdate`, `AcceptClient`, `DeleteNetObject`, `Hit`, `GameSignal`, `Clock`).
- **`lobbies/`**: Fake Join-list rooms (`127.0.3.x`) answering lobby discovery broadcasts when browsing Join Game, stepping aside once the human hosts.
- **`runner/`**: `HuntBot` (`bot_runner.py` + movement, combat, climb, grenade, revive, and voice modules). Translates DME packets into a `Snapshot`, ticks `BotBrain` at 10–30 Hz, steps across nav/3D floors, and emits `SealState`, `Hit`, and action updates.

### 4. Fleet Manager (`work/bots/manager/`)
- Drives up to 15 `HuntBot` instances in one single-threaded event loop, sharing map/nav/LOS caches (`fastpath.py`).
- Manages team balancing (`roster.py`), staggered 2013-style arrivals (`arrivals.py`), mid-match churn (`churn.py`, `mid_drop.py`), holding one seat open so the human host controls `START`, and offline mock-host benchmarking (`--mock`).

### 5. Bot Brain (`work/bots/brain/`)
- Pure-logic AI isolated behind `interface.py` (`Snapshot` -> `Intent`, `MapQuery`).
- Features 10 personas (`personas.py`), skill scaling (`difficulty.py`), 2013-era names/clans/regulars/loadouts/appearances, Demolition bomb/objective tactics, feature switches (`switches.py`), and a headless simulator (`python -m brain.sim`).
- Detailed spec: [docs/brain-interface.md](brain-interface.md).

### 6. Navigation & Line of Sight (`work/nav/`)
- **`navmap.py`**: 2D/multi-floor 1 m walkable grids + hand-authored overrides (`links.json`, `slides.json`, `stalls.json`).
- **`nav3d.py`**: 0.5 m 3D walkable heightfields (optionally rasterized via vendored Recast in `work/nav/tools/recast/`).
- **`los/losmesh.py`**: Exact raycasting against extracted `ISLE` collision triangles (`open.json` overrides).
- **`brain_map.py`**: Coordinate adapter between game units (10 units/m, Y-up) and brain metres (Z-up).
- All map data is extracted locally from the user's own `UCUS-98645` ISO via `scripts/extract_game_data.py`.

### 7. Host Memory Plugin (`work/bots/plugin/`)
- Runs alongside PPSSPP at 10 Hz (`host.py`) using `procmem.py` (Windows `ReadProcessMemory`/`WriteProcessMemory` or Linux `/proc/<pid>/mem`, strictly scoped to the bundled PPSSPP process and PSP user RAM) or localhost WebSocket debugger (`dbg.py`).
- Provides colored/animated player name & clan tag (`names.py` via `my-name.txt`), round-start host spawn rotation (`spawns.py`), and position readout (`readout.py`).

### 8. ISO Byte Patchers & Save Tools (`work/iso-patch/`, `work/room-title/`, `work/save/`)
- **`iso-patch/` & `room-title/`**: Pure-Python in-place byte patches on `PSP_GAME/USRDIR/SOCOMPSP.PRX` inside the private ISO copy (`FTB199` strips `"AD HOC: "` from room titles; `FTB245` limits Create Game mode selector to Demolition).
- **`save/`**: Pure-Python PSP Mode-5 save AES-128/CMAC tool (`psp_save.py`, `set_ce.py`) using user-supplied console keys (`work/save/psp_keys.example.json`).

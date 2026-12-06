# FTB2-Bots

**Offline network-player bots for *SOCOM: U.S. Navy SEALs Fireteam Bravo 2* (PSP, `UCUS-98645`) on PPSSPP.**

Created by **Clayton Collins ([@cjtigerboy](https://github.com/cjtigerboy))** — released under the [MIT License](LICENSE).

FTB2-Bots lets you host a standard Ad Hoc multiplayer match in *Fireteam Bravo 2* and play with up to 15 simulated network players that join your lobby, pick realistic 2013-era names, clan tags, appearances, and loadouts, navigate full 3D maps, throw grenades, plant/defuse Demolition bombs, revive teammates, and fight like real lobby players — all completely offline on `127.0.0.1`.

---

## Bring Your Own Game Disc (Legal Notice)

This repository contains **no copyrighted game files, ROMs/ISOs, extracted game assets, decompiled binaries, or console encryption keys**.

To run FTB2-Bots or generate local navigation/table data, you must supply your own legally obtained copy of:
- **SOCOM: U.S. Navy SEALs Fireteam Bravo 2 (USA)** PSP ISO (`UCUS-98645`)
- **PPSSPP v1.20.4** (for playing/packaging; unmodified upstream builds are licensed under GPL-2.0-or-later)

*SOCOM* and *Fireteam Bravo* are trademarks of their respective owners. This project is an independent, non-commercial community preservation and AI project and is not affiliated with or endorsed by Sony Interactive Entertainment or Zipper Interactive.

---

## Features

- **Real Ad Hoc Network Emulation:** Implements PPSSPP v1.20.4's local Ad Hoc control protocol (`127.0.0.1:27312`), PDP/PTP sockets, and FTB2's DME wire protocol in pure Python stdlib.
- **Up to 15 Bots & 2013 Lobby Feel:** Staggered arrivals, persistent lobby regulars, optional fake Join-list rooms, team balancing, mid-match churn, and preset voice/taunt lines.
- **3D Navigation & Collision Line-of-Sight:** 2D multi-floor grids, 3D walkable heightfields (via Recast), and exact collision-triangle raycasts extracted locally from your own ISO.
- **10 Bot Personas & Tactical AI:** Decoupled `BotBrain` (`Snapshot` -> `Intent`) with Demolition bomb play, cover, peeking, flanking, suppressive fire, and configurable feature switches (`work/bots/brain/switches.py`).
- **Host Sidecar Plugin:** Optional localhost-only features (`work/bots/plugin/`) including custom colored/animated player name & clan tag (`my-name.txt`) and round-start spawn rotation.
- **Zero Runtime Pip Dependencies:** The bot engine, launcher, ISO patcher, and save tools run on **Python 3.11+ standard library only**.

---

## Quick Start

### 1. Clone & Extract Data From Your Own ISO

1. Clone the repository:
   ```bash
   git clone https://github.com/cjtigerboy/FTB2-Bots.git
   cd FTB2-Bots
   ```
2. Install the optional extraction dependencies (`numpy` is required for nav mesh extraction):
   ```bash
   pip install -r requirements-dev.txt
   ```
3. Extract map navigation, collision LOS meshes, and game tables locally from your own `UCUS-98645` ISO (opened read-only; generated files stay gitignored):
   ```bash
   python scripts/extract_game_data.py --iso /path/to/SOCOM-FTB2-USA.iso
   ```
   *(Pass `--recast` if `g++` is installed and you want Recast 0.25 m heightfields, or `--skip-nav3d` for a faster 2D+LOS-only extraction.)*

### 2. Run From Source (Cross-Platform)

- **Headless AI Simulator** (no PPSSPP needed):
  ```bash
  PYTHONPATH=work/bots python -m brain.sim --mode DEMOLITION --seals 6 --mercs 6 --seconds 240 --feed
  ```
- **Mock-Host Benchmark** (15 networked bots against a simulated host):
  ```bash
  PYTHONPATH=work/bots python -m manager --mock --bots 15
  ```
- **Join a Local PPSSPP Ad Hoc Host** (`127.0.0.1:27312`, `PortOffset=10000`):
  ```bash
  PYTHONPATH=work/bots python -m manager
  ```

### 3. Build the Standalone Windows App (`FTB2 Bots.exe`)

See [docs/BUILD.md](docs/BUILD.md) for full instructions on building the Windows portable package (`Play FTB2.exe` via `make_package.py`) and the branded Windows shell (`FTB2 Bots.exe` via `make_app.py`), which ships without an ISO and guides new players through selecting their own `UCUS-98645` disc image on first launch.

Open settings anytime via:
```bat
"FTB2 Bots.exe" --settings
```

---

## Running Tests

Core unit tests require **no ISO or game files** and run on Windows, Linux, and macOS:
```bash
python scripts/run_tests.py --core
```

After running `scripts/extract_game_data.py --iso ...`, run the full suite (including nav, 3D/LOS, brain sim, manager, and runner suites):
```bash
python scripts/run_tests.py --all
```

---

## Architecture Overview

| Directory | Purpose | Docs |
|---|---|---|
| `work/app-shell/` | Windows WinForms shell (`FTB2 Bots.exe`), settings UI, first-run ISO setup, crash guard | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| `work/launcher/` | Session launcher, PPSSPP offline guards, `make_package.py`, `make_app.py` | [docs/BUILD.md](docs/BUILD.md) |
| `work/bots/net/` | Ad Hoc transport (`adhoc/`), DME protocol (`ftb2proto/`), fake lobbies, `HuntBot` runner | [docs/net-interface.md](docs/net-interface.md) |
| `work/bots/manager/` | Single-process 15-bot fleet manager, arrivals, roster balancing, mock host | [docs/manager.md](docs/manager.md) |
| `work/bots/brain/` | Pure-logic AI state machine, 10 personas, switches, headless simulator | [docs/brain-interface.md](docs/brain-interface.md) |
| `work/bots/plugin/` | Localhost PPSSPP memory sidecar (colored/animated names, spawn rotation) | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| `work/nav/` | 2D grids (`navmap.py`), 3D walkable spans (`nav3d.py`), LOS mesh (`losmesh.py`) | [docs/nav-interface.md](docs/nav-interface.md) |
| `work/iso-patch/`, `work/room-title/` | In-place `SOCOMPSP.PRX` byte patchers for user-owned ISO copies | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| `work/save/` | Pure-Python PSP Mode-5 save cipher & CE/LI editor (user supplies keys) | [docs/save-format.md](docs/save-format.md) |
| `scripts/` | 1-command ISO data extractor (`extract_game_data.py`) & test runner (`run_tests.py`) | [docs/BUILD.md](docs/BUILD.md) |

---

## Security & Offline Guarantee

- **Strictly Loopback (`127.0.0.1`):** All Ad Hoc sockets, fake lobby rooms, and PPSSPP debugger/INI overrides enforce loopback addresses (`LoopbackOnlyError` rejects non-loopback hosts) and disable UPnP / external DNS.
- **Non-Destructive:** Your original ISO file and your system `Documents/PPSSPP` folder are never modified (at most `controls.ini` is read once on first launch if enabled).
- **Process Memory Disclosure:** When enabled (`plugin_host` / `plugin_writes`), `work/bots/plugin/procmem.py` opens the **bundled** PPSSPP process (`ReadProcessMemory`/`WriteProcessMemory` on Windows, `/proc/<pid>/mem` on Linux) strictly within PSP user RAM (`0x08800000..0x0A000000`) to support colored/animated names and spawn rotation. See [SECURITY.md](SECURITY.md) for details.

---

## Credits & License

- **Author & Lead Developer:** **Clayton Collins ([@cjtigerboy](https://github.com/cjtigerboy))** — bot engine, reverse engineering, DME wire protocol, navigation/LOS pipeline, launcher, Windows shell, and custom `hound.ico` icon.
- See [CREDITS.md](CREDITS.md) for full project & third-party open-source attributions.
- Licensed under the [MIT License](LICENSE).

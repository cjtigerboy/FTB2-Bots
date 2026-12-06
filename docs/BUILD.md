# Build, Setup & Data Extraction Guide

Created by **Clayton Collins ([@cjtigerboy](https://github.com/cjtigerboy))** — [github.com/cjtigerboy/FTB2-Bots](https://github.com/cjtigerboy/FTB2-Bots).

---

## Prerequisites

### Cross-Platform (Linux / macOS / Windows)
- **Python 3.11+** (runtime requires **standard library only**; zero pip dependencies).
- Optional dev/extraction dependencies (`pip install -r requirements-dev.txt`):
  - `numpy` (required to extract nav meshes from your ISO)
  - `pillow`, `websocket-client`, `zstandard`, `capstone` (optional dev/visualization tools)
- **SOCOM: U.S. Navy SEALs Fireteam Bravo 2 (USA)** PSP ISO (`UCUS-98645`, v1.00) — user-supplied.
- Optional `g++` (only if building Recast `rcdump` for `--recast` 3D nav rasterization).

### Windows Standalone Package Extras
- **Windows 10 / 11** with built-in **.NET Framework 4** (`%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe` — included with Windows, no Visual Studio required).
- **Python 3.11** (for `make_package.py` when bundling the embedded Windows Python runtime).
- **PPSSPP v1.20.4** (Windows 64-bit portable build), placed at `work/tools/ppsspp/` (`PPSSPPWindows64.exe`, `assets/`, `LICENSE.TXT`).

---

## Step 1: Extract Game Data From Your Own ISO

Before running bots or full map tests from source, extract the map nav grids, 3D walkable spans, collision LOS meshes, and game tables from your own `UCUS-98645` ISO:

```bash
python scripts/extract_game_data.py --iso /path/to/SOCOM-FTB2-USA.iso
```

Options:
- `--run-dir /path/to/PSP_GAME/USRDIR/RUN`: use an already-unpacked `RUN` directory instead of `--iso`.
- `--recast`: compile `work/nav/tools/recast/rcdump` with `g++` and use Recast for 3D heightfield generation.
- `--skip-nav3d`: skip 3D heightfields for a faster initial extraction.
- `--include-voice`: also generate local `work/sp/data/voice-lines.json` (used only for readable voice-line labels in logs).

Your ISO is opened read-only and never modified. Generated files go to gitignored folders under `work/nav/data/`, `work/nav/data3d/`, `work/nav/los/data/`, `work/sp/data/`, and `work/bots/brain/data/game_catalog.json`.

---

## Step 2: Run Tests

```bash
# Core unit tests (no ISO-extracted data required; runs in CI)
python scripts/run_tests.py --core

# Full suite (requires Step 1 ISO data extraction)
python scripts/run_tests.py --all
```

---

## Step 3: Build the Windows Standalone App (`FTB2 Bots.exe`)

Run from the repository root on Windows (Python 3.11) after completing Step 1 and placing PPSSPP v1.20.4 in `work/tools/ppsspp/`:

1. Build the intermediate portable package (use `--no-iso` for public redistribution without a disc image):
   ```bat
   python work\launcher\tools\make_package.py --no-iso
   ```
   Output: `work\package\ftb2-bots\`.

2. Build the public Windows app shell (`FTB2 Bots.exe`):
   ```bat
   python work\launcher\tools\make_app.py --from work\package\ftb2-bots --edition public
   ```
   Output: `work\package\ftb2-app-public\FTB2 Bots.exe` alongside `data\app\`, `data\runtime\`, `data\ppsspp\`, `licenses\`, and `readme.txt`.

   On first launch, `FTB2 Bots.exe` opens a "Bring Your Own Disc" prompt asking the player for their own `UCUS-98645` `.iso`, validates it, copies it into `data\iso\FTB2.iso`, and patches only that private copy.

3. Open app settings anytime:
   ```bat
   "work\package\ftb2-app-public\FTB2 Bots.exe" --settings
   ```

4. Run the packaged self-test (3 bots vs mock host, no PPSSPP window):
   ```bat
   "work\package\ftb2-app-public\FTB2 Bots.exe" --selftest
   ```

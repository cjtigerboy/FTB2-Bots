# Portable Windows App & Package (`FTB2 Bots.exe`)

Created by **Clayton Collins ([@cjtigerboy](https://github.com/cjtigerboy))** — [github.com/cjtigerboy/FTB2-Bots](https://github.com/cjtigerboy/FTB2-Bots).

One folder, one double-click, using the game's own Ad Hoc menus. See [ARCHITECTURE.md](ARCHITECTURE.md) and [BUILD.md](BUILD.md) for overall architecture and build steps.

## Play

Double-click `FTB2 Bots.exe` (the folder is self-contained and can be copied anywhere writable):

1. On first launch in the public edition (shipped without a disc image), the setup dialog asks for your own *SOCOM: U.S. Navy SEALs Fireteam Bravo 2* ISO (`UCUS-98645`), verifies it, copies it into `data\iso\FTB2.iso`, and patches only that private copy. Your original file is never modified.
2. PPSSPP opens with the game. In the game, go to **AD HOC** and create a game as usual.
3. Bots discover your room, read its map and mode, and trickle in. They leave one seat open in the lobby so the host controls `START`, and the final bot joins once the match begins.
4. Quit PPSSPP to end. The bots leave cleanly, the local Ad Hoc server stops, and no background processes remain.

Open the settings window anytime with `"FTB2 Bots.exe" --settings`, or edit `data\settings.json`:

| Key | Default | Meaning |
|---|---|---|
| `bots` | `null` | Number of bots (`1`–`15`), or `null` to fill the room |
| `free_slots` | `0` | Extra seats to leave open |
| `difficulty` | `0.45` | Middle of the room's skill spread (`0` to `1`) |
| `stagger` | `7.0` | Mean seconds between bot arrivals |
| `fullscreen` | `true` | Launch PPSSPP fullscreen |
| `graphics` | `"best"` | `"best"` (Vulkan, MSAA), `"standard"`, or `"compatibility"` (Direct3D 11) |
| `sound` | `true` | Enable audio |
| `copy_my_controls` | `true` | First start only: copy button mapping from `Documents\PPSSPP` (read-only) unless `pad_preset` is enabled |
| `pad_preset` | `true` | Apply the bundled PSP-style controller layout |
| `keep_logs` | `4` | Session log folders retained under `data\logs\` |
| `bot_log`, `bot_log_mb` | `"notes+raw"`, `10.0` | Per-bot log verbosity and size cap in MB |
| `keep_bot_logs` | `2` | Newest sessions that retain per-bot logs |

## App Layout (`work\package\ftb2-app-public\`)

| Path | Content |
|---|---|
| `FTB2 Bots.exe` | Windows WinForms entry point (`work\app-shell\`): settings UI (`--settings`), first-run ISO setup, crash guard, `F9` mark hotkey, self-test (`--selftest`) |
| `data\app\` | Bot engine, launcher, manager, nav/LOS data, game tables, and `isotools\` |
| `data\runtime\` | Embedded Python 3.11 runtime (stdlib + minimal extension modules, path-pinned via `python311._pth`) |
| `data\ppsspp\` | Unmodified PPSSPP 1.20.4 portable installation (`installed.txt` removed) |
| `data\iso\` | Private patched disc copy (empty in public builds until first-run setup) |
| `data\logs\` | Session logs, `shell.log`, and `marks.jsonl` |
| `licenses\` | MIT `LICENSE.txt`, `CREDITS.md`, `ppsspp-license.txt` (GPL-2.0+), `python-license.txt`, and `notices.txt` |

## Session Guards (`work\launcher\ftb2bots\`)

| Step | Module | Behavior |
|---|---|---|
| Isolation guards | `ppsspp.py`, `session.py` | Verifies portable mode (`installed.txt` absent, writable memstick), valid `UCUS-98645` disc, no conflicting PPSSPP instance, sufficient free RAM, and port `27312` availability |
| Network lock | `ppsspp.py` | Rewrites and verifies `ppsspp.ini` before launch (`proAdhocServer = 127.0.0.1`, `PrimaryDNSServer = 127.0.0.1`, `InfrastructureAutoDNS = False`, `EnableUPnP = False`, `ReportingHost = ""`) |
| Process lifetime | `jobs.py` | Joins a Windows kill-on-close Job Object and single-instance mutex (`Local\FTB2BotsShell`) |
| Local server | `session.py` | Starts `MockAdhocServer` on `127.0.0.1:27312` before PPSSPP launches so PPSSPP never binds external interfaces |
| Fleet & plugin | `session.py` | Runs `PluginHost` and `BotManager` alongside PPSSPP and shuts down cleanly when PPSSPP exits |

## Build & Self-Test Commands

```bat
python scripts\extract_game_data.py --iso path\to\SOCOM-FTB2-USA.iso
python work\launcher\tools\make_package.py --no-iso
python work\launcher\tools\make_app.py --from work\package\ftb2-bots --edition public
"work\package\ftb2-app-public\FTB2 Bots.exe" --selftest
```

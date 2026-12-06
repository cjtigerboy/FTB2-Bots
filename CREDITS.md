# Credits & Attributions

## Project Creator

- **Clayton Collins ([@cjtigerboy](https://github.com/cjtigerboy))**
  - Creator and author of **FTB2-Bots** (`https://github.com/cjtigerboy/FTB2-Bots`)
  - Reverse engineering of *SOCOM: U.S. Navy SEALs Fireteam Bravo 2* (`UCUS-98645`) Ad Hoc / DME match protocol, game tables, and savedata format
  - Pure-Python Ad Hoc transport, `ftb2proto` codec, `HuntBot` runner, `BotManager`, and `BotBrain` AI system
  - Navigation extraction pipeline, 3D walkable heightfield & ISLE line-of-sight mesh engine
  - Windows WinForms shell (`FTB2 Bots.exe`), portable packager, ISO setup & PRX byte patchers, and custom `hound.ico` icon

## Third-Party Open-Source Software & References

FTB2-Bots builds on and interoperates with the following open-source projects:

| Project | Usage in FTB2-Bots | License | Source / Notes |
|---|---|---|---|
| **PPSSPP** (Henrik Rydgard & contributors) | Target PSP emulator & Ad Hoc protocol; included unmodified in packaged Windows builds | GPL-2.0-or-later | https://github.com/hrydgard/ppsspp |
| **Recast Navigation** (Mikko Mononen) | Vendored C++ rasterizer under `work/nav/tools/recast/Recast/` for optional 3D walkable heightfield builds | zlib License | https://github.com/recastnavigation/recastnavigation (`work/nav/tools/recast/Recast/License.txt`) |
| **Python** | Runtime & development language (standard library only at runtime) | PSF License | https://www.python.org/ |
| **Horizon** | Reference for Sony/Medius DME message layout | MIT License | https://github.com/hashsploit/horizon |
| **ghidra-allegrex** | PSP Allegrex MIPS processor module used during offline protocol research | Apache-2.0 | https://github.com/kotcrab/ghidra-allegrex |

## Trademarks & Game Assets

*SOCOM*, *U.S. Navy SEALs*, *Fireteam Bravo 2*, and *PSP* are trademarks of Sony Interactive Entertainment / their respective owners. No copyrighted game binaries, assets, dialogue, or console keys are distributed in this repository.

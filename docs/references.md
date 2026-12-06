# External references

FTB2-Bots is created by **Clayton Collins ([@cjtigerboy](https://github.com/cjtigerboy))** under the MIT License (see `CREDITS.md` and `LICENSE`).

| What | Where | Licence | Use |
|---|---|---|---|
| Horizon server (Medius/DME/SCE-RT) | github.com/Horizon-Private-Server/horizon-server | MIT, (c) 2020 Daniel Gerendasy | Reference only for RT_MSG ids, framing and ciphers. No code copied into our tree; if any is ported, keep the MIT notice with it. |
| PPSSPP v1.20.4 HLE sources | github.com/hrydgard/ppsspp (tag v1.20.4) | GPL-2.0-or-later | NID name tables and ad hoc behaviour notes only. Not copied into our code. |
| ghidra-allegrex | github.com/kotcrab/ghidra-allegrex | Apache-2.0 | Ghidra processor module used during offline research. |
| Recast (recastnavigation) | `work/nav/tools/recast/Recast` (Recast library sources only), github.com/recastnavigation/recastnavigation | zlib, (c) 2009 Mikko Mononen; notice in `work/nav/tools/recast/Recast/License.txt` | Optional offline builder of the 3D walkable layout (`tools/recast/rcdump.cpp`, built by `build.sh`). Runtime reads `work/nav/data3d` directly. |

# Security Policy

## Supported Versions

Security fixes apply to the latest `main` branch of `cjtigerboy/FTB2-Bots`.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.
Instead, report security issues privately via GitHub Security Advisories on
`https://github.com/cjtigerboy/FTB2-Bots/security/advisories/new`.

## Security Design & Transparency

FTB2-Bots is designed for strictly local, offline play:

1. **Loopback-Only Networking (`127.0.0.1`):**
   - `work/bots/net/adhoc/` enforces `require_loopback()` (`127.0.0.0/8`), raising `LoopbackOnlyError` on any non-loopback address.
   - `work/launcher/ftb2bots/ppsspp.py` locks the bundled PPSSPP configuration (`proAdhocServer = 127.0.0.1`, `PrimaryDNSServer = 127.0.0.1`, `InfrastructureAutoDNS = False`, `EnableUPnP = False`, `RemoteDebuggerLocal = True`) and aborts launch if those locks fail.
2. **Process Memory Access (`work/bots/plugin/procmem.py`):**
   - When the optional host plugin is active, `procmem.py` reads/writes memory of **only** the bundled PPSSPP child process (verified by executable path inside the portable package, game ID `UCUS98645`, and PSP user RAM range `0x08800000..0x0A000000`).
   - This is used strictly for local quality-of-life features (colored/animated player name & clan tag, host spawn rotation, position bookmarks) and never touches other running processes.
   - Because `FTB2 Bots.exe` launches a subprocess that calls `OpenProcess` / `WriteProcessMemory` on Windows, some heuristic antivirus scanners may raise false positives; all source code is inspectable in this repository.
3. **Read-Only on User Files:**
   - `work/app-shell/isosetup.py` and `scripts/extract_game_data.py` open user-supplied `.iso` files strictly read-only.
   - The launcher never modifies your system `Documents/PPSSPP` folder.

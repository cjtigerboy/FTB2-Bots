# Contributing to FTB2-Bots

Thank you for your interest in contributing to **FTB2-Bots** (created by **Clayton Collins / [@cjtigerboy](https://github.com/cjtigerboy)**)!

## Strict Legal & Safety Rules

Before opening an issue or Pull Request, please observe these non-negotiable project rules:

1. **No Copyrighted Game Files or Assets:** Never commit PSP `.iso`/`.cso` images, unpacked `PSP_GAME/` files, `.PRX`/`.ELF`/`.ZDB`/`.RDR` binaries, extracted game dialogue, screenshots of proprietary game UI, or Ghidra decompilations of proprietary binaries.
2. **No Encryption Keys or Personal Data:** Never commit Sony PSP console keys, game keys (`work/save/psp_keys.json`), personal emails, local user paths (`C:\Users\...`, `/home/...`), or emulator capture logs.
3. **Offline Loopback Only (`127.0.0.1`):** All networking code must stay strictly bound to loopback addresses (`127.0.0.0/8`) and must never contact external game servers, master servers, or remote hosts.
4. **Never Touch External PPSSPP / Original ISOs:** Tools must operate read-only on user-supplied ISOs and must never write to the user's system `Documents/PPSSPP` folder.

---

## Development Setup

1. **Python 3.11+** (runtime code uses Python standard library only).
2. Install optional development/extraction packages:
   ```bash
   pip install -r requirements-dev.txt
   ```
3. Run the core tests without any ISO data:
   ```bash
   python scripts/run_tests.py --core
   ```
4. If you have your own `UCUS-98645` ISO and want to run the full test suite or live matches:
   ```bash
   python scripts/extract_game_data.py --iso /path/to/SOCOM-FTB2-USA.iso
   python scripts/run_tests.py --all
   ```

---

## Code & Architecture Conventions

- **Runtime Dependencies:** Keep runtime modules (`work/bots/brain`, `work/bots/net`, `work/bots/manager`, `work/bots/plugin`, `work/launcher/ftb2bots`, `work/nav/*.py`) **100% Python standard library only**. Third-party packages (`numpy`, `pillow`, etc.) belong strictly in offline `tools/` scripts.
- **Feature Switches:** Behavioral changes in `work/bots/brain` and `work/bots/net/runner` should generally be gated behind a named boolean switch in `work/bots/brain/switches.py` (`DEFAULTS`). Note that `switches.on()` defaults to `True` for unknown names, and `test_switch_audit.py` verifies every literal switch call exists in `DEFAULTS`.
- **Clean Syntax:** Ensure zero `SyntaxWarning` issues on Python 3.11+ (`python -W error::SyntaxWarning -m compileall -q work scripts`).
- **Tests:** Add unit tests alongside your changes (`unittest` standard library) and ensure `python scripts/run_tests.py --core` (and `--all` if you have extracted ISO data) passes before submitting a PR.

---

## Submitting a Pull Request

1. Fork the repository and create a feature branch from `main`.
2. Keep PRs focused on a single feature, bugfix, or documentation improvement.
3. Run the verification checks:
   ```bash
   python -W error::SyntaxWarning -m compileall -q work scripts
   python scripts/run_tests.py --core
   ```
4. Fill out the Pull Request template clearly describing what changed and how it was tested.

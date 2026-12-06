"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.
https://github.com/cjtigerboy/FTB2-Bots

Cross-platform unit test runner.

Usage:
    python scripts/run_tests.py          # auto-detect ISO-extracted data; run core (or all if present)
    python scripts/run_tests.py --core   # run only tests that do not require ISO-extracted game data
    python scripts/run_tests.py --all    # run all suites including nav/brain/manager/runner ISO suites
"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORK = REPO / "work"

CORE_DISCOVERY_SUITES = [
    ("app-shell", ["-m", "unittest", "discover", "-s", "work/app-shell/tests", "-t", "work/app-shell/tests"], {}),
    ("iso-patch", ["-m", "unittest", "discover", "-s", "work/iso-patch/tests", "-t", "work/iso-patch/tests"], {}),
    ("launcher", ["-m", "unittest", "discover", "-s", "work/launcher/tests", "-t", "work/launcher"], {}),
    ("plugin", ["-m", "unittest", "discover", "-s", "work/bots/plugin/tests", "-t", "work/bots"], {}),
    ("net-adhoc", ["-m", "unittest", "discover", "-s", "work/bots/net/tests", "-t", "work/bots/net/tests"], {"PYTHONPATH": str(WORK / "bots" / "net")}),
    ("net-ftb2proto", ["-m", "unittest", "discover", "-s", "work/bots/net/ftb2proto/tests", "-t", "work/bots/net"], {}),
]

CORE_BRAIN_TESTS = [
    "work/bots/brain/tests/test_ammo_aware.py",
    "work/bots/brain/tests/test_brain_modules.py",
    "work/bots/brain/tests/test_calm_replans.py",
    "work/bots/brain/tests/test_carrier.py",
    "work/bots/brain/tests/test_carrier_keeps.py",
    "work/bots/brain/tests/test_commitment.py",
    "work/bots/brain/tests/test_cover_kit.py",
    "work/bots/brain/tests/test_dark_sight.py",
    "work/bots/brain/tests/test_door_hold.py",
    "work/bots/brain/tests/test_footsteps.py",
    "work/bots/brain/tests/test_grab_notes.py",
    "work/bots/brain/tests/test_grass_hide.py",
    "work/bots/brain/tests/test_habits.py",
    "work/bots/brain/tests/test_light_lookups.py",
    "work/bots/brain/tests/test_line_steer.py",
    "work/bots/brain/tests/test_name_colors.py",
    "work/bots/brain/tests/test_one_target.py",
    "work/bots/brain/tests/test_pace.py",
    "work/bots/brain/tests/test_plan_ahead.py",
    "work/bots/brain/tests/test_player_lanes.py",
    "work/bots/brain/tests/test_skill_buff.py",
    "work/bots/brain/tests/test_sound_turn.py",
    "work/bots/brain/tests/test_spawn_rush.py",
    "work/bots/brain/tests/test_steady_nav.py",
    "work/bots/brain/tests/test_switch_audit.py",
    "work/bots/brain/tests/test_switch_names.py",
    "work/bots/brain/tests/test_tuned_learned.py",
]

CORE_MANAGER_TESTS = [
    "work/bots/manager/tests/test_churn.py",
    "work/bots/manager/tests/test_human_note.py",
    "work/bots/manager/tests/test_mid_drop.py",
    "work/bots/manager/tests/test_stay_after_loss.py",
]


def iso_data_present() -> bool:
    return (
        (WORK / "nav" / "data" / "index.json").is_file()
        and (WORK / "bots" / "brain" / "data" / "game_catalog.json").is_file()
        and (WORK / "sp" / "data" / "weapons.json").is_file()
    )


def run_step(name: str, args: list, extra_env: dict) -> bool:
    env = os.environ.copy()
    env.update(extra_env)
    print(f"==> [{name}] python {' '.join(args)}", flush=True)
    t0 = time.time()
    res = subprocess.run([sys.executable, "-B", *args], cwd=str(REPO), env=env)
    elapsed = time.time() - t0
    status = "PASS" if res.returncode == 0 else f"FAIL (exit {res.returncode})"
    print(f"    {status} in {elapsed:.2f}s\n", flush=True)
    return res.returncode == 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run FTB2-Bots unit tests.")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--core", action="store_true", help="Run only non-ISO core unit tests (CI default)")
    mode.add_argument("--all", action="store_true", help="Run all suites including ISO-data tests")
    args = ap.parse_args(argv)

    run_all = args.all or (not args.core and iso_data_present())
    if args.all and not iso_data_present():
        print(
            "ERROR: --all requested, but ISO-extracted game data is missing.\n"
            "Run: python scripts/extract_game_data.py --iso <path-to-UCUS-98645.iso>",
            file=sys.stderr,
        )
        return 2

    ok = True
    for name, cmd, extra_env in CORE_DISCOVERY_SUITES:
        ok = run_step(name, cmd, extra_env) and ok

    ok = run_step("brain-core", ["-m", "unittest", *CORE_BRAIN_TESTS], {"PYTHONPATH": str(WORK / "bots")}) and ok
    ok = run_step("manager-core", ["-m", "unittest", *CORE_MANAGER_TESTS], {"PYTHONPATH": str(WORK / "bots")}) and ok

    if run_all:
        ok = run_step("nav-selftest", ["work/nav/tools/selftest.py"], {}) and ok
        ok = run_step("net-lobbies", ["-m", "unittest", "discover", "-s", "work/bots/net/lobbies/tests", "-t", "work/bots/net"], {}) and ok
        ok = run_step("manager-full", ["-m", "unittest", "discover", "-s", "work/bots/manager/tests", "-t", "work/bots"], {}) and ok
        ok = run_step("brain-full", ["-m", "unittest", "discover", "-s", "work/bots/brain/tests", "-t", "work/bots"], {"PYTHONPATH": str(WORK / "bots")}) and ok
        ok = run_step(
            "net-runner-full",
            ["-m", "unittest", "discover", "-s", "work/bots/net/runner/tests", "-t", "work/bots/net"],
            {"PYTHONPATH": os.pathsep.join([str(WORK / "bots" / "net"), str(WORK / "bots")])},
        ) and ok
    else:
        print("Note: Skipped ISO-dependent nav/brain/manager/runner suites (run scripts/extract_game_data.py first, then --all).")

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.
https://github.com/cjtigerboy/FTB2-Bots

Extract navigation meshes, line-of-sight geometry, and game tables from a user-owned
SOCOM: U.S. Navy SEALs Fireteam Bravo 2 (USA, UCUS-98645) ISO or unpacked RUN folder.

Usage:
    python scripts/extract_game_data.py --iso /path/to/SOCOM-FTB2-USA.iso
    python scripts/extract_game_data.py --run-dir /path/to/PSP_GAME/USRDIR/RUN

The user's ISO is opened read-only and never modified. Generated files are written into
gitignored paths under work/nav/data/, work/nav/data3d/, work/nav/los/data/,
work/sp/data/, and work/bots/brain/data/game_catalog.json.
"""

import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORK = REPO / "work"
SECTOR = 2048
DISC_ID = b"UCUS-98645"


class _Iso9660:
    """Minimal read-only ISO 9660 reader (no external dependencies)."""

    def __init__(self, path: Path):
        self.fh = open(path, "rb")
        pvd = self._read(16 * SECTOR, SECTOR)
        if len(pvd) < SECTOR or pvd[1:6] != b"CD001":
            raise SystemExit(f"Not an ISO 9660 image: {path}")
        self.root = self._record(pvd, 156)

    def close(self):
        self.fh.close()

    def _read(self, off: int, n: int) -> bytes:
        self.fh.seek(off)
        return self.fh.read(n)

    @staticmethod
    def _record(buf: bytes, o: int) -> dict:
        ln = buf[o]
        extent = struct.unpack_from("<I", buf, o + 2)[0]
        size = struct.unpack_from("<I", buf, o + 10)[0]
        flags = buf[o + 25]
        nlen = buf[o + 32]
        name = buf[o + 33:o + 33 + nlen].decode("latin1").split(";")[0]
        return {"len": ln, "extent": extent, "size": size, "dir": bool(flags & 2), "name": name}

    def listdir(self, rec: dict) -> list:
        buf = self._read(rec["extent"] * SECTOR, rec["size"])
        out = []
        o = 0
        while o < len(buf):
            ln = buf[o]
            if ln == 0:
                o = (o // SECTOR + 1) * SECTOR
                continue
            r = self._record(buf, o)
            if r["name"] not in ("\x00", "\x01"):
                out.append(r)
            o += ln
        return out

    def lookup(self, iso_path: str) -> dict:
        rec = self.root
        for part in [p for p in iso_path.replace("\\", "/").split("/") if p]:
            hits = [r for r in self.listdir(rec) if r["name"].upper() == part.upper()]
            if not hits:
                raise FileNotFoundError(iso_path)
            rec = hits[0]
        return rec

    def read_file(self, rec: dict) -> bytes:
        return self._read(rec["extent"] * SECTOR, rec["size"])

    def extract_tree(self, iso_path: str, dst: Path) -> int:
        rec = self.lookup(iso_path)
        if not rec["dir"]:
            raise SystemExit(f"Expected directory in ISO: {iso_path}")
        count = 0

        def walk(cur: dict, target: Path):
            nonlocal count
            target.mkdir(parents=True, exist_ok=True)
            for entry in self.listdir(cur):
                out_path = target / entry["name"]
                if entry["dir"]:
                    walk(entry, out_path)
                else:
                    self.fh.seek(entry["extent"] * SECTOR)
                    remaining = entry["size"]
                    with open(out_path, "wb") as out_f:
                        while remaining > 0:
                            chunk = self.fh.read(min(remaining, 1 << 20))
                            if not chunk:
                                break
                            out_f.write(chunk)
                            remaining -= len(chunk)
                    count += 1

        walk(rec, dst)
        return count


def _run(label: str, cmd: list, cwd: Path = REPO) -> None:
    print(f"==> {label}", flush=True)
    res = subprocess.run([str(c) for c in cmd], cwd=str(cwd))
    if res.returncode != 0:
        raise SystemExit(f"Step failed ({label}) with exit code {res.returncode}")


def _check_dependencies(skip_nav3d: bool, use_recast: bool) -> None:
    try:
        import numpy  # noqa: F401
    except ImportError as exc:
        raise SystemExit(
            "Missing required dev dependency: numpy.\n"
            "Install optional extraction dependencies with: pip install -r requirements-dev.txt"
        ) from exc
    if not skip_nav3d and use_recast:
        recast_dir = WORK / "nav" / "tools" / "recast"
        exe_name = "rcdump.exe" if os.name == "nt" else "rcdump"
        if not (recast_dir / exe_name).exists():
            if os.name == "nt":
                raise SystemExit(
                    f"Missing {recast_dir / exe_name}. Compile rcdump.cpp with Recast or omit --recast."
                )
            _run("Compile Recast rcdump", ["sh", str(recast_dir / "build.sh")], cwd=recast_dir)


def _unpack_run_from_iso(iso_path: Path, dst_root: Path) -> Path:
    if not iso_path.is_file():
        raise SystemExit(f"ISO not found: {iso_path}")
    iso = _Iso9660(iso_path)
    try:
        try:
            umd_rec = iso.lookup("UMD_DATA.BIN")
        except FileNotFoundError as exc:
            raise SystemExit(f"UMD_DATA.BIN missing from ISO: {iso_path}") from exc
        umd = iso.read_file(umd_rec)
        if not umd.startswith(DISC_ID):
            got = umd[:16].decode("latin1", errors="replace").split("|")[0]
            raise SystemExit(f"Expected {DISC_ID.decode()} (USA FTB2), got {got!r}")
        run_dir = dst_root / "PSP_GAME" / "USRDIR" / "RUN"
        print(f"==> Unpacking PSP_GAME/USRDIR/RUN from {iso_path.name} (read-only)...", flush=True)
        n = iso.extract_tree("PSP_GAME/USRDIR/RUN", run_dir)
        print(f"    Extracted {n} files to {run_dir}", flush=True)
        return run_dir
    finally:
        iso.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Extract FTB2-Bots data tables, nav meshes, and LOS meshes from your FTB2 ISO.")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--iso", type=Path, help="Path to SOCOM FTB2 (USA, UCUS-98645) .iso image (read-only)")
    src.add_argument("--run-dir", type=Path, help="Path to already-unpacked PSP_GAME/USRDIR/RUN directory")
    ap.add_argument("--keep-unpacked", type=Path, default=None,
                    help="Optional folder to retain unpacked RUN files when using --iso (default: temporary dir)")
    ap.add_argument("--skip-nav3d", action="store_true", help="Skip 3D heightfield generation (work/nav/data3d)")
    ap.add_argument("--recast", action="store_true", help="Use Recast C++ rasterizer when building 3D nav data")
    ap.add_argument("--include-voice", action="store_true", help="Also extract optional local voice-lines.json for debug logs")
    ap.add_argument("--judge-floors", action="store_true", help="Run route_check judging during build_floors.py (slower)")
    ap.add_argument("--skip-selftest", action="store_true", help="Skip final nav selftest verification")
    args = ap.parse_args(argv)

    t0 = time.time()
    _check_dependencies(args.skip_nav3d, args.recast)

    py = sys.executable
    tmp_dir = None
    try:
        if args.iso is not None:
            if args.keep_unpacked is not None:
                unpack_root = args.keep_unpacked.resolve()
                unpack_root.mkdir(parents=True, exist_ok=True)
            else:
                tmp_dir = tempfile.mkdtemp(prefix="ftb2-extract-")
                unpack_root = Path(tmp_dir)
            run_dir = _unpack_run_from_iso(args.iso.resolve(), unpack_root)
        else:
            run_dir = args.run_dir.resolve()
            if not run_dir.is_dir():
                raise SystemExit(f"RUN directory not found: {run_dir}")

        sp_tools = WORK / "sp" / "tools"
        sp_data = WORK / "sp" / "data"
        nav_tools = WORK / "nav" / "tools"
        los_tools = WORK / "nav" / "los" / "tools"

        _run("Extract game catalog", [py, WORK / "bots" / "brain" / "tools" / "extract_game_data.py", "--run-dir", run_dir])
        _run("Extract weapons table", [py, sp_tools / "weapons.py", run_dir, sp_data / "weapons.json"])
        _run("Extract maps table", [py, sp_tools / "maps.py", run_dir, sp_data / "maps.json"])
        _run("Extract character looks", [py, sp_tools / "looks.py", run_dir, sp_data / "looks.json"])
        _run("Extract character definitions", [py, sp_tools / "chars.py", run_dir, sp_data / "weapons.json", sp_data / "characters.json"])
        _run("Extract animation tables", [py, sp_tools / "anims.py", run_dir, sp_data / "anim-tables.json"])
        _run("Extract AI/MP settings", [py, sp_tools / "settings.py", run_dir, sp_data])
        if args.include_voice:
            _run("Extract local voice line labels", [py, sp_tools / "voice.py", run_dir, sp_data / "voice-lines.json"])

        _run("Build 2D/multi-floor nav grids", [py, nav_tools / "build_nav.py", run_dir, WORK / "nav" / "data"])
        _run("Build ISLE line-of-sight collision meshes", [py, los_tools / "build_los.py", "--run-dir", run_dir])
        _run("Compute tactical map hints", [py, sp_tools / "tactical.py", sp_data / "tactical.json"])

        floor_flags = ["--write", "--judge"] if args.judge_floors else ["--write"]
        _run("Patch nav floor heights", [py, nav_tools / "build_floors.py", *floor_flags])
        _run("Build nav steep-run overrides", [py, nav_tools / "build_runs.py", "--write"])
        _run("Build nav wall-cut overrides", [py, nav_tools / "build_walls.py", "--write"])
        _run("Build nav sealed-room masks", [py, nav_tools / "build_sealed.py", "--write"])
        _run("Build nav tent masks", [py, nav_tools / "build_tents.py", "--write"])
        _run("Build nav spawn-room exits", [py, nav_tools / "build_rooms.py", "--write"])
        _run("Build nav hole fills", [py, nav_tools / "build_fill.py", "--write"])
        _run("Build nav probe overrides", [py, nav_tools / "build_probe.py", "--write"])

        if not args.skip_nav3d:
            cmd3d = [py, nav_tools / "build_nav3d.py", "--write"]
            if args.recast:
                cmd3d.append("--recast")
            _run("Build 3D walkable heightfields", cmd3d)

        if not args.skip_selftest:
            _run("Verify extracted navigation data", [py, nav_tools / "selftest.py"])

        print(f"\nDone in {time.time() - t0:.1f}s. Extracted game data is ready for local play and full tests.")
        return 0
    finally:
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())

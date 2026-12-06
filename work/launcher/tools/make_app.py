"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.
https://github.com/cjtigerboy/FTB2-Bots

Build the Windows app: one exe and a tidy data folder with plain open-source code beside it.

  python work/launcher/tools/make_app.py [--from work/package/ftb2-bots] [--out work/package/ftb2-app-public]
                                         [--edition public|personal] [--no-selftest]

Takes a package built by make_package.py and makes:

  FTB2 Bots.exe      Windows launcher, settings UI (--settings), disc check / setup, crash guard
  data\\app\\          bot code and launcher modules from the package plus data\\app\\isotools\\
  data\\runtime\\      the package's Python runtime (unchanged)
  data\\ppsspp\\       PPSSPP as in the package, unmodified (GPL; licence and source note in licenses\\)
  data\\iso\\          public: empty, the app asks for the player's own ISO on first start and
                     patches a private copy. personal: copies the package's patched disc copy
  licenses\\, readme.txt

Rebuilding over an existing app keeps the player's things in data\\: memory stick, ppsspp.ini,
settings, lobby regulars, switches, logs and the disc copy. Refuses while the app or its game is running.
"""

import argparse
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
REPO = WORK.parent
SHELL = WORK / "app-shell"
EXE = "FTB2 Bots.exe"
ISO_TOOLS = [SHELL / "isosetup.py", WORK / "iso-patch" / "prx_patch.py", WORK / "iso-patch" / "patch_menu_modes.py",
             WORK / "room-title" / "patch_room_title.py"]
KEEP_STATE = ["settings.json", "lobby-regulars.json", "switches.json"]
PPSSPP_VERSION = "1.20.4"
HOME_PATH_RE = re.compile(r"(?:[A-Za-z]:[/\\]Users[/\\][^/\\\s\"']+|/home/[^/\s\"']+|/Users/[^/\s\"']+)")

README = """FTB2 Bots — Created by Clayton Collins (@cjtigerboy)
https://github.com/cjtigerboy/FTB2-Bots

1. Double-click "FTB2 Bots.exe".
2. In the game go to AD HOC and create a game the way you always did.
3. Bots join your room on their own. Quit the game (PPSSPP) to end.
{disc}
Keep "FTB2 Bots.exe" next to its data folder; copy the whole folder to move it.
Settings: run "FTB2 Bots.exe" --settings (or edit data\\settings.json).

Created by Clayton Collins (@cjtigerboy) under the MIT License (see licenses\\LICENSE.txt).
PPSSPP is free software under the GNU GPL v2 or later and is included unmodified; see
licenses\\ for every licence and where to get the source.
SOCOM and Fireteam Bravo are trademarks of their owners; no game files are included{nogame}.
"""
DISC_PERSONAL = ""
DISC_PUBLIC = """
First start: the app asks for your own SOCOM FTB2 ISO (US, UCUS-98645). It checks it, copies it
into data\\iso and patches only that copy. Your file is never changed.
"""

NOTICE = """Third-party software in this app

PPSSPP {ver} (data\\ppsspp)
  PSP emulator by Henrik Rydgard and the PPSSPP team. Free software under the GNU General Public
  License version 2 or later: licenses\\ppsspp-license.txt. Included unmodified, as released.
  Source code for this exact version: https://github.com/hrydgard/ppsspp/tree/v{ver}
  (git tag v{ver}). On request the distributor of this app provides the same source on a disc
  or by download for at least three years from the date this copy was made.

Python 3.11 embedded runtime (data\\runtime)
  Python Software Foundation License: licenses\\python-license.txt.

FTB2-Bots (bot engine, launcher, app shell, and icon)
  Created by Clayton Collins (@cjtigerboy) under the MIT License (licenses\\LICENSE.txt).
  Source repository: https://github.com/cjtigerboy/FTB2-Bots
"""


def say(text):
    print(time.strftime("%H:%M:%S ") + text, flush=True)


def csc():
    base = Path(os.environ.get("WINDIR", "C:\\Windows")) / "Microsoft.NET"
    for fw in ("Framework64", "Framework"):
        exe = base / fw / "v4.0.30319" / "csc.exe"
        if exe.exists():
            return exe
    raise SystemExit("csc.exe (.NET Framework 4) not found")


def compile_cs(sources, out, target, resources=(), icon=None, refs=()):
    cmd = [str(csc()), "/nologo", "/codepage:65001", "/optimize+", "/target:" + target, "/out:" + str(out)]
    cmd += ["/r:" + r for r in refs]
    if icon:
        cmd.append("/win32icon:" + str(icon))
    for path, name in resources:
        cmd.append("/resource:%s,%s" % (path, name))
    cmd += [str(s) for s in sources]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not Path(out).exists():
        raise SystemExit("C# build failed for %s:\n%s%s" % (Path(out).name, r.stdout, r.stderr))


def build_source(meta):
    v = meta["version"]
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    return ("using System.Reflection;\n"
            '[assembly: AssemblyTitle("FTB2 Bots")]\n'
            '[assembly: AssemblyProduct("FTB2 Bots")]\n'
            '[assembly: AssemblyDescription("FTB2 Bots - Offline bot engine for SOCOM Fireteam Bravo 2")]\n'
            '[assembly: AssemblyCompany("Clayton Collins (@cjtigerboy)")]\n'
            '[assembly: AssemblyCopyright("Copyright (c) 2026 Clayton Collins (@cjtigerboy) - MIT License")]\n'
            '[assembly: AssemblyVersion("%s")]\n'
            '[assembly: AssemblyFileVersion("%s")]\n'
            '[assembly: AssemblyInformationalVersion("%s")]\n') % (v, v, esc(meta["label"]))


def install_app_tree(package, dst_app):
    """Copy package app\\ directly to data\\app\\ and compile data\\app\\isotools\\."""
    if dst_app.exists():
        shutil.rmtree(dst_app)
    copy_tree(package / "app", dst_app, skip={"__pycache__"})
    isotools = dst_app / "isotools"
    isotools.mkdir(parents=True, exist_ok=True)
    n = sum(1 for p in dst_app.rglob("*") if p.is_file())
    for src in ISO_TOOLS:
        shutil.copy2(src, isotools / src.name)
        pyc = isotools / (src.stem + ".pyc")
        py_compile.compile(str(src), cfile=str(pyc), dfile="app/isotools/" + src.name, doraise=True, optimize=2,
                           invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
        n += 2
    return n


def running(out):
    """True when the app or its game holds files in out (Windows refuses to rename a running exe)."""
    for f in (out / EXE, out / "data" / "runtime" / "python311.dll", out / "data" / "ppsspp" / "PPSSPPWindows64.exe"):
        if f.exists():
            probe = f.with_name(f.name + ".probe")
            try:
                f.rename(probe)
                probe.rename(f)
            except OSError:
                return True
    return False


def copy_tree(src, dst, skip=()):
    for path in src.rglob("*"):
        rel = path.relative_to(src)
        if rel.parts and rel.parts[0] in skip:
            continue
        target = dst / rel
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


def clean_recent(ini):
    """Empty PPSSPP's recent-games list so the menu doesn't list a prior build's disc copy."""
    if not ini.exists():
        return 0
    lines = ini.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    out, section, dropped = [], "", 0
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s.lower()
        elif section == "[recent]" and s.lower().startswith("filename"):
            dropped += 1
            continue
        out.append(line)
    if dropped:
        ini.write_text("\r\n".join(out) + "\r\n", encoding="utf-8")
    return dropped


PPSSPP_INIS = (Path("memstick") / "PSP" / "SYSTEM" / "ppsspp.ini", Path("ppsspp.ini"))


def clean_ppsspp_inis(ppsspp_dir):
    return sum(clean_recent(ppsspp_dir / rel) for rel in PPSSPP_INIS)


def untouched_template(text):
    """True when a my-name.txt is exactly what the name feature writes by itself on first run."""
    sys.path.insert(0, str(WORK / "bots"))
    try:
        from plugin import names
    except Exception:                                   # noqa: BLE001
        return False
    lines = [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("#")
             and not re.match(r"^(tag|fps|profile)\s*:", l.strip(), re.I)]
    if len(lines) != 1:
        return False
    bare = re.sub(r"\{\*\d\}", "", lines[0])
    return text.replace("\r\n", "\n").strip() == names.template(bare).replace("\r\n", "\n").strip()


def carry_name_file(pkg, app):
    """Carry the player's my-name.txt into the app without overwriting user-edited copies."""
    if not pkg.exists():
        return "none in the package"
    if not app.exists():
        shutil.copy2(pkg, app)
        return "copied from the package"
    a = app.read_text(encoding="utf-8", errors="replace")
    p = pkg.read_text(encoding="utf-8", errors="replace")
    if a == p:
        return "same as the package"
    if untouched_template(a):
        shutil.copy2(app, app.with_name("my-name.txt.auto-old"))
        shutil.copy2(pkg, app)
        return "package version restored (the app's auto-made one kept as my-name.txt.auto-old)"
    return "kept the app's own (edited) version"


def extra_scrub_terms():
    raw = os.environ.get("FTB2_EXTRA_SCRUB_TERMS", "")
    return [t.strip() for t in raw.split(",") if t.strip()]


def scan(out):
    hits = []
    extra = extra_scrub_terms()
    for path in out.rglob("*"):
        rel = path.relative_to(out).parts
        if not path.is_file() or path.suffix.lower() not in (".txt", ".json", ".ini", ".md", "._pth", ".py"):
            continue
        if "memstick" in rel or "logs" in rel or "assets" in rel:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for m in HOME_PATH_RE.findall(text):
            hits.append("%s: %s" % (path.relative_to(out), m))
        for term in extra:
            if term in text:
                hits.append("%s: %s" % (path.relative_to(out), term))
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="src", default=str(WORK / "package" / "ftb2-bots"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--edition", choices=("personal", "public"), default="public")
    ap.add_argument("--no-selftest", action="store_true")
    a = ap.parse_args(argv)
    package = Path(a.src).resolve()
    out = Path(a.out or (WORK / "package" / ("ftb2-app" if a.edition == "personal" else "ftb2-app-public"))).resolve()
    public = a.edition == "public"
    t0 = time.time()
    for need in ("app/build.json", "runtime/pythonw.exe", "ppsspp/PPSSPPWindows64.exe"):
        if not (package / need).exists():
            raise SystemExit("not a built package (missing %s): %s" % (need, package))
    if out.exists() and running(out):
        raise SystemExit("the app in %s is running; quit it first" % out)
    build = json.loads((package / "app" / "build.json").read_text(encoding="utf-8"))
    label = "%s (bots %s)" % (a.edition, build.get("batch") or build.get("bots_from", "?"))
    data = out / "data"
    data.mkdir(parents=True, exist_ok=True)

    # 1. plain app code and isotools under data\app\
    say("app: %d files" % install_app_tree(package, data / "app"))

    # 2. compile FTB2 Bots.exe
    tmp = Path(tempfile.mkdtemp(prefix="ftb2-build-", dir=str(out.parent)))
    try:
        version = "1.%d.%d" % (int(time.strftime("%m%d")), int(time.strftime("%H%M")))
        (tmp / "build.cs").write_text(build_source({"version": version, "label": label}), encoding="utf-8")
        compile_cs([SHELL / "shell.cs", SHELL / "setup.cs", SHELL / "appsettings.cs", SHELL / "guard.cs",
                    SHELL / "pad.cs", tmp / "build.cs"], tmp / EXE, "winexe",
                   resources=[(SHELL / "assets" / "controls-psp.ini", "controls-psp.ini")],
                   icon=SHELL / "assets" / "hound.ico",
                   refs=["System.Drawing.dll", "System.Windows.Forms.dll", "System.Core.dll",
                         "System.Web.Extensions.dll"])
        say("exe: %s, %.0f KB" % (EXE, (tmp / EXE).stat().st_size / 1024))
        shutil.copy2(tmp / EXE, out / EXE)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 3. runtime and PPSSPP (the player's memory stick and ini are kept)
    if (data / "runtime").exists():
        shutil.rmtree(data / "runtime")
    shutil.copytree(package / "runtime", data / "runtime")
    keep_ppsspp = {"memstick", "ppsspp.ini"} if (data / "ppsspp").exists() else set()
    if public:
        keep_ppsspp |= {"memstick", "ppsspp.ini"}
    copy_tree(package / "ppsspp", data / "ppsspp", skip=keep_ppsspp)
    for sub in ("PSP/SYSTEM", "PSP/SAVEDATA"):
        (data / "ppsspp" / "memstick" / sub).mkdir(parents=True, exist_ok=True)
    say("recent games list: %d entries cleared" % clean_ppsspp_inis(data / "ppsspp"))
    marker = data / "ppsspp" / "installed.txt"
    if marker.exists():
        marker.unlink()
    (data / "logs").mkdir(exist_ok=True)
    (data / "iso").mkdir(exist_ok=True)

    # 4. the player's state and disc (personal edition only)
    if not public:
        for name in KEEP_STATE:
            if (package / name).exists() and not (data / name).exists():
                shutil.copy2(package / name, data / name)
        say("name file: %s" % carry_name_file(package / "my-name.txt", data / "my-name.txt"))
        src_iso = package / "iso" / "FTB2.iso"
        dst_iso = data / "iso" / "FTB2.iso"
        if src_iso.exists() and not (dst_iso.exists() and dst_iso.stat().st_size == src_iso.stat().st_size):
            say("disc image: copying %.0f MB" % (src_iso.stat().st_size / 2 ** 20))
            shutil.copy2(src_iso, dst_iso)
    else:
        for f in (data / "iso").glob("*"):
            raise SystemExit("public edition must ship without a disc image, found %s" % f)

    # 5. licences and readme
    lic = out / "licenses"
    lic.mkdir(exist_ok=True)
    if (package / "licenses" / "python-license.txt").exists():
        shutil.copy2(package / "licenses" / "python-license.txt", lic / "python-license.txt")
    if (REPO / "LICENSE").exists():
        shutil.copy2(REPO / "LICENSE", lic / "LICENSE.txt")
    if (REPO / "CREDITS.md").exists():
        shutil.copy2(REPO / "CREDITS.md", lic / "CREDITS.md")
    gpl = data / "ppsspp" / "LICENSE.TXT"
    if not gpl.exists():
        raise SystemExit("PPSSPP licence (LICENSE.TXT) missing from the package; it must ship with PPSSPP")
    shutil.copy2(gpl, lic / "ppsspp-license.txt")
    (lic / "notices.txt").write_text(NOTICE.format(ver=PPSSPP_VERSION).replace("\n", "\r\n"), encoding="utf-8")
    (out / "readme.txt").write_text(README.format(disc=DISC_PUBLIC if public else DISC_PERSONAL,
                                                  nogame="" if public else " in a public copy")
                                    .replace("\n", "\r\n"), encoding="utf-8")
    (data / "app-build.json").write_text(json.dumps({"built": time.strftime("%Y-%m-%d %H:%M:%S"), "edition": a.edition,
                                                     "from": build}, indent=1), encoding="utf-8")

    hits = scan(out) if public else []
    for h in hits:
        say("PERSONAL STRING " + h)
    total = sum(p.stat().st_size for p in out.rglob("*") if p.is_file() and p.suffix.lower() != ".iso")
    say("app %s (%s): %.1f MB without the disc image, built in %.0f s" % (out, a.edition, total / 2 ** 20, time.time() - t0))
    if hits:
        return 1
    if a.no_selftest:
        return 0
    t = time.time()
    r = subprocess.run([str(out / EXE), "--selftest"], cwd=str(out), capture_output=True, text=True, timeout=240)
    log = (data / "logs" / "shell.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()[-4:]
    say("self-test through the exe: code %d (%.0f s); shell.log: %s" % (r.returncode, time.time() - t, " | ".join(log)))
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())

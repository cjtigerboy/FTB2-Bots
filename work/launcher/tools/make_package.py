"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.
https://github.com/cjtigerboy/FTB2-Bots

Build the portable package: one folder, one double-click.

  python work/launcher/tools/make_package.py [--out work/package/ftb2-bots] [--no-iso] [--no-selftest]

What goes in (all relative to the package folder, nothing absolute anywhere):
  Play FTB2.exe, play.bat, readme.txt, settings.json
  app\\       the launcher and the bot code, laid out as in the project tree (app = work),
             precompiled (hash-checked .pyc, source paths stored relative)
  runtime\\   Python 3.11 as an embedded runtime: the interpreter, the standard library as
             one zip of .pyc files, the few extension modules the bots use; no tkinter
  ppsspp\\    PPSSPP exe and assets; an empty memory stick (portable mode: no installed.txt)
  iso\\       a copy of the working copy of the disc image (never the original)
  logs\\, licenses\\

Not in: tests, rig and capture tools, reverse engineering notes, wire logs, the dev venv,
git history, the 32-bit PPSSPP, any existing memory stick content.

After building it scans every text file for absolute paths and personal strings, writes
manifest.json (size and SHA-256 per file), prints the size per folder and runs the package's
own self-test (three bots against a stand-in host, no game) with the packaged runtime.
"""

import argparse
import hashlib
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
REPO = WORK.parent
LAUNCHER = HERE.parent

# project folder -> (package folder under app\, names to leave out)
CODE = [
    (WORK / "bots" / "net", "bots/net", {"rig", "tests", "__pycache__", "logs"}),
    (WORK / "bots" / "brain", "bots/brain", {"tests", "tools", "__pycache__"}),
    (WORK / "bots" / "plugin", "bots/plugin", {"tests", "__pycache__"}),        # FTB355 plugin host
    (WORK / "bots" / "manager", "bots/manager", {"tests", "tools", "logs", "__pycache__", "rig.py", "rig_host.py",
                                                "bench.py", "screens.json", ".gitignore"}),
    (WORK / "nav", "nav", {"tools", "preview", "__pycache__", "tests"}),
    (WORK / "sp" / "data", "sp/data", {"__pycache__"}),
    (LAUNCHER / "ftb2bots", "launcher/ftb2bots", {"__pycache__"}),
]
KEEP_SUFFIX = {".py", ".json"}
KEEP_SOURCE = {"navmap.py", "brain_map.py"}     # the brain looks for these two files by name
# extension modules of the standard library the bots and the launcher import
PYDS = ["_socket.pyd", "select.pyd", "_ctypes.pyd", "libffi-8.dll", "_queue.pyd", "unicodedata.pyd"]
RUNTIME_FILES = ["python.exe", "pythonw.exe", "python311.dll", "python3.dll", "vcruntime140.dll",
                 "vcruntime140_1.dll"]
STDLIB_SKIP = {"test", "tests", "idlelib", "lib2to3", "ensurepip", "venv", "distutils", "turtledemo",
               "pydoc_data", "site-packages", "tkinter", "__pycache__", "msilib", "sqlite3", "curses",
               "dbm", "xmlrpc", "wsgiref", "unittest", "asyncio", "multiprocessing", "concurrent",
               "email", "html", "http", "xml"}
STDLIB_SKIP_FILES = {"turtle.py", "pydoc.py", "doctest.py", "pdb.py", "smtplib.py", "ftplib.py",
                     "imaplib.py", "poplib.py", "nntplib.py", "telnetlib.py", "smtpd.py", "tarfile.py",
                     "mailbox.py", "antigravity.py", "this.py", "cgi.py", "cgitb.py", "webbrowser.py",
                     "ssl.py", "uuid.py"}
HOME_PATH_RE = re.compile(r"(?:[A-Za-z]:[/\\]Users[/\\][^/\\\s\"']+|/home/[^/\s\"']+|/Users/[^/\s\"']+)")

STUB_CS = r'''
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;

static class Play
{
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int MessageBoxW(IntPtr h, string text, string caption, uint type);

    [STAThread]
    static int Main(string[] args)
    {
        string root = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
        string python = Path.Combine(root, "runtime", "pythonw.exe");
        if (!File.Exists(python))
        {
            MessageBoxW(IntPtr.Zero, "The runtime folder is missing. Copy the whole FTB2 Bots folder, not just this file.", "FTB2 Bots", 0x30);
            return 1;
        }
        var info = new ProcessStartInfo(python, "-I -B -m ftb2bots " + string.Join(" ", args));
        info.WorkingDirectory = root;
        info.UseShellExecute = false;
        Process.Start(info);
        return 0;
    }
}
'''

README = """SOCOM Fireteam Bravo 2 with bots

1. Double-click "Play FTB2".
2. In the game go to AD HOC, create a game the way you always did: any map, any mode.
3. Bots join your room on their own. Start the match when you like. Quit PPSSPP to end.

Everything stays in this folder and on this PC. Copy the folder anywhere (it must be writable).
Optional settings are in settings.json: bots (a number, or null to fill the room),
free_slots (seats to keep open), difficulty (0 to 1), fullscreen, graphics ("best", "standard" for the lower resolution of earlier builds, or "compatibility").
"""


def say(text):
    print(text, flush=True)


def export_commit(commit, out):
    """The bot library, brain, nav and data tables exactly as committed at `commit` (git
    archive into a scratch folder next to the package). The manager and the launcher always
    come from the tree on disk."""
    import io
    import tarfile
    scratch = out.parent / ("_src-" + commit)
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    paths = ["work/bots/net", "work/bots/brain", "work/nav", "work/sp/data"]
    if subprocess.run(["git", "cat-file", "-e", "%s:work/bots/plugin" % commit], cwd=str(WORK.parent),
                      capture_output=True).returncode == 0:
        paths.append("work/bots/plugin")                # FTB355: commits before the plugin host have none
    data = subprocess.run(["git", "archive", "--format=tar", commit] + paths,
                          cwd=str(WORK.parent), capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(scratch)
    return scratch / "work"


def copy_code(out, library_root=None):
    count = 0
    for src, rel, skip in CODE:
        if library_root is not None and rel in ("bots/net", "bots/brain", "bots/plugin", "nav", "sp/data"):
            src = library_root / src.relative_to(WORK)
        if not src.is_dir():
            continue
        dst_root = out / "app" / rel
        for path in src.rglob("*"):
            parts = set(path.relative_to(src).parts)
            if parts & skip or not path.is_file() or path.suffix.lower() not in KEEP_SUFFIX:
                continue
            dst = dst_root / path.relative_to(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dst)
            count += 1
    return count


def compile_tree(folder, shown_root):
    """Ship compiled code only: every .py becomes a .pyc beside it (docstrings and comments
    stripped, hash-checked, the path stored in the code objects relative) and the .py is removed."""
    n = 0
    for py in list(folder.rglob("*.py")):
        if py.name in KEEP_SOURCE:
            continue
        shown = "app/" + py.relative_to(shown_root).as_posix()
        py_compile.compile(str(py), cfile=str(py.with_suffix(".pyc")), dfile=shown, doraise=True, optimize=2,
                           invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
        py.unlink()
        n += 1
    return n


def build_runtime(out):
    base = Path(sys.base_prefix)
    rt = out / "runtime"
    rt.mkdir(parents=True, exist_ok=True)
    for name in RUNTIME_FILES:
        shutil.copy2(base / name, rt / name)
    for name in PYDS:
        shutil.copy2(base / "DLLs" / name, rt / name)
    lib = base / "Lib"
    tmp = out / "_stdlib_tmp"
    with zipfile.ZipFile(rt / "python311.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for py in lib.rglob("*.py"):
            rel = py.relative_to(lib)
            if set(rel.parts) & STDLIB_SKIP or rel.name in STDLIB_SKIP_FILES:
                continue
            cfile = tmp / rel.with_suffix(".pyc")
            cfile.parent.mkdir(parents=True, exist_ok=True)
            try:
                py_compile.compile(str(py), cfile=str(cfile), dfile="lib/" + rel.as_posix(), doraise=True,
                                   invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
            except py_compile.PyCompileError:
                continue
            z.write(cfile, rel.with_suffix(".pyc").as_posix())
    shutil.rmtree(tmp, ignore_errors=True)
    # search path pinned to the folder: the zip, the runtime folder, the launcher; nothing else
    (rt / "python311._pth").write_text("python311.zip\n.\n..\\app\\launcher\n", encoding="ascii")
    shutil.copy2(base / "LICENSE.txt", out / "licenses" / "python-license.txt")


def build_stub(out):
    csc = Path(os.environ.get("WINDIR", "C:\\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    src = out / "_play.cs"
    src.write_text(STUB_CS, encoding="utf-8")
    exe = out / "Play FTB2.exe"
    r = subprocess.run([str(csc), "/nologo", "/target:winexe", "/optimize+", "/out:" + str(exe), str(src)],
                       capture_output=True, text=True)
    src.unlink()
    if r.returncode != 0 or not exe.exists():
        raise SystemExit("stub build failed: " + r.stdout + r.stderr)
    (out / "play.bat").write_text('@echo off\r\ncd /d "%~dp0"\r\nstart "" "runtime\\pythonw.exe" -I -B -m ftb2bots %*\r\n',
                                  encoding="ascii")


def copy_ppsspp(out):
    src = WORK / "tools" / "ppsspp"
    dst = out / "ppsspp"
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src / "PPSSPPWindows64.exe", dst / "PPSSPPWindows64.exe")
    shutil.copytree(src / "assets", dst / "assets", dirs_exist_ok=True)
    for name in ("LICENSE.TXT", "README.md"):
        if (src / name).exists():
            shutil.copy2(src / name, dst / name)
    (dst / "memstick" / "PSP" / "SYSTEM").mkdir(parents=True, exist_ok=True)
    (dst / "memstick" / "PSP" / "SAVEDATA").mkdir(parents=True, exist_ok=True)
    marker = dst / "installed.txt"
    if marker.exists():
        marker.unlink()


def copy_iso(out):
    src = WORK / "iso" / "FTB2.iso"          # already a working copy; the original is never read here
    dst = out / "iso" / "FTB2.iso"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size == src.stat().st_size:
        return False
    shutil.copy2(src, dst)
    return True


def extra_scrub_terms():
    raw = os.environ.get("FTB2_EXTRA_SCRUB_TERMS", "")
    return [t.strip() for t in raw.split(",") if t.strip()]


def scan(out):
    """Absolute home paths or configured terms in any text/compiled file fail the build."""
    hits = []
    extra = extra_scrub_terms()
    for path in out.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in (".py", ".json", ".txt", ".bat", ".ini", ".md", "._pth"):
            continue
        rel = path.relative_to(out).parts
        if rel[:1] == ("ppsspp",) and ("assets" in rel or "memstick" in rel):
            continue                              # PPSSPP's own files, and the player's memory stick
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in HOME_PATH_RE.findall(text):
            hits.append("%s: %s" % (path.relative_to(out), m))
        for needle in extra:
            if needle in text:
                hits.append("%s: %s" % (path.relative_to(out), needle))
    for path in (out / "app").rglob("*.pyc"):         # compiled code: string constants only
        data = path.read_bytes()
        for m in HOME_PATH_RE.findall(data.decode("utf-8", errors="ignore")):
            hits.append("%s: %s" % (path.relative_to(out), m))
        for needle in extra:
            if needle.encode("utf-8") in data:
                hits.append("%s: %s" % (path.relative_to(out), needle))
    return hits


def sizes(out):
    rows = {}
    for path in out.rglob("*"):
        if path.is_file():
            top = path.relative_to(out).parts[0]
            rows[top] = rows.get(top, 0) + path.stat().st_size
    return rows


def manifest(out):
    data = {}
    for path in sorted(out.rglob("*")):
        if path.is_file() and path.name != "manifest.json" and path.suffix.lower() not in (".iso", ".cso"):
            data[path.relative_to(out).as_posix()] = [path.stat().st_size,
                                                      hashlib.sha256(path.read_bytes()).hexdigest()]
    (out / "manifest.json").write_text(json.dumps(data, indent=0), encoding="utf-8")
    return len(data)


def rollback(out):
    """Swap app\\ and app-previous\\: the build before the last patch is live again (and the
    patched one becomes app-previous, so rolling back twice returns to it)."""
    app, previous, tmp = out / "app", out / "app-previous", out / "app-swap"
    if not previous.exists():
        raise SystemExit("no app-previous in %s" % out)
    app.rename(tmp)
    previous.rename(app)
    tmp.rename(previous)
    say("rolled back: now live %s" % (app / "build.json").read_text(encoding="utf-8").replace("\n", " "))
    return 0


def patch_code(out, a):
    """Build app\\ fresh in a staging folder and swap it in. Nothing else in the package changes."""
    if not (out / "runtime" / "python.exe").exists():
        raise SystemExit("no package at %s to patch" % out)
    stage = out.parent / "_stage"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    library = export_commit(a.bots_from, stage) if a.bots_from else None
    say("code: %d files (bots from %s)" % (copy_code(stage, library), a.bots_from or "the working tree"))
    if library is not None:
        shutil.rmtree(library.parent, ignore_errors=True)
    say("compiled: %d modules" % compile_tree(stage / "app", stage / "app"))
    (stage / "app" / "build.json").write_text(json.dumps({
        "built": time.strftime("%Y-%m-%d %H:%M:%S"), "bots_from": a.bots_from or "working tree", "code_only": True,
        "batch": a.batch or "",
        "tree_head": subprocess.run(["git", "log", "-1", "--format=%h %s"], cwd=str(WORK.parent),
                                    capture_output=True, text=True).stdout.strip()}, indent=1), encoding="utf-8")
    # the build being replaced stays beside the new one as app-previous\\ (not on the search
    # path), so one step back is a rename: make_package.py --rollback
    for rel in ("switches.json", "bots/switches.json"):      # switches set inside app\ carry over
        if (out / "app" / rel).exists() and not (stage / "app" / rel).exists():
            shutil.copy2(out / "app" / rel, stage / "app" / rel)
    previous = out / "app-previous"
    if previous.exists():
        shutil.rmtree(previous)
    (out / "app").rename(previous)
    (stage / "app").rename(out / "app")
    shutil.rmtree(stage, ignore_errors=True)
    hits = [h for h in scan(out) if not h.startswith("logs")]
    for h in hits:
        say("PERSONAL STRING " + h)
    say("manifest: %d files" % manifest(out))
    if hits:
        return 1
    if not a.no_selftest:
        r = subprocess.run([str(out / "runtime" / "python.exe"), "-I", "-B", "-m", "ftb2bots", "--selftest"],
                           cwd=str(out), capture_output=True, text=True, timeout=180)
        say("self-test with the packaged runtime: %s" % (r.stdout + r.stderr).strip()[-200:])
        return r.returncode
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(WORK / "package" / "ftb2-bots"))
    ap.add_argument("--no-iso", action="store_true")
    ap.add_argument("--bots-from", help="take the bot library, brain, nav and data from this commit "
                                        "instead of the tree on disk")
    ap.add_argument("--no-selftest", action="store_true")
    ap.add_argument("--batch", help="a name for this patch (written to app\\build.json and into every session log)")
    ap.add_argument("--rollback", action="store_true",
                    help="put the build from before the last --code-only patch back (swaps app and app-previous)")
    ap.add_argument("--code-only", action="store_true",
                    help="replace only app\\ (the compiled launcher and bot code) in an existing package; "
                         "PPSSPP, its memory stick, the runtime, settings.json, logs and the disc image are "
                         "not touched. Safe while a session from the package is running: it takes effect at "
                         "the next start")
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    t0 = time.time()
    if a.rollback:
        return rollback(out)
    if a.code_only:
        return patch_code(out, a)
    # the player's own things survive a rebuild: memory stick (profile, saves, controls), settings, logs
    keep = out.parent / "_keep"
    if keep.exists():
        shutil.rmtree(keep)
    memstick = out / "ppsspp" / "memstick"
    if memstick.exists() and any(memstick.rglob("*")):
        keep.mkdir(parents=True)
        shutil.move(str(memstick), str(keep / "memstick"))
    for name in ("app", "runtime", "ppsspp", "licenses", "manifest.json", "Play FTB2.exe", "play.bat", "readme.txt"):
        target = out / name
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    for name in ("logs", "licenses", "iso"):
        (out / name).mkdir(parents=True, exist_ok=True)
    library = None
    if a.bots_from:
        library = export_commit(a.bots_from, out)
        say("bot library, brain, nav and data from commit %s" % a.bots_from)
    say("code: %d files" % copy_code(out, library))
    if library is not None:
        shutil.rmtree(library.parent, ignore_errors=True)
    (out / "app" / "build.json").write_text(json.dumps({
        "built": time.strftime("%Y-%m-%d %H:%M:%S"),
        "bots_from": a.bots_from or "working tree",
        "tree_head": subprocess.run(["git", "log", "-1", "--format=%h %s"], cwd=str(WORK.parent),
                                    capture_output=True, text=True).stdout.strip()}, indent=1), encoding="utf-8")
    say("compiled: %d modules" % compile_tree(out / "app", out / "app"))
    build_runtime(out)
    build_stub(out)
    copy_ppsspp(out)
    for lic_name, dst_name in (("LICENSE", "LICENSE.txt"), ("CREDITS.md", "CREDITS.md")):
        if (REPO / lic_name).exists():
            shutil.copy2(REPO / lic_name, out / "licenses" / dst_name)
    if (keep / "memstick").exists():
        shutil.rmtree(out / "ppsspp" / "memstick", ignore_errors=True)
        shutil.move(str(keep / "memstick"), str(out / "ppsspp" / "memstick"))
        shutil.rmtree(keep, ignore_errors=True)
        say("memory stick kept (profile, saves, controls)")
    (out / "readme.txt").write_text(README.replace("\n", "\r\n"), encoding="utf-8")
    if not a.no_iso:
        say("disc image: %s" % ("copied" if copy_iso(out) else "already there"))
    hits = [h for h in scan(out) if not h.startswith("logs")]
    for h in hits:
        say("PERSONAL STRING " + h)
    say("manifest: %d files" % manifest(out))
    total = 0
    for top, size in sorted(sizes(out).items(), key=lambda kv: -kv[1]):
        say("  %-16s %8.1f MB" % (top, size / 2 ** 20))
        total += size if top != "iso" else 0
    say("package without the disc image: %.1f MB, built in %.0f s" % (total / 2 ** 20, time.time() - t0))
    if hits:
        return 1
    if not a.no_selftest:
        t = time.time()
        r = subprocess.run([str(out / "runtime" / "python.exe"), "-I", "-B", "-m", "ftb2bots", "--selftest"],
                           cwd=str(out), capture_output=True, text=True, timeout=180)
        say("self-test with the packaged runtime: %s (%.0f s)" % ((r.stdout + r.stderr).strip()[-300:], time.time() - t))
        return r.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())

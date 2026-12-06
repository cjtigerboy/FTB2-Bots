"""Keep PPSSPP log files small for every window our rig launches.

An old play-test window once wrote 18 GB of repeated messages. Two guards:
1. LOG_INI: appended to each launch's ini, errors only for every category and the two
   chattiest ones (ATRAC audio loop warnings, SCENET ad hoc messages) off entirely.
2. watch(path): a daemon thread that empties the log whenever it passes LIMIT bytes
   (keeping the last 64 KB at the top of the fresh file), for as long as the process lives.
"""

import os
import threading
import time

LIMIT = 200 * 1024 * 1024
KEEP = 64 * 1024
CATEGORIES = ("SYSTEM BOOT COMMON CPU FILESYS G3D HLE JIT LOADER MPEG ATRAC ME MEMMAP SASMIX SAVESTATE "
              "FRAMEBUF AUDIO IO ACHIEVEMENTS HTTP PRINTF TEXREPLACE DEBUGGER UI IRQ SCENET SCECTRL "
              "SCEDISPLAY SCEINTC SCEKERNEL SCEMODULE SCEUTILITY SCERTC SCESAS").split()
QUIET = {"ATRAC", "SCENET"}

LOG_INI = "[Log]\r\n" + "".join(
    "%sEnabled = %s\r\n%sLevel = 1\r\n" % (c, "False" if c in QUIET else "True", c) for c in CATEGORIES)


def _trim(path):
    try:
        size = os.path.getsize(path)
    except OSError:
        return
    if size <= LIMIT:
        return
    try:
        with open(path, "r+b") as f:
            f.seek(size - KEEP)
            tail = f.read(KEEP)
            f.seek(0)
            f.write(b"[log trimmed at %d bytes]\n" % size + tail)
            f.truncate()
    except OSError:
        pass        # the emulator holds the file without write sharing: nothing to do safely


def watch(path, alive, every=10.0):
    """Trim `path` every `every` seconds while alive() is true. Returns the thread."""
    def run():
        while alive():
            _trim(path)
            time.sleep(every)
        _trim(path)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t

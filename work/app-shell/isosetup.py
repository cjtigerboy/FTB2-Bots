"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

Make the app's private disc copy from the player's own FTB2 ISO (public edition).

    python -I isosetup.py <player's iso> <data\\iso\\FTB2.iso>

Prints one line per event for the app's setup window:
    STEP <text>        what is happening
    PROGRESS <0-100>   copy progress
    OK <text>          done, the copy is ready
    FAIL <text>        nothing usable was made (any partial copy is removed)

Checks, in order: an ISO 9660 image; the disc id in UMD_DATA.BIN is UCUS-98645 (US release);
the game program PSP_GAME\\USRDIR\\SOCOMPSP.PRX has the release size and, with our patch spots
read as the original bytes, the SHA-256 of the clean release program. Then: enough free space,
copy to <target>.part, apply the two patches the package image carries (FTB199 room title
without "AD HOC:", FTB245 Create Game offers Demolition only), check the patched program's
SHA-256, rename to the target. The player's file is only ever opened for reading.
"""
import hashlib
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import patch_menu_modes   # noqa: E402  (FTB245 byte list)
import patch_room_title   # noqa: E402  (FTB199 bytes)

SECTOR = 2048
DISC_ID = b"UCUS-98645"
PRX_PATH = ("PSP_GAME", "USRDIR", "SOCOMPSP.PRX")
PRX_SIZE = 6273904
CLEAN_PRX_SHA256 = "4c12c29fe761fef3df5f99a29ecce3277b78570b7cc0d7669f4803bc1a92d98a"
PATCHED_PRX_SHA256 = "8d1d793aa45d5c884e99414c6a36ef84f21b3509af23f9a9473ae1a052464394"
PATCHES = list(patch_menu_modes.PATCHES) + [(patch_room_title.OFFSET, patch_room_title.ORIGINAL,
                                             patch_room_title.PATCHED)]


def say(kind, text=""):
    print(("%s %s" % (kind, text)).rstrip(), flush=True)


class Refused(Exception):
    pass


def _record(buf, o):
    extent = struct.unpack_from("<I", buf, o + 2)[0]
    size = struct.unpack_from("<I", buf, o + 10)[0]
    nlen = buf[o + 32]
    name = buf[o + 33:o + 33 + nlen].decode("latin1").split(";")[0]
    return extent, size, name


def find(fh, parts):
    """(byte offset, size) of a file in an ISO 9660 image, or None."""
    fh.seek(16 * SECTOR)
    pvd = fh.read(SECTOR)
    if len(pvd) < SECTOR or pvd[1:6] != b"CD001":
        raise Refused("This file is not a disc image (ISO 9660). Choose the .iso of your FTB2 disc.")
    extent, size, _ = _record(pvd, 156)
    for part in parts:
        fh.seek(extent * SECTOR)
        buf = fh.read(min(size, 1 << 20))
        o, found = 0, None
        while o < len(buf):
            ln = buf[o]
            if ln == 0:
                o = (o // SECTOR + 1) * SECTOR
                continue
            e, s, name = _record(buf, o)
            if name.upper() == part.upper():
                found = (e, s)
                break
            o += ln
        if found is None:
            return None
        extent, size = found
    return extent * SECTOR, size


def program(fh):
    loc = find(fh, PRX_PATH)
    if loc is None:
        raise Refused("The game program is missing from this image.")
    base, size = loc
    if size != PRX_SIZE:
        raise Refused("This is a different version of the game (program size %d). The app needs the US release, "
                      "UCUS-98645." % size)
    fh.seek(base)
    return base, bytearray(fh.read(size))


def normalized_sha(prx, to_patched):
    """SHA-256 of the program with every patch spot set to the original (or patched) bytes; refuses
    any spot holding something else."""
    b = bytearray(prx)
    for off, old, new in PATCHES:
        found = bytes(b[off:off + len(old)])
        if found not in (old, new):
            raise Refused("This image was changed by another tool (bytes at program +0x%X). Use an unmodified "
                          "copy of your disc." % off)
        b[off:off + len(old)] = new if to_patched else old
    return hashlib.sha256(b).hexdigest()


def check(path):
    with open(path, "rb") as fh:
        loc = find(fh, ("UMD_DATA.BIN",))
        if loc is None:
            raise Refused("This image has no disc id (UMD_DATA.BIN); it is not a PSP game disc.")
        fh.seek(loc[0])
        umd = fh.read(min(loc[1], 64))
        if not umd.startswith(DISC_ID):
            found = umd.split(b"|")[0].decode("latin1", "replace") or "unknown"
            raise Refused("This is not the US release of FTB2 (needs UCUS-98645, this disc is %s)." % found)
        _, prx = program(fh)
    if normalized_sha(prx, False) != CLEAN_PRX_SHA256:
        raise Refused("The game program on this image does not match the US release. Use a clean copy of your disc.")
    return os.path.getsize(path)


def make_copy(src, target, size):
    folder = os.path.dirname(os.path.abspath(target))
    os.makedirs(folder, exist_ok=True)
    free = shutil.disk_usage(folder).free
    if free < size + (64 << 20):
        raise Refused("Not enough free space for the copy: %.1f GB needed, %.1f GB free."
                      % ((size + (64 << 20)) / 2 ** 30, free / 2 ** 30))
    part = target + ".part"
    done, last = 0, -1
    with open(src, "rb") as fi, open(part, "wb") as fo:
        while True:
            chunk = fi.read(8 << 20)
            if not chunk:
                break
            fo.write(chunk)
            done += len(chunk)
            pct = int(done * 90 / max(1, size))
            if pct != last:
                say("PROGRESS", pct)
                last = pct
        fo.flush()
        os.fsync(fo.fileno())
    if done != size:
        raise Refused("The copy came out short; the disc file may be on a removed drive.")
    return part


def patch(part):
    with open(part, "r+b") as fh:
        base, prx = program(fh)
        for off, old, new in PATCHES:
            fh.seek(base + off)
            fh.write(new)
        fh.flush()
        os.fsync(fh.fileno())
        _, prx = program(fh)
    if hashlib.sha256(prx).hexdigest() != PATCHED_PRX_SHA256:
        raise Refused("The patched copy did not check out; nothing was kept.")


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    src, target = os.path.abspath(argv[1]), os.path.abspath(argv[2])
    if os.path.normcase(src) == os.path.normcase(target):
        say("FAIL", "Choose your own ISO, not the app's copy.")
        return 1
    part = target + ".part"
    try:
        say("STEP", "Checking the disc image...")
        size = check(src)
        say("STEP", "US release (UCUS-98645) confirmed. Copying (%.0f MB)..." % (size / 2 ** 20))
        make_copy(src, target, size)
        say("STEP", "Patching the app's private copy...")
        patch(part)
        say("PROGRESS", 97)
        if os.path.exists(target):
            os.replace(target, target + ".old")
        os.replace(part, target)
        if os.path.exists(target + ".old"):
            os.remove(target + ".old")
        say("PROGRESS", 100)
        say("OK", "Disc ready. Your own file was not changed.")
        return 0
    except Refused as e:
        say("FAIL", str(e))
    except OSError as e:
        say("FAIL", "Could not read or write a file: %s" % (e.strerror or e))
    if os.path.exists(part):
        try:
            os.remove(part)
        except OSError:
            pass
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

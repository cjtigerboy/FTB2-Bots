"""Replayable FTB2 menu scripts for a debugger-driven PPSSPP instance.

  python menus.py --port 45001 boot            title screen -> main lobby (makes a profile on first run)
  python menus.py --port 45001 profile host    type a profile name on the on-screen keyboard
  python menus.py --port 45001 adhoc           main lobby -> ad hoc lobby
  python menus.py --port 45001 host            ad hoc lobby -> hosting "Silent Canyon / Demolition"
  python menus.py --port 45002 join            ad hoc lobby -> join the first listed game
  python menus.py --port 4500N shot name       VRAM screenshot to re\\capture\\shots\\name.png

Selection is read from the tan highlight in VRAM screenshots, not from fixed sleeps,
where the menus allow it.
"""
import argparse, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
from ppsspp_dbg import Dbg

WORK = Path(__file__).resolve().parents[3]
SHOTS = WORK / "re" / "capture" / "shots"
LOG = WORK / "re" / "capture" / "menu-inputs.txt"

KEYBOARD = ["`1234567890-", "Tqwertyuiop=[]", "Casdfghjkl;'", "Szxcvbnm,./\\"]  # col 0 = special key


class Menu:
    def __init__(self, port):
        self.port = port
        self.d = Dbg(port)

    def log(self, s):
        with LOG.open("a") as f:
            f.write(f"[{self.port}] {s}\n")

    def press(self, b, wait=0.5, frames=4):
        # one press at a time: wait for PPSSPP to finish it before the next one. The
        # debugger can stall for a while (its web server thread blocks); queued presses
        # would then fire together and get merged or dropped.
        try:
            self.d.press(b, frames)
        except TimeoutError:
            self.d.call("game.status", timeout=120)
            self.log(f"press {b} reply late")
        self.log(f"press {b} wait {wait}")
        time.sleep(wait)

    def press_until(self, b, done, tries=3, timeout=4.0, frames=6):
        """Press b, then poll screenshots until done(image) is true; retry the press
        (held for a few frames) up to tries times. Returns the last image or None."""
        for _ in range(tries):
            self.press(b, 0.1, frames)
            end = time.time() + timeout
            while time.time() < end:
                im = self.shot()
                if done(im):
                    return im
                time.sleep(0.3)
        return None

    def press_changes(self, b, tries=3, timeout=4.0, frames=6, region=(slice(0, 272), slice(0, 480))):
        """Press b until the screen (region) visibly changes."""
        before = self.shot()[region]
        return self.press_until(b, lambda im: abs(im[region] - before).mean() > 2.0, tries, timeout, frames)

    def shot(self, name="cur"):
        p = SHOTS / f"{name}-{self.port}.png"
        SHOTS.mkdir(parents=True, exist_ok=True)
        self.d.vram_shot(str(p))
        from PIL import Image
        return np.asarray(Image.open(p).convert("RGB")).astype(int)[:, :480]

    def tan(self, im, y, x0=10, x1=100):
        p = im[y - 3:y + 3, x0:x1]
        return p[..., 0].mean() - p[..., 2].mean() > 20

    def selected(self, rows, x0=10, x1=100):
        im = self.shot()
        return max(rows, key=lambda k: im[rows[k] - 3:rows[k] + 3, x0:x1, 0].mean() - im[rows[k] - 3:rows[k] + 3, x0:x1, 2].mean())

    def goto_row(self, rows, target, key="down", tries=12):
        for _ in range(tries):
            if self.selected(rows) == target:
                return True
            self.press(key, 0.45)
        return self.selected(rows) == target

    def type_text(self, text):
        r, c = 0, 0
        for ch in text:
            rr = next(i for i, row in enumerate(KEYBOARD) if ch in row[1:] or (i == 0 and ch in row))
            cc = KEYBOARD[rr].index(ch)
            for _ in range(abs(rr - r)):
                self.press("down" if rr > r else "up", 0.15)
            for _ in range(abs(cc - c)):
                self.press("right" if cc > c else "left", 0.15)
            self.press("cross", 0.2)
            r, c = rr, cc
        self.press("triangle", 3)


def is_dark(im):
    return im.mean() < 12


def boot(m, profile):
    # wait for the first dialog (blue box) then walk through boot dialogs and title
    for _ in range(60):
        im = m.shot()
        if im[100:180, 150:330, 2].mean() > 60:
            break
        time.sleep(1)
    m.press("cross", 3)                 # "saves automatically" OK
    im = m.shot()
    if im[100:180, 150:330, 2].mean() > 60:   # "no data, retry?" (first run) -> NO
        m.press("right", 0.6); m.press("cross", 3)
    time.sleep(8)
    m.press("start", 4)
    m.press("cross", 5)
    im = m.shot()
    if im[50:56, 0:200].mean() > 40 and im[110:200, 0:470].mean() > 20 and "keyboard" == "keyboard":
        pass
    # profile keyboard appears only on the first run: detect the key grid (many light keys at y 112)
    if (m.shot()[110:116, 20:240].mean() > 70):
        m.type_text(profile)
        m.press("cross", 4)             # "saved" dialog -> CONTINUE
    time.sleep(1)


def abort_instance(m, why):
    """Kill our own instance (its launcher's PIDs) and stop: never risk an online screen."""
    m.log("ABORT: " + why)
    logs = WORK / "tools" / "ppsspp" / "logs"
    for pidfile in logs.glob("instance-*.pid"):
        (logs / pidfile.name.replace(".pid", ".stop")).touch()
    m.d.close()
    sys.exit("aborted: " + why)


def adhoc(m):
    rows = {"campaign": 50, "infra": 69, "adhoc": 88, "extras": 107, "profile": 126}
    m.goto_row(rows, "adhoc")
    # main lobby guard: confirm only when two fresh screenshots agree the cursor is on AD HOC
    for _ in range(2):
        if m.selected(rows) != "adhoc":
            abort_instance(m, "main lobby cursor not on AD HOC before confirm")
        time.sleep(0.3)
    m.press("cross", 4)                 # Ad Hoc Login
    m.press("cross", 8)                 # Join Briefing Room (selected by default)


CREATE_ROWS = {"load": 69, "name": 107, "password": 126, "maxp": 145, "score": 164, "playlist": 183, "save": 202, "start": 221}


def host(m):
    m.press("right", 0.8)               # tab: Create Game
    m.press("cross", 1.5)
    m.press("cross", 1.5)               # Load Game Settings = New Game -> enables rows
    m.goto_row(CREATE_ROWS, "playlist")
    m.press("cross", 2)                 # Create/Edit Playlist
    m.press("cross", 2)                 # Add Map -> list (Silent Canyon first)
    m.press("cross", 2)                 # pick Silent Canyon -> rules (Demolition default)
    for _ in range(10):                 # Done is the bottom row
        if m.tan(m.shot(), 221):
            break
        m.press("down", 0.45)
    m.press("cross", 2)                 # rules Done
    for _ in range(4):
        if m.tan(m.shot(), 221):
            break
        m.press("down", 0.45)
    m.press("cross", 2)                 # playlist Done
    m.goto_row(CREATE_ROWS, "start")
    m.press("cross", 6)                 # Start Game -> Game Lobby


def join(m, wait_list=20):
    # Join Game tab is the default; enter it and pick the first game once listed
    m.press("cross", 1.5)
    for _ in range(wait_list):
        im = m.shot("joinlist")
        if im[64:74, 10:230].mean() > 45:     # first list row has text
            break
        time.sleep(1)
    m.press("cross", 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("cmd")
    ap.add_argument("arg", nargs="?")
    a = ap.parse_args()
    m = Menu(a.port)
    try:
        if a.cmd == "boot":
            boot(m, a.arg or "host")
        elif a.cmd == "profile":
            m.type_text(a.arg)
        elif a.cmd == "adhoc":
            adhoc(m)
        elif a.cmd == "host":
            host(m)
        elif a.cmd == "join":
            join(m)
        elif a.cmd == "shot":
            m.shot(a.arg or "cur")
        print("ok", a.cmd)
    finally:
        m.d.close()


if __name__ == "__main__":
    main()

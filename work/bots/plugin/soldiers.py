"""What the plugin features know about soldiers in the game's memory (FTB357). Found on the
cloud copy (PPSSPP 1.20.4, UCUS98645 v1.00), 2026-11-18:

- Body list: begin/end pointers at 0x08D58910 (a vector of body pointers, one per soldier).
- Body +0x00 u32 SealObject id (the room host's own soldier is object 4), +0x18 f32 x, y, z
  where this PPSSPP draws the soldier (game units, 10 = 1 m; writing it moves the soldier),
  +0x60 quaternion (0, sin(yaw/2), 0, cos(yaw/2)), +0x90 rotation matrix (m00 = cos yaw,
  m02 = -sin yaw), +0xD8 team, +0x620 bits 18-22 posture index (state_watch.py).
- 0x08D06218: the soldier the camera and the HUD follow (normally the player's own body).
"""
import math
import struct

BODY_LIST = 0x08D58910
FOCUS = 0x08D06218
HOST_OBJECT = 4
POS, QUAT, TEAM, POSTURE = 0x18, 0x60, 0xD8, 0x620
TEAMS = {0x40000001: "seal", 0x80000100: "merc"}
RAM = (0x08800000, 0x0A000000)


def body_pointers(dbg):
    b, e = struct.unpack("<II", dbg.read(BODY_LIST, 8))
    if not (RAM[0] <= b <= e < RAM[1]) or e - b > 4 * 64 or (e - b) % 4:
        return []
    return [p for p in struct.unpack("<%dI" % ((e - b) // 4), dbg.read(b, e - b)) if RAM[0] <= p < RAM[1]]


def decode(raw):
    """One body's first 0x624 bytes -> dict (object, pos, yaw in degrees 0-360, team, posture)."""
    obj = struct.unpack_from("<I", raw, 0)[0]
    x, y, z = struct.unpack_from("<3f", raw, POS)
    _, s, _, c = struct.unpack_from("<4f", raw, QUAT)
    yaw = math.degrees(2.0 * math.atan2(s, c)) % 360.0
    team = TEAMS.get(struct.unpack_from("<I", raw, TEAM)[0])
    posture = (struct.unpack_from("<I", raw, POSTURE)[0] >> 18) & 0x1F if len(raw) >= POSTURE + 4 else None
    return {"obj": obj, "pos": [round(x, 1), round(y, 1), round(z, 1)], "yaw": round(yaw, 1),
            "team": team, "posture": posture}


_cache = {}


def bodies(dbg, size=0x624, max_age=0.05):
    """{object id: (pointer, decoded)} for every soldier, shared by the features of one tick.
    One small read per body (about 1.5 KB each): reading the whole heap span between bodies in one
    call was about 450 KB a tick and slowed the game (B2.1 card, 2026-11-18)."""
    import time
    now = time.monotonic()
    hit = _cache.get(id(dbg))
    if hit and now - hit[0] < max_age:
        return hit[1]
    out = {}
    ptrs = body_pointers(dbg)
    if ptrs:
        for p in ptrs:
            try:
                raw = dbg.read(p, size)
                v = decode(raw)
            except (struct.error, ValueError):
                continue
            if v["obj"] < 0x10000:
                out[v["obj"]] = (p, v)
    _cache.clear()
    _cache[id(dbg)] = (now, out)
    return out


class OwnBody:
    """The player's own soldier (object 4) at the cost of about one 1.5 KB read a tick: the
    pointer is remembered and checked against the body list every CHECK seconds or whenever
    the body there stops being object 4 (new round, new room). Each check is two more debugger
    requests, so it is rare; the object-4 test on every read catches nearly every change."""
    CHECK = 15.0

    def __init__(self):
        self.ptr = None
        self.checked = 0.0

    def _find(self, dbg):
        for p in body_pointers(dbg):
            if struct.unpack("<I", dbg.read(p, 4))[0] == HOST_OBJECT:
                return p
        return None

    def read(self, dbg, now, size=0x624):
        if self.ptr is not None and now - self.checked >= self.CHECK:
            if self.ptr not in body_pointers(dbg):
                self.ptr = None
            self.checked = now
        for attempt in (0, 1):
            if self.ptr is None:
                self.ptr, self.checked = self._find(dbg), now
                if self.ptr is None:
                    return None
            try:
                v = decode(dbg.read(self.ptr, size))
            except (struct.error, ValueError):
                v = None
            if v is not None and v["obj"] == HOST_OBJECT:
                return v
            self.ptr = None
        return None

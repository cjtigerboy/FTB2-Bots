"""FTB353: the player's own name and tag (plugin/names.py) against a fake game memory."""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from plugin import names as N        # noqa: E402

PROFILE, PERSONA = 0x08D06C40, 0x09C65D90


class FakeRam:
    def __init__(self):
        self.m = bytearray(N.RAM_HI - N.RAM_LO)
        self.put(PROFILE, struct.pack("<I", 0x2A) + b"host".ljust(32, b"\0") + b"host".ljust(32, b"\0"))
        for base in (PERSONA, PERSONA + 0x60):
            self.put(base, struct.pack("<I", 0x40000001))
            self.put(base - 4, struct.pack("<I", 0x61))      # FTB514: the heap block header
            self.put(base + 0x0C, b"\x03\x00" + b"host")

    def put(self, a, b):
        self.m[a - N.RAM_LO:a - N.RAM_LO + len(b)] = b

    def read(self, a, n):
        assert N.RAM_LO <= a and a + n <= N.RAM_HI
        return bytes(self.m[a - N.RAM_LO:a - N.RAM_LO + n])

    def write(self, a, b):
        self.put(a, b)

    def cstr(self, a, n):
        return self.read(a, n).split(b"\0")[0]


class TestMyName(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "my-name.txt"

    def tearDown(self):
        self.dir.cleanup()

    def run_ticks(self, f, ram, n=150, t0=0.0, step=0.1):
        for i in range(n):
            f.tick(ram, f.started + t0 + i * step)

    def test_first_run_makes_the_file_and_names_both_copies(self):
        ram, f = FakeRam(), N.MyName(self.path)
        self.run_ticks(f, ram)
        self.assertIn("\n{*1}host\n", self.path.read_text())
        for base in (PERSONA, PERSONA + 0x60):
            self.assertEqual(ram.cstr(base + 0x0E, 32), b"{*1}host")
            self.assertEqual(ram.cstr(base + 0x2E, 16), b"{*2}!FXH!")       # debugger: game formats left alone
        self.assertEqual(ram.cstr(PROFILE + 4, 32), b"{*1}host")      # profile: on by default

    def test_animation_and_profile(self):
        self.path.write_text("tag: !FXH!\nfps: 2\nprofile: on\n{*1}Clay\n{*2}Clay\n")
        ram, f = FakeRam(), N.MyName(self.path)
        self.run_ticks(f, ram, n=150)                               # found within 15 s
        seen = set()
        for k in range(4):                                           # 2 fps: a new frame every 0.5 s
            self.run_ticks(f, ram, n=1, t0=20 + k * 0.5)
            seen.add(ram.cstr(PERSONA + 0x0E, 32))
        self.assertEqual(seen, {b"{*1}Clay", b"{*2}Clay"})
        self.assertEqual(ram.cstr(PROFILE + 4, 32), b"{*1}Clay")
        self.assertEqual(ram.cstr(PROFILE + 0x24, 32), b"{*1}Clay")

    def test_memory_the_game_reuses_is_left_alone(self):
        ram, f = FakeRam(), N.MyName(self.path)
        self.run_ticks(f, ram)
        ram.put(PERSONA + 0x0E, b"someone".ljust(32, b"\0"))         # the game put another object there
        self.run_ticks(f, ram, n=30, t0=20)
        self.assertEqual(ram.cstr(PERSONA + 0x0E, 32), b"someone")
        self.assertNotIn(PERSONA, f.known)


class TestStrictPersona(unittest.TestCase):
    """FTB514: only a real PersonaState is taken, and every write follows a fresh check (rig
    2026-11-19: a loose match wrote the name over a pointer table and the game crashed)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "my-name.txt"
        self.path.write_text("tag: {*2}!FXH!\nfps: 3\n{*1}HOUND\n{*2}HOUND\n{*0}HOUND\n")

    def tearDown(self):
        self.dir.cleanup()

    def ticks(self, f, ram, a, b):
        for i in range(a, b):
            f.tick(ram, f.started + i * 0.1)

    def test_lookalikes_are_never_taken(self):
        ram = FakeRam()
        ram.free_reads = True
        fake = 0x09BC5F00                                    # "\0host\0" in a pointer table: no header, team 0
        ram.put(fake + 0x0E, b"host\0")
        ram.put(fake + 0x40, struct.pack("<I", 0x0986D9A8))
        nohdr = 0x09B00000                                   # a team and a name but no heap header
        ram.put(nohdr, struct.pack("<I", 0x40000001))
        ram.put(nohdr + 0x0C, b"\x03\x00host")
        before = ram.read(PROFILE, 0x80), ram.read(fake, 0x60), ram.read(nohdr, 0x60)
        f = N.MyName(self.path)
        self.ticks(f, ram, 0, 200)
        self.assertEqual(sorted(f.known), [PERSONA, PERSONA + 0x60])
        self.assertEqual((ram.read(fake, 0x60), ram.read(nohdr, 0x60)), before[1:])
        self.assertEqual(ram.cstr(PROFILE + 0x24, 32), b"host")  # the profile's second copy is not a persona
        self.assertIn(ram.cstr(PERSONA + 0x0E, 32), (b"{*1}HOUND", b"{*2}HOUND", b"{*0}HOUND"))

    def test_reused_memory_is_not_written_between_checks(self):
        ram = FakeRam()
        ram.free_reads = True
        f = N.MyName(self.path)
        self.ticks(f, ram, 0, 100)
        self.assertIn(PERSONA, f.known)
        ram.put(PERSONA - 4, b"\xAA" * 0x48)                 # the game reused the block mid-animation
        self.ticks(f, ram, 100, 105)                          # a frame change, before the next check
        self.assertEqual(ram.read(PERSONA - 4, 0x48), b"\xAA" * 0x48)
        self.assertNotIn(PERSONA, f.known)

    def test_names_animate(self):
        ram = FakeRam()
        ram.free_reads = True
        f = N.MyName(self.path)
        self.ticks(f, ram, 0, 100)
        seen = set()
        for i in range(100, 160):
            f.tick(ram, f.started + i * 0.1)
            seen.add(ram.cstr(PERSONA + 0x0E, 32))
        self.assertEqual(seen, {b"{*1}HOUND", b"{*2}HOUND", b"{*0}HOUND"})


if __name__ == "__main__":
    unittest.main()


class TestCost(unittest.TestCase):
    """B2.1 card (run-20261118-131607): game speed fell with the old 1 MB-per-tick search."""

    def test_reads_stay_small(self):
        d = tempfile.TemporaryDirectory()
        ram, f = FakeRam(), N.MyName(Path(d.name) / "my-name.txt")
        read = []
        real = ram.read
        ram.read = lambda a, n: (read.append(n), real(a, n))[1]
        for i in range(600):                                         # one minute at 10 Hz
            f.tick(ram, f.started + i * 0.1)
        self.assertEqual(len(f.known), 2)
        late = sum(read[-100:])
        self.assertLess(sum(read) / 60, 600 * 1024)                  # whole minute: under 0.6 MB/s
        self.assertLess(len(read), 200)
        d.cleanup()


class TestCalls(unittest.TestCase):
    """Each debugger call holds the emulator a moment: a still name in a room stays near zero."""

    def test_still_name_calls_per_minute(self):
        d = tempfile.TemporaryDirectory()
        path = Path(d.name) / "my-name.txt"
        path.write_text("tag: !FXH!\n{*1}Clay\n")
        ram, f = FakeRam(), N.MyName(path)
        calls = []
        r, w = ram.read, ram.write
        ram.read = lambda a, n: (calls.append("r"), r(a, n))[1]
        ram.write = lambda a, b: (calls.append("w"), w(a, b))[1]
        for i in range(100):                                         # find and name both copies
            f.tick(ram, f.started + i * 0.1)
        self.assertEqual(ram.cstr(PERSONA + 0x0E, 32), b"{*1}Clay")
        calls.clear()
        for i in range(600):                                         # the next minute
            f.tick(ram, f.started + 10 + i * 0.1)
        self.assertLessEqual(len(calls), 13, calls)                  # one read every 5 s
        d.cleanup()


class TestFastFind(unittest.TestCase):
    """FTB387: on process memory the player is found in the whole heap about a second after the
    room opens (B3.8: the lobby showed the plain name until the match started)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "my-name.txt"

    def tearDown(self):
        self.dir.cleanup()

    def room_far_from_the_busy_area(self, free):
        ram = FakeRam()
        ram.free_reads = free
        for base in (PERSONA, PERSONA + 0x60):                      # this room's personas sit low on the heap
            ram.put(base, b"\0" * 0x40)
        far = 0x08F40000
        for base in (far, far + 0x60):
            ram.put(base, struct.pack("<I", 0x80000100))
            ram.put(base - 4, struct.pack("<I", 0x61))      # FTB514: the heap block header
            ram.put(base + 0x0C, b"\x03\x00" + b"host")
        return ram, far

    def seconds_to_name(self, free):
        ram, far = self.room_far_from_the_busy_area(free)
        f = N.MyName(self.path)
        for i in range(3000):
            f.tick(ram, f.started + i * 0.1)
            if ram.cstr(far + 0x0E, 32) == b"{*1}host" and ram.cstr(far + 0x60 + 0x0E, 32) == b"{*1}host":
                return i * 0.1
        return None

    def test_found_within_seconds_on_process_memory(self):
        t = self.seconds_to_name(True)
        self.assertIsNotNone(t)
        self.assertLess(t, 3.0)

    def test_debugger_keeps_the_slow_search(self):
        t = self.seconds_to_name(False)
        self.assertTrue(t is None or t > 10.0)

    def test_a_new_room_is_found_again_quickly(self):
        ram, far = self.room_far_from_the_busy_area(True)
        f = N.MyName(self.path)
        for i in range(50):
            f.tick(ram, f.started + i * 0.1)
        for base in (far, far + 0x60):                              # the room ends: memory reused
            ram.put(base, b"\0" * 0x40)
        new = 0x09A00000
        for base in (new, new + 0x60):
            ram.put(base, struct.pack("<I", 0x40000001))
            ram.put(base - 4, struct.pack("<I", 0x61))      # FTB514: the heap block header
            ram.put(base + 0x0C, b"\x03\x00" + b"host")
        for i in range(50, 90):                                     # 4 s later
            f.tick(ram, f.started + i * 0.1)
        self.assertEqual(ram.cstr(new + 0x0E, 32), b"{*1}host")
        self.assertEqual(ram.cstr(new + 0x60 + 0x0E, 32), b"{*1}host")


class TestFullColorTag(unittest.TestCase):
    """FTB385: on process memory the game's "[%s]" / "[%s] %s" tag formats become "%s]" / "%s] %s"
    and the player's tag brings its own "[" after its color code (the whole tag colored)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "my-name.txt"

    def tearDown(self):
        self.dir.cleanup()

    def test_formats_changed_and_tag_opened(self):
        ram = FakeRam()
        ram.free_reads = True
        ram.put(0x08C8F95B, b"Player\0\0[%s]\0\0\0\0")
        ram.put(0x08C8F8A0, b"\0\0[%s] %s\0EOG")
        ram.put(0x08C93000, b"failed to open [%s]\n\0")       # inside a longer string: left alone
        f = N.MyName(self.path)
        for i in range(30):
            f.tick(ram, f.started + i * 0.1)
        self.assertEqual(ram.read(0x08C8F95B, 14), b"Player\0\0%s]\0\0\0")
        self.assertEqual(ram.read(0x08C8F8A0, 13), b"\0\0%s] %s\0\0EOG")
        self.assertEqual(ram.read(0x08C93000, 21), b"failed to open [%s]\n\0")
        for base in (PERSONA, PERSONA + 0x60):
            self.assertEqual(ram.cstr(base + 0x2E, 16), b"{*2}[!FXH!")
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "net"))
        from runner import tag_format
        os.environ["FTB2_TAG_FORMAT"] = str(Path(self.dir.name) / "logs" / "plugin" / "tag-format.json")
        try:
            self.assertTrue(tag_format.patched("."))
        finally:
            del os.environ["FTB2_TAG_FORMAT"]

    def test_no_formats_no_bracket(self):
        ram = FakeRam()
        ram.free_reads = True
        f = N.MyName(self.path)
        for i in range(30):
            f.tick(ram, f.started + i * 0.1)
        self.assertEqual(ram.cstr(PERSONA + 0x2E, 16), b"{*2}!FXH!")


class TestProfileFix(unittest.TestCase):  # noqa
    """FTB392: a profile whose two name copies differ by color codes (B3.9 on the player's PC)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "my-name.txt"

    def tearDown(self):
        self.dir.cleanup()

    def run_case(self, n1, n2, persona_name, free=False, at=PROFILE):
        ram = FakeRam()
        ram.free_reads = free
        ram.put(PROFILE, b"\0" * 0x44)
        ram.put(at, struct.pack("<I", 0x2A) + n1.ljust(32, b"\0") + n2.ljust(32, b"\0"))
        for base in (PERSONA, PERSONA + 0x60):
            ram.put(base + 0x0E, persona_name.ljust(32, b"\0"))
        self.path.write_text("tag: {*2}!FXH!\nfps: 3\nprofile: on\n{*1}H{*0}O{*2}U{*0}N{*1}D\n")
        f = N.MyName(self.path)
        for i in range(400):
            f.tick(ram, f.started + i * 0.1)
        return ram, f

    def test_colored_first_copy(self):
        ram, f = self.run_case(b"{*1}HOUND", b"HOUND", b"{*1}HOUND")
        self.assertEqual(f.plain, b"HOUND")
        for base in (PERSONA, PERSONA + 0x60):
            self.assertEqual(ram.cstr(base + 0x0E, 32), b"{*1}H{*0}O{*2}U{*0}N{*1}D")
        self.assertIn("profile found", (Path(self.dir.name) / "logs" / "plugin" / "my-name.log").read_text())

    def test_colored_second_copy_plain_persona(self):
        ram, f = self.run_case(b"HOUND", b"{*1}HOUND", b"HOUND")
        for base in (PERSONA, PERSONA + 0x60):
            self.assertEqual(ram.cstr(base + 0x0E, 32), b"{*1}H{*0}O{*2}U{*0}N{*1}D")

    def test_profile_elsewhere_is_not_searched(self):
        ram, f = self.run_case(b"HOUND", b"HOUND", b"HOUND", free=True, at=0x08A10000)
        self.assertIsNone(f.profile_at)            # FTB507: only where the game keeps it

    def test_saved_file_name_differs_from_profile(self):
        """'profile: on' saved the file's name (HOUND) into one copy; the other is the profile name."""
        ram, f = self.run_case(b"{*1}H{*0}O{*2}U{*0}N{*1}D", b"CJ2142God", b"CJ2142God")
        self.assertEqual(f.plain, b"CJ2142God")
        self.assertEqual(ram.cstr(PERSONA + 0x0E, 32), b"{*1}H{*0}O{*2}U{*0}N{*1}D")

    def test_junk_record_never_taken(self):
        """B3.12 on the player's PC: u32 0x2A followed by b'\\xff\\xff' twice, before the real profile loads."""
        ram = FakeRam()
        ram.free_reads = True
        ram.put(PROFILE, b"\0" * 0x44)
        junk = 0x08D00000
        ram.put(junk, struct.pack("<I", 0x2A) + b"\xff\xff".ljust(32, b"\0") + b"\xff\xff".ljust(32, b"\0"))
        ram.put(0x092EEAFC, struct.pack("<I", 0x2A) + b"\xff\xff".ljust(32, b"\0") + b"\xff\xff".ljust(32, b"\0"))
        before = ram.read(0x08C00000, 0x200000), ram.read(0x09200000, 0x200000)
        self.path.write_text("tag: {*2}!FXH!\nprofile: on\n{*1}HOUND\n")
        f = N.MyName(self.path)
        for i in range(60):
            f.tick(ram, f.started + i * 0.1)
        self.assertIsNone(f.plain)
        self.assertEqual((ram.read(0x08C00000, 0x200000), ram.read(0x09200000, 0x200000)), before)
        # the real record loads later: found then, the junk still untouched
        ram.put(PROFILE, struct.pack("<I", 0x2A) + b"CJ2142God".ljust(32, b"\0") + b"CJ2142God".ljust(32, b"\0"))
        for i in range(60, 200):
            f.tick(ram, f.started + i * 0.1)
        self.assertEqual(f.profile_at, PROFILE)
        self.assertEqual(ram.read(junk + 4, 2), b"\xff\xff")
        self.assertEqual(ram.read(0x092EEB00, 2), b"\xff\xff")

    def test_real_name_rules(self):
        self.assertFalse(N._real_name(b"\xff\xff"))
        self.assertFalse(N._real_name(b"ab"))
        self.assertFalse(N._real_name(b"{*1}ab"))
        self.assertFalse(N._real_name(b"abc\x01"))
        self.assertTrue(N._real_name(b"CJ2142God"))
        self.assertTrue(N._real_name(b"{*1}H{*0}O{*2}U{*0}N{*1}D"))

    def test_colored_copy_must_be_a_file_name(self):
        ram, f = self.run_case(b"{*1}OTHER", b"CJ2142God", b"CJ2142God")
        self.assertIsNone(f.plain)

    def test_different_names_still_refused(self):
        ram, f = self.run_case(b"HOUND", b"OTHER", b"HOUND")
        self.assertIsNone(f.plain)


class TestSoldierNameAnim(unittest.TestCase):
    """FTB532: the in-game HUD name box and scoreboards read *(char **)(soldier + 0x10), a strdup
    copy made at spawn, not PersonaState + 0x0E."""

    BODY_VEC = 0x09B00000
    HOST_BODY = 0x09B10000
    BOT_BODY = 0x09B12000
    HOST_NAME = 0x09B20000
    BOT_NAME = 0x09B20100

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "my-name.txt"
        self.path.write_text(
            "tag: {*2}!FXH!\nfps: 3\nprofile: on\n"
            "{*1}H{*0}O{*2}U{*0}N{*1}D\n"
            "{*2}H{*1}O{*0}U{*1}N{*2}D\n"
            "{*0}H{*2}O{*1}U{*2}N{*0}D\n"
        )

    def tearDown(self):
        self.dir.cleanup()

    def make_ram(self, initial_name=b"{*1}H{*0}O{*2}U{*0}N{*1}D", sentinel=b"\xDE\xAD\xBE\xEF"):
        from plugin import soldiers
        ram = FakeRam()
        ram.free_reads = True
        ram.put(PROFILE, struct.pack("<I", 0x2A) + initial_name.ljust(32, b"\0") + b"CJ2142God".ljust(32, b"\0"))
        for base in (PERSONA, PERSONA + 0x60):
            ram.put(base + 0x0E, initial_name.ljust(32, b"\0"))
        # body list with a bot soldier (obj 104) and the host soldier (obj 4)
        ram.put(soldiers.BODY_LIST, struct.pack("<II", self.BODY_VEC, self.BODY_VEC + 8))
        ram.put(self.BODY_VEC, struct.pack("<II", self.BOT_BODY, self.HOST_BODY))
        ram.put(self.BOT_BODY, struct.pack("<5I", 104, 0, 0, 3, self.BOT_NAME))
        ram.put(self.BOT_NAME, b"BotMate\0")
        ram.put(self.HOST_BODY, struct.pack("<5I", 4, 0, 0, 3, self.HOST_NAME))
        ram.put(self.HOST_NAME, initial_name + b"\0" + sentinel)
        return ram

    def test_soldier_name_animates_in_place(self):
        ram = self.make_ram()
        f = N.MyName(self.path)
        seen = set()
        for i in range(60):
            f.tick(ram, f.started + i * 0.1)
            seen.add(ram.cstr(self.HOST_NAME, 32))
        self.assertEqual(seen, {
            b"{*1}H{*0}O{*2}U{*0}N{*1}D",
            b"{*2}H{*1}O{*0}U{*1}N{*2}D",
            b"{*0}H{*2}O{*1}U{*2}N{*0}D",
        })
        # pointer at soldier + 0x10 is untouched, sentinel right after NUL is untouched, bot untouched
        self.assertEqual(struct.unpack("<I", ram.read(self.HOST_BODY + 0x10, 4))[0], self.HOST_NAME)
        self.assertEqual(ram.read(self.HOST_NAME + 26, 4), b"\xDE\xAD\xBE\xEF")
        self.assertEqual(ram.cstr(self.BOT_NAME, 16), b"BotMate")

    def test_never_overflows_shorter_buffer(self):
        self.path.write_text(
            "tag: {*2}!FXH!\nfps: 3\nprofile: off\n"
            "{*1}H{*0}O{*2}U{*0}N{*1}D\n"
            "{*2}HOUND\n"
        )
        ram = self.make_ram(initial_name=b"CJ2142God")   # cap = 9 bytes
        f = N.MyName(self.path)
        seen = set()
        for i in range(60):
            f.tick(ram, f.started + i * 0.1)
            seen.add(ram.cstr(self.HOST_NAME, 32))
        self.assertIn(b"{*2}HOUND", seen)                # 9 bytes <= cap 9: written
        self.assertNotIn(b"{*1}H{*0}O{*2}U{*0}N{*1}D", seen)  # 25 bytes > cap 9: skipped
        self.assertEqual(ram.read(self.HOST_NAME + 10, 4), b"\xDE\xAD\xBE\xEF")

    def test_reused_soldier_memory_is_not_written(self):
        ram = self.make_ram()
        f = N.MyName(self.path)
        for i in range(30):
            f.tick(ram, f.started + i * 0.1)
        self.assertIsNotNone(f.soldier)
        ram.put(self.HOST_BODY, b"\xAA" * 0x14)          # soldier destroyed / memory reused
        ram.put(self.HOST_NAME, b"ReusedBuffer\0")
        for i in range(30, 40):
            f.tick(ram, f.started + i * 0.1)
        self.assertIsNone(f.soldier)
        self.assertEqual(ram.cstr(self.HOST_NAME, 32), b"ReusedBuffer")

    def test_switch_off_leaves_soldier_name_alone(self):
        from brain import switches
        ram = self.make_ram()
        f = N.MyName(self.path)
        prev = switches.DEFAULTS["name_soldier_anim"]
        switches.DEFAULTS["name_soldier_anim"] = False
        switches._values = None
        try:
            for i in range(60):
                f.tick(ram, f.started + i * 0.1)
            self.assertEqual(ram.cstr(self.HOST_NAME, 32), b"{*1}H{*0}O{*2}U{*0}N{*1}D")
            self.assertIsNone(f.soldier)
        finally:
            switches.DEFAULTS["name_soldier_anim"] = prev
            switches._values = None



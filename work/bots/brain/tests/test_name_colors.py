"""FTB352: colored / animated names and tags (brain/name_colors.py)."""
import random
import re
import unittest

from brain import name_colors as NC


class TestMarkup(unittest.TestCase):
    def test_strip_and_safe(self):
        self.assertEqual(NC.strip("{*1}Clay{*2}ton"), "Clayton")
        self.assertEqual(NC.safe("{*5}a{*1}b"), "{*0}a{*1}b")      # 3+ draws nothing: made white

    def test_fit_never_cuts_a_code(self):
        raw = NC.fit("{*1}" + "x" * 26 + "{*2}yy", NC.NAME_BYTES)
        self.assertLessEqual(len(raw), 31)
        self.assertFalse(raw.endswith(b"{*2"))
        self.assertTrue(raw.startswith(b"{*1}"))

    def test_compact(self):
        self.assertEqual(NC.compact("{*0}a{*1}{*2}b{*2}c{*1}"), "a{*2}bc")

    def test_parse(self):
        f, problems = NC.parse("# hi\ntag: {*2}!FXH!\nfps: 4\nprofile: on\n{*1}Clay\n{*2}Clay\n")
        self.assertEqual(f.names, ["{*1}Clay", "{*2}Clay"])
        self.assertEqual(f.tags, ["{*2}!FXH!"])
        self.assertTrue(f.animated)
        self.assertEqual(f.frame(0.0), (b"{*1}Clay", b"{*2}!FXH!"))
        self.assertEqual(f.frame(0.3), (b"{*2}Clay", b"{*2}!FXH!"))
        self.assertEqual(problems, [])

    def test_parse_flags_bad_codes_and_length(self):
        _, problems = NC.parse("{*7}x\n" + "{*1}" * 9)
        self.assertEqual(len(problems), 2)


class TestBots(unittest.TestCase):
    def test_minority_and_limits(self):
        r = random.Random(5)
        styled = animated = 0
        for i in range(4000):
            name = r.choice(["xXSniperXx", "jrrrr1", "SEAL_99", "Swift.Killer", "57R1K3R", "AbCdEfGhIjKlMnOp"])
            s = NC.bot_style(random.Random("%s%d" % (name, i)), name, r.choice(["", "SoG", "«BsK»"]))
            if s is None:
                continue
            styled += 1
            animated += s.animated
            for t in (0, 0.5, 1, 3.3, 7):
                n, tag = s.frame(t)
                self.assertLessEqual(len(n), 31)
                self.assertLessEqual(len(tag), 15)
                self.assertTrue(name.startswith(NC.strip(n.decode())) and NC.strip(n.decode()))
                self.assertNotRegex(n.decode(), r"\{\*[3-9]\}")
        self.assertTrue(0.10 < styled / 4000 < 0.35, styled)      # 2 in 3 tagged here; a room tags about 1 in 3 (FTB515: 1 in 10 animated)
        self.assertTrue(0.07 < animated / 4000 < 0.14, animated)      # FTB515 more_animated_bots

    def test_same_seed_same_style(self):
        a = NC.bot_style(random.Random("x:colors"), "xXSniperXx", "SoG")
        b = NC.bot_style(random.Random("x:colors"), "xXSniperXx", "SoG")
        self.assertEqual(a is None, b is None)
        if a:
            self.assertEqual(a.frame(1.0), b.frame(1.0))



class TestTagOpen(unittest.TestCase):
    """FTB385: the tag brings its own "[" after its color code, so the whole tag is colored."""

    def test_open_tag(self):
        self.assertEqual(NC.open_tag(b'{*2}FXH'), b'{*2}[FXH')
        self.assertEqual(NC.open_tag(b'FXH'), b'[FXH')
        self.assertEqual(NC.open_tag(b'{*1}T{*2}AG'), b'{*1}[T{*2}AG')
        self.assertEqual(NC.open_tag(b'{*2}[FXH'), b'{*2}[FXH')
        self.assertEqual(NC.open_tag(b''), b'')
        self.assertLessEqual(len(NC.open_tag(b'{*2}ABCDEFGHIJK')), NC.TAG_BYTES)

    def test_bot_tags_open_within_the_field(self):
        for i in range(3000):
            st = NC.bot_style(random.Random('bot%d:colors' % i), 'Name%d' % i, 'TAG')
            if st is None:
                continue
            for t in (0.0, 0.5, 1.0, 3.0):
                tag = NC.open_tag(st.frame(t)[1])
                self.assertLessEqual(len(tag), NC.TAG_BYTES)
                self.assertIn(b'[', tag)
                self.assertTrue(re.sub(rb'\{\*.\}', b'', tag).startswith(b'['), tag)

if __name__ == "__main__":
    unittest.main()

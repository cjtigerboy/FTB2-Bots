"""FTB270: the build's name (B1, B2, B3.1) in the launcher's title."""
import json
import tempfile
import unittest
from pathlib import Path

from ftb2bots import jobs


class BuildTitleTest(unittest.TestCase):
    def title(self, build):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            if build is not None:
                (root / "app").mkdir()
                (root / "app" / "build.json").write_text(json.dumps(build), encoding="utf-8")
            return jobs.build_title(root)

    def test_names(self):
        self.assertEqual(self.title({"batch": "B1"}), "FTB2 Bots B1")
        self.assertEqual(self.title({"batch": "B3.1"}), "FTB2 Bots B3.1")

    def test_commit_batch_or_none_is_plain(self):
        self.assertEqual(self.title({"batch": "a2852a8"}), "FTB2 Bots")
        self.assertEqual(self.title({}), "FTB2 Bots")
        self.assertEqual(self.title(None), "FTB2 Bots")


if __name__ == "__main__":
    unittest.main()

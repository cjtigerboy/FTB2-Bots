"""Direct unit tests for runner.loadout_codec and runner.tag_format (FTB545)."""
import json
import os
import struct
import tempfile
import time
import unittest
from pathlib import Path

from runner import loadout_codec, tag_format

REAL_WEAPONS_JSON = Path(__file__).resolve().parents[4] / "sp" / "data" / "weapons.json"


def _sample_weapons_doc():
    return {
        "default_loadouts": {
            "seal": "0000000000000000",
        },
        "weapons": [
            {"id": 1, "slot": "primary", "loadout_index": 3, "name": "M4A1", "display": "M4A1"},
            {"id": 2, "slot": "primary", "loadout_index": 7, "name": "", "display": "AK-47"},
            {"id": 3, "slot": "primary", "loadout_index": 9, "name": "", "display": ""},
            {"id": 4, "slot": "secondary", "loadout_index": 2, "name": "9MM_SUB", "display": "9mm Sub"},
            {"id": 5, "slot": "ignored_slot", "loadout_index": 1, "name": "IGNORE_ME", "display": "Ignore"},
        ],
        "attachments": [
            {"id": 10, "slot": "attachment", "loadout_index": 0, "name": "EMPTY_ATTACH_PRIM", "display": ""},
            {"id": 11, "slot": "attachment", "loadout_index": 1, "name": "EMPTY_ATTACH_SECO", "display": ""},
            {"id": 12, "slot": "attachment", "loadout_index": 5, "name": "RED_DOT", "display": "Red Dot"},
            {"id": 13, "slot": "attachment", "loadout_index": 6, "name": "SUPPRESSOR", "display": "Suppressor"},
            {"id": 14, "slot": "attachment", "loadout_index": 8, "name": "LASER", "display": "Laser"},
        ],
        "equipment": [
            {"id": 20, "slot": "equipment", "loadout_index": 0, "name": "EMPTY_EQUIP", "display": ""},
            {"id": 21, "slot": "equipment", "loadout_index": 4, "name": "FRAG", "display": "Frag"},
            {"id": 22, "slot": "equipment", "loadout_index": 9, "name": "SMOKE", "display": "Smoke"},
            {"id": 23, "slot": "equipment", "loadout_index": 12, "name": "MEDKIT", "display": "Medkit"},
        ],
    }


class LoadoutCodecTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.json_path = Path(self.tmp.name) / "weapons.json"
        self.json_path.write_text(json.dumps(_sample_weapons_doc()), encoding="utf-8")
        self.table = loadout_codec.Table(self.json_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_table_loads_slots_and_name_fallbacks(self):
        self.assertEqual(self.table.by["primary"][3], "M4A1")
        self.assertEqual(self.table.by["primary"][7], "AK-47")
        self.assertEqual(self.table.by["primary"][9], "id_3")
        self.assertNotIn("ignored_slot", self.table.by)
        self.assertEqual(self.table.defaults, {"seal": "0000000000000000"})

    def test_encode_decode_full_roundtrip_and_bit_layout(self):
        raw = self.table.encode(
            "M4A1",
            "9MM_SUB",
            primary_attachments=("RED_DOT", "SUPPRESSOR"),
            secondary_attachments=("LASER", "EMPTY_ATTACH_SECO"),
            equipment=("FRAG", "SMOKE", "MEDKIT"),
        )
        self.assertEqual(len(raw), 8)
        w0, w1 = struct.unpack("<II", raw)
        self.assertEqual(w0 & 0x1F, 3)
        self.assertEqual((w0 >> 5) & 0x3F, 5)
        self.assertEqual((w0 >> 11) & 0x3F, 6)
        self.assertEqual((w0 >> 17) & 0x3F, 8)
        self.assertEqual((w0 >> 23) & 0x3F, 1)
        self.assertEqual(w1 & 0x3F, 4)
        self.assertEqual((w1 >> 6) & 0x3F, 9)
        self.assertEqual((w1 >> 12) & 0x3F, 12)
        self.assertEqual((w1 >> 18) & 0xF, 2)

        decoded = self.table.decode(raw)
        self.assertEqual(decoded, {
            "primary": "M4A1",
            "primary_attachments": ["RED_DOT", "SUPPRESSOR"],
            "secondary": "9MM_SUB",
            "secondary_attachments": ["LASER", "EMPTY_ATTACH_SECO"],
            "equipment": ["FRAG", "SMOKE", "MEDKIT"],
        })

    def test_encode_pads_missing_and_truncates_extra_and_handles_unknowns(self):
        raw = self.table.encode(
            "UNKNOWN_PRIMARY",
            None,
            primary_attachments=("RED_DOT",),
            secondary_attachments=(),
            equipment=("FRAG", "SMOKE", "MEDKIT", "EXTRA_IGNORED"),
        )
        w0, w1 = struct.unpack("<II", raw)
        self.assertEqual(w0 & 0x1F, 0x1F)
        self.assertEqual((w1 >> 18) & 0xF, 0xF)

        decoded = self.table.decode(raw)
        self.assertIsNone(decoded["primary"])
        self.assertIsNone(decoded["secondary"])
        self.assertEqual(decoded["primary_attachments"], ["RED_DOT", "EMPTY_ATTACH_PRIM"])
        self.assertEqual(decoded["secondary_attachments"], ["EMPTY_ATTACH_SECO", "EMPTY_ATTACH_SECO"])
        self.assertEqual(decoded["equipment"], ["FRAG", "SMOKE", "MEDKIT"])

    @unittest.skipUnless(REAL_WEAPONS_JSON.is_file(), "weapons.json not present")
    def test_real_weapons_json_default_loadouts_roundtrip(self):
        table = loadout_codec.Table(REAL_WEAPONS_JSON)
        self.assertTrue(table.defaults)
        for name, hex_str in table.defaults.items():
            d = table.decode(bytes.fromhex(hex_str))
            back = table.encode(
                d["primary"],
                d["secondary"],
                d["primary_attachments"],
                d["secondary_attachments"],
                d["equipment"],
            )
            self.assertEqual(back.hex(), hex_str.lower(), name)


class TagFormatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old_env = os.environ.get("FTB2_TAG_FORMAT")
        os.environ.pop("FTB2_TAG_FORMAT", None)

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop("FTB2_TAG_FORMAT", None)
        else:
            os.environ["FTB2_TAG_FORMAT"] = self.old_env
        self.tmp.cleanup()

    def test_path_uses_env_override(self):
        custom = self.root / "custom-tag.json"
        os.environ["FTB2_TAG_FORMAT"] = str(custom)
        self.assertEqual(tag_format.path(self.root / "bots"), custom)

    def test_path_finds_ancestor_logs_dir_or_falls_back_to_parent(self):
        # With logs/ dir in an ancestor within 3 parents
        pkg = self.root / "pkg"
        (pkg / "logs").mkdir(parents=True)
        bots = pkg / "app" / "bots"
        bots.mkdir(parents=True)
        self.assertEqual(tag_format.path(bots), pkg.resolve() / tag_format.NAME)

        # Without any logs/ dir in self or 3 parents -> falls back to here.parent / NAME
        isolated = self.root / "a" / "b" / "c" / "d" / "bots"
        isolated.mkdir(parents=True)
        self.assertEqual(tag_format.path(isolated), isolated.resolve().parent / tag_format.NAME)

    def test_say_and_patched_lifecycle_fresh_closed_stale_and_corrupt(self):
        pkg = self.root / "pkg"
        (pkg / "logs").mkdir(parents=True)
        bots = pkg / "bots"
        bots.mkdir()

        # Missing file -> False
        self.assertFalse(tag_format.patched(bots))

        # say(..., True) -> fresh file with open=True, no leftover .tmp
        tag_format.say(pkg, True, now=1234.5)
        target = pkg / tag_format.NAME
        self.assertTrue(target.is_file())
        self.assertFalse(target.with_suffix(".tmp").exists())
        data = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(data, {"t": 1234.5, "open": True})

        mtime = os.stat(target).st_mtime
        self.assertTrue(tag_format.patched(bots, now=mtime + 5.0))
        self.assertTrue(tag_format.patched(bots, now=mtime + tag_format.MAX_AGE_S))
        # Stale (> MAX_AGE_S) -> False
        self.assertFalse(tag_format.patched(bots, now=mtime + tag_format.MAX_AGE_S + 0.1))

        # say(..., False) -> False even when fresh
        tag_format.say(pkg, False)
        self.assertFalse(tag_format.patched(bots, now=time.time()))

        # Corrupt JSON or non-dict JSON -> False
        target.write_text("{not json", encoding="utf-8")
        self.assertFalse(tag_format.patched(bots, now=time.time()))
        target.write_text("[]", encoding="utf-8")
        self.assertFalse(tag_format.patched(bots, now=time.time()))


if __name__ == "__main__":
    unittest.main()

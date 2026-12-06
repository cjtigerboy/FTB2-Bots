"""FTB243: the clan tag goes out in PersonaState field 5; no tag leaves the Persona as before."""
import unittest

from ftb2proto import client as C
from ftb2proto import schema


class ClanWireTests(unittest.TestCase):
    def test_default_persona_is_unchanged(self):
        before = C.persona_object(1, 100, 'Viper21', 0x80000100, 101)
        self.assertEqual(C.persona_object(1, 100, 'Viper21', 0x80000100, 101, clan=b''), before)

    def test_tag_lands_in_field_5(self):
        raw = 'KöS™'.encode('utf-8')
        msg = C.persona_object(1, 100, 'Viper21', 0x80000100, 101, clan=raw)
        field = schema.encode_value(1, 5, raw)
        self.assertEqual(len(field), 16)
        self.assertIn(field, msg)
        self.assertIn(schema.encode_value(1, 4, 'Viper21'), msg)


if __name__ == '__main__':
    unittest.main()

"""The messages as written to the log"""
import unittest

import messages
from settings import SettingType


class TestRepr(unittest.TestCase):
    def test_fields_are_shown(self):
        self.assertEqual(repr(messages.HelloResponse(True)), "HelloResponse(status='OK', debug_mode=True)")
        self.assertEqual(repr(messages.GetShelfAddressResponse("a.local", None)),
                         "GetShelfAddressResponse(shelf_address='a.local', rest_api_address=None)")

    def test_no_fields(self):
        self.assertEqual(repr(messages.TagReaderRebooted()), "TagReaderRebooted")

    def test_own_repr_gets_the_class_name(self):
        self.assertEqual(repr(messages.SetDebugMode(True)), "SetDebugMode(enabled=True)")

    def test_secrets_are_hidden(self):
        self.assertNotIn("secret", repr(messages.UpdateSetting(SettingType.BAMBU_API_KEY, "secret")))
        self.assertNotIn("secret", repr(messages.UpdatePrinterSettings("01P", "host", "secret", True)))
        self.assertIn("x.local", repr(messages.UpdateSetting(SettingType.SHELF_ADDRESS, "x.local")))

    def test_long_lists_are_counted(self):
        self.assertEqual(repr(messages.GetFilamentsResponse(list(range(10)))), "GetFilamentsResponse(filaments=<10 items>)")


if __name__ == "__main__":
    unittest.main()

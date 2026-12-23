import unittest

from readerapi import ReaderAPI, ipv4_address


class TestIPv4Address(unittest.TestCase):
    def test_name_is_resolved_to_ipv4(self):
        self.assertEqual(ipv4_address("localhost"), "127.0.0.1")

    def test_address_is_kept(self):
        self.assertEqual(ipv4_address("192.0.2.136"), "192.0.2.136")

    def test_unresolvable_name_is_kept(self):
        self.assertEqual(ipv4_address("bambootags.invalid"), "bambootags.invalid")

    def test_base_url(self):
        self.assertEqual(ReaderAPI("localhost").base_url(), "http://127.0.0.1:8000")
        self.assertEqual(ReaderAPI("localhost:8080").base_url(), "http://127.0.0.1:8080")


if __name__ == "__main__":
    unittest.main()

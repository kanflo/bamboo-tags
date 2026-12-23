import logging
import unittest
from unittest import mock

import requests

import readerapi
from readerapi import ReaderAPI, ShelfSession, ipv4_address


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


class TestLocalNetworkHint(unittest.TestCase):
    BLOCKED = requests.ConnectionError("Failed to establish a new connection: [Errno 65] No route to host")

    def setUp(self):
        readerapi._blocked_logged = False
        self.addCleanup(setattr, readerapi, "_blocked_logged", False)
        platform = mock.patch.object(readerapi.sys, "platform", "darwin")
        platform.start()
        self.addCleanup(platform.stop)

    def request(self, session: ShelfSession, result):
        with mock.patch.object(requests.Session, "request", side_effect=[result]):
            try:
                session.get("http://192.0.2.136:8000/ping")
            except requests.ConnectionError:
                pass

    def hints(self, results) -> int:
        session = ShelfSession()
        with self.assertLogs("readerapi", level=logging.WARNING) as logs:
            logging.getLogger("readerapi").warning("start")
            for result in results:
                self.request(session, result)
        return sum("Local Network" in line for line in logs.output)

    def test_logged_once(self):
        self.assertEqual(self.hints([self.BLOCKED] * 3), 1)

    def test_logged_again_after_an_answer(self):
        self.assertEqual(self.hints([self.BLOCKED, mock.Mock(), self.BLOCKED]), 2)

    def test_not_for_other_errors(self):
        self.assertEqual(self.hints([requests.ConnectionError("Connection refused")]), 0)


if __name__ == "__main__":
    unittest.main()

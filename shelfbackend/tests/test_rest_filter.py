"""The REST API's filter of requests from other shelves, and its access log filter"""
import logging
import time
import unittest

import app_rest
import messages


class FakeClient:
    """Answers GetShelfAddress with address, and counts the questions"""
    def __init__(self, address: str):
        self.address = address
        self.calls = 0

    def exchange_message(self, message):
        self.calls += 1
        return messages.GetShelfAddressResponse(self.address, None)


class TestShelfFilter(unittest.TestCase):
    def setUp(self):
        self.saved_client = app_rest.shelf_client
        self.client = FakeClient("127.0.0.1:8000")
        app_rest.shelf_client = self.client
        self.filter = app_rest.ShelfFilter()
        logging.disable(logging.WARNING)

    def tearDown(self):
        app_rest.shelf_client = self.saved_client
        logging.disable(logging.NOTSET)

    def age(self, seconds: float):
        self.filter._refreshed = time.time() - seconds

    def test_our_shelf(self):
        self.assertTrue(self.filter.allowed("127.0.0.1"))
        self.assertTrue(self.filter.allowed("127.0.0.1"))
        self.assertEqual(self.client.calls, 1)

    def test_other_shelf_checked_again_after_a_second(self):
        self.assertTrue(self.filter.allowed("127.0.0.1"))
        self.assertFalse(self.filter.allowed("10.9.9.9"))
        self.assertEqual(self.client.calls, 1)
        self.age(2)
        self.assertFalse(self.filter.allowed("10.9.9.9"))
        self.assertEqual(self.client.calls, 2)

    def test_chosen_shelf_gets_through(self):
        self.assertTrue(self.filter.allowed("127.0.0.1"))
        self.client.address = "10.9.9.9:8000"
        self.age(2)
        self.assertTrue(self.filter.allowed("10.9.9.9"))

    def test_previous_shelf_refused_after_refresh(self):
        self.assertTrue(self.filter.allowed("127.0.0.1"))
        self.client.address = "10.9.9.9:8000"
        self.age(11)
        self.assertFalse(self.filter.allowed("127.0.0.1"))


class TestAccessLogFilter(unittest.TestCase):
    def setUp(self):
        self.filter = app_rest.HeartbeatRequestFilter()
        self.saved_level = logging.getLogger().level
        logging.getLogger().setLevel(logging.INFO)

    def tearDown(self):
        logging.getLogger().setLevel(self.saved_level)

    def passes(self, line: str) -> bool:
        return self.filter.filter(logging.LogRecord("werkzeug", logging.INFO, "", 0, line, None, None))

    def test_heartbeats_and_refused_requests_are_debug(self):
        self.assertFalse(self.passes('10.0.0.5 - - [x] "GET /heartbeat HTTP/1.1" 200 -'))
        self.assertFalse(self.passes('10.0.0.5 - - [x] "GET /tagfound?slot=1 HTTP/1.1" 403 -'))
        self.assertFalse(self.passes('10.0.0.5 - - [x] "POST /health HTTP/1.1" 200 -'))
        self.assertFalse(self.passes('10.0.0.5 - - [x] "POST /health HTTP/1.1" 403 -'))

    def test_other_requests_are_info(self):
        self.assertTrue(self.passes('10.0.0.5 - - [x] "GET /tagfound?slot=1 HTTP/1.1" 200 -'))


if __name__ == "__main__":
    unittest.main()

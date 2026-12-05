"""The shelf's health report: the REST API passes it on, the backend keeps it and logs crashes and
errors, the web app shows it"""
import logging
import unittest

import app_rest
import messages
from tests.helpers import make_backend
from webapp.developerdialog import format_duration, health_lines


def report(**fields) -> dict:
    """A health report as the shelf sends it, see esp32-tags/main/health.c"""
    r = {
        "version": "20261205-abc123", "idf_version": "v5.4.4", "uptime_s": 600,
        "reset_reason": "power on", "starts": 1, "panics": 0, "watchdogs": 0, "brownouts": 0,
        "heap_free": 150000, "heap_min_free": 120000, "heap_largest_block": 100000,
        "stack_free_min": {"heartbeat": 5000, "led_task": 900, "rc522": 1200},
        "wifi_rssi": -60, "wifi_disconnects": 0, "wifi_last_disconnect_reason": 0, "mutex_timeouts": 0,
        "slots": [{"tags_read": 1, "read_errors": 0} for _ in range(4)],
    }
    r.update(fields)
    return r


class TestBackendHealth(unittest.TestCase):
    def setUp(self):
        self.backend = make_backend()

    def send(self, r: dict) -> list[str]:
        """Handle a report, return the warnings logged"""
        with self.assertLogs("app_backend", level=logging.DEBUG) as logs:
            self.backend.handle_message(None, messages.ShelfHealth(r), False)
        self.assertIsInstance(self.backend.sent[-1], messages.BackendResponse)
        return [line for line in logs.output if line.startswith("WARNING")]

    def test_kept_and_answered(self):
        self.send(report())
        self.backend.handle_message(None, messages.GetShelfHealth(), False)
        response = self.backend.sent[-1]
        self.assertIsInstance(response, messages.ShelfHealthResponse)
        self.assertEqual(response.report["uptime_s"], 600)
        self.assertIsNotNone(response.received_at)

    def test_none_before_a_report(self):
        self.backend.handle_message(None, messages.GetShelfHealth(), False)
        self.assertIsNone(self.backend.sent[-1].report)

    def test_crash_logged_once(self):
        warnings = self.send(report(reset_reason="panic", starts=3, panics=2))
        self.assertEqual(len(warnings), 1)
        self.assertIn("panic", warnings[0])
        self.assertEqual(self.send(report(reset_reason="panic", starts=3, panics=2, uptime_s=900)), [])

    def test_planned_restart_not_logged(self):
        self.assertEqual(self.send(report(reset_reason="restart")), [])

    def test_new_errors_logged(self):
        self.send(report())
        slots = [{"tags_read": 1, "read_errors": 0} for _ in range(4)]
        slots[2]["read_errors"] = 3
        warnings = self.send(report(uptime_s=900, mutex_timeouts=1, wifi_disconnects=2, slots=slots))
        self.assertEqual(len(warnings), 1)
        for text in ("1 tag reader mutex timeouts", "2 WiFi disconnects", "3 read errors in slot 2"):
            self.assertIn(text, warnings[0])

    def test_counters_restart_with_the_shelf(self):
        self.send(report(uptime_s=9000, wifi_disconnects=5))
        # Fewer disconnects after a restart are not new ones, and a lower uptime is a new start
        self.assertEqual(self.send(report(uptime_s=60, wifi_disconnects=1, reset_reason="restart")), [])

    def test_odd_report_does_not_break(self):
        self.send({"slots": "x", "uptime_s": "y"})
        self.send({"slots": [None, 1], "stack_free_min": []})


class FakeClient:
    def __init__(self):
        self.messages: list = []

    def exchange_message(self, message):
        self.messages.append(message)
        if isinstance(message, messages.GetShelfAddress):
            return messages.GetShelfAddressResponse("127.0.0.1:8000", None)
        return messages.BackendResponse()


class TestRestHealth(unittest.TestCase):
    def setUp(self):
        self.saved_client = app_rest.shelf_client
        self.saved_filter = app_rest.shelf_filter
        self.client = FakeClient()
        app_rest.shelf_client = self.client
        app_rest.shelf_filter = app_rest.ShelfFilter()
        self.http = app_rest.app.test_client()
        logging.disable(logging.ERROR)

    def tearDown(self):
        app_rest.shelf_client = self.saved_client
        app_rest.shelf_filter = self.saved_filter
        logging.disable(logging.NOTSET)

    def test_report_passed_on(self):
        response = self.http.post("/health", json=report(), environ_base={"REMOTE_ADDR": "127.0.0.1"})
        self.assertEqual(response.get_data(as_text=True), "OK")
        sent = [m for m in self.client.messages if isinstance(m, messages.ShelfHealth)]
        self.assertEqual(sent[0].report["uptime_s"], 600)

    def test_not_json(self):
        response = self.http.post("/health", data="nope", environ_base={"REMOTE_ADDR": "127.0.0.1"})
        self.assertEqual(response.get_data(as_text=True), "NOK")

    def test_other_shelf_refused(self):
        response = self.http.post("/health", json=report(), environ_base={"REMOTE_ADDR": "10.9.9.9"})
        self.assertEqual(response.status_code, 403)


class TestHealthLines(unittest.TestCase):
    def rows(self, r: dict) -> dict[str, tuple[str, bool]]:
        return {label: (value, warning) for label, value, warning in health_lines(r, 1000.0, 1060.0)}

    def test_healthy(self):
        rows = self.rows(report())
        self.assertEqual(rows["Uptime"], ("11 min", False))
        self.assertEqual(rows["Since power on"], ("1 starts, no crashes", False))
        # Tightest stack first, under 512 bytes is a warning
        self.assertTrue(rows["Stack headroom"][0].startswith("led_task 900"))
        self.assertFalse(rows["Stack headroom"][1])
        self.assertFalse(any(warning for _, warning in rows.values()))

    def test_problems_are_warnings(self):
        slots = [{"tags_read": 1, "read_errors": 0} for _ in range(4)]
        slots[0]["read_errors"] = 2
        rows = self.rows(report(reset_reason="task watchdog", watchdogs=1, wifi_disconnects=3,
                                stack_free_min={"led_task": 300}, slots=slots))
        for label in ("Started by", "Since power on", "WiFi", "Stack headroom", "Tags read"):
            self.assertTrue(rows[label][1], label)
        self.assertIn("1: 1 (2 failed)", rows["Tags read"][0])

    def test_durations(self):
        self.assertEqual(format_duration(42), "42 s")
        self.assertEqual(format_duration(7500), "2 h 5 min")
        self.assertEqual(format_duration(3 * 86400 + 4 * 3600), "3 d 4 h")


if __name__ == "__main__":
    unittest.main()

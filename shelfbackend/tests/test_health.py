"""The shelf's health report: the REST API passes it on, the backend keeps it and logs crashes and
errors, the web app shows it"""
import json
import logging
import os
import tempfile
import time
import unittest

import app_rest
import messages
import readerapi
from bambooconfig import cfg
from tests.helpers import make_backend
from webapp.backendlink import BackendLink, LOST_CONNECTION_GRACE
from webapp.developerdialog import stack_entries, crash_lines, crash_report, format_duration, health_lines

CRASH = {"task": "led_task", "pc": "0x42001234", "backtrace": ["0x42001234", "0x42005678"],
         "backtrace_corrupted": False, "exc_cause": 29, "exc_vaddr": "0x00000010", "elf_sha256": "0123456789"}


def report(**fields) -> dict:
    """A health report as the shelf sends it, see esp32-tags/main/health.c"""
    r = {
        "version": "20261205-abc123", "idf_version": "v5.4.4", "uptime_s": 600,
        "reset_reason": "power on", "starts": 1, "panics": 0, "watchdogs": 0, "brownouts": 0,
        "heap_free": 150000, "heap_min_free": 120000, "heap_largest_block": 100000,
        "stack_free_min": {"heartbeat": 5000, "led_task": 900, "rc522": 1200},
        "wifi_rssi": -60, "wifi_disconnects": 0, "wifi_last_disconnect_reason": 0, "mutex_timeouts": 0,
        "crash": None, "slots": [{"tags_read": 1, "read_errors": 0} for _ in range(4)],
    }
    r.update(fields)
    return r


class TestBackendHealth(unittest.TestCase):
    def setUp(self):
        self.data_dir = tempfile.TemporaryDirectory()
        self.saved_data_dir = cfg.data_dir
        cfg.data_dir = self.data_dir.name
        self.backend = make_backend()

    def tearDown(self):
        cfg.data_dir = self.saved_data_dir
        self.data_dir.cleanup()

    def send(self, r: dict) -> list[str]:
        """Handle a report, return the warnings logged"""
        with self.assertLogs("app_backend", level=logging.DEBUG) as logs:
            self.backend.handle_message(None, messages.ShelfHealth(r), False)
        self.assertIsInstance(self.backend.sent[-1], messages.BackendResponse)
        return [line for line in logs.output if line.startswith("WARNING")]

    def test_counters_reset(self):
        r = report()
        r.update({"starts": 9, "panics": 3})
        self.send(r)
        self.backend.handle_message(None, messages.ResetShelfCounters(), False)
        self.assertEqual(self.backend.sent[-1].status, "OK")
        # Kept over a restart of the backend
        self.assertEqual(self.backend.load_shelf_counters_reset()["panics"], 3)
        self.backend.handle_message(None, messages.GetShelfHealth(), False)
        response = self.backend.sent[-1]
        self.assertEqual(response.counters_reset["starts"], 9)
        rows = {label: value for label, value, _ in health_lines(response.report, response.received_at, time.time(), response.counters_reset)}
        label = next(label for label in rows if label.startswith("Since "))
        self.assertNotEqual(label, "Since power on")
        self.assertEqual(rows[label], "0 restarts, no crashes")

        # A crash after the reset
        r = report()
        r.update({"starts": 10, "panics": 4, "uptime_s": 5, "reset_reason": "panic"})
        self.send(r)
        rows = {label: value for label, value, _ in health_lines(r, time.time(), time.time(), self.backend.shelf_counters_reset)}
        self.assertEqual(rows[label], "1 restart, 1 panic")

    def test_counters_reset_dropped_at_power_off(self):
        r = report()
        r.update({"starts": 9, "panics": 3})
        self.send(r)
        self.backend.reset_shelf_counters()
        r = report()
        r.update({"starts": 1, "uptime_s": 5})
        self.send(r)
        self.assertIsNone(self.backend.shelf_counters_reset)
        self.assertIsNone(self.backend.load_shelf_counters_reset())

    def reader_report(self, errors: int, disabled: int, **fields) -> dict:
        slots = [{"tags_read": 1, "read_errors": 0, "reader": "ok", "reader_errors": 0, "disabled_count": 0}
                 for _ in range(4)]
        slots[1].update({"reader_errors": errors, "disabled_count": disabled})
        return report(slots=slots, **fields)

    def readers_row(self, r: dict) -> tuple[str, bool]:
        response_reset = self.backend.reader_counters_reset
        return next((value, warning) for label, value, warning in health_lines(r, time.time(), time.time(), None, response_reset)
                    if label == "Readers")

    def test_reader_counters_reset(self):
        r = self.reader_report(5, 2)
        self.send(r)
        self.assertIn("2 ok (disabled 2x, 5 errors)", self.readers_row(r)[0])
        self.backend.handle_message(None, messages.ResetReaderCounters(), False)
        self.assertEqual(self.backend.sent[-1].status, "OK")
        # Kept over a restart of the backend, and answered
        self.assertEqual(self.backend.load_reader_counters_reset()["slots"][1], {"reader_errors": 5, "disabled_count": 2})
        self.backend.handle_message(None, messages.GetShelfHealth(), False)
        self.assertEqual(self.backend.sent[-1].reader_counters_reset["slots"][1]["reader_errors"], 5)
        value, warning = self.readers_row(r)
        self.assertTrue(value.startswith("1 ok, 2 ok, 3 ok, 4 ok; faults since "), value)
        self.assertFalse(warning)

        # More errors after the reset
        r = self.reader_report(7, 2, uptime_s=900)
        self.send(r)
        self.assertIn("2 ok (2 errors)", self.readers_row(r)[0])

    def test_reader_counters_reset_dropped_at_restart(self):
        self.send(self.reader_report(5, 2, starts=3))
        self.backend.reset_reader_counters()
        # The shelf restarted, without a crash: its readers count from 0 again
        r = self.reader_report(1, 0, starts=4, uptime_s=5)
        self.send(r)
        self.assertIsNone(self.backend.reader_counters_reset)
        self.assertIsNone(self.backend.load_reader_counters_reset())
        self.assertIn("2 ok (1 errors)", self.readers_row(r)[0])

    def test_reader_counters_reset_without_report(self):
        self.backend.handle_message(None, messages.ResetReaderCounters(), False)
        self.assertEqual(self.backend.sent[-1].status, "No report")

    def test_counters_reset_without_report(self):
        self.backend.handle_message(None, messages.ResetShelfCounters(), False)
        self.assertEqual(self.backend.sent[-1].status, "No report")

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

    def test_crash_logged_and_kept(self):
        warnings = self.send(report(reset_reason="panic", panics=1, crash=CRASH))
        self.assertTrue(any("led_task" in w and "0x42001234 0x42005678" in w for w in warnings))
        # The shelf erases its core dump after this report, the backend keeps the crash
        self.send(report(uptime_s=900))
        self.backend.handle_message(None, messages.GetShelfHealth(), False)
        last_crash = self.backend.sent[-1].last_crash
        self.assertEqual(last_crash["crash"]["task"], "led_task")
        self.assertEqual(last_crash["version"], "20261205-abc123")

    def test_crash_kept_over_restarts(self):
        self.send(report(reset_reason="panic", panics=1, crash=CRASH))
        self.assertEqual(self.backend.load_shelf_crash()["crash"], CRASH)

    def test_no_crash_file(self):
        self.assertIsNone(self.backend.load_shelf_crash())

    def test_corrupt_crash_file(self):
        with open(cfg.shelf_crash_file, "w") as f:
            f.write("{not json")
        with self.assertLogs("app_backend", level=logging.ERROR):
            self.assertIsNone(self.backend.load_shelf_crash())
        with open(cfg.shelf_crash_file, "w") as f:
            json.dump([1, 2], f)
        self.assertIsNone(self.backend.load_shelf_crash())

    def test_odd_report_does_not_break(self):
        self.send({"slots": "x", "uptime_s": "y"})
        self.send({"slots": [None, 1], "stack_free_min": []})
        self.send({"crash": {"backtrace": "x"}})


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
        self.assertEqual(rows["Since power on"], ("1 start, no crashes", False))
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

    def test_crash_rows(self):
        now = time.time()
        rows = crash_lines({"crash": CRASH, "received_at": now - 3600, "version": "v1"}, now)
        self.assertEqual(rows[0][0], "Last crash")
        self.assertIn("task led_task at 0x42001234", rows[0][1])
        self.assertTrue(rows[0][2])
        self.assertEqual(rows[1], ("Backtrace", "0x42001234 0x42005678", False))
        # Older than a day is not a warning
        self.assertFalse(crash_lines({"crash": CRASH, "received_at": now - 2 * 86400}, now)[0][2])
        self.assertEqual(crash_lines(None, now), [("Last crash", "none reported", False)])

    def test_crash_report(self):
        received_at = time.mktime((2026, 12, 11, 14, 2, 3, 0, 0, -1))
        name, text = crash_report({"crash": CRASH, "received_at": received_at, "version": "20261205-abc123"})
        self.assertEqual(name, "shelf-crash-20261211-140203.txt")
        self.assertIn("Task:      led_task", text)
        self.assertIn("xtensa-esp32s3-elf-addr2line -pfiaC -e release/bambootags-20261205-abc123.elf 0x42001234 0x42005678", text)
        self.assertIn('"exc_cause": 29', text)

    def test_crash_report_without_backtrace(self):
        name, text = crash_report({"crash": {"task": "main"}})
        self.assertEqual(name, "shelf-crash-unknown.txt")
        self.assertIn("Backtrace: none", text)
        self.assertNotIn("addr2line", text)

    def test_durations(self):
        self.assertEqual(format_duration(42), "42 s")
        self.assertEqual(format_duration(7500), "2 h 5 min")
        self.assertEqual(format_duration(3 * 86400 + 4 * 3600), "3 d 4 h")


if __name__ == "__main__":
    unittest.main()


class TestStackEntries(unittest.TestCase):
    def test_only_low_tasks_marked(self):
        r = report()
        r["stack_free_min"] = {"httpd": 260, "led_task": 900, "main": 2000}
        self.assertEqual(stack_entries(r), [("httpd", 260, True), ("led_task", 900, False), ("main", 2000, False)])

    def test_missing(self):
        r = report()
        r.pop("stack_free_min", None)
        self.assertEqual(stack_entries(r), [])


class TestLostConnectionBanner(unittest.TestCase):
    def test_waits_for_a_restart(self):
        link = BackendLink()
        link.connected = False
        link.disconnected_since = time.time() - 3
        self.assertFalse(link.connection_lost)
        link.disconnected_since = time.time() - LOST_CONNECTION_GRACE - 1
        self.assertTrue(link.connection_lost)
        link._set_connected(True)
        self.assertFalse(link.connection_lost)
        self.assertIsNone(link.disconnected_since)


class TestCrashShelf(unittest.TestCase):
    def test_asks_for_sure_and_waits(self):
        calls: list[tuple[str, dict|None]] = []

        class Response:
            def raise_for_status(self):
                pass

        class Session:
            def get(self, url, params=None, timeout=None):
                calls.append((url, params))
                return Response()

        api = readerapi.ReaderAPI("fakeshelf-one.invalid:8000")
        api.session = Session()
        waited: list[bool] = []
        api._wait_for_restart = lambda timeout=30: waited.append(True) or True
        self.assertTrue(api.crash_reader())
        self.assertEqual(calls, [("http://fakeshelf-one.invalid:8000/crash", {"sure": "yes"})])
        self.assertEqual(waited, [True])


class TestNetworkRestarts(unittest.TestCase):
    def test_counted_with_the_crashes(self):
        r = report()
        r.update({"starts": 3, "network_restarts": 2})
        rows = {label: (value, warning) for label, value, warning in health_lines(r, 1000.0, 1060.0)}
        self.assertEqual(rows["Since power on"], ("3 starts, 2 network restarts", True))

    def test_logged_by_the_backend(self):
        backend = make_backend()
        with tempfile.TemporaryDirectory() as data_dir:
            saved, cfg.data_dir = cfg.data_dir, data_dir
            try:
                backend.handle_message(None, messages.ShelfHealth(report()), False)
                r = report()
                r.update({"starts": 2, "uptime_s": 5, "reset_reason": "software", "network_restarts": 1})
                with self.assertLogs("app_backend", level=logging.WARNING) as logs:
                    backend.handle_message(None, messages.ShelfHealth(r), False)
            finally:
                cfg.data_dir = saved
        self.assertIn("did not answer it", logs.output[0])

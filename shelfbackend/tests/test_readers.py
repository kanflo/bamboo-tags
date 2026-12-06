"""Tag readers that fail over and over: their state from the shelf, through the REST API and the
backend to the web app"""
import logging
import unittest

import app_rest
import messages
from datatypes.shelf import FilamentShelf, SHELF_SLOT_COUNT
from datatypes.slot import READER_DISABLED, READER_OK
from tests.helpers import make_backend
from tests.test_health import FakeClient, report
from webapp.developerdialog import health_lines
from webapp.mainpage import slot_view


class TestBackendReaders(unittest.TestCase):
    def setUp(self):
        self.backend = make_backend()
        self.backend.shelf = FilamentShelf(SHELF_SLOT_COUNT)

    def test_state_kept_and_pushed(self):
        before = self.backend.shelf.last_update
        with self.assertLogs("app_backend", level=logging.WARNING) as logs:
            self.backend.handle_message(None, messages.ReaderStateChanged(2, READER_DISABLED), False)
        self.assertIn("slot 2 is disabled", logs.output[0])
        slot = self.backend.shelf.slot(2)
        self.assertEqual(slot.reader_state, READER_DISABLED)
        self.assertGreater(slot.reader_state_since, 0)
        self.assertGreaterEqual(self.backend.shelf.last_update, before)
        self.assertIsInstance(self.backend.sent[-1], messages.BackendResponse)

    def test_disabled_by_user(self):
        with self.assertLogs("app_backend", level=logging.WARNING) as logs:
            self.backend.handle_message(None, messages.ReaderStateChanged(1, READER_DISABLED, True), False)
        self.assertIn("slot 1 was disabled by the user", logs.output[0])
        self.assertNotIn("failed", logs.output[0])
        self.assertEqual(self.backend.shelf.slot(1).reader_state, READER_DISABLED)

    def test_disabled_by_user_in_status(self):
        with self.assertLogs("app_backend", level=logging.WARNING) as logs:
            self.backend.apply_shelf_tags([
                {"index": 0, "present": False, "valid": False, "reader": "disabled", "reader_by_user": True, "uid": None, "data": None},
            ])
        self.assertIn("disabled by the user", logs.output[0])

    def test_old_message_without_by_user(self):
        message = messages.ReaderStateChanged(2, READER_DISABLED)
        del message._by_user  # As pickled by an older REST API
        self.assertFalse(message.by_user)

    def test_same_state_not_logged_again(self):
        self.backend.reader_state_changed(1, READER_DISABLED)
        since = self.backend.shelf.slot(1).reader_state_since
        with self.assertNoLogs("app_backend", level=logging.INFO):
            self.backend.reader_state_changed(1, READER_DISABLED)
        self.assertEqual(self.backend.shelf.slot(1).reader_state_since, since)

    def test_unknown_state_ignored(self):
        with self.assertLogs("app_backend", level=logging.WARNING):
            self.backend.reader_state_changed(0, "broken")
        self.assertEqual(self.backend.shelf.slot(0).reader_state, READER_OK)

    def test_state_from_status(self):
        self.backend.apply_shelf_tags([
            {"index": 0, "present": False, "valid": False, "reader": "disabled", "uid": None, "data": None},
            {"index": 1, "present": False, "valid": False, "uid": None, "data": None},  # older firmware
        ])
        self.assertEqual(self.backend.shelf.slot(0).reader_state, READER_DISABLED)
        self.assertEqual(self.backend.shelf.slot(1).reader_state, READER_OK)

    def test_old_pickled_slot(self):
        slot = self.backend.shelf.slot(3)
        for attribute in ("_reader_state", "_reader_state_since"):
            if hasattr(slot, attribute):
                delattr(slot, attribute)
        self.assertEqual(slot.reader_state, READER_OK)
        self.assertEqual(slot.reader_state_since, 0)


class TestRestReaderState(unittest.TestCase):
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

    def get(self, query: str, address: str = "127.0.0.1"):
        return self.http.get(f"/readerstate?{query}", environ_base={"REMOTE_ADDR": address})

    def test_passed_on(self):
        self.assertEqual(self.get("slot=3&state=disabled").get_data(as_text=True), "OK")
        sent = [m for m in self.client.messages if isinstance(m, messages.ReaderStateChanged)]
        self.assertEqual((sent[0].slot_index, sent[0].state, sent[0].by_user), (2, "disabled", False))

    def test_by_user_passed_on(self):
        self.assertEqual(self.get("slot=1&state=disabled&by_user=1").get_data(as_text=True), "OK")
        sent = [m for m in self.client.messages if isinstance(m, messages.ReaderStateChanged)]
        self.assertTrue(sent[0].by_user)

    def test_bad_requests(self):
        for query in ("slot=3&state=broken", "slot=9&state=ok", "state=ok"):
            self.assertEqual(self.get(query).get_data(as_text=True), "NOK", query)

    def test_other_shelf_refused(self):
        self.assertEqual(self.get("slot=1&state=ok", "10.9.9.9").status_code, 403)


class TestWebReaders(unittest.TestCase):
    def test_slot_view(self):
        shelf = FilamentShelf(SHELF_SLOT_COUNT)
        shelf.slot(1).set_reader_state(READER_DISABLED)
        view = slot_view(shelf, 1, {})
        self.assertEqual((view.state, view.reader_state), ("notag", READER_DISABLED))
        self.assertGreater(view.reader_since, 0)
        # A changed reader state redraws the card
        self.assertNotEqual(view, slot_view(FilamentShelf(SHELF_SLOT_COUNT), 1, {}))

    def test_health_readers_row(self):
        slots = [{"tags_read": 0, "read_errors": 0, "reader": "ok", "reader_errors": 0, "disabled_count": 0}
                 for _ in range(4)]
        rows = {label: (value, warning) for label, value, warning in health_lines(report(slots=slots), 0, 0)}
        self.assertEqual(rows["Readers"], ("1 ok, 2 ok, 3 ok, 4 ok", False))
        slots[2].update(reader="disabled", reader_errors=14, disabled_count=2)
        rows = {label: (value, warning) for label, value, warning in health_lines(report(slots=slots), 0, 0)}
        self.assertEqual(rows["Readers"], ("1 ok, 2 ok, 3 disabled (disabled 2x, 14 errors), 4 ok", True))

    def test_no_readers_row_from_older_firmware(self):
        labels = [label for label, _, _ in health_lines(report(), 0, 0)]
        self.assertNotIn("Readers", labels)


if __name__ == "__main__":
    unittest.main()


class TestShelfRestart(unittest.TestCase):
    def test_restart_forgets_disabled_readers(self):
        """Readers disabled during a cancelled upgrade work again after the shelf's restart, which
        it does not report as a state change"""
        backend = make_backend()
        backend.shelf = FilamentShelf(SHELF_SLOT_COUNT)
        backend.ota_in_progress = False
        synced: list[bool] = []
        backend.sync_shelf_tags = lambda: synced.append(True)
        logging.disable(logging.WARNING)
        try:
            for i in range(SHELF_SLOT_COUNT):
                backend.reader_state_changed(i, READER_DISABLED)
            backend.handle_message(None, messages.TagReaderRebooted(), False)
        finally:
            logging.disable(logging.NOTSET)
        self.assertEqual([slot.reader_state for slot in backend.shelf.slots], [READER_OK] * SHELF_SLOT_COUNT)
        self.assertEqual(synced, [True])

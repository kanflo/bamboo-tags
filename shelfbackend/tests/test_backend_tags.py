"""Tags found in the shelf, written by the web app or read by the shelf"""
import logging
import time
import unittest

import messages
from datatypes.amsslot import AMSSlot
from datatypes.shelf import FilamentShelf
from datatypes.tag import Tag
from printersync import PrinterSync
from tests.helpers import make_backend

GREY = "v1/t=GFG99/c=949494ff/m=eSun/cn=Grey"
RED = "v1/t=GFL99/c=ff0000ff/m=eSun/cn=Red"


class TestTagFound(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.INFO)
        self.backend = make_backend()
        self.backend.shelf = FilamentShelf(4)
        self.backend.printer_sync = PrinterSync(4)
        self.saved_tags: list[Tag] = []
        self.backend.add_tag_to_db = lambda tag: self.saved_tags.append(tag)
        self.restarts: list[int] = []
        restart = self.backend.printer_sync.restart
        self.backend.printer_sync.restart = lambda slot_index=None: (self.restarts.append(slot_index), restart(slot_index))

    def tearDown(self):
        logging.disable(logging.NOTSET)

    def found(self, data: str):
        self.backend.handle_message(None, messages.TagFound(1, Tag("04 AA", data)), False)

    def test_new_data_is_synced(self):
        self.found(GREY)
        self.backend.led_states[1] = "ams_synced"
        self.found(RED)
        self.assertEqual(self.backend.shelf.slot(1).tag.data, RED)
        self.assertEqual(self.restarts, [1, 1])
        self.assertEqual(len(self.saved_tags), 2)
        # The LED is set again for the new filament
        self.assertIsNone(self.backend.led_states[1])

    def test_repeated_report_is_not_sent_again(self):
        # The shelf and the web app both report a written tag
        self.found(RED)
        self.backend.led_states[1] = "ams_updating"
        self.found(RED)
        self.assertEqual(self.restarts, [1])
        self.assertEqual(len(self.saved_tags), 1)
        # The shelf sets "updating" when it writes, the backend sets the LED again
        self.assertIsNone(self.backend.led_states[1])

    def test_written_over_unformatted_tag(self):
        self.backend.handle_message(None, messages.UnformattedTagFound(1, Tag("04 AA")), False)
        self.found(RED)
        self.assertEqual(self.backend.shelf.slot(1).tag.data, RED)
        self.assertEqual(self.restarts, [1])


class TestSyncAfterReport(unittest.TestCase):
    """A tag list asked for before the shelf reported a slot is older than that report"""
    def setUp(self):
        logging.disable(logging.INFO)
        self.backend = make_backend()
        self.backend.shelf = FilamentShelf(4)
        self.backend.printer_sync = PrinterSync(4)
        self.backend.add_tag_to_db = lambda tag: None

    def tearDown(self):
        logging.disable(logging.NOTSET)

    def empty(self, index: int) -> dict:
        return {"index": index, "present": False, "valid": False, "reader": "ok", "uid": None, "data": None}

    def test_tag_found_while_the_shelf_answered(self):
        # As on the shelf after a restart: the status is asked for, the shelf reads a tag and
        # reports it, then the status without it arrives
        requested_at = time.monotonic()
        self.backend.handle_message(None, messages.TagFound(2, Tag("04 AA", GREY)), False)
        self.backend.apply_shelf_tags([self.empty(i) for i in range(4)], requested_at)
        self.assertEqual(self.backend.shelf.slot(2).tag.data, GREY)

    def test_tag_removed_while_the_shelf_answered(self):
        self.backend.handle_message(None, messages.TagFound(2, Tag("04 AA", GREY)), False)
        requested_at = time.monotonic()
        self.backend.handle_message(None, messages.TagRemoved(2), False)
        status = [self.empty(i) for i in range(4)]
        status[2] = {"index": 2, "present": True, "valid": True, "reader": "ok", "uid": "04 AA", "data": GREY}
        self.backend.apply_shelf_tags(status, requested_at)
        self.assertIsNone(self.backend.shelf.slot(2).tag)

    def test_later_status_is_applied(self):
        self.backend.handle_message(None, messages.TagFound(2, Tag("04 AA", GREY)), False)
        self.backend.apply_shelf_tags([self.empty(i) for i in range(4)], time.monotonic())
        self.assertIsNone(self.backend.shelf.slot(2).tag)


class TestAMSUpdateWhileOffline(unittest.TestCase):
    def test_ams_update_does_not_set_the_printer_online(self):
        logging.disable(logging.INFO)
        self.addCleanup(logging.disable, logging.NOTSET)
        backend = make_backend()
        backend.shelf = FilamentShelf(4)
        backend.handle_message(None, messages.PrinterDisconnected(), False)
        backend.handle_message(None, messages.AMSUpdate(AMSSlot(0, True, "GFL99", "PLA", "Generic PLA", "000000FF")), False)
        self.assertFalse(backend.shelf.printer_is_connected)


if __name__ == "__main__":
    unittest.main()

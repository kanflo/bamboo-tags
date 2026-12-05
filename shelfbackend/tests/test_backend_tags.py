"""Tags found in the shelf, written by the web app or read by the shelf"""
import logging
import unittest

import messages
from datatypes.shelf import FilamentShelf
from datatypes.tag import Tag
from printersync import PrinterSync
from tests.helpers import make_backend

OLD = "v1/Me/0001/eSun/GFG99/Grey/949494ff/0/0"
NEW = "v1/Me/0001/eSun/GFL99/Red/ff0000ff/0/0"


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
        self.found(OLD)
        self.backend.led_states[1] = "ams_synced"
        self.found(NEW)
        self.assertEqual(self.backend.shelf.slot(1).tag.data, NEW)
        self.assertEqual(self.restarts, [1, 1])
        self.assertEqual(len(self.saved_tags), 2)
        # The LED is set again for the new filament
        self.assertIsNone(self.backend.led_states[1])

    def test_repeated_report_is_not_sent_again(self):
        # The shelf and the web app both report a written tag
        self.found(NEW)
        self.backend.led_states[1] = "ams_updating"
        self.found(NEW)
        self.assertEqual(self.restarts, [1])
        self.assertEqual(len(self.saved_tags), 1)
        # The shelf sets "updating" when it writes, the backend sets the LED again
        self.assertIsNone(self.backend.led_states[1])

    def test_written_over_unformatted_tag(self):
        self.backend.handle_message(None, messages.UnformattedTagFound(1, Tag("04 AA")), False)
        self.found(NEW)
        self.assertEqual(self.backend.shelf.slot(1).tag.data, NEW)
        self.assertEqual(self.restarts, [1])


if __name__ == "__main__":
    unittest.main()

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


class TestRewriteOldTags(unittest.TestCase):
    """Tags in the old format are rewritten in the new one. TODO: Remove with the old format."""
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.backend = make_backend()
        self.backend.shelf = FilamentShelf(4)
        self.backend.printer_sync = PrinterSync(4)
        self.backend.add_tag_to_db = lambda tag: None
        self.threads = []
        rewrite = self.backend.rewrite_old_tag
        self.backend.rewrite_old_tag = lambda slot_index, tag: self.threads.append(rewrite(slot_index, tag))

    def tearDown(self):
        logging.disable(logging.NOTSET)

    def found(self, data: str, slot_index: int = 1, uid: str = "04 AA"):
        self.backend.handle_message(None, messages.TagFound(slot_index, Tag(uid, data)), False)
        for thread in self.threads:
            if thread is not None:
                thread.join()

    def test_old_tag_is_rewritten(self):
        self.found("FLMNT/v1/Me/0001/eSun/GFG99/Grey/949494ff/0/0/1234/END/")
        # Slot numbers start at 1, only the same tag is written
        self.assertEqual(self.backend.reader.written, [(2, "v1/t=GFG99/c=949494ff/m=eSun/cn=Grey", "04 AA")])

    def test_new_tag_is_not_rewritten(self):
        self.found("v1/t=GFG99/c=949494ff/m=eSun")
        self.assertEqual(self.backend.reader.written, [])

    def test_not_with_old_firmware(self):
        self.backend.reader.named_tags = False
        self.found(OLD)
        self.assertEqual(self.backend.reader.written, [])

    def test_not_during_ota(self):
        self.backend.ota_in_progress = True
        self.found(OLD)
        self.assertEqual(self.backend.reader.written, [])

    def test_not_again_at_once(self):
        # Eg. the write failed and the spool was moved to another slot
        self.backend.reader.ok = False
        self.found(OLD, slot_index=1)
        self.found(OLD, slot_index=2)
        self.assertEqual(len(self.backend.reader.written), 1)

    def test_again_after_a_while(self):
        self.found(OLD, slot_index=1)
        self.backend.tag_rewrites["04 AA"] -= 61
        self.found(OLD, slot_index=2)
        self.assertEqual(len(self.backend.reader.written), 2)


if __name__ == "__main__":
    unittest.main()

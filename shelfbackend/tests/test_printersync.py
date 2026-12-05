"""Sending the tags to the printer until the AMS matches, and the slot LEDs that show it"""
import logging
import unittest

import printersync as ps
from datatypes.amsslot import AMSSlot
from datatypes.shelf import FilamentShelf
from datatypes.tag import Tag

TAG = Tag("04 AA", "v1/Me/0001/eSun/GFG99/Grey/949494ff/0/0")
T = 1000.0


def ams(loaded: bool, code: str = "GFG99", color: str = "949494FF") -> AMSSlot:
    return AMSSlot(1, loaded, code, "PETG", "x", color)


class TestPrinterSync(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.INFO)
        self.shelf = FilamentShelf(4)
        self.sync = ps.PrinterSync(4)
        self.shelf.set_slot_tag(1, TAG)

    def tearDown(self):
        logging.disable(logging.NOTSET)

    def check(self, t: float):
        return self.sync.check(self.shelf, t)

    def test_printer_offline(self):
        self.assertEqual(self.check(T), ([], {1: ps.LED_UPDATING}))

    def test_empty_ams_slot_waits_for_a_spool(self):
        self.shelf.printer_is_connected = True
        self.shelf.ams_update(ams(False, "", "00000000"))
        send, leds = self.check(T)
        self.assertEqual(send, [])
        self.assertEqual(leds[1], ps.LED_UPDATING)
        self.assertTrue(self.shelf.slot(1).is_syncing)

    def test_resend_then_error_then_synced(self):
        self.shelf.printer_is_connected = True
        self.shelf.ams_update(ams(True, "GFL99", "000000FF"))
        self.assertEqual(self.check(T), ([1], {1: ps.LED_UPDATING}))
        self.assertEqual(self.check(T + 10)[0], [])
        self.assertEqual(self.check(T + 15)[0], [1])
        self.assertEqual(self.sync.attempts(1), 2)
        self.assertEqual(self.check(T + 30)[0], [1])
        self.assertEqual(self.check(T + 44), ([], {1: ps.LED_UPDATING}))
        self.assertEqual(self.check(T + 45), ([], {1: ps.LED_ERROR}))
        # Slow retries, the LED stays error
        self.assertEqual(self.check(T + 90), ([1], {1: ps.LED_ERROR}))
        # The printer took it
        self.shelf.ams_update(ams(True))
        self.assertEqual(self.check(T + 91), ([], {1: ps.LED_SYNCED}))
        self.assertEqual(self.sync.attempts(1), 0)
        # Changed in Bambu Studio: sent again
        self.shelf.ams_update(ams(True, "GFL99", "FF0000FF"))
        self.assertEqual(self.check(T + 100), ([1], {1: ps.LED_UPDATING}))

    def test_printer_back_online(self):
        self.shelf.printer_is_connected = True
        self.shelf.ams_update(ams(True, "GFL99", "FF0000FF"))
        self.check(T)
        self.shelf.printer_is_connected = False
        self.assertEqual(self.check(T + 200), ([], {1: ps.LED_UPDATING}))
        self.shelf.printer_is_connected = True
        self.shelf.ams_update(ams(True, "GFL99", "FF0000FF"))
        self.sync.restart()
        self.assertEqual(self.check(T + 201)[0], [1])

    def test_removed_tag_has_no_led(self):
        self.shelf.clear_slot_tag(1)
        send, leds = self.check(T)
        self.assertEqual(send, [])
        self.assertNotIn(1, leds)


if __name__ == "__main__":
    unittest.main()

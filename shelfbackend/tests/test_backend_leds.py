"""The slot LEDs the backend sets on the shelf"""
import unittest

import messages
from tests.helpers import FakeReader, make_backend, run_led_thread


class TestLedOff(unittest.TestCase):
    def test_removed_tag_turns_lit_slot_off(self):
        backend = make_backend()
        backend.led_states[1] = "ams_synced"
        backend.led_queue.put((1, "ams_synced"))
        backend.handle_message(None, messages.TagRemoved(1), False)
        run_led_thread(backend)
        # The queued state of the removed tag is not sent, off is
        self.assertEqual(backend.reader.leds, [(2, "off")])

    def test_removed_tag_of_unlit_slot_sends_nothing(self):
        backend = make_backend()
        backend.handle_message(None, messages.TagRemoved(2), False)
        run_led_thread(backend)
        self.assertEqual(backend.reader.leds, [])
        self.assertIsNone(backend.led_states[2])

    def test_refused_off_is_not_retried(self):
        backend = make_backend()
        backend.reader = FakeReader(ok=False)
        backend.led_states[0] = "ams_error"
        backend.handle_message(None, messages.TagRemoved(0), False)
        run_led_thread(backend)
        self.assertEqual(backend.led_retry_at[0], 0.0)

    def test_failed_state_is_retried(self):
        backend = make_backend()
        backend.reader = FakeReader(ok=False)
        backend.led_states[3] = "ams_synced"
        backend.led_queue.put((3, "ams_synced"))
        run_led_thread(backend)
        self.assertIsNone(backend.led_states[3])
        self.assertGreater(backend.led_retry_at[3], 0.0)


if __name__ == "__main__":
    unittest.main()

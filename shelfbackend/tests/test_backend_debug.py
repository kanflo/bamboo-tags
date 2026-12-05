"""Verbose logging of the backend and of the shelf"""
import logging
import os
import tempfile
import unittest

import messages
from bambooconfig import cfg
from settings import SettingType
from tests.helpers import make_backend


class TestDebugModes(unittest.TestCase):
    def setUp(self):
        self.data_dir = tempfile.TemporaryDirectory()
        self.saved_data_dir = cfg.data_dir
        cfg.data_dir = self.data_dir.name
        self.saved_level = logging.getLogger().level
        self.backend = make_backend()
        # Shelf log levels are set in a thread, record them instead
        self.shelf_levels: list[bool] = []
        self.backend.set_reader_log_level = lambda: self.shelf_levels.append(self.backend.shelf_debug_mode)

    def tearDown(self):
        cfg.data_dir = self.saved_data_dir
        logging.getLogger().setLevel(self.saved_level)
        self.data_dir.cleanup()

    def test_backend_debug_leaves_the_shelf_alone(self):
        self.backend.handle_message(None, messages.SetDebugMode(True), False)
        self.assertEqual(self.shelf_levels, [])
        self.assertTrue(self.backend.debug_mode)

    def test_shelf_debug_mode(self):
        self.backend.handle_message(None, messages.GetShelfDebugMode(), False)
        self.assertFalse(self.backend.sent[-1].enabled)
        self.backend.handle_message(None, messages.SetShelfDebugMode(True), False)
        self.assertEqual(self.shelf_levels, [True])
        self.assertIsInstance(self.backend.sent[-1], messages.BackendResponse)
        self.backend.handle_message(None, messages.GetShelfDebugMode(), False)
        self.assertTrue(self.backend.sent[-1].enabled)

    def test_kept_over_a_restart(self):
        self.backend.handle_message(None, messages.SetDebugMode(True), False)
        self.backend.handle_message(None, messages.SetShelfDebugMode(True), False)
        self.assertTrue(os.path.exists(cfg.settings_file))
        restarted = make_backend()
        restarted.settings.load()
        restarted.load_debug_modes()
        self.assertTrue(restarted.debug_mode)
        self.assertTrue(restarted.shelf_debug_mode)

    def test_off_removes_the_setting(self):
        self.backend.handle_message(None, messages.SetDebugMode(True), False)
        self.backend.handle_message(None, messages.SetDebugMode(False), False)
        self.assertIsNone(self.backend.settings.get(SettingType.DEBUG_MODE))
        restarted = make_backend()
        restarted.settings.load()
        restarted.load_debug_modes()
        # Not set, so -v on the command line still decides
        self.assertIsNone(restarted.debug_mode)

    def test_shelf_level_set_when_the_shelf_connects(self):
        self.backend.shelf_debug_mode = True
        self.backend.log_shelf_connection = lambda connected: None
        self.backend.handle_message(None, messages.TagReaderHeartbeat(True), False)
        self.assertEqual(self.shelf_levels, [True])


if __name__ == "__main__":
    unittest.main()

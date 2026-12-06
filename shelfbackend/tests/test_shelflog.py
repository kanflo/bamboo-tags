"""The shelf log app: log lines with their level, and the rc522 debug lines only when asked for"""
import logging
import unittest

import app_shelflog


class TestShelfLogLines(unittest.TestCase):
    def logged(self, line: str, log_rc522: bool) -> list[str]:
        with self.assertLogs("shelf", level=logging.DEBUG) as logs:
            app_shelflog.log_line(line, "192.0.2.140", False, log_rc522)
            # assertLogs needs a line, this one is dropped below
            logging.getLogger("shelf").debug("end")
        return [line for line in logs.output if not line.endswith(":end")]

    def test_rc522_debug_dropped_by_default(self):
        self.assertEqual(self.logged("D (1234) rc522: Polling", False), [])

    def test_rc522_debug_logged_when_asked(self):
        self.assertEqual(self.logged("D (1234) rc522: Polling", True), ["DEBUG:shelf:D (1234) rc522: Polling"])

    def test_other_lines_kept(self):
        self.assertEqual(self.logged("I (1234) rc522: Task exited", False), ["INFO:shelf:I (1234) rc522: Task exited"])
        self.assertEqual(self.logged("D (1234) httpd_uri: GET /status", False), ["DEBUG:shelf:D (1234) httpd_uri: GET /status"])

    def test_colors_removed_before_matching(self):
        self.assertEqual(self.logged("\x1b[0;37mD (1234) rc522: Polling\x1b[0m", False), [])


class TestUnsetSetting(unittest.TestCase):
    def test_unset_switch_is_not_an_error(self):
        """The rc522 setting is asked for every few seconds and is not set until switched on"""
        import messages
        from settings import SettingType
        from tests.helpers import make_backend
        backend = make_backend()
        with self.assertNoLogs("app_backend", level=logging.WARNING):
            backend.handle_message(None, messages.GetSetting(SettingType.SHELF_LOG_RC522), False)
        self.assertIsNone(backend.sent[-1].value)

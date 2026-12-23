"""The Windows tray icon, with a stand-in for pystray, which only the Windows build has"""
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock


class FakeIcon:
    """Runs setup in a thread as pystray does, and returns from run() when stopped"""
    instance: "FakeIcon"

    def __init__(self, name, image, title, menu):
        self.name, self.image, self.title, self.menu = name, image, title, menu
        self.visible = False
        self._stopped = threading.Event()
        self.notifications: list[tuple[str, str]] = []
        FakeIcon.instance = self

    def notify(self, message, title=None):
        self.notifications.append((title, message))

    def run(self, setup):
        threading.Thread(target=setup, args=(self,), daemon=True).start()
        self._stopped.wait(5)

    def stop(self):
        self._stopped.set()


class FakeMenuItem:
    def __init__(self, text, action, default=False):
        self.text, self.action, self.default = text, action, default


fake_pystray = types.SimpleNamespace(Icon=FakeIcon, MenuItem=FakeMenuItem,
                                     Menu=type("Menu", (), {"SEPARATOR": None, "__init__": lambda self, *items: setattr(self, "items", items)}))


class TestTray(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(sys.modules, {"pystray": fake_pystray})
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("portable_win", None)
        import portable_win
        self.portable_win = portable_win
        portable_win.POLL_INTERVAL = 0.01
        self.addCleanup(sys.modules.pop, "portable_win", None)

    def item(self, text: str) -> FakeMenuItem:
        return next(i for i in FakeIcon.instance.menu.items if i is not None and i.text == text)

    def test_polls_until_quit_then_stops(self):
        polls: list[float] = []
        stopped: list[float] = []
        def quit_soon():
            time.sleep(0.1)
            self.item("Quit Bamboo Tags").action(FakeIcon.instance)
        threading.Thread(target=quit_soon, daemon=True).start()
        self.portable_win.run(lambda: polls.append(time.monotonic()), lambda: stopped.append(time.monotonic()),
                              "http://localhost:8080", Path("."))
        self.assertTrue(FakeIcon.instance.visible)
        self.assertGreater(len(polls), 2)
        self.assertEqual(len(stopped), 1)
        # Not stopped while the services were still polled
        self.assertGreaterEqual(stopped[0], polls[-1])

    def test_open_is_the_default_item(self):
        threading.Timer(0.05, lambda: FakeIcon.instance.stop()).start()
        self.portable_win.run(lambda: None, lambda: None, "http://localhost:8080", Path("."))
        self.assertTrue(self.item("Open Bamboo Tags").default)
        self.assertIn("http://localhost:8080", FakeIcon.instance.title)
        self.assertEqual(FakeIcon.instance.image.size, (256, 256))


    def test_hint_at_the_first_start_only(self):
        for first_start, expected in ((True, 1), (False, 0)):
            threading.Timer(0.05, lambda: FakeIcon.instance.stop()).start()
            self.portable_win.run(lambda: None, lambda: None, "http://localhost:8080", Path("."), first_start)
            time.sleep(0.02)
            self.assertEqual(len(FakeIcon.instance.notifications), expected)
            if expected:
                self.assertEqual(FakeIcon.instance.notifications[0][0], "Bamboo Tags runs in the tray")


if __name__ == "__main__":
    unittest.main()

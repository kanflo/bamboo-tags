"""The portable version: its launcher, folder and log files"""
import logging
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import app_portable
import bambooconfig
import journallog

BACKEND_DIR = Path(__file__).parent.parent
# Follows the launcher as a service does, then writes its process id
SERVICE = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
import app_portable
app_portable.follow_launcher(int(os.environ["BAMBOOTAGS_LAUNCHER_PORT"]))
with open(sys.argv[2], "a") as f:
    f.write(f"{os.getpid()}\\n")
time.sleep(60)
"""


def wait_for(condition, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


class TempFolderTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()


class FolderTest(TempFolderTest):
    """Restores the working directory and config, which prepare_folder() changes"""
    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        for name, value in vars(bambooconfig.cfg).items():
            self.addCleanup(setattr, bambooconfig.cfg, name, value)


class TestFolder(FolderTest):
    def test_config_data_and_logs_are_in_the_folder(self):
        config = app_portable.prepare_folder(self.folder)
        self.assertEqual(config, self.folder / "bambootags.conf")
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["bambootags.conf", "data", "logs"])
        self.assertEqual(Path(bambooconfig.cfg.settings_file).resolve(), self.folder / "data" / "settings.json")
        self.assertFalse(bambooconfig.cfg.developer_mode)

    def test_existing_config_is_kept(self):
        config = self.folder / "bambootags.conf"
        config.write_text("[general]\nlog_dir = mylogs\n")
        app_portable.prepare_folder(self.folder)
        self.assertEqual(config.read_text(), "[general]\nlog_dir = mylogs\n")
        self.assertTrue((self.folder / "mylogs").is_dir())

    def test_bad_config_is_a_launcher_error(self):
        for text in ("[web]\nport = many\n", "port = 1\n"):
            (self.folder / "bambootags.conf").write_text(text)
            with self.assertRaises(app_portable.LauncherError):
                app_portable.prepare_folder(self.folder)

    def test_folder_that_cannot_be_written(self):
        with mock.patch("shutil.copyfile", side_effect=PermissionError(13, "Permission denied", "x")):
            with self.assertRaises(app_portable.LauncherError):
                app_portable.prepare_folder(self.folder)


class TestMacApp(FolderTest):
    def test_folder_is_in_the_library_and_made(self):
        with mock.patch.object(app_portable, "MAC_APP", True), mock.patch.dict(os.environ, {"HOME": str(self.folder)}):
            folder = app_portable.default_folder()
            self.assertEqual(folder, self.folder / "Library" / "Application Support" / "BambooTags")
            app_portable.prepare_folder(folder)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["bambootags.conf", "data", "logs"])


class TestOneAtATime(TempFolderTest):
    def test_lock(self):
        first = app_portable.lock(self.folder / "lock")
        self.assertIsNotNone(first)
        self.assertIsNone(app_portable.lock(self.folder / "lock"))
        first.close()
        again = app_portable.lock(self.folder / "lock")
        self.assertIsNotNone(again)
        again.close()

    def test_port_in_use(self):
        for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
            with socket.socket(socket.AF_INET, kind) as s:
                s.bind(("127.0.0.1", 0))
                if kind == socket.SOCK_STREAM:
                    s.listen()
                port = s.getsockname()[1]
                self.assertFalse(app_portable.port_is_free("127.0.0.1", port, kind))
            self.assertTrue(app_portable.port_is_free("127.0.0.1", port, kind))


class TestLauncher(TempFolderTest):
    def launcher(self, code: str) -> app_portable.Launcher:
        self.pids = self.folder / "pids"
        command = [sys.executable, "-c", code, str(BACKEND_DIR), str(self.pids)]
        launcher = app_portable.Launcher({"test": command}, str(self.folder), restart_delay=0.1)
        self.addCleanup(launcher.server.close)
        return launcher

    def started(self) -> int:
        return len(self.pids.read_text().splitlines()) if self.pids.exists() else 0

    def test_starts_again_and_stops(self):
        launcher = self.launcher(SERVICE)
        with self.assertLogs("launcher", level=logging.INFO):
            launcher.poll()
            self.assertTrue(wait_for(lambda: self.started() == 1))
            launcher.processes["test"].kill()

            def restarted() -> bool:
                launcher.poll()
                return self.started() == 2
            self.assertTrue(wait_for(restarted))
            process = launcher.processes["test"]
            launcher.stop()
        self.assertIsNotNone(process.returncode)

    def test_service_exits_when_the_launcher_is_gone(self):
        launcher = self.launcher(SERVICE)
        with self.assertLogs("launcher", level=logging.INFO):
            launcher.poll()
            process = launcher.processes["test"]
            self.addCleanup(process.kill)
            self.assertTrue(wait_for(lambda: self.started() == 1 and launcher.connections))
            # What the system does when the launcher is killed
            for connection in launcher.connections:
                connection.close()
            try:
                self.assertEqual(process.wait(10), 0)
            except subprocess.TimeoutExpired:
                self.fail("The service still runs")

    def test_crash_output_is_logged(self):
        launcher = self.launcher("raise RuntimeError('broken 🔴')")
        with self.assertLogs("launcher", level=logging.INFO) as logs:
            launcher.poll()
            self.assertTrue(wait_for(lambda: any("[test] RuntimeError" in line for line in logs.output)))
            launcher.stop()


class TestLogFile(TempFolderTest):
    def test_service_logs_to_its_file(self):
        root = logging.getLogger()
        handlers, level = list(root.handlers), root.level
        with mock.patch.dict(os.environ, {"BAMBOOTAGS_LOG_DIR": str(self.folder)}):
            journallog.setup("bambootags-backend")
        added = [h for h in root.handlers if h not in handlers]
        try:
            logging.getLogger("test").info("🔵 Started")
        finally:
            root.setLevel(level)
            for handler in added:
                root.removeHandler(handler)
                handler.close()
        self.assertEqual(len(added), 1)
        self.assertIn("🔵 Started", (self.folder / "backend.log").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

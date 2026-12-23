"""Saving the settings and the last tag so that a crash never leaves a broken file"""
import logging
import os
import tempfile
import unittest
from unittest import mock

from bambooconfig import cfg
from safefile import write_atomically
from settings import BackendSettings, SettingType


class DataDirTest(unittest.TestCase):
    """A test with cfg.data_dir in a temporary folder"""
    def setUp(self):
        self.data_dir = tempfile.TemporaryDirectory()
        self.saved_data_dir = cfg.data_dir
        cfg.data_dir = self.data_dir.name
        logging.disable(logging.CRITICAL)

    def tearDown(self):
        cfg.data_dir = self.saved_data_dir
        logging.disable(logging.NOTSET)
        self.data_dir.cleanup()


class TestWriteAtomically(DataDirTest):
    def test_writes_and_leaves_no_temporary_file(self):
        path = os.path.join(self.data_dir.name, "f.txt")
        write_atomically(path, "one")
        write_atomically(path, "two")
        with open(path) as f:
            self.assertEqual(f.read(), "two")
        self.assertEqual(os.listdir(self.data_dir.name), ["f.txt"])

    def test_old_file_kept_if_writing_fails(self):
        path = os.path.join(self.data_dir.name, "f.txt")
        write_atomically(path, "old")
        with mock.patch("os.fsync", side_effect=OSError("disk gone")):
            with self.assertRaises(OSError):
                write_atomically(path, "new")
        with open(path) as f:
            self.assertEqual(f.read(), "old")


class TestSettingsFile(DataDirTest):
    def test_saved_and_loaded(self):
        settings = BackendSettings()
        settings.set(SettingType.SHELF_ADDRESS, "a.local")
        settings.save()
        loaded = BackendSettings()
        loaded.load()
        self.assertEqual(loaded.get(SettingType.SHELF_ADDRESS), "a.local")

    def test_corrupted_file_is_kept(self):
        with open(cfg.settings_file, "w") as f:
            f.write('{"shelf_address": "a.lo')
        settings = BackendSettings()
        settings.load()
        self.assertEqual(settings.get(SettingType.USER_SIGNATURE), "Bamboo User")
        with open(f"{cfg.settings_file}.corrupt") as f:
            self.assertEqual(f.read(), '{"shelf_address": "a.lo')


class TestCorruptSettings(DataDirTest):
    def check_kept_as_corrupt(self, content: bytes):
        with open(cfg.settings_file, "wb") as f:
            f.write(content)
        settings = BackendSettings()
        settings.load()
        self.assertEqual(settings.get(SettingType.USER_SIGNATURE), "Bamboo User")
        with open(f"{cfg.settings_file}.corrupt", "rb") as f:
            self.assertEqual(f.read(), content)

    def test_not_text(self):
        self.check_kept_as_corrupt(b'{"shelf_address": "\xff\xfe"}')

    def test_not_an_object(self):
        self.check_kept_as_corrupt(b"[]")
        os.remove(f"{cfg.settings_file}.corrupt")
        self.check_kept_as_corrupt(b"null")


class TestConcurrentSaves(DataDirTest):
    def test_each_save_is_whole(self):
        import threading
        path = os.path.join(self.data_dir.name, "f.txt")
        texts = [str(i) * 10000 for i in range(8)]
        threads = [threading.Thread(target=write_atomically, args=(path, text)) for text in texts]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        with open(path) as f:
            self.assertIn(f.read(), texts)
        self.assertEqual(os.listdir(self.data_dir.name), ["f.txt"])

    def test_mode_of_replaced_file_kept(self):
        path = os.path.join(self.data_dir.name, "f.txt")
        with open(path, "w") as f:
            f.write("old")
        os.chmod(path, 0o640)
        write_atomically(path, "new")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o640)


class TestLastTagFile(DataDirTest):
    def test_saved_and_loaded(self):
        from datatypes.tag import Tag
        from webapp import tagdialog
        tag = Tag("04 AA")
        tag.data = "v1/t=GFG99/c=949494ff/m=eSun/cn=Grey/nt=230-250/k=0.04"
        tagdialog._save_last_tag(tag)
        loaded = tagdialog._load_last_tag()
        self.assertEqual((loaded.uid, loaded.data), (tag.uid, tag.data))

    def test_corrupted_file_is_ignored(self):
        from webapp import tagdialog
        with open(cfg.last_tag_file, "w") as f:
            f.write('{"uid": "04 AA", ')
        self.assertIsNone(tagdialog._load_last_tag())


class TestOldLastTagOption(DataDirTest):
    def test_warned_about_and_started(self):
        # The last tag was YAML in a file of its own, it is not moved to data_dir
        import bambooconfig
        saved = dict(vars(cfg))
        self.addCleanup(vars(cfg).update, saved)
        config = os.path.join(self.data_dir.name, "bambootags.conf")
        with open(config, "w") as f:
            f.write(f"[general]\ndata_dir = {self.data_dir.name}\n[web]\nlast_tag_file = /old/last_tag.yaml\n")
        logging.disable(logging.NOTSET)
        with self.assertLogs("bambooconfig", level=logging.WARNING) as logs:
            bambooconfig.load(config)
        self.assertIn("last_tag_file", logs.output[0])
        self.assertTrue(cfg.last_tag_file.endswith("last_tag.json"))


if __name__ == "__main__":
    unittest.main()

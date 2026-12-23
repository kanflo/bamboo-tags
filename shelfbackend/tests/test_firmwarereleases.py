"""Shelf firmware downloaded from the GitHub releases, with a stand-in for GitHub"""
import os
import unittest
from unittest import mock

import requests

import bambooconfig
import firmwarereleases
from bambooconfig import cfg
from tests.test_saving import DataDirTest

REPO = "kanflo/bamboo-tags"
API = firmwarereleases.API_URL.format(repo=REPO)


def firmware_name(n: int) -> str:
    return f"bambootags-202612{n:02d}-120000-abcdef{n % 10}.bin"


class FakeResponse:
    def __init__(self, status: int, json_data=None, content: bytes = b""):
        self.status_code, self._json, self.content = status, json_data, content

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


class FakeGitHub:
    """Serves the release list and the files of its releases"""
    def __init__(self):
        self.releases: list[dict] = []
        self.files: dict[str, bytes] = {}
        self.status = 200
        self.downloads: list[str] = []

    def release(self, n: int, draft=False, prerelease=False, size: int | None = None):
        name = firmware_name(n)
        content = f"firmware {n}".encode()
        url = f"https://github.example/download/{name}"
        self.files[url] = content
        self.releases.append({
            "tag_name": f"v1.{n}", "name": f"Version 1.{n}", "html_url": f"https://github.example/v1.{n}",
            "draft": draft, "prerelease": prerelease,
            "assets": [{"name": name, "size": len(content) if size is None else size, "browser_download_url": url},
                       {"name": name.replace(".bin", "-usb.bin"), "size": 10, "browser_download_url": url + "-usb"}]})

    def get(self, url, **kwargs):
        if url == API:
            return FakeResponse(self.status, self.releases)
        self.downloads.append(url.rsplit("/", 1)[-1])
        return FakeResponse(200, content=self.files[url])


class FirmwareTest(DataDirTest):
    def setUp(self):
        super().setUp()
        os.makedirs(cfg.firmware_dir)
        saved = (cfg.firmware_source, cfg.firmware_github_repo)
        self.addCleanup(lambda: (setattr(cfg, "firmware_source", saved[0]), setattr(cfg, "firmware_github_repo", saved[1])))
        cfg.firmware_source, cfg.firmware_github_repo = "github", REPO
        firmwarereleases._last_fetch = 0
        firmwarereleases._last_error = None
        self.github = FakeGitHub()

    def fetch(self, **kwargs):
        return firmwarereleases.fetch(session=self.github, **kwargs)  # type: ignore[arg-type]

    def files(self) -> list[str]:
        return sorted(os.listdir(cfg.firmware_dir))


class TestFetch(FirmwareTest):
    def test_downloads_the_published_ota_images(self):
        self.github.release(1)
        self.github.release(2, draft=True)
        self.github.release(3, prerelease=True)
        self.assertIsNone(self.fetch())
        self.assertEqual(self.files(), [firmware_name(1)])
        with open(os.path.join(cfg.firmware_dir, firmware_name(1)), "rb") as f:
            self.assertEqual(f.read(), b"firmware 1")
        self.assertEqual(firmwarereleases.releases()[firmware_name(1)].name, "Version 1.1")

    def test_keeps_the_newest_and_never_deletes_local_files(self):
        local = "bambootags-20260101-000000-1234567.bin"
        open(os.path.join(cfg.firmware_dir, local), "w").close()
        for n in range(1, 8):
            self.github.release(n)
        self.fetch()
        newest = [firmware_name(n) for n in range(3, 8)]
        self.assertEqual(self.files(), sorted([local, *newest]))
        # A new release pushes out the oldest download
        self.github.release(8)
        firmwarereleases._last_fetch = 0
        self.fetch()
        self.assertNotIn(firmware_name(3), self.files())
        self.assertIn(firmware_name(8), self.files())
        self.assertIn(local, self.files())

    def test_downloads_once(self):
        self.github.release(1)
        self.fetch()
        firmwarereleases._last_fetch = 0
        self.fetch()
        self.assertEqual(self.github.downloads, [firmware_name(1)])

    def test_a_file_already_there_stays_local(self):
        """Eg. copied by release.sh before the release was published"""
        self.github.release(1)
        open(os.path.join(cfg.firmware_dir, firmware_name(1)), "w").close()
        self.fetch()
        self.assertEqual(self.github.downloads, [])
        self.assertEqual(firmwarereleases.releases(), {})

    def test_wrong_size_is_not_kept(self):
        self.github.release(1, size=999)
        self.assertIn("999", self.fetch() or "")
        self.assertEqual(self.files(), [])

    def test_no_repository_keeps_the_downloads(self):
        self.github.release(1)
        self.fetch()
        self.github.status = 404
        firmwarereleases._last_fetch = 0
        self.assertIn("not found", self.fetch() or "")
        self.assertEqual(self.files(), [firmware_name(1)])

    def test_not_fetched_again_within_the_interval(self):
        self.github.release(1)
        self.fetch(min_interval_s=600)
        self.github.release(2)
        self.fetch(min_interval_s=600)
        self.assertEqual(self.files(), [firmware_name(1)])

    def test_nothing_with_local_source(self):
        cfg.firmware_source = "local"
        self.github.release(1)
        self.assertIsNone(self.fetch())
        self.assertEqual(self.files(), [])


class TestConfig(DataDirTest):
    def load(self, text: str):
        saved = dict(vars(cfg))
        self.addCleanup(vars(cfg).update, saved)
        path = os.path.join(self.data_dir.name, "bambootags.conf")
        with open(path, "w") as f:
            f.write(f"[general]\ndata_dir = {self.data_dir.name}\n{text}")
        bambooconfig.load(path)

    def test_github_is_the_default(self):
        self.load("")
        self.assertEqual((cfg.firmware_source, cfg.firmware_github_repo), ("github", "kanflo/bamboo-tags"))

    def test_local(self):
        self.load("[firmware]\nsource = local\n")
        self.assertEqual(cfg.firmware_source, "local")

    def test_bad_values_refused(self):
        with self.assertRaises(ValueError):
            self.load("[firmware]\nsource = ftp\n")
        with self.assertRaises(ValueError):
            self.load("[firmware]\ngithub_repo = bamboo-tags\n")


if __name__ == "__main__":
    unittest.main()

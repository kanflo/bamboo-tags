"""Shelf firmware from the GitHub releases of the project, with [firmware] source = github.

The OTA image of each published release, bambootags-<version>.bin, is downloaded to the firmware
folder, where the web app offers it and the REST API serves it as any other firmware file. Drafts
and pre-releases are left out. The newest KEEP are kept, older downloads are deleted. Files put in
the folder in other ways, eg. by esp32-tags/release.sh, are never touched.

Which files came from GitHub, and from which release, is kept in cfg.firmware_releases_file.
The shelf checks the signature of what it installs, a file changed on the way is refused.
"""

import json
import logging
import os
import re
import threading
import time
from dataclasses import asdict, dataclass

import requests

from bambooconfig import cfg
from safefile import write_atomically

logger = logging.getLogger(__name__)

API_URL = "https://api.github.com/repos/{repo}/releases"
# The newest downloaded releases kept in the firmware folder
KEEP = 5
# The firmware page waits for the list of releases
API_TIMEOUT_S = 10
DOWNLOAD_TIMEOUT_S = 60
# Between fetches by the web app's firmware check, and when the firmware page is opened
FETCH_INTERVAL_S = 6 * 3600
PAGE_FETCH_INTERVAL_S = 600
# An OTA image is about 1-2 MB, the firmware partition is smaller than this
MAX_SIZE = 4 * 1024 * 1024
# A firmware version is its UTC build time and git revision, as in webapp/common.py
FIRMWARE_FILE_PATTERN = r"bambootags-(\d{8}-\d{6})-[a-f0-9]{7}\.bin"


@dataclass
class Release:
    """The GitHub release a firmware file came from"""
    tag: str
    name: str
    url: str


_lock = threading.Lock()
_last_fetch: float = 0
_last_error: str | None = None


def releases() -> dict[str, Release]:
    """The downloaded firmware files, by file name, and their releases"""
    try:
        with open(cfg.firmware_releases_file) as f:
            data = json.load(f)
        return {name: Release(**release) for name, release in data.items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, TypeError) as e:
        logger.warning(f"Cannot read {cfg.firmware_releases_file}: {e}")
        return {}


def _save(downloaded: dict[str, Release]):
    write_atomically(cfg.firmware_releases_file,
                     json.dumps({name: asdict(r) for name, r in sorted(downloaded.items())}, indent=2) + "\n")


def _published(repo: str, session: requests.Session) -> dict[str, tuple[Release, dict]]:
    """The OTA images of the published releases, by file name, with their release and asset"""
    response = session.get(API_URL.format(repo=repo), params={"per_page": 30}, timeout=API_TIMEOUT_S,
                           headers={"Accept": "application/vnd.github+json"})
    if response.status_code == 404:
        # No such repository, or one without releases that is not public
        raise LookupError(f"GitHub repository {repo} not found")
    response.raise_for_status()
    found: dict[str, tuple[Release, dict]] = {}
    for release in response.json():
        if release.get("draft") or release.get("prerelease"):
            continue
        for asset in release.get("assets", []):
            if re.fullmatch(FIRMWARE_FILE_PATTERN, asset.get("name", "")):
                found[asset["name"]] = (Release(tag=release.get("tag_name", ""),
                                                name=release.get("name") or release.get("tag_name", ""),
                                                url=release.get("html_url", "")), asset)
    return found


def _download(asset: dict, path: str, session: requests.Session):
    size = asset.get("size", 0)
    if not 0 < size <= MAX_SIZE:
        raise ValueError(f"{asset['name']} is {size} bytes, not a firmware image")
    response = session.get(asset["browser_download_url"], timeout=DOWNLOAD_TIMEOUT_S)
    response.raise_for_status()
    if len(response.content) != size:
        raise ValueError(f"{asset['name']} was {len(response.content)} bytes, GitHub says {size}")
    temporary = path + ".download"
    with open(temporary, "wb") as f:
        f.write(response.content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporary, path)


def fetch(min_interval_s: float = 0, session: requests.Session | None = None) -> str | None:
    """Download new firmware from the GitHub releases and delete the downloads that are no longer
    among the newest KEEP. Does nothing with [firmware] source = local, or if the last fetch was less
    than min_interval_s ago. Returns None, or what went wrong (also logged)."""
    global _last_fetch, _last_error
    if cfg.firmware_source != "github":
        return None
    with _lock:
        if time.monotonic() - _last_fetch < min_interval_s and _last_fetch:
            return _last_error
        _last_fetch = time.monotonic()
        try:
            _fetch(cfg.firmware_github_repo, session or requests.Session())
            error = None
        except (requests.RequestException, OSError, ValueError, LookupError) as e:
            error = f"Could not get the firmware releases of {cfg.firmware_github_repo} from GitHub: {e}"
        if error != _last_error:
            # Once, not at every fetch while GitHub cannot be reached
            if error:
                logger.warning(error)
            elif _last_error:
                logger.info("Got the firmware releases from GitHub again")
        _last_error = error
        return error


def _fetch(repo: str, session: requests.Session):
    published = _published(repo, session)
    # The newest by build time, which sorts as text
    keep = sorted(published, key=lambda name: re.fullmatch(FIRMWARE_FILE_PATTERN, name).group(1),  # type: ignore[union-attr]
                  reverse=True)[:KEEP]
    downloaded = releases()
    os.makedirs(cfg.firmware_dir, exist_ok=True)
    for name in keep:
        path = os.path.join(cfg.firmware_dir, name)
        release, asset = published[name]
        if name not in downloaded and os.path.exists(path):
            # Put there by hand or by release.sh, the same build: leave it as a local file
            continue
        if not os.path.exists(path):
            _download(asset, path, session)
            logger.info(f"Downloaded {name} of the release {release.name}")
        downloaded[name] = release
        _save(downloaded)
    for name in [n for n in downloaded if n not in keep]:
        try:
            os.remove(os.path.join(cfg.firmware_dir, name))
            logger.info(f"Deleted {name}, no longer among the newest {KEEP} releases")
        except FileNotFoundError:
            pass
        del downloaded[name]
        _save(downloaded)

"""System configuration for the Bamboo Tags services.

The configuration is read from an INI style file (see system/bambootags.conf for a sample)
passed to each service with --config /path/to/bambootags.conf. Settings missing from the
file, or all settings if no file is given, fall back to the defaults below.

All data files (settings, filament database, last written tag, shelf firmware) are in one
folder, data_dir, under fixed names. Relative paths are resolved against the working directory
of the service.

Values are read at use time through the module level `cfg` object, so load() must be called
before any socket is opened or file is accessed, typically first thing in main.
"""

import argparse
import configparser
import logging
import os
import pathlib
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)


# The files in the data folder
SETTINGS_FILE = "settings.json"
DATABASE_FILE = "filaments.sql"
LAST_TAG_FILE = "last_tag.json"
SHELF_CRASH_FILE = "shelf_crash.json"
SHELF_COUNTERS_FILE = "shelf_counters.json"
READER_COUNTERS_FILE = "reader_counters.json"
FIRMWARE_DIR = "firmware"
FIRMWARE_RELEASES_FILE = "firmware_releases.json"

# [firmware] source: where shelf firmware comes from, see firmwarereleases.py
FIRMWARE_SOURCES = ("github", "local")


@dataclass
class BambooConfig:
    # [general] The folder of all data files, see the properties below
    data_dir: str = "data"
    # The folder of the log files, only used by the portable version (app_portable.py)
    log_dir: str = "logs"

    # [backend] The backend pickle server, all other services connect to it
    backend_host: str = "127.0.0.1"
    backend_port: int = 65432

    # [rest] REST API called by the tag reader, it also serves the firmware for OTA updates
    rest_address: str = "0.0.0.0"
    rest_port: int = 8000

    # [web] The web UI
    web_address: str = "0.0.0.0"
    web_port: int = 8080
    # Shows the Developer section in the Settings page (on when no config file is loaded), where the developer tools in the UI,
    # eg. a button that erases a tag, are turned on and off
    developer_mode: bool = False

    # [snitch] UDP receiver of message copies, for debugging
    snitch_host: str = "127.0.0.1"
    snitch_port: int = 9999

    # [shelflog] UDP receiver of the shelf's (ESP32) log
    shelflog_address: str = "0.0.0.0"
    shelflog_port: int = 5555

    # [firmware] github: the published releases of github_repo are also downloaded to the firmware
    # folder. local: only the files put in the firmware folder are offered.
    firmware_source: str = "github"
    firmware_github_repo: str = "kanflo/bamboo-tags"

    @property
    def settings_file(self) -> str:
        """User settings, as edited in the web app"""
        return os.path.join(self.data_dir, SETTINGS_FILE)

    @property
    def database(self) -> str:
        """The SQLite filament database, created if missing"""
        return os.path.join(self.data_dir, DATABASE_FILE)

    @property
    def last_tag_file(self) -> str:
        """The last written tag, offered when writing the next one"""
        return os.path.join(self.data_dir, LAST_TAG_FILE)

    @property
    def shelf_crash_file(self) -> str:
        """The last crash of the shelf, from the core dump in its health report"""
        return os.path.join(self.data_dir, SHELF_CRASH_FILE)

    @property
    def shelf_counters_file(self) -> str:
        """The shelf's restart and crash counters when they were last reset in the web app"""
        return os.path.join(self.data_dir, SHELF_COUNTERS_FILE)

    @property
    def reader_counters_file(self) -> str:
        """The tag readers' fault counters when they were last reset in the web app"""
        return os.path.join(self.data_dir, READER_COUNTERS_FILE)

    @property
    def firmware_dir(self) -> str:
        """Firmware for OTA updates of the shelf, served from /firmware/ of the REST API"""
        return os.path.join(self.data_dir, FIRMWARE_DIR)

    @property
    def firmware_releases_file(self) -> str:
        """The firmware files downloaded from GitHub releases, and their releases"""
        return os.path.join(self.data_dir, FIRMWARE_RELEASES_FILE)


cfg = BambooConfig()

# Maps (section, option) in the config file to the BambooConfig attribute
_OPTIONS: dict[tuple[str, str], str] = {
    ("general", "data_dir"): "data_dir",
    ("general", "log_dir"): "log_dir",
    ("backend", "host"): "backend_host",
    ("backend", "port"): "backend_port",
    ("rest", "address"): "rest_address",
    ("rest", "port"): "rest_port",
    ("web", "address"): "web_address",
    ("web", "port"): "web_port",
    ("web", "developer_mode"): "developer_mode",
    ("snitch", "host"): "snitch_host",
    ("snitch", "port"): "snitch_port",
    ("shelflog", "address"): "shelflog_address",
    ("shelflog", "port"): "shelflog_port",
    ("firmware", "source"): "firmware_source",
    ("firmware", "github_repo"): "firmware_github_repo",
}


def load(path: str | None) -> BambooConfig:
    """Load the config file into `cfg`. With no path, the defaults are kept, except that developer
    mode is on: running without a config file is a development setup, the services installed by
    'make install' always get one.
    Raises FileNotFoundError or ValueError on a missing file or bad values."""
    if path is None:
        cfg.developer_mode = True
        logger.info("No config file, using the defaults with developer mode on")
        _make_data_dir()
        return cfg
    parser = configparser.ConfigParser()
    if not parser.read(path):
        raise FileNotFoundError(f"Config file {path} not found")

    known_sections = {section for section, _ in _OPTIONS} | {section for section, _ in _MOVED}
    # Options for files that are now in data_dir, as (section, option, path in the config file)
    moved: list[tuple[str, str, str]] = []
    for file_section in parser.sections():
        section = _OLD_SECTIONS.get(file_section, file_section)
        if section != file_section:
            logger.warning(f"[{file_section}] in {path} is an old name, rename it to [{section}]")
        if section not in known_sections:
            logger.warning(f"Unknown section [{file_section}] in {path}")
            continue
        for option, value in parser.items(file_section):
            if (section, option) in _MOVED:
                moved.append((file_section, option, value))
                continue
            attr = _OPTIONS.get((section, option))
            if attr is None:
                logger.warning(f"Unknown option '{option}' in [{file_section}] in {path}")
                continue
            if isinstance(getattr(cfg, attr), bool):
                try:
                    setattr(cfg, attr, parser.getboolean(file_section, option))
                except ValueError:
                    raise ValueError(f"[{file_section}] {option} must be a boolean (yes/no, true/false, on/off, 1/0), got '{value}'")
            elif isinstance(getattr(cfg, attr), int):
                try:
                    setattr(cfg, attr, int(value))
                except ValueError:
                    raise ValueError(f"[{file_section}] {option} must be an integer, got '{value}'")
            else:
                setattr(cfg, attr, str(pathlib.Path(value).expanduser()) if attr in _PATHS else value)
    if cfg.firmware_source not in FIRMWARE_SOURCES:
        raise ValueError(f"[firmware] source must be one of {', '.join(FIRMWARE_SOURCES)}, got '{cfg.firmware_source}'")
    if cfg.firmware_source == "github" and not re.fullmatch(r"[\w.-]+/[\w.-]+", cfg.firmware_github_repo):
        raise ValueError(f"[firmware] github_repo must be owner/name, eg. kanflo/bamboo-tags, got '{cfg.firmware_github_repo}'")
    # Refuse to start rather than quietly start over with empty settings or a new database
    lines: list[str] = []
    for section, option, value in moved:
        new_path = os.path.join(cfg.data_dir, _MOVED[(_OLD_SECTIONS.get(section, section), option)])
        if option == "last_tag_file":
            # The last tag was YAML, it is not moved and nothing is lost without it, only the next
            # new tag starts empty. No reason to refuse to start.
            logger.warning(f"[{section}] {option} in {path} is no longer used, remove the option and delete {value}")
        elif _same_path(value, new_path):
            logger.warning(f"[{section}] {option} in {path} is no longer used, the file is in data_dir already. Remove the option")
        else:
            lines.append(f"  [{section}] {option}: move {value} to {new_path}")
    if lines:
        raise ValueError(f"{path} has options that are no longer used, all data files are now in data_dir "
                         f"({cfg.data_dir}, set in [general]). Move the files and remove the options:\n" + "\n".join(lines))
    logger.info(f"Loaded config from {path}")
    _make_data_dir()
    return cfg


def _same_path(a: str, b: str) -> bool:
    return os.path.abspath(os.path.expanduser(a)) == os.path.abspath(os.path.expanduser(b))


def _make_data_dir():
    """Create the data folder and its firmware folder if missing"""
    os.makedirs(cfg.firmware_dir, exist_ok=True)


# Old section names, still read as the new name. [remi] was the web UI before it was replaced by the
# NiceGUI app, the config file in /etc is never overwritten by 'make install' so it may still have it.
_OLD_SECTIONS: dict[str, str] = {"remi": "web"}

_PATHS = {"data_dir", "log_dir"}

# Options for the data files before they were all put in data_dir, and the file name there now
_MOVED: dict[tuple[str, str], str] = {
    ("backend", "database"): DATABASE_FILE,
    ("backend", "settings_file"): SETTINGS_FILE,
    ("rest", "firmware_dir"): FIRMWARE_DIR,
    ("web", "last_tag_file"): LAST_TAG_FILE,
}


def add_argument(parser: argparse.ArgumentParser):
    """Add the --config option to a service's argument parser."""
    parser.add_argument("--config", metavar="PATH", help="Path to bambootags.conf (default: built in defaults)")

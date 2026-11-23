"""System configuration for the Bamboo Tags services.

The configuration is read from an INI style file (see system/bambootags.conf for a sample)
passed to each service with --config /path/to/bambootags.conf. Settings missing from the
file, or all settings if no file is given, fall back to the defaults below.

Relative paths are resolved against the working directory of the service.

Values are read at use time through the module level `cfg` object, so load() must be called
before any socket is opened or file is accessed, typically first thing in main.
"""

import argparse
import configparser
import logging
import pathlib
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class BambooConfig:
    # [backend] The backend pickle server, all other services connect to it
    backend_host: str = "127.0.0.1"
    backend_port: int = 65432
    database: str = "data/filaments.sql"
    settings_file: str = str(pathlib.Path.home() / ".shelfbackend_settings.json")

    # [rest] REST API called by the tag reader, and the OTA firmware server
    rest_address: str = "0.0.0.0"
    rest_port: int = 8000
    ota_port: int = 4443
    firmware_dir: str = "firmware"
    ota_cert_file: str = "server.crt"
    ota_key_file: str = "server.key"

    # [web] The web UI
    web_address: str = "0.0.0.0"
    web_port: int = 8080
    last_tag_file: str = "data/last_tag.yaml"
    # Shows the Developer section in the Settings page (on when no config file is loaded), where the developer tools in the UI,
    # eg. a button that erases a tag, are turned on and off
    developer_mode: bool = False

    # [snitch] UDP receiver of message copies, for debugging
    snitch_host: str = "127.0.0.1"
    snitch_port: int = 9999

    # [shelflog] UDP receiver of the shelf's (ESP32) log
    shelflog_address: str = "0.0.0.0"
    shelflog_port: int = 5555


cfg = BambooConfig()

# Maps (section, option) in the config file to the BambooConfig attribute
_OPTIONS: dict[tuple[str, str], str] = {
    ("backend", "host"): "backend_host",
    ("backend", "port"): "backend_port",
    ("backend", "database"): "database",
    ("backend", "settings_file"): "settings_file",
    ("rest", "address"): "rest_address",
    ("rest", "port"): "rest_port",
    ("rest", "ota_port"): "ota_port",
    ("rest", "firmware_dir"): "firmware_dir",
    ("rest", "ota_cert_file"): "ota_cert_file",
    ("rest", "ota_key_file"): "ota_key_file",
    ("web", "address"): "web_address",
    ("web", "port"): "web_port",
    ("web", "last_tag_file"): "last_tag_file",
    ("web", "developer_mode"): "developer_mode",
    ("snitch", "host"): "snitch_host",
    ("snitch", "port"): "snitch_port",
    ("shelflog", "address"): "shelflog_address",
    ("shelflog", "port"): "shelflog_port",
}


def load(path: str | None) -> BambooConfig:
    """Load the config file into `cfg`. With no path, the defaults are kept, except that developer
    mode is on: running without a config file is a development setup, the services installed by
    'make install' always get one.
    Raises FileNotFoundError or ValueError on a missing file or bad values."""
    if path is None:
        cfg.developer_mode = True
        logger.info("No config file, using the defaults with developer mode on")
        return cfg
    parser = configparser.ConfigParser()
    if not parser.read(path):
        raise FileNotFoundError(f"Config file {path} not found")

    known_sections = {section for section, _ in _OPTIONS}
    for file_section in parser.sections():
        section = _OLD_SECTIONS.get(file_section, file_section)
        if section != file_section:
            logger.warning(f"[{file_section}] in {path} is an old name, rename it to [{section}]")
        if section not in known_sections:
            logger.warning(f"Unknown section [{file_section}] in {path}")
            continue
        for option, value in parser.items(file_section):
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
    logger.info(f"Loaded config from {path}")
    return cfg


# Old section names, still read as the new name. [remi] was the web UI before it was replaced by the
# NiceGUI app, the config file in /etc is never overwritten by 'make install' so it may still have it.
_OLD_SECTIONS: dict[str, str] = {"remi": "web"}

_PATHS = {"database", "settings_file", "firmware_dir", "ota_cert_file", "ota_key_file", "last_tag_file"}


def add_argument(parser: argparse.ArgumentParser):
    """Add the --config option to a service's argument parser."""
    parser.add_argument("--config", metavar="PATH", help="Path to bambootags.conf (default: built in defaults)")

"""If this is the portable version, where app_portable.py runs the services instead of systemd.

app_portable.py sets these environment variables for the services it starts.
"""

import os
from pathlib import Path

# The folder of the log files, set only in the portable version
LOG_DIR_VARIABLE = "BAMBOOTAGS_LOG_DIR"
# The port of the launcher that the service follows, see app_portable.py
LAUNCHER_PORT_VARIABLE = "BAMBOOTAGS_LAUNCHER_PORT"

PORTABLE: bool = LOG_DIR_VARIABLE in os.environ


def log_dir() -> str|None:
    """The folder of the log files, None if not the portable version"""
    return os.environ.get(LOG_DIR_VARIABLE)


def build_version() -> str:
    """The version of the portable build, from the file written by portable/bambootags.spec"""
    try:
        return (Path(__file__).parent / "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"

"""Logging setup shared by the Bamboo Tags services.

Log records go to the systemd journal through JournalHandler, tagged with
SYSLOG_IDENTIFIER=<identifier> and APP=bambootags so the combined log of all
services can be followed with `journalctl APP=bambootags -f` (or `make viewlog`).
The journal records file, line and function itself, so only the message is formatted.

When not running as a systemd service (from a terminal, or on a machine without the
systemd Python module) records are also, or only, written to stderr with the given format.
Under systemd stderr already goes to the journal, so it is not used there to avoid
duplicate entries.

In the portable version (see portable.py) records go to a file per service instead.
"""

import logging
import logging.handlers
import os
import sys

import portable

# Journal field shared by all services
APP = "bambootags"

LONG_FORMAT = "%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s"
SHORT_FORMAT = "%(asctime)s %(levelname)s %(message)s"

# The log files of the portable version: a full file is renamed to .1, .1 to .2 and so on
LOG_FILE_SIZE = 5 * 1024 * 1024
LOG_FILE_BACKUPS = 3


def add_log_file(folder: str, name: str, fmt: str):
    """Log to <folder>/<name>.log"""
    handler = logging.handlers.RotatingFileHandler(
        os.path.join(folder, f"{name}.log"), maxBytes=LOG_FILE_SIZE, backupCount=LOG_FILE_BACKUPS, encoding="utf-8")
    handler.setFormatter(logging.Formatter(fmt))
    logging.getLogger().addHandler(handler)


def setup(identifier: str, level: int = logging.INFO, fmt: str = LONG_FORMAT, app: str = APP):
    """Set up logging for a service, call once first thing in main.

    Args:
        identifier: The SYSLOG_IDENTIFIER, e.g. "bambootags-backend". Match SyslogIdentifier= in the unit file.
        level: Root log level.
        fmt: Format for the stderr handler when not running under systemd.
        app: The APP journal field. Services use the default; the snitch uses its own to stay out of `make viewlog`.
    """
    root = logging.getLogger()
    root.setLevel(level)

    log_dir = portable.log_dir()
    if log_dir is not None:
        add_log_file(log_dir, identifier.removeprefix("bambootags-"), fmt)
        return

    journal_handler: logging.Handler | None = None
    try:
        from systemd.journal import JournalHandler  # pyright: ignore[reportMissingImports]
        journal_handler = JournalHandler(SYSLOG_IDENTIFIER=identifier, APP=app)
        journal_handler.setFormatter(logging.Formatter("%(message)s"))
        root.addHandler(journal_handler)
    except ImportError:
        pass

    # systemd sets JOURNAL_STREAM when stdout/stderr is connected to the journal
    under_systemd = "JOURNAL_STREAM" in os.environ
    if journal_handler is None or not under_systemd:
        stream_handler = logging.StreamHandler(sys.stderr)
        stream_handler.setFormatter(logging.Formatter(fmt))
        root.addHandler(stream_handler)

    if journal_handler is None:
        logging.getLogger(__name__).debug("systemd.journal not available, logging to stderr only")

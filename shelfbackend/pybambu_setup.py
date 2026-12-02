"""Sets up pybambu for Bamboo Tags. Import this before anything from pybambu.

pybambu is the Bambu Lab printer and cloud library of ha-bambulab, the git submodule in
ha-bambulab/. The module is not at the top of that repo, so pybambu/ is a symlink to
ha-bambulab/custom_components/bambu_lab/pybambu. The submodule is used as it is, the local
changes we need are made here:

- The User-Agent sent to Bambu Cloud, see CLOUD_USER_AGENT.
- The log lines of bambu_client.py (the printer connection) are logged at INFO, not DEBUG,
  see setup_logging().
- The printer's media (FTP and TCP 6000) is not used, see disable_media().
"""

import logging

import compat  # Must be imported before pybambu # pyright: ignore[reportUnusedImport]
import pybambu
import pybambu.bambu_cloud

# The User-Agent of requests to Bambu Cloud. The bambu_cloud functions read USER_AGENT from
# their module when a request is made, so setting it there changes all of them.
CLOUD_USER_AGENT = "Handy/4.4.3"
pybambu.bambu_cloud.USER_AGENT = CLOUD_USER_AGENT # pyright: ignore[reportAttributeAccessIssue]

# pybambu logs to this logger, see pybambu/const.py
PYBAMBU_LOGGER = "pybambu"


class _ClientInfoFilter(logging.Filter):
    """Logs the DEBUG lines of bambu_client.py (connects, disconnects, the watchdog) at INFO.
    pybambu's other DEBUG lines are only logged in debug mode."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno != logging.DEBUG:
            return True
        if record.filename == "bambu_client.py":
            record.levelno = logging.INFO
            record.levelname = logging.getLevelName(logging.INFO)
            return True
        # The pybambu logger lets DEBUG through for the lines above, so check the level of the
        # process (the root logger, switched at runtime by debug mode) here
        return logging.getLogger().isEnabledFor(logging.DEBUG)


def disable_media(client: pybambu.BambuClient):
    """Keep client off the printer's media: the files on its SD card (FTP and, on newer
    firmware, TCP 6000), for Home Assistant's print previews and timelapses. pybambu turns
    media on for any printer with a host and ignores the enable_ftp config, so this sets its
    flag. Without it pybambu probes TCP 6000 at each connect, which times out on a P1S
    ("TCP 6000 login failed"), and downloads the print file when a print starts.
    Call before connecting."""
    client._enable_ftp = False # pyright: ignore[reportPrivateUsage]


def setup_logging(*filters: logging.Filter):
    """Log bambu_client.py's DEBUG lines at INFO, then apply filters (in order) to pybambu's
    log lines. Call after the logging of the process has been set up."""
    pybambu_logger = logging.getLogger(PYBAMBU_LOGGER)
    # Let DEBUG records be made, _ClientInfoFilter decides which are logged
    pybambu_logger.setLevel(logging.DEBUG)
    pybambu_logger.addFilter(_ClientInfoFilter())
    for f in filters:
        pybambu_logger.addFilter(f)

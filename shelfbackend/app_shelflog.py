"""Receives the log of the filament shelf (ESP32), sent over UDP by esp32-tags/main/udplog.c.

The shelf sends its log data as written, a log line may come in several datagrams and a
datagram may hold several lines, so the data is split into lines per sender. Each line is
logged with the level of the ESP-IDF log line, eg. "W (1234) tag: ..." is logged as a warning.
"""
import argparse
import logging
import re
import socket
import threading
import time

import bambooconfig
import journallog
import messages
from bambooconfig import cfg
from client import ShelfClient, set_debug_mode
from settings import SettingType

logger = logging.getLogger("shelf")

# ESP-IDF log lines start with a level letter, "I (1234) tag: message"
LEVELS: dict[str, int] = {
    "E": logging.ERROR,
    "W": logging.WARNING,
    "I": logging.INFO,
    "D": logging.DEBUG,
    "V": logging.DEBUG,
}
ESP_LOG_LINE = re.compile(r"^([EWIDV]) \(\d+\) ")
# Debug lines of the RC522 driver, most of the shelf's debug log. Logged only if the
# SHELF_LOG_RC522 setting is on.
RC522_DEBUG_LINE = re.compile(r"^D \(\d+\) rc522:")
# How often the setting is read from the backend, in seconds
SETTING_INTERVAL = 5.0
# Color codes added by ESP-IDF when CONFIG_LOG_COLORS is set
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
# Keep at most this much of a line that never ends
MAX_PARTIAL_LINE = 4096


class Rc522Setting:
    """The SHELF_LOG_RC522 setting, read from the backend in a thread. Off while the backend
    cannot be reached, as when the setting has never been set. The backend's verbose logging is
    read too: the app gets no pushes from the backend, which tell the other services."""
    def __init__(self):
        self.log_rc522: bool = False
        self.verbose: bool|None = None
        self.client = ShelfClient(client_name="Shelf log", blocking_reconnect=False)

    def start(self):
        threading.Thread(target=self._run, name="rc522-setting", daemon=True).start()

    def _run(self):
        while True:
            # First a wait: the services start at the same time, the backend may not be up yet
            time.sleep(SETTING_INTERVAL)
            response = self.client.exchange_message(messages.GetSetting(SettingType.SHELF_LOG_RC522))
            if isinstance(response, messages.GetSettingResponse):
                log_rc522 = (response.value or "").lower() == "true"
                if log_rc522 != self.log_rc522:
                    logging.info(f"{'Logging' if log_rc522 else 'Not logging'} the shelf's rc522 debug lines")
                self.log_rc522 = log_rc522
            response = self.client.exchange_message(messages.GetSetting(SettingType.DEBUG_MODE))
            if isinstance(response, messages.GetSettingResponse):
                verbose = (response.value or "").lower() == "true"
                if verbose != self.verbose:
                    set_debug_mode(verbose)
                    self.verbose = verbose


def log_line(line: str, sender: str, multiple_senders: bool, log_rc522: bool = True):
    line = ANSI_ESCAPE.sub("", line).rstrip()
    if len(line) == 0:
        return
    if not log_rc522 and RC522_DEBUG_LINE.match(line):
        return
    match = ESP_LOG_LINE.match(line)
    level = LEVELS[match.group(1)] if match else logging.INFO
    logger.log(level, f"[{sender}] {line}" if multiple_senders else line)


def main():
    parser = argparse.ArgumentParser(description="Receives the log of the filament shelf")
    bambooconfig.add_argument(parser)
    args = parser.parse_args()
    # Own APP field so the shelf's chatter stays out of `make viewlog`, see `make shelflog`
    # The shelf's lines at all levels, it only sends debug lines in shelf debug mode. The app's own
    # lines, eg. of its backend client, follow the backend's verbose logging like the other services.
    journallog.setup("bambootags-shelflog", logging.INFO, journallog.SHORT_FORMAT, app="bambootags-shelflog")
    logger.setLevel(logging.DEBUG)
    bambooconfig.load(args.config)
    logging.info(f"🔵 Started Shelf Log App, listening on UDP port {cfg.shelflog_port}")

    rc522_setting = Rc522Setting()
    rc522_setting.start()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((cfg.shelflog_address, cfg.shelflog_port))
    # Data received after the last newline, per sender
    partial: dict[str, str] = {}
    while True:
        data, addr = sock.recvfrom(65535)
        sender: str = addr[0]
        text = partial.get(sender, "") + data.decode("utf-8", errors="replace")
        lines = text.split("\n")
        partial[sender] = lines.pop()[-MAX_PARTIAL_LINE:]
        for line in lines:
            log_line(line, sender, len(partial) > 1, rc522_setting.log_rc522)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass

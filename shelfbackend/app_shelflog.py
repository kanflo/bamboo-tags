"""Receives the log of the filament shelf (ESP32), sent over UDP by esp32-tags/main/udplog.c.

The shelf sends its log data as written, a log line may come in several datagrams and a
datagram may hold several lines, so the data is split into lines per sender. Each line is
logged with the level of the ESP-IDF log line, eg. "W (1234) tag: ..." is logged as a warning.
"""
import argparse
import logging
import re
import socket

import bambooconfig
import journallog
from bambooconfig import cfg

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
# Color codes added by ESP-IDF when CONFIG_LOG_COLORS is set
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
# Keep at most this much of a line that never ends
MAX_PARTIAL_LINE = 4096


def log_line(line: str, sender: str, multiple_senders: bool):
    line = ANSI_ESCAPE.sub("", line).rstrip()
    if len(line) == 0:
        return
    match = ESP_LOG_LINE.match(line)
    level = LEVELS[match.group(1)] if match else logging.INFO
    logger.log(level, f"[{sender}] {line}" if multiple_senders else line)


def main():
    parser = argparse.ArgumentParser(description="Receives the log of the filament shelf")
    bambooconfig.add_argument(parser)
    args = parser.parse_args()
    # Own APP field so the shelf's chatter stays out of `make viewlog`, see `make shelflog`
    journallog.setup("bambootags-shelflog", logging.DEBUG, journallog.SHORT_FORMAT, app="bambootags-shelflog")
    bambooconfig.load(args.config)
    logging.info(f"🔵 Started Shelf Log App, listening on UDP port {cfg.shelflog_port}")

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
            log_line(line, sender, len(partial) > 1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass

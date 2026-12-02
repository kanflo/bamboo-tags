"""A snitch app that receives copies of all messages sent"""
import argparse
import sys
import logging
import pickle
import socket
from snitch import SnitchMessage
import bambooconfig
import journallog
from bambooconfig import cfg

logger = logging.getLogger(__name__)

MAX_DATAGRAM = 65535


RESET = "\x1b[0m"
COLORS = {
    "GREEN": "\x1b[32m",
    "YELLOW": "\x1b[33m",
    "BLUE": "\x1b[34m",
    "MAGENTA": "\x1b[35m",
    "CYAN": "\x1b[36m",
    "WHITE": "\x1b[37m",
    "RED": "\x1b[31m",
    # bright variants
    "BRIGHT_BLACK": "\x1b[90m",
    "BRIGHT_RED": "\x1b[91m",
    "BRIGHT_GREEN": "\x1b[92m",
    "BRIGHT_YELLOW": "\x1b[93m",
    "BRIGHT_BLUE": "\x1b[94m",
    "BRIGHT_MAGENTA": "\x1b[95m",
    "BRIGHT_CYAN": "\x1b[96m",
    "BRIGHT_WHITE": "\x1b[97m",
}


class ColorCache():
    def __init__(self):
        self.color_lookup: dict[str, str] = {}
        self.colors = COLORS

    def lookup(self, client: str) -> str:
        if client in self.color_lookup:
            return self.color_lookup[client]
        first_key = next(iter(self.colors))
        color = self.colors.pop(first_key)
        self.color_lookup[client] = color
        return color


def main():
    parser = argparse.ArgumentParser(description="This is the BambooTag message snitch")
    parser.add_argument("--full-log", help="Log with file and line number", action="store_true")
    bambooconfig.add_argument(parser)
    args = parser.parse_args()
    # --full-log is accepted but, as before, the short format is always used for the console
    # Own APP field so the snitch's chatter stays out of `make viewlog`, see `make snitchlog`
    journallog.setup("bambootags-snitch", logging.DEBUG, journallog.SHORT_FORMAT, app="bambootags-snitch")
    logging.info("🔵 Started Snitch App")
    bambooconfig.load(args.config)

    HOST = cfg.snitch_host
    PORT = cfg.snitch_port
    colors: ColorCache = ColorCache()

    # Make sure colors are deterministic
    colors.lookup("Backend")
    colors.lookup("RestAPI")
    colors.lookup("Web")
    colors.lookup("Web Push")
    colors.lookup("Printer")
    colors.lookup("Printer Push")
    colors.lookup("CliClient")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((HOST, PORT))
    logger.info(f"Snitch UDP server listening on {HOST}:{PORT}")

    try:
        while True:
            try:
                # The largest UDP datagram, a smaller buffer cuts large messages short
                data, _ = sock.recvfrom(MAX_DATAGRAM)
                response_obj = pickle.loads(data)
                if isinstance(response_obj, SnitchMessage):
                    logger.info(f"[{colors.lookup(response_obj.reporter)}{response_obj.reporter:12s}{RESET}] {colors.lookup(response_obj.message.source)}{response_obj.message.source:12s}{RESET} -> {colors.lookup(response_obj.message.destination)}{response_obj.message.destination:12s}{RESET} : {response_obj.message}")
                else:
                    logger.error(f"Received unknown message {response_obj}")

            except Exception as e:
                logger.error("Failed to unpickle a snitched message", exc_info=e)
    finally:
        sock.close()

if __name__ == "__main__":
    main()

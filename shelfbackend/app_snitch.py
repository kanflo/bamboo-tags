"""A snitch app that receives copies of all messages sent"""
import sys
import logging
import pickle
import socket
from snitch import SnitchMessage

logger = logging.getLogger(__name__)


RESET = "\x1b[0m"
COLORS = {
    "RED": "\x1b[31m",
    "GREEN": "\x1b[32m",
    "YELLOW": "\x1b[33m",
    "BLUE": "\x1b[34m",
    "MAGENTA": "\x1b[35m",
    "CYAN": "\x1b[36m",
    "WHITE": "\x1b[37m",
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
    if False:  #"--full-log" in sys.argv:
        # Log with file, line number etc.
        logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    else:
        logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.DEBUG)
    logging.info("🔵 Started Snitch App")


    HOST = "127.0.0.1"
    PORT = 9999
    colors: ColorCache = ColorCache()

    # Make sure colors are deterministic
    colors.lookup("Backend")
    colors.lookup("RestAPI")
    colors.lookup("REMI")
    colors.lookup("REMI Push")
    colors.lookup("PrinterApp")
    colors.lookup("PrinterApp Push")
    colors.lookup("CliClient")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((HOST, PORT))
    logger.info(f"Snitch UDP server listening on {HOST}:{PORT}")

    try:
        while True:
            try:
                data, _ = sock.recvfrom(4096)
                response_obj = pickle.loads(data)
                if isinstance(response_obj, SnitchMessage):
                    logger.info(f"[{colors.lookup(response_obj.reporter)}{response_obj.reporter:18s}{RESET}] {colors.lookup(response_obj.message.source)}{response_obj.message.source:18s}{RESET} -> {colors.lookup(response_obj.message.destination)}{response_obj.message.destination:18s}{RESET} : {response_obj.message}")
                else:
                    logger.error(f"Received unknown message {response_obj}")

            except Exception as e:
                logger.error("Failed to pickle", exc_info=e)
    finally:
        sock.close()

if __name__ == "__main__":
    main()

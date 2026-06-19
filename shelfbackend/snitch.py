"""A snitch used for tracing messages sent between the different apps."""

import socket
import pickle
import logging
import messages
import socket

SERVER_HOST = "127.0.0.1"
SERVER_PORT = 9999

logger = logging.getLogger(__name__)


class SnitchMessage():
    def __init__(self, reporter: str, message: messages.Message):
        self._reporter = reporter
        self._message = message

    @property
    def reporter(self) -> str:
        """Return message reporter"""
        return self._reporter

    @property
    def message(self) -> messages.Message:
        """Return message"""
        return self._message


class ShelfSnitch:
    """A class snitching messages."""
    def __init__(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def report(self, reporter: str, message: messages.Message):
        """Snitch on comms. The client is expected to pass its name.
        The destination is always "backend" unless it is the backend that is sending the message"""
        try:
            #logger.info(f"⚪⚪⚪⚪⚪⚪⚪⚪ {message}")
            data = pickle.dumps(SnitchMessage(reporter, message))
            self._sock.sendto(data, (SERVER_HOST, SERVER_PORT))
        except Exception as e:
            logger.warning(f"Failed to snitch {message}: {str(e)}")

    def report_rx(self, destination: str, message: messages.Message):
        """Snitch on comms. The client is expected to pass its name.
        The destination is always "backend" unless it is the backend that is sending the message"""
        try:
            data = pickle.dumps(SnitchMessage(source, destination, message))
            self._sock.sendto(data, (SERVER_HOST, SERVER_PORT))
        except Exception as e:
            logger.warning(f"Failed to snitch {message}: {str(e)}")


if __name__ == "__main__":
    def main():
        c = ShelfSnitch()
        m = messages.Hello("snitch test")
        c.report("snitch test", m)
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    main()

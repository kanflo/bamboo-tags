"""A snitch used for tracing messages sent between the different apps."""

import errno
import logging
import pickle
import socket

import messages
from bambooconfig import cfg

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


class OversizedMessage(messages.Message):
    """Sent to the snitch in place of a message too large for a UDP datagram"""
    def __init__(self, message: messages.Message, size: int):
        super().__init__()
        self.source = message.source
        self.destination = message.destination
        self._description = f"<{type(message).__name__}, {size} bytes, too large to snitch>"

    def __str__(self) -> str:
        return self._description

    def __repr__(self) -> str:
        return self._description


class ShelfSnitch:
    """A class snitching messages. Each message is sent to the snitch app as one UDP datagram."""
    def __init__(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def report(self, reporter: str, message: messages.Message):
        """Snitch on comms. The client is expected to pass its name.
        The destination is always "backend" unless it is the backend that is sending the message"""
        try:
            data = pickle.dumps(SnitchMessage(reporter, message))
            try:
                self._sock.sendto(data, (cfg.snitch_host, cfg.snitch_port))
            except OSError as e:
                if e.errno != errno.EMSGSIZE:
                    raise
                # Too large for a datagram, tell the snitch what it was
                stub = pickle.dumps(SnitchMessage(reporter, OversizedMessage(message, len(data))))
                self._sock.sendto(stub, (cfg.snitch_host, cfg.snitch_port))
        except Exception as e:
            logger.warning(f"Failed to snitch {message}: {str(e)}")

if __name__ == "__main__":
    def main():
        c = ShelfSnitch()
        m = messages.Hello("snitch test")
        c.report("snitch test", m)
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    main()

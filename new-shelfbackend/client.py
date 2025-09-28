"""This file defines the client module for the filament shelf backend."""

import socket
import time
import os
import pickle
import logging

import messages
from hostconfig import BACKEND_ADDRESS, BACKEND_PORT
from datatypes.shelf import FilamentShelf

logger = logging.getLogger(__name__)

NUM_ATTEMPTS = 3

class SheflClient:
    """A class for communicating with the filament shelf backend server."""
    def __init__(self, client_name: str, host: str|None = None, port: int|None = None):
        if host is None or port is None:
            host = BACKEND_ADDRESS
            port = BACKEND_PORT
        self.client_name = client_name
        self.host = host
        self.port = port
        self.socket = None

    def _exchange(self, message: messages.Message) -> messages.Message|None:
        """Exchange a message with the server and return the response."""
        assert self.socket is not None
        #if self.socket is None:
        #    logger.warning("Not connected to server")
        #    return None
        for _ in range(NUM_ATTEMPTS):
            try:
                data = pickle.dumps(message)
                self.socket.sendall(data)
                response_data = self.socket.recv(4096)
                response_obj = pickle.loads(response_data)
                return response_obj
            except BrokenPipeError as e:
                logger.error(f"Broken pipe error during message exchange: {e}", exc_info=e)
                time.sleep(2)
                self.connect()
            except Exception as e:
                logger.error(f"Error during message exchange: {e}", exc_info=e)
                return None
        return None

    def connect(self, timeout: float = 2.0) -> bool:
        """Connect to the server and send a Hello message."""
        try:
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.settimeout(timeout)  # Set timeout in seconds
            self.socket.connect((self.host, self.port))
            response = self._exchange(messages.Hello(self.client_name))
            if response is None:
                logger.error("🔴 No response from server after sending Hello")
                self.socket = None
                return False
            logger.info(f"Connected to server, received response: {response}")
            return True
        except (ConnectionError, socket.timeout) as e:
            logger.info(f"Connection error: {e}")
            self.socket = None
            return False

    def disconnect(self):
        """Disconnect from the server."""
        if self.socket:
            self.socket.close()
            self.socket = None
            logger.info("Disconnected from server")

    def send_request(self, message: messages.Message) -> messages.Message|None:
        """Send a request message to the server and return the response."""
        logger.info("🟠 Sending message")
        response = self._exchange(message)
        if not response:
            logger.error("🔴 No response from server")
            return None
        if isinstance(response, messages.BackendResponse):
            if response.status != "OK":
                logger.error(f"🔴 Server returned error status: {response.status}")
        return response

    def is_connected(self) -> bool:
        """Check if the client is connected to the server."""
        return self.socket is not None

    def get_shelf(self) -> FilamentShelf|None:
        """Request the current shelf state from the server."""
        response = self._exchange(messages.ShelfState())
        if isinstance(response, messages.ShelfState):
            return response.shelf
        logger.warning("Did not receive ShelfState response from server")
        return None


def main():
    c = SheflClient(client_name="TestClient")
    if not c.connect():
        logger.error("Failed to connect to server")
        return
    shelf: FilamentShelf|None = c.get_shelf()
    logger.info(f"Received shelf")
    s = str(shelf)
    for line in s.split("\n"):
        logger.info(f"| {line}")

    c.disconnect()
    logger.info("Client finished")

if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    main()
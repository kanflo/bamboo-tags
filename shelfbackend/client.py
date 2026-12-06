"""This file defines the client module for the filament shelf backend."""

import socket
import threading
import time
import logging

import framing
import messages
from bambooconfig import cfg
from datatypes.shelf import FilamentShelf
from settings import SettingType
from snitch import ShelfSnitch

logger = logging.getLogger(__name__)

NUM_ATTEMPTS = 3


def set_debug_mode(enabled: bool):
    """Set the log level of this process to DEBUG or INFO"""
    logging.getLogger().setLevel(logging.DEBUG if enabled else logging.INFO)
    logger.info(f"Debug mode {'enabled' if enabled else 'disabled'}")

class ShelfClient:
    """A class for communicating with the filament shelf backend server."""
    def __init__(self, client_name: str, backend_host: str|None = None, backend_port: int|None = None, blocking_reconnect: bool = True):
        """
        Args:
            blocking_reconnect: If the connection is lost, wait in recv_message() until reconnected.
                If False, recv_message() returns None and the next message exchange tries to
                reconnect once, is_connected() tells if the connection was lost. For apps that
                must not hang while the backend is down, eg. the web app.
        """
        # None means use the config file values, looked up at connect time as the
        # client may be created before the config file has been loaded
        self._blocking_reconnect: bool = blocking_reconnect
        self._client_name: str = client_name
        self._backend_host: str|None = backend_host
        self._backend_port: int|None = backend_port
        self._socket: socket.socket|None = None
        # Bytes of a message that has not fully arrived, and messages that arrived with another one
        self._reader: framing.MessageReader = framing.MessageReader()
        self._request_push: bool = False
        self._timeout = 2.0
        self._snitch: ShelfSnitch = ShelfSnitch()
        # Held while a message is sent and its response received. The client may be used from
        # several threads (eg. the web app pages and their worker threads), without it one thread
        # could receive the response meant for another. Reentrant: _exchange() may reconnect,
        # which exchanges a Hello.
        self._lock: threading.RLock = threading.RLock()

    @property
    def client_name(self) -> str:
        """Return name of client"""
        return self._client_name

    @property
    def socket(self) -> socket.socket|None:
        """Return client socket"""
        return self._socket

    def recv_message(self) -> messages.Message|None:
        """Receive a message. Returns None in case of errors or timeout"""
        if self._socket is None:
            return None
        try:
            while True:
                message = self._reader.next_message()
                if message is not None:
                    break
                data = self._socket.recv(1024*1024)
                if not data:
                    raise EOFError("connection closed by the backend")
                self._reader.feed(data)
            self._snitch.report(self.client_name, message)
            if isinstance(message, messages.SetDebugMode):
                # Pushed from the backend, handled here for all clients
                set_debug_mode(message.enabled)
                return None
            return message
        except TimeoutError:
            # A partly received message stays in the reader for the next call
            return None
        except (EOFError, OSError, framing.FramingError) as e:
            # EOFError: the backend closed the connection, recv() returned no data
            logger.error(f"Client {self.client_name} was disconnected from backend ({type(e).__name__}: {e})")
            self.disconnect()
            if not self._blocking_reconnect:
                return None
            logger.error("Reconnecting")
            while not self.connect(self._timeout, self._request_push, False):
                time.sleep(1)
            logger.error("Client reconnected to backend")
            return None

    def has_buffered_message(self) -> bool:
        """If a complete message has already been received, recv_message() then returns it at once.
        For callers that select() on the socket, which does not see buffered messages."""
        return self._reader.has_message()

    def _exchange(self, message: messages.Message, timeout: float = 1.0, wait_for_response: bool = True) -> messages.Message|None:
        """Exchange a message with the backend and return the response."""
        with self._lock:
            return self._exchange_locked(message, timeout, wait_for_response)

    def _exchange_locked(self, message: messages.Message, timeout: float, wait_for_response: bool) -> messages.Message|None:
        if self._socket is None:
            # Lost the connection without blocking reconnect, try once
            if not self.connect(self._timeout, self._request_push, False):
                return None
        assert self._socket is not None
        #if self._socket is None:
        #    logger.warning("Not connected to server")
        #    return None
        start_time: float = time.time()
        for attempt in range(NUM_ATTEMPTS):
            try:
                message.source = self.client_name
                message.destination = "Backend"
                self._snitch.report(self.client_name, message)
                self._socket.sendall(framing.encode(message))
                if wait_for_response:
                    if attempt > 0:
                        logger.info(f"Retrying message exchange attempt #{attempt}")
                    return self.recv_message()
                return None
            except (BrokenPipeError, ConnectionError) as e:
                if not self._blocking_reconnect:
                    logger.error(f"Lost connection to backend during message exchange: {e}")
                    self.disconnect()
                    return None
                logger.error(f"Broken pipe error during message exchange: {e}", exc_info=e)
                time.sleep(2)
                self.connect()
            except Exception as e:
                logger.error(f"Error during message exchange #{attempt}: {e}", exc_info=e)
                continue
            if time.time() > start_time + timeout:
                logger.error("Timeout waiting for reply")
            logger.info("Retrying message exchange...")
        return None

    def connect(self, timeout: float = 2.0, request_push: bool = False, log_errors: bool = True) -> bool:
        """Connect to the backend and send a Hello message."""
        try:
            # Save the following in case we need to reconnect
            self._request_push = request_push
            self._timeout = timeout
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._reader = framing.MessageReader()
            self._socket.settimeout(timeout)  # Set timeout in seconds
            host = self._backend_host if self._backend_host is not None else cfg.backend_host
            port = self._backend_port if self._backend_port is not None else cfg.backend_port
            self._socket.connect((host, port))
            response = self._exchange(messages.Hello(self.client_name, push_updates=request_push))
            if response is None:
                logger.error("🔴 No response from server after sending Hello")
                self._socket = None
                return False
            logger.info(f"Connected to server, received response: {response}")
            if isinstance(response, messages.HelloResponse) and response.debug_mode is not None:
                set_debug_mode(response.debug_mode)
            return True
        except (ConnectionError, socket.timeout) as e:
            if log_errors:
                logger.info(f"Connection error: {e}")
            self._socket = None
            return False

    def disconnect(self):
        """Disconnect from the server."""
        self._reader = framing.MessageReader()
        if self._socket:
            self._socket.close()
            self._socket = None
            logger.info("Disconnected from server")

    def exchange_message(self, message: messages.Message, timeout: float = 1.0) -> messages.Message|None:
        """Send a request message to the server and return the response."""
        logger.debug("🟠 Sending message")
        response = self._exchange(message, timeout)
        if not response:
            logger.error(f"🔴 No response from server for message {message}")
            return None
        if isinstance(response, messages.BackendResponse):
            # CANCEL answers the progress report of a cancelled upgrade, not an error
            if response.status not in ("OK", "CANCEL"):
                logger.error(f"🔴 Server returned error status: {response.status} for message {message}")
        return response

    def send_message(self, message: messages.Message, timeout: float = 1.0):
        """Send a request message to the server."""
        logger.debug("🟠 Sending message (no response expected)")
        self._exchange(message, timeout, wait_for_response=False)

    def is_connected(self) -> bool:
        """Check if the client is connected to the server."""
        return self._socket is not None

    def get_shelf(self) -> FilamentShelf|None:
        """Request the current shelf state from the server."""
        response = self._exchange(messages.ShelfState())
        if isinstance(response, messages.ShelfState):
            return response.shelf
        logger.warning("Did not receive ShelfState response from server")
        return None

    def update_setting(self, key: SettingType, value: str) -> bool:
        """Update a setting on the server."""
        response = self._exchange(messages.UpdateSetting(key, value))
        if isinstance(response, messages.UpdateSettingResponse):
            return response.success
        logger.warning(f"Did not receive UpdateSettingResponse for key '{key}' from server")
        # TODO: Return error message from response?
        return False

    def get_setting(self, key: SettingType) -> str|None:
        """Request a setting value from the server."""
        response = self._exchange(messages.GetSetting(key))
        if isinstance(response, messages.GetSettingResponse):
            return response.value
        logger.warning(f"Did not receive GetSettingResponse for key '{key}' from server")
        return None

def main():
    c = ShelfClient(client_name="TestClient")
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

"""The connection between the web app and the backend, shared by all browser tabs."""

import logging
import threading
import time

from client import ShelfClient
from datatypes.shelf import FilamentShelf
from settings import SettingType
from bambooconfig import cfg
import messages

logger = logging.getLogger(__name__)

# Seconds between attempts to reconnect to the backend
RECONNECT_INTERVAL = 2.0


class BackendLink:
    """Two connections to the backend: `client` for requests, used by the pages (from
    run.io_bound(), it is thread safe) and a push connection read by a thread here.

    The thread keeps `shelf` up to date and bumps `version` on every change, the pages
    poll `version` with a ui.timer and redraw when it changes. NiceGUI elements should only
    be changed from the event loop, so the thread never touches the UI."""

    def __init__(self):
        self.client = ShelfClient(client_name="Web", blocking_reconnect=False)
        self.push_client = ShelfClient(client_name="Web Push", blocking_reconnect=False)
        self.connected: bool = False
        self.shelf: FilamentShelf|None = None
        # Bumped whenever connected or shelf changes
        self.version: int = 0
        # Set when the backend reports if new printer settings worked, None meaning "don't know"
        self.printer_settings_valid: bool|None = None
        # The developer tools are shown, as set in the Settings page
        self.developer_mode: bool = False
        self._thread: threading.Thread|None = None

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="backend-link", daemon=True)
            self._thread.start()

    def _set_connected(self, connected: bool):
        if connected != self.connected:
            self.connected = connected
            self.version += 1
            if connected:
                logger.info("Connected to backend")
            else:
                logger.error("Lost connection to backend")

    def _connect(self) -> bool:
        if not self.push_client.connect(timeout=1.0, request_push=True, log_errors=False):
            return False
        # The request connection is stale too, if not already found out
        self.client.disconnect()
        if not self.client.connect(timeout=2, log_errors=False):
            logger.error("Push client connected but not the client, retrying")
            self.push_client.disconnect()
            return False
        return True

    def _run(self):
        last_attempt: float = 0
        while True:
            if not self.push_client.is_connected():
                self._set_connected(False)
                if time.time() - last_attempt < RECONNECT_INTERVAL:
                    time.sleep(0.2)
                    continue
                last_attempt = time.time()
                if not self._connect():
                    continue
                self.developer_mode = self._get_developer_mode()
                self.refresh()
                self._set_connected(True)
                continue
            message = self.push_client.recv_message()
            if message is None:
                continue
            logger.debug(f"🟠 Web Push Received {message}")
            if isinstance(message, messages.PrinterSettingsValidated):
                logger.info(f"Printer settings validated: {message.success}")
                self.printer_settings_valid = message.success
            else:
                self.refresh()

    def refresh(self):
        """Fetch the shelf state from the backend"""
        response = self.client.exchange_message(messages.ShelfState())
        if isinstance(response, messages.ShelfState) and response.shelf is not None:
            self.shelf = response.shelf
            self.version += 1

    def _get_developer_mode(self) -> bool:
        """Developer mode as set in the Settings page. Only with developer_mode in the config file,
        which also shows the Developer section in the Settings page."""
        if not cfg.developer_mode:
            return False
        value = self.client.get_setting(SettingType.DEVELOPER_MODE)
        if value is None:
            return cfg.developer_mode
        return value.lower() == "true"

    def set_developer_mode(self, developer_mode: bool):
        self.developer_mode = developer_mode
        self.version += 1


link = BackendLink()

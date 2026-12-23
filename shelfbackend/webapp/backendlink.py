"""The connection between the web app and the backend, shared by all browser tabs."""

import logging
import threading
import time

from client import ShelfClient
from datatypes.shelf import FilamentShelf
from settings import SettingType
from bambooconfig import cfg
import messages
from webapp.common import cloud_state, get_shelf_info, newer_firmware
import firmwarereleases

logger = logging.getLogger(__name__)

# Seconds between attempts to reconnect to the backend
RECONNECT_INTERVAL = 2.0
# The lost connection banner waits this long, a restart of the backend takes a few seconds
LOST_CONNECTION_GRACE = 10.0
# Seconds between asking the backend for the Bambu Cloud state
CLOUD_CHECK_INTERVAL = 30.0
# Seconds between asking while the backend has not settled the cloud state, eg. just started
CLOUD_RECHECK_INTERVAL = 3.0
# Seconds between asking the shelf for its firmware version and looking in the firmware directory
FIRMWARE_CHECK_INTERVAL = 60.0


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
        # When the connection was lost, or the link started, None while connected
        self.disconnected_since: float|None = time.time()
        self.shelf: FilamentShelf|None = None
        # Bumped whenever connected or shelf changes
        self.version: int = 0
        # Set when the backend reports if new printer settings worked, None meaning "don't know"
        self.printer_settings_valid: bool|None = None
        # The developer tools are shown, as set in the Settings page
        self.developer_mode: bool = False
        # The Bambu Cloud state of the backend, None if not known
        self.cloud_state: messages.BambuCloudState|None = None
        # The firmware version the shelf runs, None until it has answered
        self.shelf_firmware: str|None = None
        # The shelf address shelf_firmware was read from
        self.shelf_firmware_address: str|None = None
        # A newer firmware version in the firmware directory, None if there is none or it is not known
        self.firmware_update: str|None = None
        self._thread: threading.Thread|None = None
        self._cloud_thread: threading.Thread|None = None
        self._firmware_thread: threading.Thread|None = None

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="backend-link", daemon=True)
            self._thread.start()
            self._cloud_thread = threading.Thread(target=self._cloud_run, name="backend-link-cloud", daemon=True)
            self._cloud_thread.start()
            self._firmware_thread = threading.Thread(target=self._firmware_run, name="backend-link-firmware", daemon=True)
            self._firmware_thread.start()

    def _set_connected(self, connected: bool):
        if connected != self.connected:
            self.connected = connected
            self.disconnected_since = None if connected else time.time()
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

    @property
    def connection_lost(self) -> bool:
        """Not connected to the backend for a while, not just during a restart of it"""
        since = self.disconnected_since
        return not self.connected and since is not None and time.time() - since >= LOST_CONNECTION_GRACE

    @property
    def cloud_logged_out(self) -> bool:
        """The backend is known not to be logged in to Bambu Cloud"""
        return self.cloud_state == messages.BambuCloudState.LOGGED_OUT

    def check_cloud(self) -> messages.BambuCloudState|None:
        """Ask the backend for its Bambu Cloud state (blocking), eg. after logging in"""
        state = cloud_state(self.client) if self.connected else None
        self.cloud_state = state
        return state

    def _cloud_run(self):
        """Keeps cloud_state up to date: checks when the backend connection comes up, then every
        CLOUD_CHECK_INTERVAL, or every CLOUD_RECHECK_INTERVAL while the backend is still checking"""
        was_connected = False
        last_check: float = 0
        while True:
            time.sleep(0.5)
            if not self.connected:
                was_connected = False
                self.cloud_state = None
                continue
            unsettled = self.cloud_state in (None, messages.BambuCloudState.UNKNOWN)
            interval = CLOUD_RECHECK_INTERVAL if unsettled else CLOUD_CHECK_INTERVAL
            if not was_connected or time.time() - last_check >= interval:
                was_connected = True
                last_check = time.time()
                self.check_cloud()

    def _firmware_run(self):
        """Keeps firmware_update up to date: asks the shelf for its version and looks for newer
        firmware in the firmware directory every FIRMWARE_CHECK_INTERVAL. Downloads new firmware
        from the GitHub releases now and then, see firmwarereleases.py."""
        while True:
            try:
                firmwarereleases.fetch(firmwarereleases.FETCH_INTERVAL_S)
            except Exception as e:
                logger.error("Fetching the firmware releases failed", exc_info=e)
            if self.connected:
                try:
                    address = self.client.get_setting(SettingType.SHELF_ADDRESS)
                    if address != self.shelf_firmware_address:
                        # Another shelf, or none: the version of the previous one does not apply
                        self.shelf_firmware_address = address
                        self.shelf_firmware = None
                    if address:
                        version = get_shelf_info(address).get("version")
                        # An offline shelf keeps its last known version
                        if version is not None:
                            self.shelf_firmware = version
                    self.check_firmware()
                except Exception as e:
                    logger.error("Firmware check failed", exc_info=e)
            time.sleep(FIRMWARE_CHECK_INTERVAL)

    def check_firmware(self, shelf_firmware: str|None = None) -> str|None:
        """Look for newer firmware than the shelf runs (blocking). shelf_firmware is a version just
        read from the shelf, eg. by the Settings page. Returns the newer version, None if none."""
        if shelf_firmware is not None:
            self.shelf_firmware = shelf_firmware
        update = newer_firmware(self.shelf_firmware)
        if update != self.firmware_update:
            logger.info(f"Newer shelf firmware: {update}" if update else "The shelf runs the newest firmware")
            self.firmware_update = update
        return update

    @property
    def firmware_update_available(self) -> bool:
        """Newer firmware for the shelf, and the shelf is connected so that it can be upgraded"""
        return self.firmware_update is not None and self.shelf is not None and self.shelf.esp32_is_connected

    @property
    def needs_attention(self) -> bool:
        """Something in the Settings page needs attention, shown as a red dot on the Settings button"""
        return self.cloud_logged_out or self.firmware_update_available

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

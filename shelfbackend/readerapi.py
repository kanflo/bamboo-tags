"""A class for the ESP32 tag reader API.
This is used to read tags from the ESP32 tag reader and to write tags to it."""


import logging
import socket
import sys
import time
from urllib.parse import quote

import requests

logger = logging.getLogger(__name__)

DEFAULT_PORT = 8000


def ipv4_address(host: str) -> str:
    """The IPv4 address of a host name, or the name if it cannot be resolved (the request then
    fails as it would have)"""
    try:
        return str(socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)[0][4][0])
    except (OSError, IndexError):
        return host


# Whether the hint about macOS blocking the local network has been logged since the shelf last
# answered, so that it is logged once and not for every request
_blocked_logged = False


class ShelfSession(requests.Session):
    """A session that logs where to allow Bamboo Tags when macOS blocks it from the local network"""

    def request(self, *args, **kwargs):  # pyright: ignore[reportIncompatibleMethodOverride]
        global _blocked_logged
        try:
            response = super().request(*args, **kwargs)
        except requests.ConnectionError as e:
            # What macOS answers while it blocks a program from the local network. An app built
            # again needs to be allowed again, it is not signed with a lasting identity.
            if sys.platform == "darwin" and "No route to host" in str(e) and not _blocked_logged:
                _blocked_logged = True
                logger.warning("macOS may be blocking Bamboo Tags from the shelf, allow it in System Settings > "
                               "Privacy & Security > Local Network")
            raise
        _blocked_logged = False
        return response


class TagRejected(Exception):
    """The tag reader refused a write (an HTTP 4xx), eg. data that does not fit on the tag.
    Retrying does not help."""


class ReaderAPI:
    """A class for the ESP32 tag reader API. This is used to read tags from the ESP32 tag reader and to write tags to it."""

    def __init__(self, reader_address: str, rest_api_address: str|None = None):
        """Initialize the API class

        Args:
            reader_address (str): Address of reader, IP address or host name eg. "bambootags.local:8000".
                                  If no port is specified, default port 8000 will be used.
            rest_api_address (str): Local IP address and port of the backend REST API, eg. "192.0.2.1:8080
        """
        if ":" not in reader_address:
            reader_address = f"{reader_address}:{DEFAULT_PORT}"
        self.reader_address = reader_address
        self.rest_api_address = rest_api_address
        self.session = ShelfSession()

    def base_url(self) -> str:
        """The URL of the tag reader, with its host name resolved to an IPv4 address. The shelf has
        no IPv6 address, and macOS waits 5 s for one when a .local name is resolved for any
        family, longer than the shelf waits for an answer. The name is resolved for each request,
        mDNS answers from its cache, so that a new address of the shelf is used."""
        host, _, port = self.reader_address.rpartition(":")
        return f"http://{ipv4_address(host)}:{port}"

    def ping(self) -> bool:
        """Pings the ESP32 tag reader to check if it is online. Returns True if the reader is online, False otherwise."""
        try:
            response = self.session.get(f"{self.base_url()}/ping", timeout=5)
            response.raise_for_status()
            return True
        except requests.RequestException as e:
            logging.error(f"Error pinging tag reader: {e}")
            return False

    def identify(self) -> bool:
        """Identifies the ESP32 tag reader. Returns True if successful, False otherwise."""
        try:
            response = self.session.get(f"{self.base_url()}/identify", timeout=5)
            response.raise_for_status()
            return True
        except requests.RequestException as e:
            logging.error(f"Error identifying tag reader: {e}")
            return False

    def start_ota(self, firmware_name: str) -> bool:
        """Starts the OTA process for the ESP32 tag reader. Returns True if successful, False otherwise."""
        try:
            response = self.session.get(f"{self.base_url()}/ota?firmware={firmware_name}", timeout=5)
            response.raise_for_status()
            return True
        except requests.RequestException as e:
            logging.error(f"Error starting OTA: {e}")
            return False

    def init_reader(self) -> bool:
        """Initializes the ESP32 tag reader. Returns True if successful, False otherwise."""
        if self.rest_api_address is None:
            logging.error("Local server address is not set. Cannot initialize tag reader.")
            return False
        try:
            server_address: str = self.rest_api_address if ":" not in self.rest_api_address else self.rest_api_address.split(":")[0]
            server_port = self.rest_api_address.split(":")[1] if ":" in self.rest_api_address else "8000"
            response = self.session.get(f"{self.base_url()}/init?server={server_address}&port={server_port}", timeout=5)
            response.raise_for_status()
            return True
        except requests.RequestException as e:
            # Retried while the shelf is away, the caller logs the outcome
            logging.debug(f"Error initializing tag reader: {e}")
            return False

    def rename_reader(self, name: str) -> bool:
        """Renames the ESP32 tag reader. Returns True if successful, False otherwise."""
        try:
            response = self.session.get(f"{self.base_url()}/rename", params={"name": name}, timeout=5)
            response.raise_for_status()
            return True
        except requests.RequestException as e:
            logging.error(f"Error renaming tag reader: {e}")
        return False

    def set_led(self, slot_number: int, state: str) -> bool:
        """Sets the LED state of the ESP32 tag reader. Returns True if successful, False otherwise.
        Args:
            slot_number (int): The number of the LED slot to set (1-4)
            state (str): The state to set the LED to. One of "off", "ams_updating", "ams_synced", "ams_error"
        """
        try:
            response = self.session.get(f"{self.base_url()}/led?slot={slot_number}&state={state}", timeout=5)
            response.raise_for_status()
            return response.text.strip() == "OK"
        except requests.RequestException as e:
            logging.error(f"Error setting LED state: {e}")
            return False

    def get_status(self) -> dict[str, str]:
        """Gets the status of the ESP32 tag reader, including present tags. Returns a dictionary with the status information."""
        try:
            response = self.session.get(f"{self.base_url()}/status", timeout=5)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as e:
            logging.error(f"Error getting tag reader status: {e}")
            return {}

    def get_version(self) -> dict[str, str|None]:
        """Gets the version of the ESP32 tag reader. Returns a dictionary with the version information."""
        try:
            response = self.session.get(f"{self.base_url()}/version", timeout=5)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as e:
            logging.error(f"Error getting tag reader version: {e}")
            return {}

    def forget_backend(self) -> bool:
        """Makes the shelf forget the backend address and restart, as after WiFi setup. Returns
        True if successful, False otherwise, eg. with firmware older than the endpoint."""
        try:
            response = self.session.get(f"{self.base_url()}/forgetbackend", timeout=5)
            response.raise_for_status()
            return True
        except requests.RequestException as e:
            logging.error(f"Error making the shelf forget its backend: {e}")
            return False

    def reboot_reader(self) -> bool:
        """Reboots the ESP32 tag reader. Returns True if successful, False otherwise."""
        try:
            logger.warning("Rebooting tag reader, it will be offline for a few seconds...")
            response = self.session.get(f"{self.base_url()}/restart", timeout=5)
            response.raise_for_status()
            return self._wait_for_restart()
        except requests.RequestException as e:
            logging.error(f"Error rebooting tag reader: {e}")
        return False

    def crash_reader(self) -> bool:
        """Crash the shelf on purpose, to test its core dump. Returns True once it answers again."""
        try:
            logger.warning("Crashing the shelf on purpose, it will be offline for a few seconds...")
            response = self.session.get(f"{self.base_url()}/crash", params={"sure": "yes"}, timeout=5)
            response.raise_for_status()
            return self._wait_for_restart()
        except requests.RequestException as e:
            logging.error(f"Error crashing the shelf: {e}")
        return False

    def _wait_for_restart(self, timeout: float = 30) -> bool:
        """Wait for the reader to answer again after a restart"""
        # The reader restarts 250 ms after answering, don't ping it before it has gone down
        time.sleep(3)
        start_time = time.time()
        while time.time() - start_time < timeout:
            if self.ping():
                return True
            logger.info("Waiting for tag reader reboot...")
            time.sleep(2)
        return False

    """
    /ping
    *    Returns "pong\n"
    *  /init/?server=<server>&port=<port>
    *    Set IP address and port of backend server
    *  /rename?name=<server>
    *    Rename the device, reflected in mDNS hostname
    *  /led?slot=<slot>&state=<state>
    *    Set led (slot:1..4, state:[off, ams_updating, ams_synced, ams_error]), returns "OK\n" or "ERROR\n"
    *  /writetag?slot=<slot>&tag=<data>[&uid=<uid>]
    *    Write tag (slot:1..4, tag:url encoded tag data), returns "OK" or an HTTP error. With uid,
    *    only if the tag in the slot has that UID
    *  /erasetag?slot=<slot>
    *    Erase tag (slot:1..4) so that it reads as unformatted, returns "OK" or an HTTP error
    *  /status
    *    Return reader status, including present tags
    *  /reboot
    *    Reboot the device
    """

    def write_tag(self, slot_number: int, tag_data: str, uid: str|None = None) -> bool:
        """Writes a tag to the ESP32 tag reader, only if the tag in the slot has the UID uid if
        given. Returns True if successful, False otherwise. Raises TagRejected with the reader's
        reason if it refuses the request."""
        try:
            # Encoded by hand: requests leaves "&", "#" and "+" in a URL as they are, which would cut
            # the tag data short or change it. "/" separates the fields, it is safe in a query.
            url = f"{self.base_url()}/writetag?slot={slot_number}&tag={quote(tag_data, safe='/')}"
            if uid is not None:
                url += f"&uid={quote(uid, safe='')}"
            response = self.session.get(url, timeout=10)
            if 400 <= response.status_code < 500:
                reason = response.text.strip() or response.reason
                logging.error(f"Tag reader refused the tag: {response.status_code} {reason}")
                raise TagRejected(reason)
            response.raise_for_status()
            return True
        except requests.RequestException as e:
            logging.error(f"Error writing tag: {e}")
            return False

    def set_log_level(self, level: str) -> bool:
        """Sets the least severe level of the log lines the tag reader sends to the shelf log listener
        (app_shelflog.py), one of "error", "warn", "info" or "debug". Returns True if successful."""
        try:
            response = self.session.get(f"{self.base_url()}/loglevel?level={level}", timeout=5)
            response.raise_for_status()
            return response.text.strip() == level
        except requests.RequestException as e:
            logging.error(f"Error setting tag reader log level: {e}")
            return False

    def erase_tag(self, slot_number: int) -> bool:
        """Erases the tag in a slot (1-4) so that it reads as unformatted. Returns True if successful, False otherwise."""
        try:
            response = self.session.get(f"{self.base_url()}/erasetag?slot={slot_number}", timeout=10)
            response.raise_for_status()
            return True
        except requests.RequestException as e:
            logging.error(f"Error erasing tag: {e}")
            return False

    def set_reader_enabled(self, slot_number: int, enabled: bool) -> bool:
        """Enables or disables the tag reader of a slot (1-4) by the user. A reader enabled by the user
        starts over, one disabled by the user stays disabled until enabled or the shelf restarts.
        Returns True if successful, False otherwise, eg. with firmware older than the endpoint."""
        try:
            response = self.session.get(f"{self.base_url()}/reader?slot={slot_number}&enable={1 if enabled else 0}", timeout=5)
            response.raise_for_status()
            return response.text.strip() == "OK"
        except requests.RequestException as e:
            logging.error(f"Error {'enabling' if enabled else 'disabling'} the tag reader of slot {slot_number}: {e}")
            return False


if __name__ == "__main__":
    import sys
    logging.basicConfig(
        level=logging.INFO if "-v" in sys.argv else logging.INFO,
        format="[%(asctime)s] %(levelname)s [%(name)s.%(funcName)s:%(lineno)d] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S")

    api = ReaderAPI("bambootags.local:8000", "192.0.2.131:8000")
    if api.ping():
        logger.info("Tag reader is online")
    else:
        logger.error("Tag reader is offline")

import argparse
import threading
import logging
import time
from enum import Enum
import os
import socket
import sys

from flask import Flask, request, send_from_directory

from client import ShelfClient
from datatypes.shelf import SHELF_SLOT_COUNT
from datatypes.tag import Tag
from datatypes.slot import READER_STATES
import messages
import readerapi
import bambooconfig
import journallog
from bambooconfig import cfg


logger = logging.getLogger(__name__)

app = Flask("ShelfRestServer")
shelf_client = ShelfClient(client_name="RestAPI")

# Add a heart beat to the ESP32 tag reader. When the heat beat has not been received
# for a while, call the /init endpoint again to reinitialize the connection.
# This is needed because the ESP32 tag reader sometimes loses connection to the backend
# and does not recover until /init endpoint is called again
last_heartbeat: float = 0
# After the start, the shelf is told where the REST API runs this often until it answers, for
# STARTUP_RETRY_S. Eg. on macOS, the first attempt fails until local network access is allowed.
STARTUP_RETRY_INTERVAL_S = 5
STARTUP_RETRY_S = 120
TAG_READER_HEARTBEAT_INTERVAL_S = 35  # The tag reader has a 30s heartbeat interval. See esp32-tags/main/backend.c


class InitResult(Enum):
    DONE = "done"
    FAILED = "failed"
    NO_ADDRESS = "no address"  # Not an error, the backend has not found a shelf yet


def send_shelf_init(quiet: bool = False) -> InitResult:
    """Send the /init command to the tag reader to initialize it and let it know where this REST API runs.
    quiet logs the attempt at DEBUG, for repeated attempts at a shelf that does not answer."""
    log_attempt = logger.debug if quiet else logger.info
    response: messages.Message|messages.GetShelfAddressResponse|None = shelf_client.exchange_message(messages.GetShelfAddress())
    if not response:
        logger.error("Failed to get shelf address from backend")
        return InitResult.FAILED

    if not isinstance(response, messages.GetShelfAddressResponse):
        logger.error("Invalid response type from backend, expected GetShelfAddressResponse")
        return InitResult.FAILED

    if response.shelf_address is None:
        return InitResult.NO_ADDRESS

    shelf_address: str = response.shelf_address
    rest_api_address: str = response.rest_api_address
    log_attempt(f"Telling the shelf {shelf_address} to use the REST API at {rest_api_address}")

    api: readerapi.ReaderAPI = readerapi.ReaderAPI(shelf_address, rest_api_address)
    if not api.init_reader():
        log_attempt(f"The shelf {shelf_address} did not answer, retrying")
        if sys.platform == "darwin" and "No route to host" in (api.init_error or ""):
            # What macOS answers while it blocks the app from the local network
            logger.warning("macOS may be blocking the shelf. Allow Bamboo Tags in System Settings > "
                           "Privacy & Security > Local Network")
        return InitResult.FAILED
    log_attempt(f"The shelf {shelf_address} now uses the REST API at {rest_api_address}")
    # Let the backend pick up the tags already in the shelf
    if not shelf_client.exchange_message(messages.SyncShelfTags()):
        logger.error("Failed to send SyncShelfTags message to backend")
    return InitResult.DONE


class HeartbeatRequestFilter(logging.Filter):
    """Demote werkzeug's access log line for the tag reader's /heartbeat and /health requests to
    DEBUG, they arrive every 30 s and 5 min. Also the requests of another shelf that are refused (403), ShelfFilter
    logs that shelf once. Other requests are logged at INFO as before."""
    def filter(self, record: logging.LogRecord) -> bool:
        message: str = record.getMessage()
        routine: bool = '"GET /heartbeat ' in message or '"POST /health ' in message or ('" 403 ' in message and ('"GET /' in message or '"POST /' in message))
        if routine and record.levelno == logging.INFO:
            record.levelno = logging.DEBUG
            record.levelname = logging.getLevelName(logging.DEBUG)
            # The level check was done before filtering, so redo it for the new level against the
            # root logger: werkzeug pins its own logger to INFO, the root level is what -v and the
            # backend's debug mode set. Checked per record as debug mode can change at runtime.
            return logging.getLogger().isEnabledFor(logging.DEBUG)
        return True


def heartbeat_check_thread():
    """A thread that checks if the heartbeat from the tag reader has been received recently.
    If not, it calls the /init endpoint again to reinitialize the connection. Logs when the
    heartbeats stop, the repeated attempts to reach the shelf after that are logged at DEBUG."""
    logger.info("Starting heartbeat check thread")
    last_result: InitResult|None = None
    beating = False  # Heartbeats arrive from the shelf

    def init(quiet: bool):
        nonlocal last_result
        result = send_shelf_init(quiet)
        if result == InitResult.NO_ADDRESS and last_result != InitResult.NO_ADDRESS:
            logger.info("No shelf address yet, waiting for the backend to find a shelf")
        last_result = result

    init(quiet=False)
    started = time.time()
    while last_result != InitResult.DONE and last_heartbeat == 0 and time.time() - started < STARTUP_RETRY_S:
        # Until the shelf has answered once, eg. while macOS asks for local network access
        time.sleep(STARTUP_RETRY_INTERVAL_S)
        init(quiet=True)
        if last_result == InitResult.DONE:
            logger.info("The shelf answered")
    while True:
        time.sleep(TAG_READER_HEARTBEAT_INTERVAL_S)
        logger.debug(f"Time since last heartbeat: {int(time.time() - last_heartbeat)}s")
        if time.time() - last_heartbeat <= TAG_READER_HEARTBEAT_INTERVAL_S:
            beating = True
            continue
        quiet = not beating
        if beating:
            logger.warning("🔴 No heartbeat received from the shelf, trying to reconnect")
            beating = False
        try:
            init(quiet)
            if not shelf_client.is_connected():
                logger.warning("Not connected to backend, trying to reconnect")
                shelf_client.connect()
            if not shelf_client.exchange_message(messages.TagReaderHeartbeat(False)):
                logger.error("Failed to send TagReaderHeartbeat message to backend")
        except Exception as e:
            logger.error("Error sending TagReaderHeartbeat message to backend", exc_info=e)


class ShelfFilter:
    """Lets through requests from the shelf the backend uses only. Another shelf that still has this
    backend's address, eg. one replaced by a new shelf, would otherwise keep sending heartbeats
    and tags. The shelf address is resolved to its IP addresses, if that fails all are let through."""
    # The shelf the requests come from is checked again after this long, so that the previous
    # shelf is refused soon after a shelf change
    REFRESH_INTERVAL_S = 10
    # Another shelf is checked again after this long, so that a shelf chosen in the web app gets
    # through with its first request. Short, the backend is asked over the local socket.
    REFUSED_REFRESH_INTERVAL_S = 1

    def __init__(self):
        self._lock = threading.Lock()
        self._address: str|None = None
        self._ips: set[str]|None = None  # None if unknown, all requests are let through
        self._refreshed: float = 0
        self._ignored: set[str] = set()  # Logged once per address

    def _refresh(self):
        self._refreshed = time.time()
        response = shelf_client.exchange_message(messages.GetShelfAddress())
        if not isinstance(response, messages.GetShelfAddressResponse):
            logger.error("Failed to get the shelf address from the backend")
            self._ips = None
            return
        address: str|None = response.shelf_address
        if address != self._address:
            self._ignored.clear()
            self._address = address
        if address is None:
            self._ips = set()
            return
        host = address.rsplit(":", 1)[0] if address.count(":") == 1 else address
        try:
            # IPv4 only, the shelf has no IPv6 address and macOS waits 5 s for one, longer than
            # the shelf waits for the answer to its request
            self._ips = {str(info[4][0]) for info in socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)}
        except OSError as e:
            logger.debug(f"Could not resolve the shelf address {host}: {e}")
            self._ips = None

    def allowed(self, remote: str|None) -> bool:
        with self._lock:
            if remote is None:
                return True
            # Unknown IPs let all through, not checked more often than our shelf as a failing
            # lookup may be slow
            known: bool = self._ips is None or remote in self._ips
            age: float = time.time() - self._refreshed
            if age > (self.REFRESH_INTERVAL_S if known else self.REFUSED_REFRESH_INTERVAL_S):
                self._refresh()
            if self._ips is None or remote in self._ips:
                return True
            if remote not in self._ignored:
                self._ignored.add(remote)
                if self._address is None:
                    logger.warning(f"🔴 Ignoring the shelf at {remote}, no shelf address is set. Choose it in the web app to use it")
                else:
                    logger.warning(f"🔴 Ignoring the shelf at {remote}, the backend uses the shelf {self._address}. "
                                   "Change the shelf address in the web app to use it, or reset the shelf's settings")
            return False


shelf_filter = ShelfFilter()
# Called by the shelf, the firmware downloads are not
SHELF_PATHS = ("/heartbeat", "/health", "/readerstate", "/reboot", "/tagfound", "/tagremoved", "/unformattedtagfound", "/ota/")


@app.before_request
def only_our_shelf():
    if request.path.startswith(SHELF_PATHS) and not shelf_filter.allowed(request.remote_addr):
        return "Not the shelf of this backend", 403
    return None


@app.route("/heartbeat")
def rest_heartbeat():
    """Receive heartbeat from the tag reader and publish the heart beat to the backend."""
    global last_heartbeat
    last_heartbeat = time.time()
    if not shelf_client.exchange_message(messages.TagReaderHeartbeat(True)):
        logger.error("Failed to send TagReaderHeartbeat message to backend")
    return "OK"


@app.route("/health", methods=["POST"])
def rest_health():
    """Receive the shelf's health report, a JSON object, and pass it to the backend."""
    report = request.get_json(silent=True)
    if not isinstance(report, dict):
        logger.error(f"The health report from {request.remote_addr} is not a JSON object")
        return "NOK"
    if not shelf_client.exchange_message(messages.ShelfHealth(report)):
        logger.error("Failed to send ShelfHealth message to backend")
        return "NOK"
    return "OK"


@app.route("/readerstate")
def rest_reader_state():
    """The state of a slot's tag reader changed, see esp32-tags/main/reader.h."""
    slot_index: int|None = slot_index_arg()
    state: str|None = request.args.get("state")
    if slot_index is None or state not in READER_STATES:
        logger.error(f"Bad reader state {state} for slot {request.args.get('slot')}")
        return "NOK"
    # Sent by newer firmware for a reader disabled by the user, not because it failed
    by_user: bool = request.args.get("by_user") == "1"
    if not shelf_client.exchange_message(messages.ReaderStateChanged(slot_index, state, by_user)):
        logger.error("Failed to send ReaderStateChanged message to backend")
        return "NOK"
    return "OK"


@app.route("/reboot")
def rest_reboot():
    """Called when the tag reader has rebooted."""
    logger.info(f"The shelf at {request.remote_addr} restarted")
    if not shelf_client.exchange_message(messages.TagReaderRebooted()):
        logger.error("Failed to send TagReaderRebooted message to backend")
    return "OK"


def slot_index_arg() -> int|None:
    """The slot index of the slot number (1..SHELF_SLOT_COUNT) in the request, None if missing or
    not a slot. Python would take index -1 of slot 0 as the last slot."""
    slot: str|None = request.args.get("slot")
    try:
        slot_number = int(slot) if slot is not None else 0
    except ValueError:
        slot_number = 0
    if not 1 <= slot_number <= SHELF_SLOT_COUNT:
        logger.error(f"No slot {slot} in {request.path}, slots are 1..{SHELF_SLOT_COUNT}")
        return None
    return slot_number - 1


@app.route("/tagfound")
def rest_tagfound():
    """Receive tag found from the tag reader and publish the tag to the backend."""
    try:
        slot_index: int|None = slot_index_arg()
        if slot_index is None:
            return "NOK"
        uid: str|None = request.args.get("uid")
        if uid is None:
            return "NOK"
        tag_data: str|None = request.args.get("tag")
        if tag_data is None:
            return "NOK"
        logger.info(f"Found tag, slot:{slot_index} data:{tag_data} uid:{uid}")
        if not shelf_client.exchange_message(messages.TagFound(slot_index, Tag(uid, tag_data))):
            logger.error("Failed to send TagFound message to backend")
            return "NOK"
    except Exception as e:
        logger.error("API error", exc_info=e)
        return "NOK"
    return "OK"

@app.route("/tagremoved")
def rest_tag_removed():
    """Receive tag removed from the tag reader and publish the tag removal to the backend."""
    try:
        slot_index: int|None = slot_index_arg()
        if slot_index is None:
            return "NOK"
        logger.info(f"Tag removed, slot:{slot_index}")
        if not shelf_client.exchange_message(messages.TagRemoved(slot_index)):
            logger.error("Failed to send TagRemoved message to backend")
            return "NOK"
    except Exception as e:
        logger.error("API error", exc_info=e)
        return "NOK"
    return "OK"

@app.route("/unformattedtagfound")
def rest_unformattedtagfound():
    """Receive unformatted tag found from the tag reader and publish the tag to the backend."""
    try:
        slot_index: int|None = slot_index_arg()
        if slot_index is None:
            return "NOK"
        uid: str|None = request.args.get("uid")
        if uid is None:
            return "NOK"
        logger.info(f"Unformatted tag, slot:{slot_index}")
        if not shelf_client.exchange_message(messages.UnformattedTagFound(slot_index, Tag(uid))):
            logger.error("Failed to send UnformattedTagFound message to backend")
            return "NOK"
    except Exception as e:
        logger.error("API error", exc_info=e)
        return "NOK"
    return "OK"

@app.route("/firmware/<name>")
def rest_firmware(name: str):
    """Serve a firmware image to the tag reader for an upgrade. Plain HTTP, the tag reader only
    installs an image signed with the same key as its running firmware."""
    logger.info(f"Serving firmware {name}")
    # send_from_directory refuses names outside the directory
    return send_from_directory(os.path.abspath(cfg.firmware_dir), name, mimetype="application/octet-stream")


@app.route("/ota/start")
def rest_ota_start():
    """Start the OTA process for the tag reader."""
    try:
        logger.info(f"Starting OTA process")
        if not shelf_client.exchange_message(messages.OTAStart()):
            logger.error("Failed to send OTAStart message to backend")
            return "NOK"
    except Exception as e:
        logger.error("API error", exc_info=e)
        return "NOK"
    return "OK"

@app.route("/ota/progress")
def rest_ota_progress():
    """Receive OTA progress from the tag reader and publish the progress to the backend."""
    try:
        progress: str|None = request.args.get("progress")
        if progress is None:
            return "NOK"
        progress_value: int = int(progress)
        logger.info(f"OTA progress: {progress_value}%")
        response = shelf_client.exchange_message(messages.OTAProgress(progress_value))
        if not response:
            logger.error("Failed to send OTAProgress message to backend")
            return "NOK"
        if isinstance(response, messages.BackendResponse) and response.status == "CANCEL":
            # The shelf's REST API is stopped during an upgrade, this answer is how it hears of it
            logger.info("Telling the shelf that the upgrade was cancelled")
            return "CANCEL"
    except Exception as e:
        logger.error("API error", exc_info=e)
        return "NOK"
    return "OK"

@app.route("/ota/finish")
def rest_ota_finish():
    """Receive OTA finish from the tag reader and publish the result to the backend."""
    try:
        success: str|None = request.args.get("success")
        if success is None:
            return "NOK"
        success_value: bool = success.lower() == "1" or success.lower() == "true"
        logger.info(f"OTA finished, success: {success_value}")
        if not shelf_client.exchange_message(messages.OTAFinish(success_value)):
            logger.error("Failed to send OTAFinish message to backend")
            return "NOK"
    except Exception as e:
        logger.error("API error", exc_info=e)
        return "NOK"
    return "OK"


def main():
    parser = argparse.ArgumentParser(description="This is the BambooTag REST API")
    parser.add_argument("-v", "--verbose", help="Increase output verbosity", action="store_true")
    parser.add_argument("-d", "--debug", help="Run in debug mode, Flask will make the app restart if changed", action="store_true")
    bambooconfig.add_argument(parser)
    args = parser.parse_args()
    level = logging.DEBUG if args.verbose else logging.INFO

    journallog.setup("bambootags-rest", level)
    logging.getLogger("werkzeug").addFilter(HeartbeatRequestFilter())
    bambooconfig.load(args.config)
    logging.info("🔵 Starting Filament Shelf REST App")

    while not shelf_client.connect():
        logger.warning("Failed to connect to backend, retrying in 5 seconds")
        time.sleep(5)
    logger.info("Connected to backend")

    heartbeat_thread = threading.Thread(target=heartbeat_check_thread, daemon=True)
    heartbeat_thread.start()

    app.run(host = cfg.rest_address, port = cfg.rest_port, debug = args.debug)


if __name__ == "__main__":
    main()

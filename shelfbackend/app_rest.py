import argparse
import threading
import logging
import time

from flask import Flask, request

from client import ShelfClient
from datatypes.tag import Tag
import messages
import readerapi
import config


logger = logging.getLogger(__name__)

app = Flask("ShelfRestServer")
shelf_client = ShelfClient(client_name="RestAPI")

# Add a heart beat to the ESP32 tag reader. When the heat beat has not been received
# for a while, call the /init endpoint again to reinitialize the connection.
# This is needed because the ESP32 tag reader sometimes loses connection to the backend
# and does not recover until /init endpoint is called again
last_heartbeat: float = 0
TAG_READER_HEARTBEAT_INTERVAL_S = 35  # The tag reader has a 30s heartbeat interval. See esp32-tags/main/backend.c


def send_shelf_init():
    """Send the /init command to the tag reader to initialize it and let it know where this REST API runs."""
    logger.info("Sending shelf init to tag reader")
    shelf_address: str = ""
    rest_api_address: str = ""

    response: messages.Message|messages.GetShelfAddressResponse|None = shelf_client.send_request(messages.GetShelfAddress())
    if not response:
        logger.error("Failed to get shelf address from backend")
        return

    if not isinstance(response, messages.GetShelfAddressResponse):
        logger.error("Invalid response type from backend, expected GetShelfAddressResponse")
        return

    if response.shelf_address is None:
        logger.error("Shelf address is not set in backend, cannot initialize tag reader")
        return

    shelf_address = response.shelf_address
    rest_api_address = response.rest_api_address
    logger.info(f"Got shelf address from backend: {shelf_address}")

    api: readerapi.ReaderAPI = readerapi.ReaderAPI(shelf_address, rest_api_address)
    if api.init_reader():
        logger.info("Successfully initialized tag reader")
    else:
        logger.error("Failed to initialize tag reader")


def heartbeat_check_thread():
    """A thread that checks if the heartbeat from the tag reader has been received recently.
    If not, it calls the /init endpoint again to reinitialize the connection."""
    global last_heartbeat
    logger.info("Starting heartbeat check thread")
    send_shelf_init()
    while True:
        time.sleep(TAG_READER_HEARTBEAT_INTERVAL_S)
        logger.info(f"Time since last sleep: {int(time.time() - last_heartbeat)}s")
        if time.time() - last_heartbeat > TAG_READER_HEARTBEAT_INTERVAL_S:
            logger.warning("🔴 No heartbeat received from tag reader")
            try:
                send_shelf_init()
                if not shelf_client.is_connected():
                    logger.warning("Not connected to backend, trying to reconnect")
                    shelf_client.connect()
                if not shelf_client.send_request(messages.TagReaderHeartbeat(False)):
                    logger.error("Failed to send TagReaderHeartbeat message to backend")
            except Exception as e:
                logger.error("Error sending TagReaderHeartbeat message to backend", exc_info=e)


@app.route("/heartbeat")
def rest_heartbeat():
    """Receive heartbeat from the tag reader and publish the heart beat to the backend."""
    global last_heartbeat
    last_heartbeat = time.time()
    if not shelf_client.send_request(messages.TagReaderHeartbeat(True)):
        logger.error("Failed to send TagReaderHeartbeat message to backend")
    return "OK"


@app.route("/reboot")
def rest_reboot():
    """Called when the tag reader has rebooted."""
    # TODO: Publish reboot to the backend
    return "OK"


@app.route("/tagfound")
def rest_tagfound():
    """Receive tag found from the tag reader and publish the tag to the backend."""
    try:
        slot: str|None = request.args.get("slot")
        if slot is None:
            return "NOK"
        uid: str|None = request.args.get("uid")
        if uid is None:
            return "NOK"
        tag_data: str|None = request.args.get("tag")
        if tag_data is None:
            return "NOK"
        slot_number: int = int(slot)
        slot_index: int = slot_number - 1
        logger.info(f"Found tag, slot:{slot_index} data:{tag_data} uid:{uid}")
        if not shelf_client.send_request(messages.TagFound(slot_index, Tag(uid, tag_data))):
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
        slot: str|None = request.args.get("slot")
        if slot is None:
            return "NOK"
        slot_number: int = int(slot)
        slot_index: int = slot_number - 1
        logger.info(f"Tag removed, slot:{slot_index}")
        if not shelf_client.send_request(messages.TagRemoved(slot_index)):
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
        slot: str|None = request.args.get("slot")
        if slot is None:
            return "NOK"
        uid: str|None = request.args.get("uid")
        if uid is None:
            return "NOK"
        slot_number: int = int(slot)
        slot_index: int = slot_number - 1
        logger.info(f"Unformatted tag, slot:{slot_index}")
        if not shelf_client.send_request(messages.UnformattedTagFound(slot_index, Tag(uid))):
            logger.error("Failed to send UnformattedTagFound message to backend")
            return "NOK"
    except Exception as e:
        logger.error("API error", exc_info=e)
        return "NOK"
    return "OK"


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="This is the BambooTag REST API")
    parser.add_argument("-v", "--verbose", help="Increase output verbosity", action="store_true")
    parser.add_argument("-d", "--debug", help="Run in debug mode, Flask will make the app restart if changed", action="store_true")
    args = parser.parse_args()
    level = logging.DEBUG if args.verbose else logging.INFO

    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=level)
    logging.info("🔵 Starting Filament Shelf REST App")

    while not shelf_client.connect():
        logger.warning("Failed to connect to backend, retrying in 5 seconds")
        time.sleep(5)
    logger.info("Connected to backend")

    heartbeat_thread = threading.Thread(target=heartbeat_check_thread, daemon=True)
    heartbeat_thread.start()

    app.run(host = '0.0.0.0', port = config.FILAMENT_BACKEND_REST_PORT, debug = args.debug)

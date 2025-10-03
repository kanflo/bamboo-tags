import argparse
import threading
import socket
import logging
import time

import requests
from flask import Flask, request

from client import ShelfClient
import messages


#from tag import Tag, TagState

logger = logging.getLogger(__name__)

app = Flask("ShelfRestServer")
shelf_client = ShelfClient(client_name="RestAPI")

FILAMENT_BACKEND_PORT = 8000

# Add a heart beat to the ESP32 tag reader. When the heat beat has not been received
# for a while, call the /init endpoint again to reinitialize the connection.
# This is needed because the ESP32 tag reader sometimes loses connection to the backend
# and does not recover until /init endpoint is called again
last_heartbeat: float = 0
HEARTBEAT_INTERVAL = 15  # seconds

# r = requests.get(f"http://bambootags.local:8000/init?server={self.get_my_ip()}&port={FILAMENT_BACKEND_PORT}")

def get_my_ip() -> str:
    """Get the IP address of the current machine."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.connect(("8.8.8.8", 80))
    my_ip: str = s.getsockname()[0]
    s.close()
    return my_ip


def send_shelf_init():
    logger.info("Sending shelf init to tag reader")
    r = requests.get(f"http://bambootags.local:8000/init?server={get_my_ip()}&port={FILAMENT_BACKEND_PORT}")


def heartbeat_check():
    global last_heartbeat
    logger.info("Starting heartbeat check thread")
    send_shelf_init()
    while True:
        time.sleep(HEARTBEAT_INTERVAL)
        logger.info(f"{time.time() - last_heartbeat}")
        if time.time() - last_heartbeat > HEARTBEAT_INTERVAL:
            logger.warning("No heartbeat received from tag reader")
            try:
                send_shelf_init()
                if not shelf_client.send_request(messages.TagReaderHeartbeat(False)):
                    logger.error("Failed to send TagReaderHeartbeat message to backend")
            except Exception as e:
                logger.error("Error sending TagReaderHeartbeat message to backend", exc_info=e)


@app.route("/heartbeat")
def rest_heartbeat():
    global last_heartbeat
    last_heartbeat = time.time()
    if not shelf_client.send_request(messages.TagReaderHeartbeat(True)):
        logger.error("Failed to send TagReaderHeartbeat message to backend")
    return "OK"


@app.route("/tagfound")
def rest_tagfound():
    try:
        logger.info(f"Found tag, args:{request.args}")
        slot_number: int = int(request.args.get("slot")) # pyright: ignore[reportUnknownVariableType]
        slot_index: int = slot_number - 1
        tag_data: str = request.args.get("tag") # type: ignore
        uid: str = request.args.get("uid").replace(" ", "") # type: ignore
        logger.info(f"Found tag, slot:{slot_index} data:{tag_data} uid:{uid}")
        if not shelf_client.send_request(messages.TagFound(slot_index, tag_data, uid)): # type: ignore
            logger.error("Failed to send TagFound message to backend")
            return "NOK"
    except Exception as e:
        logger.error("API error", exc_info=e)
        return "NOK"
    return "OK"

@app.route("/tagremoved")
def rest_tag_removed():
    try:
        global filament_shelf
        slot_number: int = int(request.args.get("slot")) # type: ignore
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
    try:
        global filament_shelf
        slot_number: int = int(request.args.get("slot")) # type: ignore
        slot_index: int = slot_number - 1
        uid: str = request.args.get("uid") # type: ignore
        logger.info(f"Unformatted tag, slot:{slot_index}")
        if not shelf_client.send_request(messages.UnformattedTagFound(slot_index, uid)): # pyright: ignore[reportUnknownArgumentType]
            logger.error("Failed to send UnformattedTagFound message to backend")
            return "NOK"
    except Exception as e:
        logger.error("API error", exc_info=e)
        return "NOK"
    return "OK"


if __name__ == '__main__':
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    logging.info("🔵 Starting Filament Shelf REST App")

    parser = argparse.ArgumentParser(description="This is the BambooTag REST API")
    parser.add_argument("-v", "--verbose", help="Increase output verbosity", action="store_true")
    parser.add_argument("-d", "--debug", help="Run in debug mode", action="store_true")
    args = parser.parse_args()
    level = logging.DEBUG if args.verbose else logging.WARNING

    heartbeat_thread = threading.Thread(target=heartbeat_check, daemon=True)
    heartbeat_thread.start()

    while not shelf_client.connect():
        logger.warning("Failed to connect to backend, retrying in 5 seconds")
        time.sleep(5)

    app.run(host = '0.0.0.0', port = FILAMENT_BACKEND_PORT, debug = args.debug)

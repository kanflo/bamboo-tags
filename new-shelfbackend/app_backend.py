"""
The backend application for the filament shelf.
"""

import socket
import select
import pickle
import time
import random
import logging
#import shelfbackend
import messages

from datatypes.shelf import FilamentShelf
from datatypes.slot import Slot
from datatypes.tag import Tag, TagState

from hostconfig import BACKEND_ADDRESS, BACKEND_PORT

logger = logging.getLogger(__name__)

SHELF_SLOT_COUNT = 4

shelf = FilamentShelf(SHELF_SLOT_COUNT)

def filament_backend():
    """Main function to run the filament backend."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_sock:
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.bind((BACKEND_ADDRESS, BACKEND_PORT))
        server_sock.listen()
        server_sock.setblocking(False)
        logger.info(f"Server listening on {BACKEND_ADDRESS}:{BACKEND_PORT}")

        sockets: list[socket.socket] = [server_sock]
        clients: dict[socket.socket, tuple[str, int]] = {}

        while True:
            readable, _, _ = select.select(sockets, [], [])
            for sock in readable:
                if sock is server_sock:
                    conn, addr = server_sock.accept()
                    conn.setblocking(False)
                    sockets.append(conn)
                    clients[conn] = addr
                    logger.info(f"Connected by {addr}")
                else:
                    data = sock.recv(4096)
                    if data:
                        try:
                            logger.info("🟠 Got message")
                            msg: messages.Message = pickle.loads(data)
                            if isinstance(msg, messages.Hello):
                                logger.info(f"Received hello from: {msg.client_name}")
                                # TODO: Store client name somewhere
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.ShelfState):
                                logger.info(f"Received shelf state")
                                sock.sendall(pickle.dumps(messages.ShelfState(shelf)))
                            elif isinstance(msg, messages.AMSUpdate):
                                logger.info(f"Received AMS update: {msg.ams_data}")
                                shelf.set_printer_connected(True)
                                shelf.ams_update(msg.ams_data)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.PrinterConnected):
                                logger.info(f"Received printer connected message")
                                shelf.set_printer_connected(True)
                                shelf.set_printer_name(msg.printer_name)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.PrinterDisconnected):
                                logger.info(f"Received printer disconnected message")
                                shelf.set_printer_connected(False)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.PrintJobStatus):
                                logger.info(f"Received printer job status")
                                shelf.set_printjob_status(msg.status)
                                shelf.set_printer_connected(True)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.TagFound):
                                logger.info(f"Tag found in slot {msg.slot_index}: {msg.tag_data} (uid: {msg.uid})")
                                shelf.set_slot_tag(msg.slot_index, Tag(TagState.SYNCING, msg.tag_data, msg.uid))
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.UnformattedTagFound):
                                logger.info(f"Unformatted tag found in slot {msg.slot_index}: (uid: {msg.uid})")
                                shelf.set_slot_tag(msg.slot_index, Tag(TagState.INVALID, None, msg.uid))
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.TagRemoved):
                                logger.info(f"Tag removed from slot {msg.slot_index}")
                                shelf.clear_slot_tag(msg.slot_index)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.TagReaderHeartbeat):
                                logger.info(f"Received ESP32 heartbeat, is beating: {msg.is_beating}")
                                shelf.set_esp32_connected(msg.is_beating)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            else:
                                logger.error(f"🔴 Received unknown message: {msg}")
                                sock.sendall(pickle.dumps(messages.BackendResponse("Unnown message type")))
                        except Exception as e:
                            logger.error(f"🔴 Error unpickling data: {e}", exc_info=e)
                            sock.sendall(pickle.dumps(messages.BackendResponse("Protocol error")))
                    else:
                        logger.info(f"Disconnected {clients[sock]}")
                        sockets.remove(sock)
                        sock.close()
                        del clients[sock]

# 2025-09-28 11:24:16,474 __main__ app_printer.py:80 INFO HMS: HMSList(_count=1, _errors={'Count': 1, '1-Code': 'HMS_0300_0D00_0001_0008', '1-Error': 'unknown', '1-Wiki': 'https://wiki.bambulab.com/en/x1/troubleshooting/hmscode/0300_0D00_0001_0008', '1-Severity': 'fatal'})

if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    logging.info("🔵 Starting Filament Backend App")

    filament_backend()

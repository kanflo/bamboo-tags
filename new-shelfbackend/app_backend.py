"""
The backend application for the filament shelf.
"""

import sys
import socket
import select
import pickle
import time
import random
import logging
#import shelfbackend
import messages

from typing import Any

from datatypes.shelf import FilamentShelf
from datatypes.slot import Slot
from datatypes.tag import Tag

from hostconfig import BACKEND_ADDRESS, BACKEND_PORT

logger = logging.getLogger(__name__)

SHELF_SLOT_COUNT = 4

shelf = FilamentShelf(SHELF_SLOT_COUNT)



class Client:
    def __init__(self, addr: tuple[str, int], client_name: str = "Unknown"):
        self._addr: tuple[str, int] = addr
        self._client_name: str = client_name
        self._last_seen: float = time.time()
        self._push_requested: bool = False

    def was_seen(self):
        self._last_seen = time.time()

    @property
    def addr(self) -> tuple[str, int]:
        return self._addr

    @property
    def client_name(self) -> str:
        return self._client_name

    @client_name.setter
    def client_name(self, client_name: str):
        self._client_name = client_name

    @property
    def last_seen(self) -> float:
        return self._last_seen

    @property
    def push_requested(self) -> bool:
        return self._push_requested

    @push_requested.setter
    def push_requested(self, push_requested: bool):
        self._push_requested = push_requested

    def __repr__(self) -> str:
        return f"Client({self._client_name}, {self._addr}, last seen: {time.ctime(self._last_seen)})"


def filament_backend():
    """Main function to run the filament backend."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_sock:
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        start_time: float = time.time()
        while time.time() - start_time < 5:
            try:
                server_sock.bind((BACKEND_ADDRESS, BACKEND_PORT))
                break
            except OSError as e:
                logger.warning(f"Port {BACKEND_PORT} is in use, retrying in 1 second...")
                time.sleep(1)
        else:
            logger.error(f"Could not bind to port {BACKEND_PORT}, exiting")
            sys.exit(1)
        server_sock.listen()
        server_sock.setblocking(False)
        logger.info(f"Server listening on {BACKEND_ADDRESS}:{BACKEND_PORT}")

        sockets: list[socket.socket] = [server_sock]
        clients: dict[socket.socket, Client] = {}

        last_update: float = 0

        while True:
            readable, _, _ = select.select(sockets, [], [])
            for sock_iterator in readable:
                if sock_iterator is server_sock:
                    sock, addr = server_sock.accept()
                    sock.setblocking(False)
                    sockets.append(sock)
                    clients[sock] = Client(addr)
                    logger.info(f"Connected by {addr}")
                else:
                    sock = sock_iterator
                    try:
                        print(sock)
                        data = sock.recv(4096)
                    except Exception as e:
                        logger.error(f"Got {e} on recv, closing socket for client {clients[sock]}")
                        logger.info(f"Disconnected {clients[sock]}")
                        del clients[sock]
                        for client in clients:
                            logger.info(client)
                        sockets.remove(sock)
                        sock.close()
                        continue
                    if data:
                        try:
                            logger.info("🟠 Got message")
                            clients[sock].was_seen()
                            msg: messages.Message = pickle.loads(data)
                            if isinstance(msg, messages.Hello):
                                logger.info(f"Received hello from: {msg.client_name}{' (push updates)' if msg.push_updates else ''}")
                                clients[sock].client_name = msg.client_name
                                clients[sock].push_requested = msg.push_updates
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
                                logger.info(f"Tag found in slot {msg.slot_index}: {msg.tag}")
                                shelf.set_slot_tag(msg.slot_index, msg.tag)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.UnformattedTagFound):
                                logger.info(f"Unformatted tag found in slot {msg.slot_index}: (uid: {msg.uid})")
                                shelf.set_slot_tag(msg.slot_index, Tag(msg.uid))
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.TagRemoved):
                                logger.info(f"Tag removed from slot {msg.slot_index}")
                                shelf.clear_slot_tag(msg.slot_index)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.TagReaderHeartbeat):
                                logger.info(f"Received ESP32 heartbeat, is beating: {msg.is_beating}")
                                shelf.set_esp32_connected(msg.is_beating)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.TestPush):
                                if "--test" in sys.argv:
                                    logger.info(f"Received Test push")
                                    sock.sendall(pickle.dumps(messages.BackendResponse()))
                                    time.sleep(1)
                                    for s in clients:
                                        if clients[s].push_requested:
                                            logger.info(f"Sending test push to {clients[s].client_name}")
                                            s.sendall(pickle.dumps(messages.TestPush()))
                                else:
                                    sock.sendall(pickle.dumps(messages.BackendResponse("Not in test mode")))
                            elif isinstance(msg, messages.TestQuit):
                                if "--test" in sys.argv:
                                    logger.info(f"Received Test quit")
                                    sock.sendall(pickle.dumps(messages.BackendResponse()))
                                    for sock in clients:
                                        logger.info(f"Sending quit to {clients[sock].client_name}")
                                        sock.sendall(pickle.dumps(messages.TestQuit()))
                                        sock.close()
                                    server_sock.close()
                                    sys.exit()
                                else:
                                    sock.sendall(pickle.dumps(messages.BackendResponse("Not in test mode")))
                            else:
                                logger.error(f"🔴 Received unknown message: {msg}")
                                sock.sendall(pickle.dumps(messages.BackendResponse("Unknown message type")))
                        except Exception as e:
                            logger.error(f"🔴 Error unpickling data: {e}", exc_info=e)
                            sock.sendall(pickle.dumps(messages.BackendResponse("Protocol error")))

                        # Check if we should inform clients with updated shelf state
                        if shelf.last_update > last_update:
                            last_update = shelf.last_update
                            for s in clients:
                                if clients[s].push_requested:
                                    logger.info(f"Informing {clients[s].client_name} of shelf update")
                                    s.sendall(pickle.dumps(messages.ShelfUpdated(shelf.last_update)))

                    else:
                        logger.info(f"Disconnected {clients[sock]}")
                        sockets.remove(sock)
                        sock.close()
                        del clients[sock]
                        logger.info(clients)

# 2025-09-28 11:24:16,474 __main__ app_printer.py:80 INFO HMS: HMSList(_count=1, _errors={'Count': 1, '1-Code': 'HMS_0300_0D00_0001_0008', '1-Error': 'unknown', '1-Wiki': 'https://wiki.bambulab.com/en/x1/troubleshooting/hmscode/0300_0D00_0001_0008', '1-Severity': 'fatal'})

if __name__ == "__main__":
    level = logging.DEBUG if "-v" in sys.argv else logging.INFO
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=level)
    logging.info("🔵 Starting Filament Backend App")

    filament_backend()

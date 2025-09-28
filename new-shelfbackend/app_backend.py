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
                                shelf.ams_update(msg.ams_data)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.PrinterConnected):
                                logger.info(f"Received printer connected message")
                                shelf.set_printer_connected(True)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            else:
                                logger.info(f"Received unknown message: {msg}")
                            # Create a Response object and send it back
                            #resp: Response = Response(req.command, req.value)
                            #sock.sendall(pickle.dumps(resp))
                        except Exception as e:
                            logger.error(f"Error unpickling data: {e}", exc_info=e)
                            sock.sendall(pickle.dumps(messages.BackendResponse("Protocol error")))
                    else:
                        logger.info(f"Disconnected {clients[sock]}")
                        sockets.remove(sock)
                        sock.close()
                        del clients[sock]


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    logging.info("🔵 Starting Filament Backend App")

    filament_backend()

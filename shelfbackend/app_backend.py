"""
The backend application for the filament shelf.
"""

import argparse
import sys
import socket
import select
import pickle
import time
import logging
import messages
import requests
from datetime import datetime, timezone

import peewee

import config
from datatypes.shelf import FilamentShelf
from datatypes.tag import Tag
from datatypes.client import Client

from hostconfig import BACKEND_ADDRESS, BACKEND_PORT

logger = logging.getLogger(__name__)

SHELF_SLOT_COUNT = 4

shelf = FilamentShelf(SHELF_SLOT_COUNT)
db: peewee.SqliteDatabase = peewee.SqliteDatabase(sys.argv[-1])


class Filament(peewee.Model):
    id = peewee.PrimaryKeyField()
    uid = peewee.CharField(unique=True)
    filament_description = peewee.CharField()
    color_name = peewee.CharField()
    color_code = peewee.CharField()
    type_code = peewee.CharField()
    maker = peewee.CharField()
    owner = peewee.CharField()
    owner_serial = peewee.CharField()
    weight = peewee.IntegerField()
    created_at = peewee.DateTimeField(default=datetime.now().astimezone(timezone.utc))
    updated_at = peewee.DateTimeField(default=datetime.now().astimezone(timezone.utc))
    class Meta:
        database = db  # use the SQLite database

def get_my_ip() -> str:
    """Get the IP address of the current machine."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.connect(("8.8.8.8", 80))
    my_ip: str = s.getsockname()[0]
    s.close()
    return my_ip

class FilamentBackend:
    """The filament backend, keeper of states"""
    def __init__(self):
        self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._shelf_address: str = "bambootags.local:8000"  # TODO: Save in database or config file
        start_time: float = time.time()
        while time.time() - start_time < 5:
            try:
                self._server_sock.bind((BACKEND_ADDRESS, BACKEND_PORT))
                break
            except OSError as e:
                logger.warning(f"Port {BACKEND_PORT} is in use, retrying in 1 second...")
                time.sleep(1)
        else:
            logger.error(f"Could not bind to port {BACKEND_PORT}, exiting")
            sys.exit(1)
        self._server_sock.listen()
        self._server_sock.setblocking(False)
        logger.info(f"Server listening on {BACKEND_ADDRESS}:{BACKEND_PORT}")

        self._sockets: list[socket.socket] = [self._server_sock]
        self._clients: dict[socket.socket, Client] = {}


    def db_add_tag(self, tag: Tag):
        """Add a written tag to the database"""
        try:
            filament = Filament.get(Filament.uid == tag.uid) # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
            updated: bool = False
            if filament.filament_description != tag.filament_description: # pyright: ignore[reportUnknownMemberType]
                filament.filament_description = tag.filament_description
                updated = True
            if filament.color_name != tag.color_name: # pyright: ignore[reportUnknownMemberType]
                filament.color_name = tag.color_name
                updated = True
            if filament.color_code != tag.color_code: # pyright: ignore[reportUnknownMemberType]
                filament.color_code = tag.color_code
                updated = True
            if filament.color_code != tag.color_code: # pyright: ignore[reportUnknownMemberType]
                filament.color_code = tag.color_code
                updated = True
            if filament.type_code != tag.type_code: # pyright: ignore[reportUnknownMemberType]
                filament.type_code = tag.type_code
                updated = True
            if filament.maker != tag.maker: # pyright: ignore[reportUnknownMemberType]
                filament.maker = tag.maker
                updated = True
            if filament.owner != tag.owner: # pyright: ignore[reportUnknownMemberType]
                filament.owner = tag.owner
                updated = True
            if filament.owner_serial != tag.owner_serial: # pyright: ignore[reportUnknownMemberType]
                filament.owner_serial = tag.owner_serial
            if updated:
                filament.updated_at = datetime.now().astimezone(timezone.utc)
                filament.save() # pyright: ignore[reportUnknownMemberType]
                logger.info(f"Tag updated")
        except peewee.DoesNotExist:
            logger.info("Adding tag to database")
            Filament.create(uid = tag.uid, # pyright: ignore[reportUnknownMemberType]
                            filament_description = tag.filament_description,
                            color_name = tag.color_name,
                            color_code = tag.color_code,
                            type_code = tag.type_code,
                            maker = tag.maker,
                            owner = tag.owner,
                            owner_serial = tag.owner_serial,
                            weight = 0)  # TODO: Handle weight


    def send_to(self, client_name: str, message: messages.Message):
        """Send message to a client"""
        message_sent: bool = False
        for s in self._clients:
            if self._clients[s].client_name == "PrinterApp Push":
                logger.info("⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪⚪")
                logger.info(f"Sending message to {client_name}")
                s.sendall(pickle.dumps(message))
                message_sent = True
        if not message_sent:
            logger.error(f"🔴 Client {client_name} not found!")


    def run(self, test_mode: bool):
        """Main function to run the filament backend."""
        last_update: float = 0

        while True:
            readable, _, _ = select.select(self._sockets, [], [])
            for sock_iterator in readable:
                if sock_iterator is self._server_sock:
                    sock, addr = self._server_sock.accept()
                    sock.setblocking(False)
                    self._sockets.append(sock)
                    self._clients[sock] = Client(addr)
                    logger.info(f"Connected by {addr}")
                else:
                    sock = sock_iterator
                    try:
                        data = sock.recv(4096)
                    except Exception as e:
                        logger.error(f"Got {e} on recv, closing socket for client {self._clients[sock]}")
                        logger.info(f"Disconnected {self._clients[sock]}")
                        del self._clients[sock]
                        for client in self._clients:
                            logger.info(client)
                        self._sockets.remove(sock)
                        sock.close()
                        continue
                    if data:
                        try:
                            logger.info("🟠 Got message")
                            self._clients[sock].was_seen()
                            msg: messages.Message = pickle.loads(data)
                            if isinstance(msg, messages.Hello):
                                logger.info(f"Received hello from: {msg.client_name}{' (push updates)' if msg.push_updates else ''}")
                                self._clients[sock].client_name = msg.client_name
                                self._clients[sock].push_requested = msg.push_updates
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.ShelfState):
                                logger.info(f"Received shelf state")
                                sock.sendall(pickle.dumps(messages.ShelfState(shelf)))
                            elif isinstance(msg, messages.AMSUpdate):
                                logger.info(f"Received AMS update: {msg.ams_data}")
                                shelf.printer_is_connected = True
                                in_sync: bool = shelf.ams_update(msg.ams_data)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                                if in_sync:
                                    logger.info("🔵 🔵 🔵 🔵 🔵 🔵 🔵 🔵")
                                    url =f"http://{self._shelf_address}/led?slot={msg.ams_data.tray_id+1}&state=ams_synced"
                                    logger.info(url)
                                    requests.get(url)
                            elif isinstance(msg, messages.PrinterConnected):
                                logger.info(f"Received printer connected message")
                                shelf.printer_is_connected = True
                                shelf.printer_name = msg.printer_name
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.PrinterDisconnected):
                                logger.info(f"Received printer disconnected message")
                                shelf.printer_is_connected = False
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.PrintJobStatus):
                                logger.info(f"Received printer job status")
                                shelf.set_printjob_status(msg.status)
                                shelf.printer_is_connected = True
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.TagFound):
                                logger.info(f"Tag found in slot {msg.slot_index}: {msg.tag}")
                                in_sync: bool = shelf.set_slot_tag(msg.slot_index, msg.tag)
                                self.db_add_tag(msg.tag)
                                if msg.tag.is_valid:
                                    # TODO: Resend after 8-10s if the slot does not become synced
                                    self.send_to("PrinterApp Push", msg)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                                if in_sync:
                                    logger.info("🔵🔵🔵🔵🔵🔵🔵🔵")
                                    url: str = f"http://{self._shelf_address}/led?slot={msg.slot_index+1}&state=ams_synced"
                                    logger.info(url)
                                    requests.get(url)
                            elif isinstance(msg, messages.UnformattedTagFound):
                                logger.info(f"Unformatted tag found in slot {msg.slot_index}: (uid: {msg.tag.uid})")
                                shelf.set_slot_tag(msg.slot_index, Tag(msg.tag.uid))
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.TagRemoved):
                                logger.info(f"Tag removed from slot {msg.slot_index}")
                                shelf.clear_slot_tag(msg.slot_index)
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.TagReaderHeartbeat):
                                logger.info(f"Received ESP32 heartbeat, is beating: {msg.is_beating}")
                                shelf.esp32_is_connected = msg.is_beating
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.ListClients):
                                logger.info(f"Received client list request")
                                client_list: list[Client] = []
                                for s in self._clients:
                                    client_list.append(self._clients[s])
                                sock.sendall(pickle.dumps(messages.ListClients(client_list)))
                            elif isinstance(msg, messages.SetShelfAddress):
                                logger.info(f"Received set shelf address request: {msg.address}")
                                self._shelf_address = msg.address
                                sock.sendall(pickle.dumps(messages.BackendResponse()))
                            elif isinstance(msg, messages.GetShelfAddress):
                                logger.info(f"Received get shelf address request")
                                sock.sendall(pickle.dumps(messages.GetShelfAddressResponse(self._shelf_address, f"{get_my_ip()}:{config.FILAMENT_BACKEND_REST_PORT}")))
                            elif isinstance(msg, messages.TestPush):
                                if test_mode:
                                    logger.info(f"Received Test push")
                                    sock.sendall(pickle.dumps(messages.BackendResponse()))
                                    time.sleep(1)
                                    for s in self._clients:
                                        if self._clients[s].push_requested:
                                            logger.info(f"Sending test push to {self._clients[s].client_name}")
                                            s.sendall(pickle.dumps(messages.TestPush()))
                                else:
                                    sock.sendall(pickle.dumps(messages.BackendResponse("Not in test mode")))
                            elif isinstance(msg, messages.TestQuit):
                                if test_mode:
                                    logger.info(f"Received Test quit")
                                    sock.sendall(pickle.dumps(messages.BackendResponse()))
                                    for sock in self._clients:
                                        logger.info(f"Sending quit to {self._clients[sock].client_name}")
                                        sock.sendall(pickle.dumps(messages.TestQuit()))
                                        sock.close()
                                    self._server_sock.close()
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
                            for s in self._clients:
                                if self._clients[s].push_requested:
                                    logger.info(f"Informing {self._clients[s].client_name} of shelf update")
                                    s.sendall(pickle.dumps(messages.ShelfUpdated(shelf.last_update)))

                    else:
                        logger.info(f"Disconnected {self._clients[sock]}")
                        self._sockets.remove(sock)
                        sock.close()
                        del self._clients[sock]
                        logger.info(self._clients)

# 2025-09-28 11:24:16,474 __main__ app_printer.py:80 INFO HMS: HMSList(_count=1, _errors={'Count': 1, '1-Code': 'HMS_0300_0D00_0001_0008', '1-Error': 'unknown', '1-Wiki': 'https://wiki.bambulab.com/en/x1/troubleshooting/hmscode/0300_0D00_0001_0008', '1-Severity': 'fatal'})

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="This is the BambooTag Backend")
    parser.add_argument("-v", "--verbose", help="Increase output verbosity", action="store_true")
    parser.add_argument("-t", "--test", help="Enable test mode", action="store_true")
    parser.add_argument('database', type=str, help='Path to filament database')

    args = parser.parse_args()
    level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=level)
    db.connect()
    db.create_tables([Filament]) # pyright: ignore[reportUnknownMemberType]
    # f = Filament.create(uid = "11:22:33:44", filament_description = "Filament", color_name = "Devilish Orange", color_code = "ff0000ff", type_code = "CFL100", maker = "PolyTerra", owner = "Johan", weight = 42)
    logging.info("🔵 Starting Filament Backend App")
    backend = FilamentBackend()
    backend.run(args.test)
    db.close()

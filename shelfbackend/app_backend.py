"""
The backend application for the filament self.
"""

import argparse
import json
import os
from typing import Any
import sys
import socket
import select
import framing
import time
import logging
import threading
import queue
import messages
import requests
from datetime import datetime, timezone

import peewee
from playhouse.migrate import SqliteMigrator, migrate

from datatypes.shelf import SHELF_SLOT_COUNT, FilamentShelf
from datatypes.tag import Tag
from datatypes.slot import READER_DISABLED, READER_FAILING, READER_OK, READER_STATES
from datatypes.client import Client

import bambooconfig
import journallog
from bambooconfig import cfg
from safefile import write_atomically
from settings import BackendSettings, SettingType, BAMBU_REGION, OPTIONAL_SETTINGS
from readerapi import ReaderAPI, TagRejected, DEFAULT_PORT as SHELF_DEFAULT_PORT
import shelfdiscovery
from printersync import LED_OFF, PrinterSync
from snitch import ShelfSnitch
from client import set_debug_mode
import pybambu_setup  # Must be imported before pybambu # pyright: ignore[reportUnusedImport]
from pybambu.bambu_cloud import BambuCloud

logger = logging.getLogger(__name__)

# Seconds between checks that the AMS slots match the tags, see sync_printer()
PRINTER_SYNC_INTERVAL = 2.0
# Seconds before trying again to set an LED that could not be set
LED_RETRY_INTERVAL = 30.0
# Seconds before a tag in the old format is rewritten again if rewriting it failed.
# TODO: Remove the rewriting once all tags are in the new format
TAG_REWRITE_RETRY_INTERVAL = 60.0
# How long to look for a started print job in Bambu Cloud, and how often
PRINT_JOB_FETCH_TIMEOUT = 10 * 60
PRINT_JOB_FETCH_INTERVAL = 30
# A cloud print job started earlier than this before we saw the printer start printing is an older job
PRINT_JOB_MAX_AGE = 15 * 60
# Print job states (lower case) in which the printer reports the progress of the current job
PROGRESS_STATES = ["running", "pause"]
# An upgrade with no word from the shelf for this many seconds has failed, eg. the shelf lost
# power. It reports progress every 32 kB and finishes a few seconds after the last.
OTA_STALL_TIMEOUT = 30
# A client that has this many bytes of messages it has not read is dropped, it reconnects
MAX_SEND_BUFFER = 2 * framing.MAX_MESSAGE_SIZE

# Enforce foreign keys, so that on_delete works for the PrintJobUsage references
# The database path is set with db.init() once the config has been loaded
db: peewee.SqliteDatabase = peewee.SqliteDatabase(None, pragmas={"foreign_keys": 1})


def utc_now() -> datetime:
    """Current time in UTC. Used as a callable field default, so it is evaluated for each new row."""
    return datetime.now().astimezone(timezone.utc)

class Filament(peewee.Model):
    id = peewee.AutoField()
    uid = peewee.CharField(unique=True)
    filament_description = peewee.CharField()
    color_name = peewee.CharField()
    color_code = peewee.CharField()
    type_code = peewee.CharField()
    maker = peewee.CharField()
    # Remaining filament in grams
    weight = peewee.IntegerField()
    # Weight of the empty spool in grams, None if unknown
    empty_spool_weight = peewee.IntegerField(null=True)
    # Filament on the roll when it was new in grams (100% left), None if unknown
    initial_weight = peewee.IntegerField(null=True)
    # When the spool was last weighed
    weighed_at = peewee.DateTimeField(null=True)
    # The tag is in the old v1 format, as last read. TODO: Remove when all tags have been rewritten
    old_tag_format = peewee.BooleanField(default=False)
    created_at = peewee.DateTimeField(default=utc_now)
    updated_at = peewee.DateTimeField(default=utc_now)
    class Meta:
        database = db  # use the SQLite database

class SpoolWeight(peewee.Model):
    """Empty spool weight per maker and filament type. An empty type_code is the default for the maker."""
    id = peewee.AutoField()
    maker = peewee.CharField()
    type_code = peewee.CharField(default="")
    empty_weight = peewee.IntegerField()
    updated_at = peewee.DateTimeField()
    class Meta:
        database = db
        indexes = ((("maker", "type_code"), True),)

class PrintJob(peewee.Model):
    """A print job fetched from Bambu Cloud when it started. Its filament usage is subtracted from the
    filaments when it ends: all of it for a finished print, the share done for a stopped print."""
    # Values of state
    PRINTING = "printing"  # Not ended yet, nothing subtracted
    FINISHED = "finished"  # Ended as finished, the whole usage subtracted
    STOPPED = "stopped"    # Cancelled or failed, the usage times progress subtracted
    UNKNOWN = "unknown"    # Ended without known progress, nothing subtracted

    id = peewee.AutoField()
    task_id = peewee.CharField(unique=True)
    title = peewee.CharField(default="")
    started_at = peewee.DateTimeField(null=True)
    # Total filament used by the print job in grams as estimated by Bambu Cloud, for all AMS trays and the
    # external spool combined. Includes filament not subtracted from any tag. The usage per tray is in PrintJobUsage.
    weight = peewee.FloatField(default=0)
    # Jobs from before the usage was subtracted at the end were subtracted in full when they started
    state = peewee.CharField(default=FINISHED)
    # Percent done when the job ended, the share of the usage subtracted. None while printing or unknown.
    progress = peewee.IntegerField(null=True)
    ended_at = peewee.DateTimeField(null=True)
    created_at = peewee.DateTimeField(default=utc_now)
    class Meta:
        database = db

class PrintJobUsage(peewee.Model):
    """The filament a print job uses from one AMS tray, and what was subtracted from the tag synced with it"""
    # Values of status
    PENDING = "pending"                # Synced with a tag, subtracted when the print job ends
    SUBTRACTED = "subtracted"          # Subtracted from the filament
    NOT_SUBTRACTED = "not_subtracted"  # The print job ended without known progress
    NOT_SYNCED = "not_synced"          # No tag synced with the tray, or the external spool
    UNKNOWN_TAG = "unknown_tag"        # The synced tag is not in the filament database
    UNKNOWN_WEIGHT = "unknown_weight"  # The weight of the filament is not known

    id = peewee.AutoField()
    print_job = peewee.ForeignKeyField(PrintJob, backref="usages", on_delete="CASCADE")
    # Global AMS tray index (AMS index * 4 + tray), 254/255 is the external spool
    tray = peewee.IntegerField()
    # Filament the whole print job uses from the tray in grams, as estimated by Bambu Cloud
    weight = peewee.FloatField()
    # Filament as given by the print job in Bambu Cloud
    type_code = peewee.CharField(default="")  # Eg. GFL99
    filament_type = peewee.CharField(default="")  # Eg. PLA
    color = peewee.CharField(default="")  # RRGGBBAA
    # The tag synced with the tray when the print job started, kept if the filament is deleted
    uid = peewee.CharField(null=True)
    filament = peewee.ForeignKeyField(Filament, null=True, backref="print_usages", on_delete="SET NULL")
    # Remaining filament in grams before and after subtracting, None unless subtracted
    weight_before = peewee.IntegerField(null=True)
    weight_after = peewee.IntegerField(null=True)
    status = peewee.CharField()
    created_at = peewee.DateTimeField(default=utc_now)
    class Meta:
        database = db

def same_color(a: str, b: str) -> bool:
    """If two color codes like "#RRGGBB" or "RRGGBBAA" are the same color, the alpha channel is ignored"""
    return a.lower().lstrip("#")[:6] == b.lower().lstrip("#")[:6]

def parse_cloud_time(value: Any) -> datetime|None:
    """Parse a Bambu Cloud time like "2023-12-21T19:02:16Z", None if missing or malformed"""
    if not isinstance(value, str) or len(value) == 0:
        return None
    try:
        # fromisoformat does not accept "Z" before Python 3.11
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None

# The filament weight of a full roll, for rolls added before the initial weight was stored
DEFAULT_INITIAL_WEIGHT = 1000

def migrate_database():
    """Create missing tables and add columns introduced after the database was created."""
    db.create_tables([Filament, SpoolWeight, PrintJob, PrintJobUsage]) # pyright: ignore[reportUnknownMemberType]
    columns = [c.name for c in db.get_columns("filament")]
    migrator = SqliteMigrator(db)
    operations = []
    if "empty_spool_weight" not in columns:
        operations.append(migrator.add_column("filament", "empty_spool_weight", Filament.empty_spool_weight))
    if "weighed_at" not in columns:
        operations.append(migrator.add_column("filament", "weighed_at", Filament.weighed_at))
    if "initial_weight" not in columns:
        operations.append(migrator.add_column("filament", "initial_weight", Filament.initial_weight))
    if "old_tag_format" not in columns:
        operations.append(migrator.add_column("filament", "old_tag_format", Filament.old_tag_format))
    job_columns = [c.name for c in db.get_columns("printjob")]
    for name, field in [("state", PrintJob.state), ("progress", PrintJob.progress), ("ended_at", PrintJob.ended_at)]:
        if name not in job_columns:
            operations.append(migrator.add_column("printjob", name, field))
    added = len(operations)
    # The owner and roll id are no longer on the tags
    for name in ["owner", "owner_serial"]:
        if name in columns:
            operations.append(migrator.drop_column("filament", name))
    if len(operations) > 0:
        logging.info(f"Migrating database, adding {added} and dropping {len(operations) - added} column(s)")
        migrate(*operations)
    if "initial_weight" not in columns:
        # Take the existing rolls as full rolls of DEFAULT_INITIAL_WEIGHT, or of what is left if that is more
        count = Filament.update(initial_weight=peewee.fn.MAX(Filament.weight, DEFAULT_INITIAL_WEIGHT)).execute() # pyright: ignore[reportUnknownMemberType]
        logging.info(f"Set the initial weight of {count} filament(s)")
    if "old_tag_format" not in columns:
        # The tags read before the new format are in the old one, until they are read again
        count = Filament.update(old_tag_format=True).execute() # pyright: ignore[reportUnknownMemberType]
        logging.info(f"Marked the tags of {count} filament(s) as in the old format")

def lookup_empty_spool_weight(maker: str, type_code: str) -> int|None:
    """Look up the empty spool weight for maker and type, falling back to the maker default."""
    for tc in [type_code, ""]:
        row = SpoolWeight.get_or_none((peewee.fn.lower(SpoolWeight.maker) == maker.strip().lower()) & (SpoolWeight.type_code == tc)) # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        if row is not None:
            return int(row.empty_weight) # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
    return None

def same_shelf(old: ReaderAPI, old_name: str|None, new_address: str) -> bool:
    """If the shelf answering at the old address, with old_name from its /version, is the shelf at
    new_address, eg. after a rename or with an IP address instead of its name"""
    new_host = new_address.rsplit(":", 1)[0] if new_address.count(":") == 1 else new_address
    if old_name and new_host.removesuffix(".local") == old_name.removesuffix(".local"):
        return True
    old_host = old.reader_address.rsplit(":", 1)[0]
    try:
        return socket.gethostbyname(old_host) == socket.gethostbyname(new_host)
    except OSError:
        return False


def release_shelf(old: ReaderAPI, new_address: str):
    """Tell the shelf that is no longer used to forget this backend, so that it stops sending to it
    and shows that it waits for a backend. Not if it is the shelf at new_address under another
    name, eg. after a rename."""
    old_address = old.reader_address.removesuffix(f":{SHELF_DEFAULT_PORT}")
    info = old.get_version()
    if not info:
        logger.info(f"The previous shelf {old_address} did not answer, it keeps the address of this backend")
        return
    if same_shelf(old, info.get("name"), new_address):
        logger.debug(f"The previous shelf {old_address} is the shelf at {new_address}")
        return
    if old.forget_backend():
        logger.info(f"Told the previous shelf {old_address} to forget this backend, it now waits for one")
    else:
        logger.warning(f"The previous shelf {old_address} did not forget this backend, its firmware may be "
                       "too old. Reset its settings to stop it from calling this backend")


def get_my_ip() -> str|None:
    """The IP address of this machine that the tag reader should call, None if it has none"""
    # The address of the default route. Connecting a UDP socket sends nothing.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError as e:
        logger.warning(f"No default route ({e}), looking up the address of the host name")
    # No default route, eg. a network without internet access
    try:
        addresses = {str(info[4][0]) for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError as e:
        logger.error(f"Cannot look up the IP address of this machine: {e}")
        return None
    addresses = {a for a in addresses if not a.startswith("127.")}
    if not addresses:
        logger.error("This machine has no IP address but loopback")
        return None
    return sorted(addresses)[0]

class FilamentBackend:
    """The filament backend, keeper of states"""
    def __init__(self, reduce_chatter: bool = False):
        self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        #self.shelf_address: str = "bambootags.local:8000"  # TODO: Save in database or config file
        self.ota_in_progress: bool = False
        self.ota_progress: int|None = None
        self.ota_last_progress_update: float|None = None
        self.ota_success: bool|None = None
        # Cancelled with OTACancel, the shelf is told in the answer to its next progress report
        self.ota_cancelled: bool = False
        self.snitch = ShelfSnitch()
        self.reduce_chatter: bool = reduce_chatter
        if self.reduce_chatter:
            logger.warning("Keeping the chatter down in this room")

        start_time: float = time.time()
        while time.time() - start_time < 5:
            try:
                self.server_sock.bind((cfg.backend_host, cfg.backend_port))
                break
            except OSError as e:
                logger.warning(f"Port {cfg.backend_port} is in use, retrying in 1 second...")
                time.sleep(1)
        else:
            logger.error(f"Could not bind to port {cfg.backend_port}, exiting")
            sys.exit(1)
        self.server_sock.listen()
        self.server_sock.setblocking(False)
        logger.info(f"Server listening on {cfg.backend_host}:{cfg.backend_port}")

        self.sockets: list[socket.socket] = [self.server_sock]
        self.clients: dict[socket.socket, Client] = {}
        # Received bytes per client, a recv() may hold part of a message or several messages
        self.readers: dict[socket.socket, framing.MessageReader] = {}
        # Clients a send failed to, dropped by the main loop (not while iterating the clients)
        self.dead_sockets: set[socket.socket] = set()
        # Bytes not yet sent per client. The sockets are non-blocking, a client that is slow to read
        # gets the rest of a message when select() says it can take more.
        self.send_buffers: dict[socket.socket, bytearray] = {}

        self.settings: BackendSettings = BackendSettings()
        self.settings.load()
        self.reader: ReaderAPI|None = None
        self.shelf = FilamentShelf(SHELF_SLOT_COUNT)

        reader_address: str|None = self.settings.get(SettingType.SHELF_ADDRESS)
        if reader_address is not None:
            self.reader = ReaderAPI(reader_address)

        self.cloud_state: messages.BambuCloudState = messages.BambuCloudState.UNKNOWN
        self.start_cloud_check()
        # Messages for a client name from other threads, sent by the main loop
        self.pending_sends: queue.Queue[tuple[str, messages.Message]] = queue.Queue()
        # Tag lists read from the tag reader by a thread, applied to the shelf by the main loop
        self.shelf_tag_lists: queue.Queue[list[Any]] = queue.Queue()
        # Filaments that would run out in a print job, (print generation, tray -> (type code, color)),
        # found by the print job thread and applied to the shelf by the main loop
        self.runout_checks: queue.Queue[tuple[int, dict[int, tuple[str, str]]]] = queue.Queue()
        # The address of the only shelf on the network, found by the discovery thread and used by the
        # main loop if there is still no shelf address
        self.discovered_shelves: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._shelf_discovery_thread, name="shelf-discovery", daemon=True).start()
        self.shelf_sync_lock = threading.Lock()
        self.shelf_sync_running = False
        self.shelf_sync_again = False
        # Debug mode set with SetDebugMode, None until set so that each app keeps its own log level.
        # Kept in the settings while on.
        self.debug_mode: bool|None = None
        # Set with SetShelfDebugMode, the shelf sends its debug log lines. Kept in the settings.
        self.shelf_debug_mode: bool = False
        self.load_debug_modes()
        # The latest health report of the shelf and when it arrived, see ShelfHealth
        self.shelf_health: dict[str, Any]|None = None
        self.shelf_health_at: float|None = None
        # The last crash the shelf reported, see ShelfHealthResponse. Kept in a file.
        self.shelf_crash: dict[str, Any]|None = self.load_shelf_crash()
        self.shelf_counters_reset: dict[str, Any]|None = self.load_shelf_counters_reset()
        self.reader_counters_reset: dict[str, Any]|None = self.load_reader_counters_reset()

        # Sends the tags to the printer until the AMS slots match, see sync_printer()
        self.printer_sync = PrinterSync(SHELF_SLOT_COUNT)
        self.next_printer_sync: float = 0
        self.printer_was_connected: bool = False
        # The LED state last set per slot by the backend, None if unknown (eg. the tag reader set it)
        self.led_states: list[str|None] = [None] * SHELF_SLOT_COUNT
        # When to try again to set an LED that could not be set, eg. while the tag reader is offline
        self.led_retry_at: list[float] = [0.0] * SHELF_SLOT_COUNT
        # When a tag in the old format was last rewritten, by UID
        self.tag_rewrites: dict[str, float] = {}
        # LED changes for the tag reader, set by a thread as the HTTP call may be slow
        self.led_queue: queue.Queue[tuple[int, str]] = queue.Queue()
        # The print job, see print_job_status(). A print job has been seen to start and not end.
        self.print_started: bool = False
        # Percent done of the print job, the last reported while printing
        self.print_progress: int|None = None
        # If print jobs left printing when the backend stopped have been looked for
        self.checked_unended_jobs: bool = False
        # Guards the print job records, written by the main loop and the fetch thread
        self.print_lock = threading.Lock()
        # Bumped when a print job starts, a fetch thread of an earlier job gives up
        self.print_generation: int = 0
        # (generation, state, progress) of a print job that ended before it was found in the cloud
        self.pending_end: tuple[int, str, int|None]|None = None
        threading.Thread(target=self._led_thread, name="leds", daemon=True).start()

    def _shelf_discovery_thread(self):
        """Look for shelves over mDNS while there is no shelf address. If there is only one, the main
        loop uses it, with more the user picks one in the web app."""
        DISCOVERY_INTERVAL_S = 30
        reported: list[str]|None = None
        while True:
            if not self.settings.get(SettingType.SHELF_ADDRESS):
                shelves = shelfdiscovery.find_shelves()
                if shelves is None:
                    # The zeroconf package is missing, logged by find_shelves
                    return
                if len(shelves) == 1:
                    self.discovered_shelves.put(shelves[0])
                elif shelves != reported:
                    if shelves:
                        logger.warning(f"Found {len(shelves)} shelves, set the address of yours in the web app: {', '.join(shelves)}")
                    else:
                        logger.info("No shelf address, and no shelf found on the network yet")
                reported = shelves
            time.sleep(DISCOVERY_INTERVAL_S)

    def set_shelf_address(self, address: str):
        """Use the shelf at address, eg. "bambootags-a1b2c3.local" or "192.168.1.10:8000", and save it"""
        self.settings.set(SettingType.SHELF_ADDRESS, address)
        self.settings.save()
        self.use_shelf(address)

    def clear_shelf_state(self):
        """Forget the tags and LEDs of the shelf, eg. when another shelf is used. Without this, the
        LEDs of the previous shelf's tags would be set on the new shelf before its tags are read,
        and an empty slot's LED cannot be turned off by the backend."""
        self.shelf.esp32_is_connected = False
        for slot_index in range(self.shelf.slot_count):
            if self.shelf.slot(slot_index).tag is not None:
                self.shelf.clear_slot_tag(slot_index)
        while not self.led_queue.empty():
            try:
                self.led_queue.get_nowait()
            except queue.Empty:
                break
        self.forget_leds()

    def forget_shelf(self):
        """No shelf, as on a new installation. The discovery thread looks for one again."""
        logger.info("Forgetting the shelf")
        self.reader = None
        self.clear_shelf_state()

    def use_shelf(self, address: str):
        """Talk to the shelf at address from now on. A shelf at a new address may be another shelf,
        so tell it where the REST API is and read its tags, replacing those of the previous one."""
        previous: str|None = self.reader.reader_address if self.reader else None
        if ReaderAPI(address).reader_address == previous:
            self.forget_leds()
            return
        # Before the new reader is set, so that the LED thread sends nothing of the previous shelf
        # to it. Connected again with the first heartbeat of the new shelf.
        self.clear_shelf_state()
        self.reader = ReaderAPI(address)
        logger.info(f"Using the shelf {self.shelf_name()}")
        my_ip: str|None = get_my_ip()
        rest_api_address: str|None = f"{my_ip}:{cfg.rest_port}" if my_ip else None
        reader = ReaderAPI(address, rest_api_address)
        name = self.shelf_name()
        previous_reader: ReaderAPI|None = ReaderAPI(previous) if previous else None
        def init():
            if previous_reader is not None:
                release_shelf(previous_reader, address)
            if rest_api_address and reader.init_reader():
                logger.info(f"The shelf {name} now uses the REST API at {rest_api_address}")
                if self.shelf_debug_mode:
                    # A shelf starts with sending info lines and more severe
                    self.set_reader_log_level()
            else:
                logger.info(f"The shelf {name} did not answer, the REST API keeps trying")
            self.sync_shelf_tags()
        threading.Thread(target=init, name="shelf-init", daemon=True).start()

    def start_cloud_check(self):
        """Check in the background if the saved Bambu token can access Bambu Cloud"""
        self.cloud_state = messages.BambuCloudState.UNKNOWN
        t = threading.Thread(target=self._cloud_check_thread)
        t.daemon = True
        t.start()

    def _cloud_check_thread(self):
        token: str|None = self.settings.get(SettingType.BAMBU_API_KEY)
        if not token:
            logger.info("No Bambu token saved, not logged in to Bambu Cloud")
            self.cloud_state = messages.BambuCloudState.LOGGED_OUT
            return
        cloud = BambuCloud(BAMBU_REGION, "", "", token)
        # The device list is fetched with the token, it is None if that fails
        logged_in = cloud.get_device_list() is not None
        if token != self.settings.get(SettingType.BAMBU_API_KEY):
            # The token changed while checking, a newer check is running
            return
        self.cloud_state = messages.BambuCloudState.LOGGED_IN if logged_in else messages.BambuCloudState.LOGGED_OUT
        if logged_in:
            logger.info("🟢 Logged in to Bambu Cloud")
        else:
            logger.warning("🔴 Could not access Bambu Cloud with the saved token")


    def print_job_status(self, status: str, progress: int|None):
        """The printer reported its print job state. A started print job is fetched from Bambu Cloud
        and recorded, its filament usage is subtracted when it ends."""
        self.shelf.set_printjob_status(status)
        printing: bool|None = self.shelf.is_printing
        if printing:
            if not self.print_started:
                self.print_started = True
                self.print_progress = None
                self.start_print_job_fetch()
            # While preparing, the printer may still report the progress of the previous job
            if progress is not None and status.lower() in PROGRESS_STATES:
                self.print_progress = progress
        elif printing is False:
            if self.print_started:
                self.print_started = False
                self.end_print_job(status, progress, ended_while_away=False)
            elif not self.checked_unended_jobs:
                # A print job may have ended while the backend was not running
                self.checked_unended_jobs = True
                if PrintJob.select().where(PrintJob.state == PrintJob.PRINTING).exists(): # pyright: ignore[reportUnknownMemberType]
                    logger.info("A print job ended while the backend was not running")
                    self.end_print_job(status, progress, ended_while_away=True)
        # None: the state is not known, eg. the printer is offline. A print job goes on until the
        # printer reports that it is not printing.

    def start_print_job_fetch(self):
        """The printer started printing. Fetch the print job from Bambu Cloud in the background and
        record which tags are in the slots that are synced with the AMS right now."""
        synced_uids: dict[int, str] = {}
        for i, slot in enumerate(self.shelf.slots):
            if slot.tag is not None and slot.tag.is_valid and slot.ams_data is not None and not slot.is_syncing:
                synced_uids[i] = slot.tag.uid
        logger.info(f"🖨️  Print job started, slots synced with tags: {synced_uids}")
        with self.print_lock:
            # A new print job, an end of an earlier job that was never found in the cloud is dropped
            self.print_generation += 1
            self.pending_end = None
            generation = self.print_generation
        self.checked_unended_jobs = True
        t = threading.Thread(target=self._print_job_thread, args=(synced_uids, utc_now(), generation))
        t.daemon = True
        t.start()

    def _print_job_thread(self, synced_uids: dict[int, str], detected_at: datetime, generation: int):
        token: str|None = self.settings.get(SettingType.BAMBU_API_KEY)
        serial: str|None = self.settings.get(SettingType.PRINTER_SERIAL)
        if not token or not serial:
            logger.warning("Not logged in to Bambu Cloud or no printer serial number, cannot fetch the print job")
            return
        cloud = BambuCloud(BAMBU_REGION, "", "", token)
        # The cloud may not know about the job right away, keep asking for a while
        deadline: float = time.time() + PRINT_JOB_FETCH_TIMEOUT
        while True:
            if generation != self.print_generation:
                logger.warning("🔴 Another print job started before this one was found in Bambu Cloud")
                return
            task: dict[str, Any]|None = cloud.get_latest_task_for_printer(serial)
            if task is not None and self._is_this_print_job(task, detected_at):
                break
            if time.time() > deadline:
                logger.warning("🔴 Did not find the started print job in Bambu Cloud")
                return
            time.sleep(PRINT_JOB_FETCH_INTERVAL)
        self.record_print_job(task, synced_uids, generation)

    def _is_this_print_job(self, task: dict[str, Any], detected_at: datetime) -> bool:
        """If the cloud task is the print job that started: a job we have not seen that is not too
        old, or one recorded as printing (the backend restarted during the print)"""
        job = PrintJob.get_or_none(PrintJob.task_id == str(task.get("id"))) # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        if job is not None:
            # A recorded job that has ended is the previous print, the cloud does not know this one yet
            return job.state == PrintJob.PRINTING # pyright: ignore[reportUnknownMemberType]
        started_at = parse_cloud_time(task.get("startTime"))
        if started_at is not None and (detected_at - started_at).total_seconds() > PRINT_JOB_MAX_AGE:
            logger.info(f"Latest print job in Bambu Cloud started {started_at}, too long before the print started")
            return False
        return True

    def record_print_job(self, task: dict[str, Any], synced_uids: dict[int, str], generation: int):
        """Record a started print job and the tags synced with its AMS trays. Nothing is subtracted
        until it ends, see end_print_job(). Warns about filaments that would run out."""
        task_id = str(task.get("id"))
        logger.info(f"🖨️  Print job {task_id} '{task.get('title', '')}' uses {task.get('weight')} g: {task.get('amsDetailMapping')}")
        # AMS tray -> (type code, color code) of the filaments that would run out
        runout: dict[int, tuple[str, str]] = {}
        with self.print_lock:
            job = PrintJob.get_or_none(PrintJob.task_id == task_id) # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if job is not None:
                logger.info(f"Print job {task_id} was recorded before the backend restarted")
            else:
                with db.atomic():
                    # Jobs still printing are from prints that ended while the backend was away
                    for old in PrintJob.select().where(PrintJob.state == PrintJob.PRINTING): # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                        self._finish_print_job(old, PrintJob.UNKNOWN, None)
                    job = PrintJob.create(task_id=task_id, title=str(task.get("title", "")), state=PrintJob.PRINTING, # pyright: ignore[reportUnknownMemberType]
                                          started_at=parse_cloud_time(task.get("startTime")), weight=float(task.get("weight", 0) or 0))
                    for mapping in task.get("amsDetailMapping", []):
                        # The global AMS tray index, the shelf slots are the trays of the first AMS
                        tray: int = int(mapping.get("ams", -1))
                        used: float = float(mapping.get("weight", 0) or 0)
                        uid: str|None = synced_uids.get(tray)
                        if uid is None:
                            logger.info(f"AMS tray {tray} is not synced with a tag, {used} g will not be subtracted")
                        filament = Filament.get_or_none(Filament.uid == uid) if uid is not None else None # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
                        if filament is not None and filament.weight and used > filament.weight: # pyright: ignore[reportUnknownMemberType]
                            logger.warning(f"🟠 Tag {uid} in AMS tray {tray} has {filament.weight} g left, the print job needs {used} g") # pyright: ignore[reportUnknownMemberType]
                            runout[tray] = (str(filament.type_code), str(filament.color_code)) # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
                        PrintJobUsage.create(print_job=job, tray=tray, weight=used, # pyright: ignore[reportUnknownMemberType]
                                             type_code=str(mapping.get("filamentId", "")), filament_type=str(mapping.get("filamentType", "")),
                                             color=str(mapping.get("sourceColor", "")), uid=uid, filament=filament,
                                             status=PrintJobUsage.PENDING if uid is not None else PrintJobUsage.NOT_SYNCED)
            if self.pending_end is not None and self.pending_end[0] == generation:
                # The print ended before it was found in the cloud
                _, state, progress = self.pending_end
                self.pending_end = None
                self._finish_print_job(job, state, progress)
        if job.state == PrintJob.PRINTING: # pyright: ignore[reportUnknownMemberType]
            # Runs in the print job thread: the shelf is changed and sent by the main loop
            self.runout_checks.put((generation, runout))

    def end_print_job(self, status: str, progress: int|None, ended_while_away: bool):
        """The printer stopped printing. Subtract the filament used by the print job: all of it
        if it finished, the share done if it was cancelled or failed."""
        share: int|None
        if status.lower() == "finish":
            state, share = PrintJob.FINISHED, 100
        else:
            if ended_while_away:
                # Only what the printer reports now is known
                share = progress
            else:
                # The last progress seen while printing, the printer may reset it when stopping.
                # None if it stopped before printing began, eg. while preparing.
                share = self.print_progress if self.print_progress is not None else 0
            state = PrintJob.STOPPED if share is not None else PrintJob.UNKNOWN
        self.print_progress = None
        logger.info(f"🖨️  Print job ended as {status}, {state}{f' at {share}%' if share is not None else ''}")
        with self.print_lock:
            jobs = list(PrintJob.select().where(PrintJob.state == PrintJob.PRINTING)) # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType, reportUnknownArgumentType]
            if len(jobs) == 0:
                # Not found in the cloud yet, or never: the fetch thread ends it when it records it
                logger.info("The print job has not been fetched from Bambu Cloud yet, subtracting when it is")
                self.pending_end = (self.print_generation, state, share)
                return
            for job in jobs: # pyright: ignore[reportUnknownVariableType]
                self._finish_print_job(job, state, share)

    def _finish_print_job(self, job: PrintJob, state: str, progress: int|None):
        """Subtract progress percent of the usage of each tray from the tag that was synced with it
        when the print job started. Nothing is subtracted with progress None."""
        with db.atomic():
            for usage in job.usages.where(PrintJobUsage.status == PrintJobUsage.PENDING): # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                tray, uid = usage.tray, usage.uid # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                used: float = float(usage.weight) * progress / 100 if progress is not None else 0 # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
                filament = Filament.get_or_none(Filament.uid == uid) # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
                if progress is None:
                    usage.status = PrintJobUsage.NOT_SUBTRACTED
                    logger.info(f"Progress of the print job not known, nothing subtracted from tag {uid} in AMS tray {tray}")
                elif filament is None:
                    usage.status = PrintJobUsage.UNKNOWN_TAG
                    logger.warning(f"Tag {uid} in AMS tray {tray} is not in the database")
                elif not filament.weight: # pyright: ignore[reportUnknownMemberType]
                    usage.status = PrintJobUsage.UNKNOWN_WEIGHT
                    logger.info(f"Weight of tag {uid} is unknown, {used:.1f} g not subtracted")
                else:
                    weight_before = int(filament.weight) # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]
                    weight_after = max(0, round(weight_before - used))
                    filament.weight = weight_after
                    filament.updated_at = utc_now()
                    filament.save() # pyright: ignore[reportUnknownMemberType]
                    usage.status = PrintJobUsage.SUBTRACTED
                    usage.filament = filament
                    usage.weight_before = weight_before
                    usage.weight_after = weight_after
                    logger.info(f"🟢 Tag {uid} in AMS tray {tray}: {weight_before} g - {used:.1f} g = {weight_after} g")
                usage.save() # pyright: ignore[reportUnknownMemberType]
            job.state = state
            job.progress = progress
            job.ended_at = utc_now()
            job.save() # pyright: ignore[reportUnknownMemberType]
        logger.info(f"🖨️  Print job {job.task_id} '{job.title}' {state}") # pyright: ignore[reportUnknownMemberType]
        # Pushes a shelf update, the web app then fetches the new weights
        self.shelf.refresh()

    def check_filament_runout(self, runout: dict[int, tuple[str, str]]):
        """Called by the main loop. Mark the slots whose filament would run out in the started print job and clear the other
        marks. A filament with a loaded backup of the same type code and color will not run out, the AMS
        switches to the backup. Pause the print if a filament would run out and the user wants that."""
        runout_slots: list[int] = []
        for tray, (type_code, color_code) in runout.items():
            backup = self.find_backup_slot(tray, type_code, color_code)
            if backup is not None:
                logger.info(f"AMS tray {tray} would run out, but slot {backup} has the same filament loaded")
            else:
                runout_slots.append(tray)
        for i, slot in enumerate(self.shelf.slots):
            slot.runout_warning = i in runout_slots
        self.shelf.refresh()
        if len(runout_slots) == 0:
            return
        slot_names = ", ".join(str(i+1) for i in runout_slots)
        if str(self.settings.get(SettingType.PREVENT_FILAMENT_RUNOUT)).lower() == "true":
            logger.warning(f"🔴 Filament in slot {slot_names} would run out, pausing the print")
            # Sockets are written by the main loop
            self.pending_sends.put(("Printer Push", messages.PausePrint(f"Filament in slot {slot_names} would run out")))
        else:
            logger.warning(f"🔴 Filament in slot {slot_names} would run out")

    def find_backup_slot(self, tray: int, type_code: str, color_code: str) -> int|None:
        """Index of another slot with the same filament type code and color loaded in the AMS, or None"""
        for i, slot in enumerate(self.shelf.slots):
            ams = slot.ams_data
            if i == tray or ams is None or not ams.tray_loaded:
                continue
            if ams.filament_type_code == type_code and same_color(ams.filament_color, color_code):
                return i
        return None

    def tag_found(self, slot_index: int, tag: Tag):
        """A written tag was found in a slot. sync_printer() sends it to the printer, at once."""
        # The tag reader shows "updating" on its own when it reads or writes a tag, set the LED again
        self.led_states[slot_index] = None
        self.next_printer_sync = 0
        current: Tag|None = self.shelf.slot(slot_index).tag
        if current is not None and current.is_valid and current.uid == tag.uid and current.data == tag.data:
            # Told twice, by the tag reader and by the web app that wrote it. Sending it to the
            # printer again would only repeat the same setting.
            logger.debug(f"Slot {slot_index} already has this tag")
            return
        self.shelf.set_slot_tag(slot_index, tag)
        self.add_tag_to_db(tag)
        self.printer_sync.restart(slot_index)
        if tag.is_old_format:
            self.rewrite_old_tag(slot_index, tag)

    def rewrite_old_tag(self, slot_index: int, tag: Tag) -> threading.Thread|None:
        """Have the shelf rewrite a tag in the old format in the new one, in a thread, which is
        returned. The shelf reports the rewritten tag as found, the database is updated at once in
        case that report is lost. TODO: Remove once all tags are in the new format."""
        reader: ReaderAPI|None = self.reader
        now = time.time()
        if reader is None or self.ota_in_progress:
            return None
        if now - self.tag_rewrites.get(tag.uid, -TAG_REWRITE_RETRY_INTERVAL) < TAG_REWRITE_RETRY_INTERVAL:
            logger.debug(f"The tag {tag.uid} was rewritten less than {TAG_REWRITE_RETRY_INTERVAL:.0f} s ago")
            return None
        self.tag_rewrites[tag.uid] = now
        data = tag.encode()
        def rewrite():
            if not reader.writes_named_tags():
                logger.info(f"Not rewriting the tag {tag.uid} in slot {slot_index} in the new format, the shelf firmware is too old")
                return
            logger.info(f"Rewriting the tag {tag.uid} in slot {slot_index} in the new format: {data}")
            try:
                # Only the same tag, the spool may have been swapped
                if reader.write_tag(slot_index + 1, data, tag.uid):
                    self.tag_rewritten(tag.uid)
                    return
                logger.error(f"🔴 Could not rewrite the tag {tag.uid} in slot {slot_index}, trying again when it is read")
            except TagRejected as e:
                logger.error(f"🔴 The shelf did not rewrite the tag {tag.uid} in slot {slot_index}: {e}")
        thread = threading.Thread(target=rewrite, name="tag-rewrite", daemon=True)
        thread.start()
        return thread

    def tag_rewritten(self, uid: str):
        """Note in the database that the tag is no longer in the old format. TODO: Remove with rewrite_old_tag."""
        try:
            count = Filament.update(old_tag_format=False).where(Filament.uid == uid).execute() # pyright: ignore[reportUnknownMemberType]
        except peewee.PeeweeException as e:
            logger.error(f"🔴 Could not note the rewritten tag {uid} in the database: {e}")
            return
        if count:
            logger.info(f"The tag {uid} is in the new format in the database")

    def sync_printer(self):
        """Send the tags of the slots that are not in sync to the printer, again until the AMS
        reports the setting, and set the LEDs to match. Called by the main loop."""
        now: float = time.time()
        if now < self.next_printer_sync:
            return
        self.next_printer_sync = now + PRINTER_SYNC_INTERVAL
        if self.shelf.printer_is_connected and not self.printer_was_connected:
            # Send all tags that are not in sync at once
            self.printer_sync.restart()
        self.printer_was_connected = self.shelf.printer_is_connected
        to_send, leds = self.printer_sync.check(self.shelf, now)
        for slot_index in to_send:
            tag: Tag|None = self.shelf.slot(slot_index).tag
            if tag is None:
                continue
            logger.info(f"Sending the tag in slot {slot_index} to the printer, attempt {self.printer_sync.attempts(slot_index)}")
            self.send_to("Printer Push", messages.TagFound(slot_index, tag))
        for slot_index, state in leds.items():
            if self.led_states[slot_index] != state and now >= self.led_retry_at[slot_index]:
                self.led_states[slot_index] = state
                self.led_queue.put((slot_index, state))

    def _led_thread(self):
        """Set the LEDs queued by sync_printer() on the tag reader"""
        while True:
            slot_index, state = self.led_queue.get()
            reader: ReaderAPI|None = self.reader
            if reader is None:
                continue
            if self.led_states[slot_index] != state:
                # Replaced while queued, eg. the tag was removed or another one put in the slot
                logger.debug(f"Not setting the slot {slot_index} LED to {state}, no longer wanted")
                continue
            if reader.set_led(slot_index+1, state):
                logger.info(f"Slot {slot_index} LED set to {state}")
            elif state == LED_OFF:
                # Not tried again, the tag reader turns it off itself. Firmware before the off
                # state refuses it.
                logger.warning(f"Failed to turn off the LED of slot {slot_index}")
            else:
                logger.error(f"Failed to set the LED of slot {slot_index} to {state}, trying again in {LED_RETRY_INTERVAL:.0f} s")
                if self.led_states[slot_index] == state:
                    self.led_states[slot_index] = None
                    self.led_retry_at[slot_index] = time.time() + LED_RETRY_INTERVAL

    def forget_leds(self):
        """The LEDs of the tag reader are not known, eg. after a reboot. Set them again."""
        self.led_states = [None] * SHELF_SLOT_COUNT
        self.led_retry_at = [0.0] * SHELF_SLOT_COUNT
        self.next_printer_sync = 0

    def shelf_name(self) -> str:
        """The shelf address for log lines, without the default port, eg. bambootags-a1b2c3.local"""
        if self.reader is None:
            return "(no address)"
        return self.reader.reader_address.removesuffix(f":{SHELF_DEFAULT_PORT}")

    def reader_state_changed(self, slot_index: int, state: str, by_user: bool = False):
        """Keep the state of a slot's tag reader, from the shelf or its /status. The slot's tag and
        AMS slot are left as they are while the reader is disabled. by_user: disabled by the user, eg.
        in the web app's Developer tools, not because it failed."""
        if state not in READER_STATES:
            logger.warning(f"Unknown state {state} of the tag reader of slot {slot_index}")
            return
        if not self.shelf.slot(slot_index).set_reader_state(state):
            return
        if state == READER_DISABLED and by_user:
            logger.warning(f"The tag reader of slot {slot_index} was disabled by the user. Press Try again in the web app to enable it")
        elif state == READER_DISABLED:
            logger.warning(f"🔴 The tag reader of slot {slot_index} is disabled, it failed over and over. "
                           "The shelf tries it again later, or press Try again in the web app")
        elif state == READER_FAILING:
            logger.info(f"The tag reader of slot {slot_index} has errors")
        elif state == READER_OK:
            logger.info(f"The tag reader of slot {slot_index} works")
        else:
            logger.warning(f"The tag reader of slot {slot_index} did not start")
        self.shelf.refresh()

    def shelf_restarted_readers(self):
        """The shelf restarted, its readers start over as working. It reports a reader's state only
        when it changes, so a state from before the restart, eg. readers disabled during a
        cancelled upgrade, would otherwise stay. A reader that did not start shows in /status,
        read by the sync."""
        changed = [slot.set_reader_state(READER_OK) for slot in self.shelf.slots]
        if any(changed):
            logger.info("The shelf restarted, its tag readers start over")
            self.shelf.refresh()
        self.sync_shelf_tags()

    def shelf_health_received(self, report: dict[str, Any]):
        """Keep the shelf's health report, and log what went wrong since the previous one: a crash
        at the start of the shelf, or more tag read errors, mutex timeouts or WiFi disconnects"""
        previous: dict[str, Any]|None = self.shelf_health
        self.shelf_health = report
        self.shelf_health_at = time.time()
        logger.debug(f"Shelf health: {report}")

        def count(r: dict[str, Any]|None, key: str) -> int:
            value = r.get(key) if r is not None else None
            return value if isinstance(value, int) else 0

        # A new start: the first report since the backend started, or a lower uptime
        new_start: bool = previous is None or count(report, "uptime_s") < count(previous, "uptime_s")
        reason = report.get("reset_reason")
        crash = report.get("crash")
        if isinstance(crash, dict):
            self.shelf_crash_received(crash, report.get("version"))
        if new_start and previous is not None and count(report, "network_restarts") > count(previous, "network_restarts"):
            logger.warning(f"🔴 The shelf {self.shelf_name()} restarted because the backend did not answer it for "
                           f"15 minutes or more. Since power on: {count(report, 'network_restarts')} such restarts")
        if new_start and reason in messages.SHELF_CRASH_REASONS:
            logger.warning(f"🔴 The shelf {self.shelf_name()} started after a {reason}. Since power on: "
                           f"{count(report, 'panics')} panics, {count(report, 'watchdogs')} watchdog resets, "
                           f"{count(report, 'brownouts')} brownouts")
        if self.shelf_counters_reset is not None and count(report, "starts") < count(self.shelf_counters_reset, "starts"):
            # The counters count since power on, the reset is of no use after a power off
            logger.info("The shelf was powered off since its counters were reset, they count since power on again")
            self.set_shelf_counters_reset(None)
        if self.reader_counters_reset is not None and (
                count(report, "starts") != count(self.reader_counters_reset, "starts")
                or count(report, "uptime_s") < count(self.reader_counters_reset, "uptime_s")):
            # The readers count since the shelf started
            logger.info("The shelf restarted since its reader counters were reset, they count since the start again")
            self.set_reader_counters_reset(None)
        if new_start:
            # The counters start from 0 at each start
            return

        problems: list[str] = []
        for key, what in (("mutex_timeouts", "tag reader mutex timeouts"), ("wifi_disconnects", "WiFi disconnects")):
            more = count(report, key) - count(previous, key)
            if more > 0:
                problems.append(f"{more} {what}")
        slots, previous_slots = report.get("slots"), previous.get("slots") if previous else None
        if isinstance(slots, list) and isinstance(previous_slots, list):
            for index, (slot, previous_slot) in enumerate(zip(slots, previous_slots)):
                if isinstance(slot, dict) and isinstance(previous_slot, dict):
                    more = count(slot, "read_errors") - count(previous_slot, "read_errors")
                    if more > 0:
                        problems.append(f"{more} read errors in slot {index}")
        if problems:
            logger.warning(f"The shelf {self.shelf_name()} reports since its previous health report: {', '.join(problems)}")

    def shelf_crash_received(self, crash: dict[str, Any], version: Any):
        """Log and keep the crash summary of the shelf's core dump. The shelf sends it in one health
        report and then erases its core dump."""
        backtrace = crash.get("backtrace")
        addresses = " ".join(a for a in backtrace if isinstance(a, str)) if isinstance(backtrace, list) else ""
        logger.warning(f"🔴 The shelf {self.shelf_name()} crashed in task {crash.get('task')} at {crash.get('pc')}, "
                       f"firmware {version} (ELF SHA256 {crash.get('elf_sha256')}...), backtrace: {addresses}. "
                       f"Decode it in esp32-tags/ with xtensa-esp32s3-elf-addr2line -pfiaC -e release/bambootags-{version}.elf {addresses}")
        self.shelf_crash = {"crash": crash, "received_at": time.time(), "version": version}
        try:
            write_atomically(cfg.shelf_crash_file, json.dumps(self.shelf_crash, indent=4))
        except OSError as e:
            logger.error(f"Failed to save the shelf's crash to {cfg.shelf_crash_file}: {e}")

    def reset_shelf_counters(self) -> bool:
        """Keep the restart and crash counters of the latest health report, the web app shows the
        counts since then. False if no report has arrived."""
        report = self.shelf_health
        if report is None:
            return False
        counters: dict[str, Any] = {key: report.get(key) if isinstance(report.get(key), int) else 0
                                    for key in messages.SHELF_RESET_COUNTERS}
        counters["reset_at"] = time.time()
        logger.info(f"The shelf's counters were reset at {', '.join(f'{k} {counters[k]}' for k in messages.SHELF_RESET_COUNTERS)}")
        self.set_shelf_counters_reset(counters)
        return True

    def set_shelf_counters_reset(self, counters: dict[str, Any]|None):
        self.shelf_counters_reset = counters
        try:
            if counters is None:
                os.remove(cfg.shelf_counters_file)
            else:
                write_atomically(cfg.shelf_counters_file, json.dumps(counters, indent=4))
        except FileNotFoundError:
            pass
        except OSError as e:
            logger.error(f"Failed to save the shelf's counters to {cfg.shelf_counters_file}: {e}")

    def reset_reader_counters(self) -> bool:
        """Keep the readers' fault counters of the latest health report, the web app shows the
        counts since then. False if no report has arrived."""
        report = self.shelf_health
        if report is None:
            return False
        def number(source: dict[str, Any], key: str) -> int:
            value = source.get(key)
            return value if isinstance(value, int) else 0
        slots = report.get("slots")
        counters: dict[str, Any] = {
            "reset_at": time.time(), "starts": number(report, "starts"), "uptime_s": number(report, "uptime_s"),
            "slots": [{key: number(slot if isinstance(slot, dict) else {}, key) for key in messages.READER_RESET_COUNTERS}
                      for slot in (slots if isinstance(slots, list) else [])],
        }
        logger.info(f"The tag readers' counters were reset at {counters['slots']}")
        self.set_reader_counters_reset(counters)
        return True

    def set_reader_counters_reset(self, counters: dict[str, Any]|None):
        self.reader_counters_reset = counters
        try:
            if counters is None:
                os.remove(cfg.reader_counters_file)
            else:
                write_atomically(cfg.reader_counters_file, json.dumps(counters, indent=4))
        except FileNotFoundError:
            pass
        except OSError as e:
            logger.error(f"Failed to save the tag readers' counters to {cfg.reader_counters_file}: {e}")

    def load_reader_counters_reset(self) -> dict[str, Any]|None:
        """The counters saved by reset_reader_counters, None if none or unreadable"""
        try:
            with open(cfg.reader_counters_file, "r") as f:
                counters = json.load(f)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            logger.error(f"Cannot read the tag readers' counters from {cfg.reader_counters_file}: {e}")
            return None
        if not isinstance(counters, dict) or not isinstance(counters.get("reset_at"), (int, float)) \
                or not isinstance(counters.get("slots"), list):
            return None
        return counters

    def load_shelf_counters_reset(self) -> dict[str, Any]|None:
        """The counters saved by reset_shelf_counters, None if none or unreadable"""
        try:
            with open(cfg.shelf_counters_file, "r") as f:
                counters = json.load(f)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            logger.error(f"Cannot read the shelf's counters from {cfg.shelf_counters_file}: {e}")
            return None
        return counters if isinstance(counters, dict) and isinstance(counters.get("reset_at"), (int, float)) else None

    def load_shelf_crash(self) -> dict[str, Any]|None:
        """The last crash of the shelf saved by shelf_crash_received, None if none or unreadable"""
        try:
            with open(cfg.shelf_crash_file, "r") as f:
                crash = json.load(f)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            logger.error(f"Cannot read the shelf's last crash from {cfg.shelf_crash_file}: {e}")
            return None
        return crash if isinstance(crash, dict) and isinstance(crash.get("crash"), dict) else None

    def log_shelf_connection(self, connected: bool):
        """Log that the shelf has started or stopped sending heartbeats, with its name and firmware
        version when it connects. The version is fetched in a thread to not hold up the main loop."""
        reader: ReaderAPI|None = self.reader
        address = self.shelf_name()
        if not connected:
            logger.warning(f"🔴 The shelf {address} stopped answering")
            return
        if reader is None:
            logger.info(f"🟢 The shelf {address} is connected")
            return
        def log_version():
            info = reader.get_version()
            name, version = info.get("name"), info.get("version")
            if version:
                logger.info(f"🟢 The shelf {name or address} is connected at {address}, firmware {version}")
            else:
                logger.info(f"🟢 The shelf {address} is connected")
        threading.Thread(target=log_version, name="shelf-version", daemon=True).start()

    def load_debug_modes(self):
        """Turn on the verbose logging that was on when the backend stopped"""
        if self.settings.get(SettingType.DEBUG_MODE) == "True":
            logger.info("Verbose logging of the backend is on, set in the web app")
            self.debug_mode = True
            set_debug_mode(True)
        self.shelf_debug_mode = self.settings.get(SettingType.SHELF_DEBUG_MODE) == "True"
        if self.shelf_debug_mode:
            logger.info("Verbose logging of the shelf is on, set in the web app")

    def save_flag(self, key: SettingType, enabled: bool):
        """Save an on/off setting, "True" when on, removed when off"""
        if enabled:
            self.settings.set(key, "True")
        else:
            self.settings.remove(key)
        self.settings.save()

    def set_reader_log_level(self):
        """Make the tag reader send debug log lines in shelf debug mode, otherwise info lines and more
        severe. Done in a thread to not hold up the main loop if the tag reader is slow."""
        reader: ReaderAPI|None = self.reader
        if reader is None:
            logger.warning("No tag reader address, cannot set its log level")
            return
        level: str = "debug" if self.shelf_debug_mode else "info"
        def set_level():
            if reader.set_log_level(level):
                logger.info(f"Tag reader log level set to {level}")
            else:
                logger.error(f"Failed to set tag reader log level to {level}")
        threading.Thread(target=set_level, daemon=True).start()

    def ota_failed(self, reason: str):
        """End an upgrade that the tag reader will not finish"""
        logger.error(f"🔴 The upgrade failed, {reason}")
        self.ota_in_progress = False
        self.ota_success = False
        self.ota_last_progress_update = time.time()

    def sync_shelf_tags(self):
        """Query the tag reader for the tags in the shelf, in a thread as the tag reader may take a
        while to answer. The main loop updates the slots that differ (apply_shelf_tags)."""
        reader: ReaderAPI|None = self.reader
        if reader is None:
            logger.warning("No tag reader address, cannot sync shelf tags")
            return
        with self.shelf_sync_lock:
            if self.shelf_sync_running:
                # The tags may have changed after the running query, query again when it is done
                self.shelf_sync_again = True
                return
            self.shelf_sync_running = True
        def query():
            while True:
                with self.shelf_sync_lock:
                    self.shelf_sync_again = False
                # The shelf may have changed since the last query
                reader: ReaderAPI|None = self.reader
                if reader is None:
                    with self.shelf_sync_lock:
                        self.shelf_sync_running = False
                    return
                try:
                    status = reader.get_status()
                except Exception as e:
                    # Never leave shelf_sync_running set, no sync would run again
                    logger.error("Shelf sync failed", exc_info=e)
                    status = None
                tags = status.get("tags") if isinstance(status, dict) else None
                if isinstance(tags, list):
                    self.shelf_tag_lists.put(tags) # pyright: ignore[reportUnknownArgumentType]
                else:
                    logger.warning("Could not get the tags from the tag reader")
                with self.shelf_sync_lock:
                    if not self.shelf_sync_again:
                        self.shelf_sync_running = False
                        return
        threading.Thread(target=query, name="shelf-sync", daemon=True).start()

    def apply_shelf_tags(self, tags: list[Any]):
        """Update the slots that differ from the tags reported by the tag reader. A changed slot
        refreshes the shelf, which pushes a shelf update to the clients. Called by the main loop."""
        for t in tags: # pyright: ignore[reportUnknownVariableType]
            try:
                slot_index = int(t["index"]) # pyright: ignore[reportUnknownArgumentType]
            except (KeyError, TypeError, ValueError):
                logger.warning(f"Tag reader status has a tag without index: {t}")
                continue
            if slot_index < 0 or slot_index >= self.shelf.slot_count:
                continue
            reader = t.get("reader") # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if isinstance(reader, str):
                self.reader_state_changed(slot_index, reader, t.get("reader_by_user") is True) # pyright: ignore[reportUnknownMemberType]
            current: Tag|None = self.shelf.slot(slot_index).tag
            if not t.get("present"): # pyright: ignore[reportUnknownMemberType]
                if current is not None:
                    logger.info(f"Sync: slot {slot_index} is empty")
                    self.shelf.clear_slot_tag(slot_index)
                continue
            uid = t.get("uid") # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if not uid:
                logger.warning(f"Sync: tag reader does not report the uid of the tag in slot {slot_index}, firmware too old?")
                continue
            data = t.get("data") if t.get("valid") else None # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if current is not None and current.uid == uid and (current.data if current.is_valid else None) == data:
                continue
            if data:
                logger.info(f"Sync: tag {uid} in slot {slot_index}")
                self.tag_found(slot_index, Tag(str(uid), str(data)))
            else:
                logger.info(f"Sync: unformatted tag {uid} in slot {slot_index}")
                self.shelf.set_slot_tag(slot_index, Tag(str(uid)))

    def add_tag_to_db(self, tag: Tag):
        """Add a written tag to the database"""
        try:
            filament = Filament.get(Filament.uid == tag.uid) # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
            updated: bool = False
            # The fields that come from the tag, the weights are kept
            for field in ["filament_description", "color_name", "color_code", "type_code", "maker"]:
                value = getattr(tag, field)
                if getattr(filament, field) != value:
                    setattr(filament, field, value)
                    updated = True
            if filament.old_tag_format != tag.is_old_format: # pyright: ignore[reportUnknownMemberType]
                filament.old_tag_format = tag.is_old_format
                updated = True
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
                            weight = 0,
                            empty_spool_weight = lookup_empty_spool_weight(tag.maker, tag.type_code),
                            old_tag_format = tag.is_old_format)


    def send_to(self, client_name: str, message: messages.Message) -> bool:
        """Send message to a client, returns True if it was sent"""
        message_sent: bool = False
        for s in self.clients:
            if self.clients[s].client_name == client_name and s not in self.dead_sockets:
                logger.info(f"⚪ Sending message {message} to {client_name}")
                message_sent = self.send_message(s, message) or message_sent
        if not message_sent:
            logger.error(f"🔴 Client {client_name} not found!")
        return message_sent

    def send_message(self, sock: socket.socket, message: messages.Message) -> bool:
        """Send a message to a client, returns True if it was sent. A client that cannot be sent
        to is dropped by the main loop, it reconnects."""
        message.source = "Backend"
        message.destination = self.clients[sock].client_name
        self.snitch.report("Backend", message)
        buffer = self.send_buffers.setdefault(sock, bytearray())
        buffer += framing.encode(message)
        if len(buffer) > MAX_SEND_BUFFER:
            logger.error(f"🔴 {self.clients[sock].client_name} has not read {len(buffer)} bytes, dropping it")
            self.dead_sockets.add(sock)
            return False
        if not self.flush(sock):
            logger.error(f"🔴 Failed to send {message} to {self.clients[sock].client_name}")
            return False
        return True

    def flush(self, sock: socket.socket) -> bool:
        """Send as much of the unsent bytes of a client as it takes without blocking. Returns
        False if the connection failed, the client is then dropped by the main loop."""
        buffer = self.send_buffers.get(sock)
        while buffer:
            try:
                sent = sock.send(buffer)
            except (BlockingIOError, InterruptedError):
                # The client's receive buffer is full, the rest is sent when it can take more
                return True
            except OSError as e:
                logger.error(f"🔴 Send to {self.clients[sock].client_name if sock in self.clients else sock} failed: {e}")
                self.dead_sockets.add(sock)
                return False
            del buffer[:sent]
        return True

    def drop_client(self, sock: socket.socket, reason: str):
        """Close the connection to a client"""
        client = self.clients.pop(sock, None)
        logger.info(f"Disconnected {client if client is not None else sock} ({reason})")
        if sock in self.sockets:
            self.sockets.remove(sock)
        self.readers.pop(sock, None)
        self.send_buffers.pop(sock, None)
        self.dead_sockets.discard(sock)
        try:
            sock.close()
        except OSError:
            pass

    def handle_message(self, sock: socket.socket, msg: messages.Message, test_mode: bool):
        """Handle received message from a client"""
        if isinstance(msg, messages.Hello):
            logger.info(f"Received hello from: {msg.client_name}{' (push updates)' if msg.push_updates else ''}")
            self.clients[sock].client_name = msg.client_name
            self.clients[sock].push_requested = msg.push_updates
            self.send_message(sock, messages.HelloResponse(self.debug_mode))
            if msg.client_name == "Printer Push":
                # Tags sent while the printer app was away were lost
                self.printer_sync.restart()
                self.next_printer_sync = 0
        elif isinstance(msg, messages.SetDebugMode):
            logger.info(f"Received set debug mode: {msg.enabled}")
            self.debug_mode = msg.enabled
            set_debug_mode(msg.enabled)
            self.save_flag(SettingType.DEBUG_MODE, msg.enabled)
            self.send_message(sock, messages.BackendResponse())
            # Clients connecting later get the debug mode in HelloResponse
            for s in self.clients:
                if self.clients[s].push_requested:
                    self.send_message(s, messages.SetDebugMode(msg.enabled))
        elif isinstance(msg, messages.SetShelfDebugMode):
            logger.info(f"Received set shelf debug mode: {msg.enabled}")
            self.shelf_debug_mode = msg.enabled
            self.save_flag(SettingType.SHELF_DEBUG_MODE, msg.enabled)
            self.send_message(sock, messages.BackendResponse())
            self.set_reader_log_level()
        elif isinstance(msg, messages.GetShelfDebugMode):
            self.send_message(sock, messages.ShelfDebugModeResponse(self.shelf_debug_mode))
        elif isinstance(msg, messages.ShelfState):
            logger.debug(f"Received shelf state")
            self.send_message(sock, messages.ShelfState(self.shelf))
        elif isinstance(msg, messages.AMSUpdate):
            logger.debug(f"Received AMS update: {msg.ams_data}")
            self.shelf.printer_is_connected = True
            self.shelf.ams_update(msg.ams_data)
            self.send_message(sock, messages.BackendResponse())
        elif isinstance(msg, messages.PrinterConnected):
            logger.info(f"Received printer connected message")
            self.shelf.printer_is_connected = True
            self.shelf.printer_name = msg.printer_name
            self.send_message(sock, messages.BackendResponse())
        elif isinstance(msg, messages.PrinterDisconnected):
            logger.info(f"Received printer disconnected message")
            self.shelf.printer_is_connected = False
            self.send_message(sock, messages.BackendResponse())
        elif isinstance(msg, messages.PrintJobStatus):
            logger.debug(f"Received printer job status")
            self.print_job_status(msg.status, msg.progress)
            self.shelf.printer_is_connected = True
            self.send_message(sock, messages.BackendResponse())
        elif isinstance(msg, (messages.TagFound, messages.UnformattedTagFound, messages.TagRemoved)) \
                and not 0 <= msg.slot_index < SHELF_SLOT_COUNT:
            logger.error(f"🔴 {type(msg).__name__} for slot index {msg.slot_index}, there is no such slot")
            self.send_message(sock, messages.BackendResponse("No such slot"))
        elif isinstance(msg, messages.TagFound):
            logger.info(f"Tag found in slot {msg.slot_index}: {msg.tag}")
            self.tag_found(msg.slot_index, msg.tag)
            self.send_message(sock, messages.BackendResponse())
        elif isinstance(msg, messages.TagReaderRebooted):
            logger.info(f"The shelf {self.shelf_name()} restarted")
            if self.ota_in_progress:
                # It restarts after reporting the end of an upgrade, not during one
                self.ota_failed("the tag reader restarted during the upgrade")
            self.send_message(sock, messages.BackendResponse())
            self.forget_leds()
            self.shelf_restarted_readers()
            # The tag reader starts with sending info lines and more severe
            if self.shelf_debug_mode:
                self.set_reader_log_level()
        elif isinstance(msg, messages.SyncShelfTags):
            logger.info(f"Received sync shelf tags request")
            self.send_message(sock, messages.BackendResponse())
            self.sync_shelf_tags()
        elif isinstance(msg, messages.UnformattedTagFound):
            logger.info(f"Unformatted tag found in slot {msg.slot_index}: (uid: {msg.tag.uid})")
            self.shelf.set_slot_tag(msg.slot_index, Tag(msg.tag.uid))
            self.led_states[msg.slot_index] = None
            self.send_message(sock, messages.BackendResponse())
        elif isinstance(msg, messages.TagRemoved):
            logger.info(f"Tag removed from slot {msg.slot_index}")
            self.shelf.clear_slot_tag(msg.slot_index)
            # The tag reader turns the LED off, but a state of the removed tag that the LED thread
            # was sending may arrive after that. Turn it off again if the backend has set it.
            if self.led_states[msg.slot_index] not in (None, LED_OFF):
                self.led_states[msg.slot_index] = LED_OFF
                self.led_queue.put((msg.slot_index, LED_OFF))
            else:
                self.led_states[msg.slot_index] = None
            self.send_message(sock, messages.BackendResponse())
        elif isinstance(msg, messages.TagReaderHeartbeat):
            logger.debug(f"Received ESP32 heartbeat, is beating: {msg.is_beating}")
            if msg.is_beating != self.shelf.esp32_is_connected:
                self.log_shelf_connection(msg.is_beating)
                if msg.is_beating and self.shelf_debug_mode:
                    # Also after a backend restart, a shelf starts with sending info lines and more severe
                    self.set_reader_log_level()
            self.shelf.esp32_is_connected = msg.is_beating
            self.send_message(sock, messages.BackendResponse())
        elif isinstance(msg, messages.ReaderStateChanged):
            self.reader_state_changed(msg.slot_index, msg.state, msg.by_user)
            self.send_message(sock, messages.BackendResponse())
        elif isinstance(msg, messages.ShelfHealth):
            self.shelf_health_received(msg.report)
            self.send_message(sock, messages.BackendResponse())
        elif isinstance(msg, messages.GetShelfHealth):
            self.send_message(sock, messages.ShelfHealthResponse(self.shelf_health, self.shelf_health_at, self.shelf_crash,
                                                                 self.shelf_counters_reset, self.reader_counters_reset))
        elif isinstance(msg, messages.ResetShelfCounters):
            self.send_message(sock, messages.BackendResponse("OK" if self.reset_shelf_counters() else "No report"))
        elif isinstance(msg, messages.ResetReaderCounters):
            self.send_message(sock, messages.BackendResponse("OK" if self.reset_reader_counters() else "No report"))
        elif isinstance(msg, messages.ListClients):
            logger.info(f"Received client list request")
            client_list: list[Client] = []
            for s in self.clients:
                client_list.append(self.clients[s])
            self.send_message(sock, messages.ListClients(client_list))
        elif isinstance(msg, messages.SetShelfAddress):
            # Address is expected to be valid and something like "bambootags.local:8000"
            logger.info(f"Received set shelf address request: {msg.address}")
            self.set_shelf_address(msg.address)
            self.send_message(sock, messages.BackendResponse())
        elif isinstance(msg, messages.GetShelfAddress):
            logger.debug("Received get shelf address request")
            my_ip: str|None = get_my_ip()
            self.send_message(sock, messages.GetShelfAddressResponse(self.settings.get(SettingType.SHELF_ADDRESS), f"{my_ip}:{cfg.rest_port}" if my_ip else None))
        elif isinstance(msg, messages.TestPush):
            if test_mode:
                logger.info(f"Received Test push")
                self.send_message(sock, messages.BackendResponse())
                time.sleep(1)
                for s in self.clients:
                    if self.clients[s].push_requested:
                        logger.info(f"Sending test push to {self.clients[s].client_name}")
                        self.send_message(s, messages.TestPush())
            else:
                self.send_message(sock, messages.BackendResponse("Not in test mode"))
        elif isinstance(msg, messages.TestQuit):
            if test_mode:
                logger.info(f"Received Test quit")
                self.send_message(sock, messages.BackendResponse())
                for sock in self.clients:
                    logger.info(f"Sending quit to {self.clients[sock].client_name}")
                    self.send_message(sock, messages.TestQuit())
                    sock.close()
                self.server_sock.close()
                sys.exit()
            else:
                self.send_message(sock, messages.BackendResponse("Not in test mode"))
        elif isinstance(msg, messages.GetSetting):
            if msg.setting in (SettingType.SHELF_ADDRESS, SettingType.SHELF_LOG_RC522, SettingType.DEBUG_MODE):
                # Asked for often
                logger.debug(f"Received get setting request: {msg.setting}")
            else:
                logger.info(f"Received get setting request: {msg.setting}")
            setting_value: str|None = self.settings.get(msg.setting)
            if self.settings.is_sensitive(msg.setting):
                logger.warning(f"🔴 Received get request for sensitive setting {msg.setting}, ignoring")
                self.send_message(sock, messages.GetSettingResponse(msg.setting, None, "Setting too sensitive"))
                return
            if setting_value is not None:
                self.send_message(sock, messages.GetSettingResponse(msg.setting, setting_value))
            else:
                if msg.setting in OPTIONAL_SETTINGS:
                    # Off or not set up yet, eg. the shelf address is asked for every few seconds
                    # by the setup guide in the web app until there is one
                    logger.debug(f"Setting {msg.setting} is not set")
                else:
                    logger.error(f"🔴 Setting {msg.setting} not found")
                self.send_message(sock, messages.GetSettingResponse(msg.setting, None, "Setting not found"))
        elif isinstance(msg, messages.UpdateSetting):
            # Don't log passwords and tokens
            loggable: bool = not self.settings.is_sensitive(msg.setting) and msg.setting != SettingType.BAMBU_API_KEY
            logger.info(f"Received update setting request: {msg.setting} = {msg.value if loggable else '***'}")
            try:
                setting_type = SettingType(msg.setting)
                if setting_type == SettingType.SHELF_ADDRESS and not msg.value:
                    # No shelf, as on a new installation
                    self.settings.remove(setting_type)
                else:
                    self.settings.set(setting_type, msg.value)
                self.settings.save()
                if setting_type == SettingType.SHELF_ADDRESS:
                    if msg.value:
                        self.use_shelf(msg.value)
                    else:
                        self.forget_shelf()
                elif setting_type == SettingType.BAMBU_API_KEY:
                    self.start_cloud_check()
                self.send_message(sock, messages.UpdateSettingResponse(msg.setting, True))
            except ValueError:
                logger.error(f"🔴 Received invalid setting key: {msg.setting}")
                self.send_message(sock, messages.UpdateSettingResponse(msg.setting, False, "Invalid setting key"))
        elif isinstance(msg, messages.BambuGetCloudState):
            self.send_message(sock, messages.BambuGetCloudStateResponse(self.cloud_state))
        elif isinstance(msg, messages.OTAStart):
            logger.info(f"Received OTA start request")
            self.ota_in_progress = True
            self.ota_progress = 0
            self.ota_last_progress_update = time.time()
            self.ota_success = None
            self.ota_cancelled = False
            self.send_message(sock, messages.BackendResponse("OK"))
        elif isinstance(msg, messages.OTAProgress):
            logger.info(f"Received OTA progress request, progress: {msg.progress}%")
            # A report delayed on a poor WiFi link may arrive after a later one
            self.ota_progress = max(self.ota_progress or 0, msg.progress)
            self.ota_last_progress_update = time.time()
            if self.ota_cancelled and msg.progress < 100:
                logger.warning(f"Telling the shelf to stop the cancelled upgrade at {msg.progress}%")
                self.send_message(sock, messages.BackendResponse("CANCEL"))
            else:
                self.send_message(sock, messages.BackendResponse("OK"))
        elif isinstance(msg, messages.OTACancel):
            if self.ota_in_progress:
                logger.warning("🟠 The upgrade was cancelled, the shelf stops at its next progress report")
                self.ota_cancelled = True
                self.send_message(sock, messages.BackendResponse("OK"))
            else:
                self.send_message(sock, messages.BackendResponse("No upgrade"))
        elif isinstance(msg, messages.OTAFinish):
            if self.ota_cancelled and msg.success:
                # The image was complete before the shelf heard of the cancel
                logger.warning("🟠 The upgrade finished before the shelf heard that it was cancelled")
                self.ota_cancelled = False
            elif self.ota_cancelled:
                logger.info("🟠 The shelf stopped the cancelled upgrade, it restarts on its current firmware")
            else:
                logger.info(f"🟠 Received OTA finish request, success: {msg.success}")
            self.ota_in_progress = False
            self.ota_progress = 100
            self.ota_success = msg.success
            self.ota_last_progress_update = time.time()
            self.send_message(sock, messages.BackendResponse("OK"))
        elif isinstance(msg, messages.GetOTAState):
            # Asked twice a second while the web app shows an upgrade
            logger.debug(f"🟠 Received get OTA state request")
            if self.ota_in_progress and time.time() - (self.ota_last_progress_update or 0) > OTA_STALL_TIMEOUT:
                self.ota_failed(f"no word from the tag reader for {OTA_STALL_TIMEOUT} s")
            self.send_message(sock, messages.GetOTAStateResponse(self.ota_in_progress, self.ota_progress,
                                                                 self.ota_success, self.ota_cancelled))
        elif isinstance(msg, messages.UpdatePrinterSettings):
            logger.info(f"🟠 Received get UpdatePrinterSettings from {self.clients[sock].client_name}")
            self.send_to("Printer Push", msg)
        elif isinstance(msg, messages.PrinterSettingsValidated):
            logger.info(f"🟠 Received get PrinterSettingsValidated")
            if msg.success:
                logger.info("Printer settings validated, saving updated settings")
                self.settings.set(SettingType.PRINTER_SERIAL, msg.serial_number)
                self.settings.set(SettingType.PRINTER_HOST, msg.printer_host)
                self.settings.set(SettingType.PRINTER_ACCESS_CODE, msg.printer_access_code)
                self.settings.set(SettingType.PRINTER_LOCAL_MQTT, str(msg.local_mqtt))
                self.settings.save()
            else:
                logger.error("Printer settings failed validation")
            self.send_message(sock, messages.BackendResponse("OK"))
            self.send_to("Web Push", msg)
        elif isinstance(msg, messages.GetFilamentsMessage):
            logger.debug(f"🟠 Received get filaments request")
            rows = list(Filament.select()) # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType, reportUnknownArgumentType]
            filaments: list[dict[str, str]] = [
                {
                    "id": r.id, # pyright: ignore[reportUnknownMemberType]
                    "uid": r.uid, # pyright: ignore[reportUnknownMemberType]
                    "filament_description": r.filament_description, # pyright: ignore[reportUnknownMemberType]
                    "color_name": r.color_name, # pyright: ignore[reportUnknownMemberType]
                    "color_code": r.color_code, # pyright: ignore[reportUnknownMemberType]
                    "type_code": r.type_code, # pyright: ignore[reportUnknownMemberType]
                    "maker": r.maker, # pyright: ignore[reportUnknownMemberType]
                    "weight": r.weight, # pyright: ignore[reportUnknownMemberType]
                    "empty_spool_weight": r.empty_spool_weight, # pyright: ignore[reportUnknownMemberType]
                    "initial_weight": r.initial_weight, # pyright: ignore[reportUnknownMemberType]
                    "weighed_at": r.weighed_at, # pyright: ignore[reportUnknownMemberType]
                    "old_tag_format": r.old_tag_format, # pyright: ignore[reportUnknownMemberType]
                    "created_at": r.created_at, # pyright: ignore[reportUnknownMemberType]
                    "updated_at": r.updated_at, # pyright: ignore[reportUnknownMemberType]
                }
                for r in rows # pyright: ignore[reportUnknownVariableType]
            ]
            self.send_message(sock, messages.GetFilamentsResponse(filaments))
        elif isinstance(msg, messages.UpdateFilamentMessage):
            logger.info(f"🟠 Received update filament request: {msg.filament}")
            try:
                filament = Filament.get_by_id(msg.filament["id"]) # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
                for field in ["filament_description", "color_name", "color_code", "type_code", "maker", "weight", "empty_spool_weight", "initial_weight", "weighed_at"]:
                    if field in msg.filament:
                        setattr(filament, field, msg.filament[field]) # pyright: ignore[reportUnknownArgumentType]
                filament.updated_at = datetime.now().astimezone(timezone.utc)
                filament.save() # pyright: ignore[reportUnknownMemberType]
                self.send_message(sock, messages.BackendResponse("OK"))
            except (KeyError, peewee.DoesNotExist):
                logger.error(f"🔴 Filament {msg.filament.get('id')} not found")
                self.send_message(sock, messages.BackendResponse("Filament not found"))
        elif isinstance(msg, messages.SetFilamentWeightMessage):
            logger.info(f"🟠 Received set filament weight for {msg.uid}: {msg.weight}g, empty spool {msg.empty_spool_weight}g, initial {msg.initial_weight}g")
            filament = Filament.get_or_none(Filament.uid == msg.uid) # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
            if filament is None:
                logger.error(f"🔴 Filament {msg.uid} not found")
                self.send_message(sock, messages.BackendResponse("Filament not found"))
            else:
                if msg.weight is not None:
                    filament.weight = msg.weight
                if msg.empty_spool_weight is not None:
                    filament.empty_spool_weight = msg.empty_spool_weight
                if msg.initial_weight is not None:
                    filament.initial_weight = msg.initial_weight
                filament.updated_at = datetime.now().astimezone(timezone.utc)
                filament.save() # pyright: ignore[reportUnknownMemberType]
                self.send_message(sock, messages.BackendResponse("OK"))
        elif isinstance(msg, messages.GetSpoolWeightsMessage):
            logger.info(f"🟠 Received get spool weights request")
            spool_weights: list[dict[str, Any]] = [
                {"maker": r.maker, "type_code": r.type_code, "empty_weight": r.empty_weight} # pyright: ignore[reportUnknownMemberType]
                for r in SpoolWeight.select() # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            ]
            self.send_message(sock, messages.GetSpoolWeightsResponse(spool_weights))
        elif isinstance(msg, messages.SaveSpoolWeightMessage):
            logger.info(f"🟠 Received save spool weight: {msg.maker}/{msg.type_code} = {msg.empty_weight}g (overwrite: {msg.overwrite})")
            now = datetime.now().astimezone(timezone.utc)
            row = SpoolWeight.get_or_none((peewee.fn.lower(SpoolWeight.maker) == msg.maker.strip().lower()) & (SpoolWeight.type_code == msg.type_code)) # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if row is None:
                SpoolWeight.create(maker=msg.maker.strip(), type_code=msg.type_code, empty_weight=msg.empty_weight, updated_at=now) # pyright: ignore[reportUnknownMemberType]
            elif msg.overwrite:
                row.empty_weight = msg.empty_weight
                row.updated_at = now
                row.save() # pyright: ignore[reportUnknownMemberType]
            self.send_message(sock, messages.BackendResponse("OK"))
        elif isinstance(msg, messages.DeleteFilamentMessage):
            logger.info(f"🟠 Received delete filament request for id {msg.filament_id}")
            deleted: int = Filament.delete_by_id(msg.filament_id) # pyright: ignore[reportUnknownMemberType]
            if deleted > 0:
                self.send_message(sock, messages.BackendResponse("OK"))
            else:
                logger.error(f"🔴 Filament {msg.filament_id} not found")
                self.send_message(sock, messages.BackendResponse("Filament not found"))
        else:
            logger.error(f"🔴 Received unknown message: {msg}")
            self.send_message(sock, messages.BackendResponse("Unknown message type"))


    def run(self, test_mode: bool):
        """Main function to run the filament backend."""
        last_update: float = 0

        while True:
            # Wake up now and then to send messages queued by other threads
            # and to send the rest of messages to clients that were slow to read
            unsent = [s for s, buffer in self.send_buffers.items() if buffer and s not in self.dead_sockets]
            readable, writable, _ = select.select(self.sockets, unsent, [], 1.0)
            for sock in writable:
                if sock in self.clients:
                    self.flush(sock)
            for sock_iterator in readable:
                if sock_iterator is self.server_sock:
                    sock, addr = self.server_sock.accept()
                    sock.setblocking(False)
                    self.sockets.append(sock)
                    self.clients[sock] = Client(addr)
                    self.readers[sock] = framing.MessageReader()
                    logger.info(f"Connected by {addr}")
                    continue
                sock = sock_iterator
                if sock not in self.clients:
                    # Dropped earlier in this round
                    continue
                try:
                    data = sock.recv(65536)
                except OSError as e:
                    self.drop_client(sock, f"{e} on recv")
                    continue
                if not data:
                    self.drop_client(sock, "closed by the client")
                    continue
                self.clients[sock].was_seen()
                reader = self.readers[sock]
                reader.feed(data)
                while sock in self.clients and sock not in self.dead_sockets:
                    try:
                        msg: messages.Message|None = reader.next_message()
                    except framing.FramingError as e:
                        logger.error(f"🔴 Protocol error from {self.clients[sock].client_name}: {e}")
                        self.dead_sockets.add(sock)
                        break
                    if msg is None:
                        break
                    logger.debug("🟠 Got message")
                    try:
                        self.handle_message(sock, msg, test_mode)
                    except Exception as e:
                        logger.error(f"🔴 Error handling message {msg}: {e}", exc_info=e)
                        self.send_message(sock, messages.BackendResponse("Protocol error"))

            self.drop_dead_clients()
            while not self.shelf_tag_lists.empty():
                self.apply_shelf_tags(self.shelf_tag_lists.get())
            while not self.discovered_shelves.empty():
                address = self.discovered_shelves.get()
                if not self.settings.get(SettingType.SHELF_ADDRESS):
                    logger.info(f"🟢 Found the shelf {address} on the network, using it")
                    self.set_shelf_address(address)
            while not self.runout_checks.empty():
                generation, runout = self.runout_checks.get()
                if generation == self.print_generation:
                    self.check_filament_runout(runout)
                else:
                    logger.info("A newer print job has started, not checking the runout of the earlier one")
            while not self.pending_sends.empty():
                client_name, message = self.pending_sends.get()
                self.send_to(client_name, message)

            self.sync_printer()

            # Check if we should inform clients about updated shelf state, also when changed by other threads
            if not self.reduce_chatter and self.shelf.last_update > last_update:
                last_update = self.shelf.last_update
                for s in self.clients:
                    if self.clients[s].push_requested:
                        logger.debug(f"Informing {self.clients[s].client_name} of shelf update")
                        self.send_message(s, messages.ShelfUpdated(self.shelf.last_update))
            self.drop_dead_clients()

    def drop_dead_clients(self):
        for sock in list(self.dead_sockets):
            self.drop_client(sock, "send failed or protocol error")

# 2025-09-28 11:24:16,474 __main__ app_printer.py:80 INFO HMS: HMSList(_count=1, _errors={'Count': 1, '1-Code': 'HMS_0300_0D00_0001_0008', '1-Error': 'unknown', '1-Wiki': 'https://wiki.bambulab.com/en/x1/troubleshooting/hmscode/0300_0D00_0001_0008', '1-Severity': 'fatal'})

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="This is the BambooTag Backend")
    parser.add_argument("-v", "--verbose", help="Increase output verbosity", action="store_true")
    parser.add_argument("-t", "--test", help="Enable test mode", action="store_true")
    parser.add_argument('database', type=str, nargs='?', help='Path to filament database, overrides the config file')
    parser.add_argument("-c", "--reduce-chatter", help="Reduce number of messages sent, for message debugging", action="store_true")
    bambooconfig.add_argument(parser)

    args = parser.parse_args()
    level = logging.DEBUG if args.verbose else logging.INFO
    journallog.setup("bambootags-backend", level)
    bambooconfig.load(args.config)
    database = args.database if args.database is not None else cfg.database
    logging.info(f"Using database {database}")
    db.init(database, pragmas={"foreign_keys": 1})
    db.connect()
    migrate_database()
    # f = Filament.create(uid = "11:22:33:44", filament_description = "Filament", color_name = "Devilish Orange", color_code = "ff0000ff", type_code = "CFL100", maker = "PolyTerra", weight = 42)
    logging.info("🔵 Starting Filament Backend App")
    backend = FilamentBackend(reduce_chatter = args.reduce_chatter)
    # Pick up the tags already in the shelf, clients get them when they connect
    backend.sync_shelf_tags()
    backend.run(args.test)
    db.close()

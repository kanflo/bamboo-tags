"""
The printer application for the filament shelf, listening to MQTT and sending updates to the backend.
Additionally it will receive AMS slot update jobs from the backend when a new tag has been read.
"""

import argparse
import sys
import time
import logging
import asyncio
from typing import Any

import pybambu_setup  # Must be imported before pybambu
import pybambu
from pybambu.commands import PAUSE
from pybambu.const import Features
from pybambu.models import (
    Device,
    AMSInstance,
    AMSList,
    AMSTray,
)

from client import ShelfClient
import messages
from datatypes.amsslot import AMSSlot
from datatypes.tag import Tag
from settings import SettingType, BackendSettings
import bambooconfig
import journallog

logger = logging.getLogger(__name__)

# TODO: Move to user config file


# Seconds between resending an unchanged print job status to the backend
PRINTJOB_STATUS_INTERVAL = 30
# Seconds between attempts to connect to the backend
BACKEND_RECONNECT_INTERVAL = 2.0
# The filament type of a type code prefix, when the filament name does not tell
TYPE_CODE_PREFIXES: dict[str, str] = {
    "GFA": "PLA", "GFL": "PLA", "GFG": "PETG", "GFB": "ABS", "GFC": "PC", "GFU": "TPU",
    "GFN": "PA", "GFS": "PVA", "GFT": "PPS", "GFP": "PP",
}
# Support filaments, their names do not give the type
SUPPORT_TYPES: dict[str, str] = {
    "GFS00": "PLA-S", "GFS01": "PLA-S", "GFS02": "PLA-S", "GFS05": "PLA-S", "GFS03": "PA-S", "GFS06": "ABS-S",
}


def filament_type(type_code: str) -> str:
    """The filament type the AMS shows (tray_type), eg. "PETG" for GFG99 "Generic PETG". The
    printer takes the filament profile from the type code, the type is what it shows."""
    if type_code in SUPPORT_TYPES:
        return SUPPORT_TYPES[type_code]
    try:
        name: str = Tag.read_filaments().get(type_code, "")
    except (OSError, ValueError) as e:
        logger.error(f"Cannot read the filament types: {e}")
        name = ""
    words = name.split()
    # "Generic PETG-CF", "Bambu PLA Basic", "Bambu Support For PLA"
    if len(words) > 1 and (words[1].isupper() or "-" in words[1] or "+" in words[1]):
        return words[1]
    return TYPE_CODE_PREFIXES.get(type_code[:3], "PLA")


def nozzle_temperatures(tag: Tag) -> tuple[int, int]:
    """The min and max nozzle temperature of the tag for the AMS slot, 0 for a tag without
    them as the printer was sent before tags had temperatures"""
    if tag.nozzle_temp_min is None or tag.nozzle_temp_max is None:
        return 0, 0
    return tag.nozzle_temp_min, tag.nozzle_temp_max


# The pressure advance n coefficient Bambu Studio sends with a K factor
K_FACTOR_N_COEF = 1.4


def k_factor(tag: Tag, nozzle_diameter: float|None) -> float|None:
    """The K factor of the tag for the nozzle diameter, None if the tag has none for it"""
    if nozzle_diameter is None:
        return None
    for nozzle, k in tag.k_factors.items():
        if abs(nozzle - nozzle_diameter) < 0.01:
            return k
    return None


class ConnectAttemptFilter(logging.Filter):
    """Demote pybambu's repeated "Connect: Attempting Connection" to DEBUG while the printer is unreachable.

    pybambu retries every 5 seconds and logs each attempt at INFO. Only the first attempt
    is kept at INFO, the following ones are logged at DEBUG. The filter re-arms once a
    connection has been made ("Starting listen loop" is logged right after a successful
    connect), so if the printer goes offline later the next attempt is at INFO again.
    """
    def __init__(self):
        super().__init__()
        self._log_next_attempt = True

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if message.startswith("Connect: Attempting Connection"):
            if not self._log_next_attempt:
                record.levelno = logging.DEBUG
                record.levelname = logging.getLevelName(logging.DEBUG)
                # The level check was done before filtering, so redo it for the new level, by
                # the root logger as pybambu_setup lets DEBUG through the pybambu logger.
                # Checked per record as the backend can switch debug mode at runtime.
                return logging.getLogger().isEnabledFor(logging.DEBUG)
            self._log_next_attempt = False
        elif message.startswith("Starting listen loop"):
            self._log_next_attempt = True
        return True


class BambuPrinter:
    """An interface to the PyBambu library"""
    def __init__(self) -> None:
        self._client = ShelfClient(client_name="Printer")
        # Not blocking: the main loop also follows the printer, it reconnects the push client
        self._push_client = ShelfClient(client_name="Printer Push", blocking_reconnect=False)
        self._push_last_attempt: float = 0
        self.bambu_client: pybambu.BambuClient|None = None
        self.settings: BackendSettings = BackendSettings()

    def start(self):
        # The backend may still be starting, eg. when all services are started together
        logger.info("Connecting to backend")
        while not self._client.connect(log_errors=False):
            time.sleep(BACKEND_RECONNECT_INTERVAL)
        logger.info("Connected to backend")
        self._connect_push_client()
        asyncio.run(self.main())

    def _connect_push_client(self) -> bool:
        """Connect the client the backend sends tags on, at most every BACKEND_RECONNECT_INTERVAL.
        Tags sent while it is not connected are lost, the backend sends them again when it connects."""
        if self._push_client.is_connected():
            return True
        if time.time() - self._push_last_attempt < BACKEND_RECONNECT_INTERVAL:
            return False
        self._push_last_attempt = time.time()
        if self._push_client.connect(timeout=0.5, request_push=True, log_errors=False):
            logger.info("Push client connected to backend")
            return True
        logger.debug("Push client could not connect to backend")
        return False

    def _event_handler(self, event: str):
        if not self.bambu_client:
            logger.error(f"Got event {event} when not connected")
            return
        logger.debug(f"Got event {event} (connected: {self.bambu_client.connected})")
        d: Device = self.bambu_client.get_device()
        if not (self.bambu_client.connected and d.info.online):
            # pybambu sends an event when it sets the printer offline, with the AMS data from before.
            # Sent to the backend, it would look like the printer is still there.
            logger.debug(f"Ignoring event {event}, the printer is offline")
            return
        ams: AMSList = d.ams
        l: list[AMSInstance]|None = ams.data # pyright: ignore[reportAssignmentType]
        if l is not None and len(l) > 0:  # and l[0] is not None:
            trays: dict[int, AMSTray] = l[0].tray
            for tray_id in range(len(trays)):
                t: AMSTray = trays[tray_id]
                # TODO: Why is t.idx the type code (eg. GFL99) when it is defined as an int?
                logger.debug(f"🟢 {tray_id} : {t.empty} idx:{t.idx:2s} name:{t.name:10s} type:{t.type:10s} sub_brand:{t.sub_brands:10s} color:{t.color:10s}")
                data = AMSSlot(tray_id, not t.empty, str(t.idx), t.type, t.name, t.color)
                if not self._client.exchange_message(messages.AMSUpdate(data)):
                    logger.error("🔴 Failed to send AMS update to backend")
        else:
            logger.warning(f"No AMS data available from printer: {l}")

        if d.hms.error_count > 0:
            logger.warning(f"HMS errors: {d.hms}")
        #logger.info(f"Event: {event}")
        try:
            logger.debug(f"Temperature: {d.temperature.active_nozzle_temperature}") # pyright: ignore[reportUnknownMemberType]
            logger.debug(f"Target temperature: {d.temperature.active_nozzle_target_temperature}")
            logger.debug(f"Lights: {d.lights}")
            logger.debug(f"Info: {d.info}")
            logger.debug(f"Print job: {d.print_job}")
            logger.debug(f"Fans: {d.fans}")
            logger.debug(f"Speed: {d.speed}")
            logger.debug(f"Stage: {d.stage}")
            #logger.debug(f"AMS: {d.ams}")
            #logger.debug(f"HMS: {d.hms}")
            if d.print_error.on:
                logger.info(f"Print error: {d.print_error}")
        except AttributeError as e:
            logger.error("Failed to fetch data from response: ", exc_info=e)

    def change_filament(self, tray_id: int, code: str, type: str, color: str, nozzle_temp_min: int, nozzle_temp_max: int) -> bool:
        """Change filament in an AMS slot

        Args:
            tray_id (int): Slot index (0..3)
            code (str): BambuLab filament code (eg. "GFL99")
            type (str): Type (eg "PLA")
            color (str): Color in RRGGBBAA
            nozzle_temp_min (int): Min nozzle temperature
            nozzle_temp_max (int): Max nozzle temperature

        Returns:
            bool: True if the setting was sent to the printer. If the printer took it is seen
                  in the AMS update that follows, the backend sends it again if not.
        """
        if self.bambu_client is None or not self.bambu_client.connected:
            logger.error(f"Cannot set AMS slot {tray_id}, not connected to printer")
            return False
        ams_update: dict[str, Any] = {"print":{
                        "sequence_id" : "0",
                        "command" : "ams_filament_setting",
                        "ams_id" : 0,
                        "tray_id" : tray_id,
                        "tray_info_idx" : code,
                        "tray_color" : color.upper(),
                        "nozzle_temp_min" : nozzle_temp_min,
                        "nozzle_temp_max" : nozzle_temp_max,
                        "tray_type" : type,
                        "setting_id":"",
                        #"tray_sub_brands":"eSun",  # Not standard
                        #"tray_weight":"500",  # Not standard
                        #"tray_diameter":"1.75",  # Not standard
                        #"tray_temp":"55",  # Not standard
                        #"bed_temp":"50",  # Not standard
                        #"tray_uuid":"00000000000000000000000000000001",  #Not standard
                        }
                    }
        logger.info(f"Setting AMS slot {tray_id} to {type} {code} {color} {nozzle_temp_min}-{nozzle_temp_max}°C")
        logger.debug(f"{ams_update}")
        sent: bool = self.bambu_client.publish(ams_update) # pyright: ignore[reportUnknownMemberType]
        if not sent:
            logger.error(f"🔴 Failed to send the setting of AMS slot {tray_id} to the printer")
        return sent

    def nozzle_diameter(self) -> float|None:
        """The diameter of the printer's active nozzle, None if not known"""
        if self.bambu_client is None:
            return None
        try:
            diameter = self.bambu_client.get_device().info.active_nozzle_diameter # pyright: ignore[reportUnknownMemberType]
        except (AttributeError, IndexError, KeyError, TypeError):
            return None
        return float(diameter) if isinstance(diameter, (int, float)) and diameter > 0 else None

    def set_k_factor(self, tray_id: int, tag: Tag) -> bool:
        """Set the pressure advance K factor of an AMS slot to the tag's for the active nozzle, as
        Bambu Studio does for printers that keep a K factor per slot (P1 and A1). Other printers
        select a K factor from a calibration table, which is not done. Returns True if sent."""
        if self.bambu_client is None or not self.bambu_client.connected:
            return False
        device: Device = self.bambu_client.get_device()
        if not device.supports_feature(Features.K_VALUE): # pyright: ignore[reportUnknownMemberType]
            logger.debug("The printer does not keep a K factor per AMS slot, not setting it")
            return False
        nozzle = self.nozzle_diameter()
        k = k_factor(tag, nozzle)
        if k is None:
            logger.info(f"No K factor on the tag for the {nozzle} mm nozzle, AMS slot {tray_id} keeps its own")
            return False
        command: dict[str, Any] = {"print": {
            "sequence_id": "0",
            "command": "extrusion_cali_set",
            "tray_id": tray_id,
            "k_value": k,
            "n_coef": K_FACTOR_N_COEF,
        }}
        logger.info(f"Setting the K factor of AMS slot {tray_id} to {k} for the {nozzle} mm nozzle")
        logger.debug(f"{command}")
        sent: bool = self.bambu_client.publish(command) # pyright: ignore[reportUnknownMemberType]
        if not sent:
            logger.error(f"🔴 Failed to send the K factor of AMS slot {tray_id} to the printer")
        return sent

    def create_config(self, settings_message: messages.UpdatePrinterSettings|None = None) -> dict[str, str|int|bool]|None:
        """Create a Bambu printer connection configuration, if we have the settings for it.

        Returns:
            dict[str, str|int|bool]|None: Config for printer or None if settings are not found
        """
        if settings_message is None:
            local_mqtt: str|None = self.settings.get(SettingType.PRINTER_LOCAL_MQTT)
            device_type: str|None = self.settings.get(SettingType.PRINTER_DEVICE_TYPE)
            serial: str|None = self.settings.get(SettingType.PRINTER_SERIAL)
            host: str|None = self.settings.get(SettingType.PRINTER_HOST)
            username: str|None = self.settings.get(SettingType.PRINTER_USERNAME)
            access_code: str|None = self.settings.get(SettingType.PRINTER_ACCESS_CODE)
        else:
            local_mqtt: str|None = str(settings_message.local_mqtt)
            device_type: str|None = "P1S"  # TODO: Needed?
            serial: str|None = settings_message.serial_number
            host: str|None = settings_message.printer_host
            username: str|None = "bblp"  # TODO: Needed?
            access_code: str|None = settings_message.printer_access_code

        if local_mqtt is None or local_mqtt == "":
            return None
        if device_type is None or device_type == "":
            return None
        if serial is None or serial == "":
            return None
        if host is None or host == "":
            return None
        if username is None or username == "":
            return None
        if access_code is None or access_code == "":
            return None

        config: dict[str, str|int|bool] = {
            "host" : host,
            "region" : "",
            "email" : "",
            "username" : "bblp",
            "auth_token" : "",
            "access_code" : access_code,
            "device_type" : "p1s",
            "local_mqtt" : local_mqtt.lower() == "true",
            "serial" : serial,
            "enable_camera" : False,
            "enable_ftp" : False,
            "disable_ssl_verify" : False,
        }
        logger.info(f"Created config {config}")
        return config

    async def connect(self, do_connect: bool = True, settings_message: messages.UpdatePrinterSettings|None = None) -> bool:
        """Connect to printer if we have the config for it

        Returns:
            bool: True if we're connected, False otherwise.
        """
        self.settings.load()
        config: dict[str, str|int|bool]|None = self.create_config(settings_message)
        logger.info(f"Connecting to printer using {config}")
        if config and do_connect:
            if self.bambu_client:
                logger.info("Disconnecting from printer")
                self.bambu_client.disconnect()
            self.bambu_client = pybambu.BambuClient(config)
            pybambu_setup.disable_media(self.bambu_client)
            logger.info("Connecting to printer")
            await self.bambu_client.connect(self._event_handler) # pyright: ignore[reportUnknownMemberType]
            start_time = time.time()
            logger.info(f"Connecting")

            while time.time() - start_time < 70:
                if self.bambu_client.connected:
                    break
                    #logger.info(f"Connected")
                else:
                    await asyncio.sleep(5)
                    #logger.info(f"Not connected")

            if self.bambu_client.connected:
                logger.info(f"Connected")
            else:
                logger.info(f"Not connected")

            # await self.bambu_client.disconnect()
            d: Device = self.bambu_client.get_device()
            logger.info(f"Nozzle diameter: {d.info.active_nozzle_diameter}")
            return self.bambu_client.connected
        else:
            if do_connect:
                logger.warning("Could not create connection config")
        return False

    async def handle_push_message(self, message: messages.Message):
        """Handle a message pushed by the backend"""
        # Don't log shelf update messages
        if not isinstance(message, messages.ShelfUpdated):
            logger.info(f"Got message {message}")
        if isinstance(message, messages.TagFound):
            # Dropped if the printer is offline, the backend sends it again when it is online
            tag: Tag = message.tag
            if self.change_filament(message.slot_index, tag.type_code, filament_type(tag.type_code), tag.color_code,
                                    *nozzle_temperatures(tag)):
                self.set_k_factor(message.slot_index, tag)
        elif isinstance(message, messages.UpdatePrinterSettings):
            if await self.connect(settings_message=message):
                logger.info("Connected to printer")
                self._client.exchange_message(messages.PrinterSettingsValidated(True, message.serial_number, message.printer_host, message.printer_access_code, message.local_mqtt))
            else:
                logger.error("🔴 Could not connect to printer")
                self._client.exchange_message(messages.PrinterSettingsValidated(False))
                # The backend keeps the saved settings, go back to them. connect() replaced the
                # client of the saved settings with the one that failed.
                if self.bambu_client is not None:
                    self.bambu_client.disconnect()
                    self.bambu_client = None
                logger.info("Reconnecting to the printer with the saved settings")
                if not await self.connect():
                    logger.error("🔴 Could not reconnect to the printer with the saved settings")
        elif isinstance(message, messages.PausePrint):
            if self.bambu_client and self.bambu_client.connected:
                logger.warning(f"⏸️  Pausing print: {message.reason}")
                self.bambu_client.publish(PAUSE)
            else:
                logger.error(f"Cannot pause print, not connected to printer ({message.reason})")
        elif isinstance(message, messages.ShelfUpdated):
            # TODO: Anything we feel we need to do here?
            pass
        else:
            logger.error(f"🔴 Printer received unknown message {message}")

    async def main(self):
        self.settings = BackendSettings()

        # This could be set to False to simulate printer settings not being set yet.
        if await self.connect(do_connect=True):
            logger.error("Connected to printer")
        else:
            logger.error("Could not connect to printer")

        connection_status: bool|None = None
        # The last print job state sent to the backend and when
        printjob_status: str|None = None
        printjob_progress: int|None = None
        printjob_status_sent: float = 0
        while True:
            # Handle all messages received, the backend may push faster than once per round. Connecting
            # and waiting for a message block for up to the socket timeout, in a thread so that the
            # event loop pybambu runs on is not held up.
            if await asyncio.to_thread(self._connect_push_client):
                message: messages.Message|None = await asyncio.to_thread(self._push_client.recv_message)
                while message is not None:
                    await self.handle_push_message(message)
                    message = self._push_client.recv_message() if self._push_client.has_buffered_message() else None
                if not self._push_client.is_connected():
                    logger.error("🔴 Push client lost the connection to the backend")

            await asyncio.sleep(1)
            if self.bambu_client is None:
                # Eg. the saved settings could not be restored after new settings failed
                if connection_status:
                    connection_status = False
                    self._client.exchange_message(messages.PrinterDisconnected())
                continue

            # The MQTT connection can stay up with the printer turned off, eg. to Bambu Cloud. pybambu
            # sets the printer offline when it has sent nothing for a minute.
            printer_online: bool = self.bambu_client.connected and self.bambu_client.get_device().info.online
            if connection_status != printer_online:
                connection_status = printer_online
                logger.info(f"Printer online status changed to {'online' if connection_status else 'offline'}")
                if printer_online:
                    # d.info.hw_ver='AP04'
                    # d.info.sw_ver='01.06.01.00'
                    # d.print_job.gcode_state == "FINISH"
                    # TODO : Handle d.info.hms
                    # TODO : Handle d.info.print_error
                    d: Device = self.bambu_client.get_device()
                    self._client.exchange_message(messages.PrinterConnected(d.info.device_type))
                else:
                    self._client.exchange_message(messages.PrinterDisconnected())
                    printjob_status = None

            if printer_online:
                # Send the print job state and progress when they change, and every now and then in
                # case the backend restarted. The backend subtracts the filament of a stopped print
                # by the progress.
                print_job = self.bambu_client.get_device().print_job
                status: str = print_job.gcode_state
                try:
                    progress: int|None = int(print_job.print_percentage)
                except (TypeError, ValueError):
                    progress = None
                if status != printjob_status or progress != printjob_progress or time.time() - printjob_status_sent > PRINTJOB_STATUS_INTERVAL:
                    if status != printjob_status:
                        logger.info(f"Print job status changed to {status}")
                    if self._client.exchange_message(messages.PrintJobStatus(status, progress)):
                        printjob_status = status
                        printjob_progress = progress
                        printjob_status_sent = time.time()

# Use this for printing/not printing?
# app_printer.py:80 INFO Stage: StageAction(_id=255, _print_type='idle', description='idle')


def main():
    parser = argparse.ArgumentParser(description="This is the BambooTag printer app")
    parser.add_argument("-v", "--verbose", help="Increase output verbosity", action="store_true")
    parser.add_argument("-t", "--test", help="Accepted for compatibility, has no effect", action="store_true")
    bambooconfig.add_argument(parser)
    args = parser.parse_args()
    level = logging.DEBUG if args.verbose else logging.INFO
    journallog.setup("bambootags-printer", level)
    pybambu_setup.setup_logging(ConnectAttemptFilter())
    bambooconfig.load(args.config)
    logging.info("🔵 Started Printer App")

    printer = BambuPrinter()
    printer.start()

    logger.info("Client finished")


if __name__ == "__main__":
    main()

"""
The printer application for the filament shelf, listening to MQTT and sending updates to the backend.
Additionally it will receive AMS slot update jobs from the backend when a new tag has been read.
"""

import sys
import time
import logging
import asyncio
from typing import Any

import pybambu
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

logger = logging.getLogger(__name__)

# TODO: Move to user config file
region = ""
email = ""
username = ""
local_mqtt = True
device_type = "P1S"
serial = "<printer serial>"
host = "<printer IP address>"
username = "bblp"
access_code = "<printer access code>"
auth_token = ""


class BambuPrinter:
    """An interface to the PyBambu library"""
    def __init__(self) -> None:
        self._client = ShelfClient(client_name="PrinterApp")
        self._push_client = ShelfClient(client_name="PrinterApp Push")
        self.bambu_client: pybambu.BambuClient|None = None
        self.bambu_cloud: pybambu.BambuCloud|None = None

    def start(self):
        logger.info("Connecting to backend")
        self._client.connect()
        self._push_client.connect(timeout=0.5, request_push=True)
        logger.info("Connected to backend")
        asyncio.run(self.main())

    def _event_handler(self, event: str):
        logger.info(f"🟢 Got event {event}")
        if not self.bambu_client:
            return
        d: Device = self.bambu_client.get_device()
        ams: AMSList = d.ams
        l: list[AMSInstance]|None = ams.data # pyright: ignore[reportAssignmentType]
        if l is not None and len(l) > 0:  # and l[0] is not None:
            trays: dict[int, AMSTray] = l[0].tray
            for tray_id in range(len(trays)):
                t: AMSTray = trays[tray_id]
                # TODO: Why is t.idx the type code (eg. GFL99) when it is defined as an int?
                logger.info(f"🟢 {tray_id} : {t.empty} idx:{t.idx:2s} name:{t.name:10s} type:{t.type:10s} sub_brand:{t.sub_brands:10s} color:{t.color:10s}")
                data = AMSSlot(tray_id, not t.empty, str(t.idx), t.type, t.name, t.color)
                if not self._client.send_request(messages.AMSUpdate(data)):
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

    def set_cloud_state(self, new_state: messages.BambuCloudState):
        logger.debug(f"Changing cloud state to {new_state}")
        self._client.send_request(messages.BambuSetCloudState(new_state))
        # self.cloud_state = new_state

    def update_cloud_state(self):
        logger.info("☁️  Updating cloud status")
        self.set_cloud_state(messages.BambuCloudState.UNKNOWN)

        try:
            devices: list[dict[str: str|int]] = self.bambu_cloud.get_device_list()
        except ValueError as e:
            # self.set_cloud_state(messages.BambuCloudState.LOGGED_OUT)
            logger.error("🌩️  Not authenticated with Bambulab cloud")
        else:
            if devices is None:  # API is kinda undefined here...
                # self.set_cloud_state(messages.BambuCloudState.LOGGED_OUT)
                logger.error("🌩️  Not authenticated with Bambulab cloud")
            else:
                logger.info("⛅  Logged on to the Bambulab cloud")

                # self.set_cloud_state(messages.BambuCloudState.LOGGED_IN)
                logger.debug(f"Cloud Devices: {devices}")
                if len(devices) > 0:
                    name = f"{devices[0]['name']} is connected"


    def change_filament(self, tray_id: int, code: str, type: str, color: str, nozzle_temp_min: int, nozzle_temp_max: int, k: float = 0.02) -> bool:
        """Change filament in an AMS slot

        Args:
            tray_id (int): Slot index (0..3)
            code (str): BambuLab filament code (eg. "GFL99")
            type (str): Type (eg "PLA")
            color (str): Color in RRGGBBAA
            nozzle_temp_min (int): Min nozzle temperature
            nozzle_temp_max (int): Max nozzle temperature
            k (float): K value

        Returns:
            bool: True if filament change was successful
        """
        ## TODO: What happens when the printer is offline?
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
        logger.info("🟠 Changing filament")
        logger.debug(f"{ams_update}")
        self.bambu_client.publish(ams_update) # pyright: ignore[reportOptionalMemberAccess, reportUnknownMemberType]


    async def main(self):
        config: dict[str, str|int|bool] = {
            "host" : host,
            "region" : region,
            "email" : email,
            "username" : username,
            "auth_token" : auth_token,
            "access_code" : access_code,
            "device_type" : device_type,
            "local_mqtt" : local_mqtt,
            "serial" : serial,
            "enable_camera" : False,
            "enable_ftp" : False,
            "disable_ssl_verify" : False,
        }

        self.bambu_client = pybambu.BambuClient(config)
        logger.info("Connecting to printer")
        await self.bambu_client.connect(self._event_handler) # pyright: ignore[reportUnknownMemberType]
        logger.info("Connected, starting main loop")
        self.bambu_cloud = self.bambu_client.bambu_cloud
        self.update_cloud_state()

        d: Device = self.bambu_client.get_device()

        connection_status: bool|None = None
        while True:
            message: messages.Message|None = self._push_client.recv_message()
            if message:
                logger.info(message)
                if isinstance(message, messages.TagFound):
                    tag: Tag = message.tag
                    # TODO: We're currently not allowed to change print temperature
                    self.change_filament(message.slot_index, tag.type_code, "PLA", tag.color_code, 0, 0)

            time.sleep(1)
            # TODO: We do not seem to handle printer going offline very well
            if connection_status != self.bambu_client.connected:
                connection_status = self.bambu_client.connected
                logger.info(f"⚪ Printer online status changed to {'online' if connection_status else 'offline'}")
                if self.bambu_client.connected:
                    # d.info.hw_ver='AP04'
                    # d.info.sw_ver='01.06.01.00'
                    # d.info.serial='<printer serial>'
                    # d.print_job.gcode_state == "FINISH"
                    # TODO : Handle d.info.hms
                    # TODO : Handle d.info.print_error
                    self._client.send_request(messages.PrinterConnected(d.info.device_type))
                else:
                    self._client.send_request(messages.PrinterDisconnected())
            #if not connected:
            #    if self.bambu_client.connected:
            #        logger.info("⚪⚪⚪⚪⚪⚪ Connected ⚪⚪⚪⚪⚪⚪")
            #        #self._client.send_request(messages.PrinterConnected())
    #       #         #self.bambu_client.set_ams_filament()
            #        connected = True

# Use this for printing/not printing?
# app_printer.py:80 INFO Stage: StageAction(_id=255, _print_type='idle', description='idle')


if __name__ == "__main__":
    level = logging.DEBUG if "-v" in sys.argv else logging.INFO
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=level)
    logging.info("🔵 Started Printer App")

    printer = BambuPrinter()
    printer.start()

    logger.info("Client finished")

"""
The printer application for the filament shelf, listening to MQTT and sending updates to the backend.
Additionally it will receive AMS slot update jobs from the backend when a new tag has been read.
"""

import time
import logging
import asyncio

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
        self.bambu_client: pybambu.BambuClient|None = None

    #def _printer_worker(self):
    #    logger.info("Printer worker running")
    #    asyncio.run(self.main())

    def start(self):
        logger.info("Connecting to backend")
        self._client.connect()
        logger.info("Connected to printer")
        asyncio.run(self.main())
        #p: multiprocessing.Process = multiprocessing.Process(target=self._printer_worker)
        #p.start()

    def _event_handler(self, event: str):
        logger.info(f"🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢 Got event {event}")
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
            logger.info(f"Temperature: {d.temperature.active_nozzle_temperature}") # pyright: ignore[reportUnknownMemberType]
            logger.info(f"Target temperature: {d.temperature.active_nozzle_target_temperature}")
            logger.info(f"Lights: {d.lights}")
            logger.info(f"Info: {d.info}")
            logger.info(f"Print job: {d.print_job}")
            logger.info(f"Fans: {d.fans}")
            logger.info(f"Speed: {d.speed}")
            logger.info(f"Stage: {d.stage}")
            #logger.info(f"AMS: {d.ams}")
            #logger.info(f"HMS: {d.hms}")
            logger.info(f"Print error: {d.print_error}")
        except AttributeError as e:
            logger.error("Failed to fetch data from response: ", exc_info=e)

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

        d: Device = self.bambu_client.get_device()

        connection_status: bool|None = None
        while True:
            time.sleep(1)
            # TODO: Why did I add this:
            # self._client.send_request(messages.PrintJobStatus(d.print_job.gcode_state.lower()))
            if connection_status != self.bambu_client.connected:
                connection_status = self.bambu_client.connected
                logger.info(f"Printer online status changed to {'online' if connection_status else 'offline'} ⚪⚪⚪⚪⚪⚪")
                if self.bambu_client.connected:
                    # d.info.hw_ver='AP04'
                    # d.info.sw_ver='01.06.01.00'
                    # d.info.serial='<printer serial>'
                    # d.print_job.gcode_state == "FINISH"
                    # TODO : Handle d.info.hms
                    # TODO : Handle d.info.print_error
                    logger.info("111")
                    self._client.send_request(messages.PrinterConnected(d.info.device_type))
                else:
                    logger.info("222")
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
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    logging.info("🔵 Started Printer App")

    printer = BambuPrinter()
    printer.start()

    logger.info("Client finished")

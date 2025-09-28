import time
import logging
import asyncio
import multiprocessing

import pybambu
from pybambu.models import (
    Device,
    AMSInstance,
    AMSList,
    AMSTray,
)

from hostconfig import BACKEND_ADDRESS, BACKEND_PORT
from client import SheflClient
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
        self._client = SheflClient(client_name="PrinterApp")
        self.bambu_client: pybambu.BambuClient|None = None

    #def _printer_worker(self):
    #    logger.info("Printer worker running")
    #    asyncio.run(self.main())

    def start(self):
        logger.info("Connecting to backend")
        self._client.connect()
        logger.info("Connecting to printer")
        asyncio.run(self.main())
        #p: multiprocessing.Process = multiprocessing.Process(target=self._printer_worker)
        #p.start()

    def _event_handler(self, event: str):
        logger.info(f"🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢 Got event {event}")
        d: Device = self.bambu_client.get_device()
        ams: AMSList = d.ams
        l: list[AMSInstance] = ams.data
        if l is not None and len(l) > 0 and l[0] is not None:
            trays: list[AMSTray] = l[0].tray
            for tray_id in range(len(trays)):
                t: AMSTray = trays[tray_id]
                # TODO: Why is t.idx the type code (eg. GFL99) when it is defined as an int?
                logger.info(f"🟢 {tray_id} : {t.empty} idx:{t.idx:2s} name:{t.name:10s} type:{t.type:10s} sub_brand:{t.sub_brands:10s} color:{t.color:10s}")
                data = AMSSlot(tray_id, not t.empty, str(t.idx), t.type, t.name, t.color)
                if not self._client.send_request(messages.AMSUpdate(data)):
                    logger.error("Failed to send AMS update to backend")

        #logger.info(f"Event: {event}")
        try:
            logger.info(f"Temperature: {d.temperature.active_nozzle_temperature}")
            logger.info(f"Target temperature: {d.temperature.active_nozzle_target_temperature}")
            logger.info(f"Lights: {d.lights}")
            logger.info(f"Info: {d.info}")
            logger.info(f"Print job: {d.print_job}")
            logger.info(f"Fans: {d.fans}")
            logger.info(f"Speed: {d.speed}")
            logger.info(f"Stage: {d.stage}")
            logger.info(f"AMS: {d.ams}")
            logger.info(f"HMS: {d.hms}")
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
        logger.info("Connecting ro printer")
        await self.bambu_client.connect(self._event_handler)
        logger.info("Connected, starting main loop")

        #d: Device = self.bambu_client.get_device()

        connection_status = False
        while True:
            time.sleep(1)
            if connection_status != self.bambu_client.connected:
                connection_status = self.bambu_client.connected
                logger.info(f"⚪⚪⚪⚪⚪⚪ Device online status changed to {'online' if connection_status else 'offline'} ⚪⚪⚪⚪⚪⚪")
                if self.bambu_client.connected:
                    self._client.send_request(messages.PrinterConnected())
                else:
                    self._client.send_request(messages.PrinterDisconnected())
            #if not connected:
            #    if self.bambu_client.connected:
            #        logger.info("⚪⚪⚪⚪⚪⚪ Connected ⚪⚪⚪⚪⚪⚪")
            #        #self._client.send_request(messages.PrinterConnected())
    #       #         #self.bambu_client.set_ams_filament()
            #        connected = True


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    logging.info("🔵 Started Printer App")

    printer = BambuPrinter()
    printer.start()

    logger.info("Client finished")

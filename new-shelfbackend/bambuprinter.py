import asyncio
import time
import logging
import multiprocessing

import pybambu
from pybambu.models import (
    Device,
    AMSInstance,
    AMSList,
    AMSTray,
)

import shelfbackend

logger = logging.getLogger(__name__)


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
    def __init__(self, shelf_backend: shelfbackend.ShelfBackend) -> None:
        self._shelf_backend = shelf_backend

    def printer_worker(self):
        logger.info("Printer worker running")
        asyncio.run(self.main())

    def start(self):
        logger.info("Starting printer")
        p: Process = multiprocessing.Process(target=self.printer_worker)
        p.start()

    def event_handler(self, event: str):
        global c
        logger.info(f"🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢🟢 Got event {event}")
        d: Device = c.get_device()
        ams: AMSList = d.ams
        l: list[AMSInstance] = ams.data
        if l is not None and len(l) > 0 and l[0] is not None:
            trays: list[AMSTray] = l[0].tray
            for tray_id in range(len(trays)):
                t: AMSTray = trays[tray_id]
                logger.info(f"🟢 {tray_id} : {t.empty} *{t.idx:2s}* {t.name:10s} {t.type:10s} {t.sub_brands:10s} {t.color:10s}")
                self._shelf_backend.ams_update(tray_id, not t.empty, t.idx, t.name, t.color)

        #logger.info(f"Event: {event}")
        try:
            logger.info(f"Temperature: {d.temperature.active_nozzle_temperature}")
            logger.info(f"Target temperature: {d.temperature.active_nozzle_target_temperature}")
            logger.info(f"Lights: {d.lights}")
            logger.info(f"Info: {d.info}")
            logger.info(f"Print job: {d.print_job}")
            logger.info(f"Fals: {d.fans}")
            logger.info(f"Speed: {d.speed}")
            logger.info(f"Stage: {d.stage}")
            logger.info(f"AMS: {d.ams}")
            logger.info(f"HMS: {d.hms}")
            logger.info(f"Print error: {d.print_error}")
        except AttributeError as e:
            logger.error("Failed to fetch data from response: ", exc_info=e)

    async def main(self):
        global c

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

        c = pybambu.BambuClient(config)
        logger.info("Connecting")
        await c.connect(self.event_handler)
        connected = False
        d: Device = c.get_device()

        old_connection_status = False
        while True:
            time.sleep(1)
            if old_connection_status != c.connected:
                old_connection_status = c.connected
                logger.info(f"Device online: {c.connected}")
            if not connected:
                if c.connected:
                    logger.info("*** Connected ***")
    #                #c.set_ams_filament()
                    connected = True
    #
    #        else:
    #            time.sleep(60)


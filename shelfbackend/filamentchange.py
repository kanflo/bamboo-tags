#!/usr/bin/env python

import logging
import time
import pybambu
from pybambu.models import (
    AMSInstance,
    AMSList,
    AMSTray,
    Device,
    Info,
)
from typing import Any
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shelfbackend import FilamentShelf

logger = logging.getLogger(__name__)

class FilamentChanger:
    def __init__(self, device_type: str, serial: str, host: str, access_code: str, filament_shelf: "FilamentShelf", username: str = "bblp", auth_token: str = "", region: str = "", email: str = "", local_mqtt: bool = True):
        logger.level = logging.DEBUG
        self._device_type: str = device_type
        self._serial: str = serial
        self._host: str = host
        self._access_code: str = access_code
        self._username: str = username
        self._auth_token: str = auth_token
        self._region: str = region
        self._email: str = email
        self._local_mqtt: str = local_mqtt
        self._update_ok: bool = False
        self._new_code: str = ""
        self._new_type: str = ""
        self._new_color: str = ""
        self._new_nozzle_temp_min: int = 0
        self._new_nozzle_temp_max: int = 0
        self._new_k: float = 0
        self._ams_update_sent: bool = True
        self._ams_update_completed: bool = True
        self._ams_timeout_s = 30
        self._client = pybambu.BambuClient(device_type = self._device_type, serial = self._serial, host = self._host, local_mqtt = self._local_mqtt, region = self._region, email = self._email, username = self._username, auth_token = self._auth_token, access_code = self._access_code)
        self._tray_id: int = 0
        self._filament_shelf: "FilamentShelf" = filament_shelf
        logger.info(f"🔴🔴🔴🔴🔴 Connecting to printer on {self._host}")
        self._client.connect(self.event_handler)

    def event_handler(self, event: str):
        logger.info(f"🔴 {event}")
        if event == "event_printer_data_update":
            #if self._ams_update_completed:
            #    logger.info(f"🔴 Update completed")
            #    return
            d: Device = self._client.get_device()
            ams: AMSList = d.ams
            l: list[AMSInstance] = ams.data
            if l is not None and len(l) > 0 and l[0] is not None:
                trays: list[AMSTray] = l[0].tray
                for tray_id in range(len(trays)):
                    t: AMSTray = trays[tray_id]
                    logger.info(f"🟢 {tray_id} : {t.idx:10s} {t.name:20s} {t.type:20s} {t.sub_brands:10s} {t.color:10s}")
                    self._filament_shelf.printer_update(tray_id, None if t.idx == "" else t.idx, t.color)
                    if self._ams_update_sent:
                        if tray_id == self._tray_id and t.idx == self._new_code and t.type == self._new_type and t.color == self._new_color:
                            self._ams_update_completed = True
                            self._ams_update_sent = False
                            logger.info(f"💥 Filament update completed for slot {tray_id}")

    def _send_ams_update(self):
        SEND_AMS_FILAMENT: dict[Any: Any] = {"print":{
                                "sequence_id" : "0",
                                "command" : "ams_filament_setting",
                                "ams_id" : 0,
                                "tray_id" : self._tray_id,
                                "tray_info_idx" : self._new_code,
                                "tray_color" : self._new_color,
                                "nozzle_temp_min" : self._new_nozzle_temp_min,
                                "nozzle_temp_max" : self._new_nozzle_temp_max,
                                "tray_type" : self._new_type,
                                "setting_id":"",
                                #"tray_sub_brands":"eSun",  # Not standard
                                #"tray_weight":"500",  # Not standard
                                #"tray_diameter":"1.75",  # Not standard
                                #"tray_temp":"55",  # Not standard
                                #"bed_temp":"50",  # Not standard
                                #"tray_uuid":"00000000000000000000000000000001",  #Not standard
                                }
                            }
        self._ams_update_sent = True
        logger.debug(SEND_AMS_FILAMENT)
        self._client.publish(SEND_AMS_FILAMENT)

    def change_filament(self, tray_id: int, code: str, type: str, color: str, nozzle_temp_min: int, nozzle_temp_max: int, k: float = 0.02) -> bool:
        """Change filament in an AMS slot

        Args:
            tray_id (int): Slot index (0..3)
            code (str): BambuLab filament code (eg. "GFL99")
            type (str): Type (eg "PLA")
            color (str): Color in RRGGBBAA
            nozzle_temp_min (int): Min nozzle temperature
            nozzle_temp_max (int): Maxnozzle temperature
            k (float): K value

        Returns:
            bool: True if filament change was successful
        """
        self._tray_id = tray_id
        self._new_code = code
        self._new_type = type
        self._new_color = color
        self._new_nozzle_temp_min = nozzle_temp_min
        self._new_nozzle_temp_max = nozzle_temp_max
        self._new_k = k
        start_time = time.time()
        self._ams_update_sent = False
        self._ams_update_completed = False
        # TODO: What happens when the printer is offline?
        self._send_ams_update()
        while not self._ams_update_completed and time.time() < start_time + self._ams_timeout_s:
            time.sleep(0.5)
        if self._ams_update_completed:
            logger.info(f"💥 Filament update completed for slot {tray_id}")
        else:
            logger.info(f"💀 Filament update failed for slot {tray_id}")
        return self._ams_update_completed

    def disconnect(self):
        if self._client:
            self._client.disconnect()

    def is_connected(self) -> bool:
        if self._client:
            return self._client.connected
        return False

    def get_printer_name(self) -> str:
        if self._client:
            d: Device = self._client.get_device()
            i: Info = d.info
            return i.device_type
        return ""

if __name__ == "__main__":
    device_type = "P1S"
    serial = "<printer serial>"
    host = "<printer IP address>"
    access_code = "<printer access code>"
    c = FilamentChanger(device_type, serial, host, access_code)
    success = c.change_filament(0, "GFL99", "PLA", "FF0000FF", 190, 240, 0)
    c.disconnect()
    print("Success" if success else "Failed")

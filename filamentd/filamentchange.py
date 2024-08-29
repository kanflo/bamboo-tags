#!/usr/bin/env python

import time
import pybambu
import logging
from pybambu.models import (
    Device,
    AMSInstance,
    AMSList,
    AMSTray,
)

logger = logging.getLogger(__name__)
class FilamentChanger:
    def __init__(self, device_type: str, serial: str, host: str, access_code: str, username: str = "bblp", auth_token: str = "", region: str = "", email: str = "", local_mqtt: bool = True):
        self._device_type = device_type
        self._serial = serial
        self._host = host
        self._access_code = access_code
        self._username = username
        self._auth_token = auth_token
        self._region = region
        self._email = email
        self._local_mqtt = local_mqtt
        self._update_ok: bool = False
        self._new_code: str = ""
        self._new_type: str = ""
        self._new_color: str = ""
        self._new_nozzle_temp_min: int = 0
        self._new_nozzle_temp_max: int = 0
        self._new_k: float = 0
        self._ams_update_sent: bool = False
        self._ams_update_completed: bool = False
        self._ams_timeout_s = 10

    def event_handler(self, event: str):
        if event == "event_printer_data_update":
            d: Device = self._client.get_device()
            #print(f"🟢 Device {d}")
            ams: AMSList = d.ams
            #print(f"🟢 AMS {ams}")
            l: list[AMSInstance] = ams.data
            #print(f"🟢 AMSInstance {l}")
            if l is not None and len(l) > 0 and l[0] is not None:
                trays: list[AMSTray] = l[0].tray
                #print(f"🟢 AMSTrays {trays}")
                for tray_id in range(len(trays)):
                    t: AMSTray = trays[tray_id]
                    logger.info(f"🟢 {tray_id} : {t.empty} *{t.idx:2s}* {t.name:10s} {t.type:10s} {t.sub_brands:10s} {t.color:10s}")
                    if tray_id == self._tray_id and t.idx == self._new_code and t.type == self._new_type and t.color == self._new_color:
                        logger.info("Filament update completed")
                        self._ams_update_completed = True
                if not self._ams_update_sent:
                    self._send_ams_update()

    def _send_ams_update(self):
        SEND_AMS_FILAMENT = {"print":{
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
        logger.warning(SEND_AMS_FILAMENT)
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
        self._ams_update_sent = False
        self._tray_id = tray_id
        self._new_code = code
        self._new_type = type
        self._new_color = color
        self._new_nozzle_temp_min = nozzle_temp_min
        self._new_nozzle_temp_max = nozzle_temp_max
        self._new_k = k
        logger.info(f"Changing filament, device_type:'{self._device_type}' serial:'{self._serial}' host:'{self._host}' local_mqtt:'{self._local_mqtt}' region:'{self._region}' email:'{self._email}' username:'{self._username}' auth_token:'{self._auth_token}' access_code:'{self._access_code}'")
        self._client = pybambu.BambuClient(device_type = self._device_type, serial = self._serial, host = self._host, local_mqtt = self._local_mqtt, region = self._region, email = self._email, username = self._username, auth_token = self._auth_token, access_code = self._access_code)
        self._client.connect(self.event_handler)
        start_time = time.time()
        # TODO: What happens when the printer is offline?
        while not self._ams_update_completed and time.time() < start_time + self._ams_timeout_s:
            time.sleep(0.5)
            logger.debug("AMS update not completed")
        self._client.disconnect()
        return self._ams_update_completed


if __name__ == "__main__":
    device_type = "P1S"
    serial = "<printer serial>"
    host = "<printer IP address>"
    access_code = "<printer access code>"
    c = FilamentChanger(device_type, serial, host, access_code)
    success = c.change_filament(0, "GFL99", "PLA", "FF0000FF", 190, 240, 0)
    print("Success" if success else "Failed")

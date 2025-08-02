import datetime
from enum import Enum
import json
import logging
import time
import requests

from config import config

logger = logging.getLogger(__name__)

def read_filaments() -> dict[str, str]:
    """Read filament list"""
    with open("filaments.json") as f:
        filaments = json.load(f)
    return filaments

class TagState(Enum):
    """Describes the state of a tag. If > 1 the tag is present"""
    NOT_PRESENT = 1
    INVALID = 2
    SYNCING = 3
    SYNCED = 4
    ERROR = 5  # TODO: Handle in GUI

class Tag:
    _state: TagState
    _data: str|None
    _uuid: str|None
    _filament_desc: str
    _color_name: str
    _color_code: str
    _type_code: str
    _maker: str
    _owner: str

    def __init__(self, state: TagState = TagState.NOT_PRESENT, data: str|None = None, uuid: str|None = None):
        self._state = state
        self._data = data
        self._uuid = uuid
        self._parse_tag_data()

    def _parse_tag_data(self):
        if self._data is None:
            self._version = "v1"
            self._owner = str(config["owner"])
            self._owner_serial = ""
            self._maker = ""
            self._type_code = "GFL99"
            self._color_name = ""
            self._color_code = ""
            self._print_temp = ""
            self._bed_temp = ""
            self._filament_desc = ""
        else:
            parts = self._data.split("/")
            if len(parts) == 13:
                logger.warning("Skipping header and footer of tag")
                self._data = "/".join(parts[1:-3])

            parts = self._data.split("/")
            self._version = parts[0]  # TODO: Check version
            self._owner = parts[1]
            self._owner_serial = parts[2]
            self._maker = parts[3]
            self._type_code = parts[4]
            self._color_name = parts[5]
            self._color_code = parts[6]
            self._print_temp = parts[7]
            self._bed_temp = parts[8]
            filaments = read_filaments()
            filament = filaments[self._type_code]
            # If the filament is labaled as "Generic Something" but the user has entered the maker
            # of the filament into the tag, display the maker name.
            if "Generic" in filament and len(self._maker) > 0:
                self._filament_desc = f"{self._maker} {filament.replace('Generic ', '')}"
            else:
                self._filament_desc = filament

    def _update(self):
        """Update filament data, See esp32-tags/main/tag.h for a description of the format
        Note that we do not deal with the CRC, that is internal to the tag reader"""
        # v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50
        tag_data: str = f"{self._version}/{self._owner}/{self._owner_serial}/{self._maker}/{self._type_code}/{self._color_name}/{self._color_code}/{self._print_temp}/{self._bed_temp}"
        self._data = tag_data
        self._state = TagState.SYNCING

    @property
    def is_valid(self) -> bool:
        return self._state.value > TagState.INVALID.value

    @property
    def is_present(self) -> bool:
        return self._state != TagState.NOT_PRESENT

    @property
    def is_synced(self) -> bool:
        return self._state == TagState.SYNCED

    @property
    def state(self) -> TagState:
        return self._state

    @state.setter
    def state(self, state: TagState):
        logger.info(f"Setting state of tag {self} to {state}")
        self._state = state
        if self._state in (TagState.NOT_PRESENT, TagState.INVALID):
            # If tag is set to not present or invalid, make sure we don't leave any data dangling around
            self._data = None
            self._parse_tag_data()

    @property
    def data(self) -> str|None:
        return self._data

    @data.setter
    def data(self, data: str):
        self._data = data
        logger.info(f"Setting tag data {data}")
        self._parse_tag_data()

    @property
    def uuid(self) -> str|None:
        return self._uuid

    @uuid.setter
    def uuid(self, uuid: str|None):
        self._uuid = uuid

    @property
    def descr(self) -> str:
        return self._filament_desc

    @property
    def type_code(self) -> str:
        return self._type_code

    @type_code.setter
    def type_code(self, type_code: str):
        self._type_code = type_code
        self._update()

    @property
    def maker(self) -> str:
        return self._maker

    @maker.setter
    def maker(self, maker: str):
        self._maker = maker
        self._update()

    @property
    def owner(self) -> str:
        return self._owner

    @owner.setter
    def owner(self, owner: str):
        self._owner = owner
        self._update()

    @property
    def owner_serial(self) -> str:
        return self._owner_serial

    @owner_serial.setter
    def owner_serial(self, owner_serial: str):
        self._owner_serial = owner_serial
        self._update()

    @property
    def color_name(self) -> str:
        return self._color_name

    @color_name.setter
    def color_name(self, color_name: str):
        self._color_name = color_name
        self._update()

    @property
    def color_code(self) -> str:
        """Return color code as '#RRGGBBAA' """
        return self._color_code

    @color_code.setter
    def color_code(self, color_code: str):
        self._color_code = color_code
        self._update()

    def copy(self, tag: "Tag"):
        self.state = tag.state
        self._data = tag._data
        self.uuid = tag.uuid
        self._parse_tag_data()

    def __repr__(self) -> str:
        #assert False
        return f"state:{self._state} data:{self._data} uuid:{self._uuid}"

class Slot:
    # Slot index (0..3)
    _slot_index: int
    # Slot is currently syncing with printer (TODO: Remove? This info is found in the Tag)
    _is_syncing: bool
    # Tag present in this slot
    _tag: Tag
    # Last synced printer filament code
    _printer_filament_code: str|None = None
    # Last synced printer filament color
    _printer_filament_color: str|None = None

    def __init__(self, slot_index: int):
        self._slot_index = slot_index
        self._tag = Tag()
        self._is_syncing = False

    def __repr__(self) -> str:
        return f"Slot {self._slot_index}: {self._tag}"

    def update_tag(self, tag: Tag):
        self._tag.copy(tag)
        logger.info(f"Slot {self._slot_index} updated, {tag}")

    def tag_present(self) -> bool:
        return self._tag.is_present

    def tag_valid(self) -> bool:
        return self._tag.is_valid

    def is_synced(self) -> bool:
        return self._tag.is_synced

    def get_color_code(self) -> str:
        return self._tag.color_code

    def get_color_name(self) -> str:
        return self._tag.color_name

    def get_filament_descr(self) -> str:
        return self._tag.descr

    def get_tag_data(self) -> str|None:
        return self._tag.data

    def get_tag(self) -> Tag:
        return self._tag

    def printer_slot_update(self, printer_filament_code: str|None, printer_filament_color: str|None):
        # Callback use when receiving printer updates for this slot
        self._printer_filament_code = printer_filament_code
        self._printer_filament_color = printer_filament_color

    @property
    def printer_filament_code(self) -> str|None:
        return self._printer_filament_code

    @property
    def printer_filament_color(self) -> str|None:
        return self._printer_filament_color


class FilamentChangeJob:
    _slot_index: int
    _job_time: float

    def __init__(self, slot_index: int):
        self._slot_index = slot_index
        self._job_time = datetime.datetime.now(datetime.timezone.utc).timestamp()

    @property
    def slot_index(self) -> int:
        return self._slot_index

    @property
    def job_time(self) -> float:
        return self._job_time

class FilamentShelf:
    def __init__(self, num_slots: int):
        self._printer_name = "Printer Offline"
        self._slots: list[Slot] = []
        for i in range(num_slots):
            self._slots.append(Slot(i))
        self._last_update: float = 0

    @property
    def last_update(self) -> float:
        return self._last_update

    @property
    def slot_count(self) -> int:
        return len(self._slots)

    def slot(self, slot_index: int) -> Slot:
        assert slot_index < len(self._slots)
        return self._slots[slot_index]

    def set_printer_name(self, printer_name: str):
        if self._printer_name != printer_name:
            self._printer_name = printer_name
            logger.info(f"Setting printer name to {printer_name}")
            self.refresh()

    @property
    def printer_name(self) -> str:
        return self._printer_name

    def refresh(self):
        logger.info("Refreshing shelf")
        self._last_update = time.time()

    def __repr__(self) -> str:
        s = f"Last update: {self._last_update}\n"
        for slot in self._slots:
            s += f"{slot}\n"
        return s

    def tag_update(self, slot_index: int, tag_data: str) -> bool:
        """Tag was updated

        Args:
            slot_index (int): Slot index (0..N)
            tag_data (str): Tag data

        Returns:
            bool: True if slot is in sync with printer, False otherwise
        """
        slot: Slot = self.slot(slot_index)
        tag: Tag = slot.get_tag()
        tag.data = tag_data

        logger.info(f"🟣🟣🟣🟣🟣🟣🟣 {tag.type_code} {slot.printer_filament_code} / {tag.color_code} {slot.printer_filament_color}")
        if tag.type_code == slot.printer_filament_code and tag.color_code.upper() == slot.printer_filament_color:
            logger.info("Slot already in sync")
            tag.state = TagState.SYNCED
            try:
                requests.get(f"http://bambootags.local:8000/led?slot={ams_index}&state=ams_synced")
            except (OSError, requests.exceptions.ConnectionError) as e:
                logger.error(f"Failed setting LED for slot {slot_index}")
                tag.state = TagState.ERROR
            return True
        logger.info("Slot out of sync")
        tag.state = TagState.SYNCING
        return False


    def printer_update(self, tray_id: int, filament_code: str|None, color: str):
        """Callback from the PyBambu MQTT client

        Args:
            tray_id (int): Tray ID (0..N)
            filament_code (str|None): Bambulab filament code, eg. GFL99 for Generic PLA. None if slot is empty
            color (str): Color "<RRGGBBAA>" (eg. "FFFF00FF")
        """
        logger.info(f"Backend got {tray_id} {filament_code} {color}")
        if tray_id < len(self._slots):
            slot: Slot = self._slots[tray_id]
            slot.printer_slot_update(filament_code, color)
            tag = slot.get_tag()
            if tag:
                if not tag.is_synced:
                    if tag.color_code.upper() == color.upper() and tag.type_code == filament_code:
                        logger.info(f"Slot {tray_id} is synced")
                        tag.state = TagState.SYNCED
                        try:
                            requests.get(f"http://bambootags.local:8000/led?slot={tray_id+1}&state=ams_synced")
                        except (OSError, requests.exceptions.ConnectionError) as e:
                            logger.error(f"Failed setting LED for slot {tray_id}")
                            tag.state = TagState.ERROR
                        self.refresh()
                    else:
                        logger.info(f"Slot {tray_id} is not synced but filament/color does not match (type:{tag.type_code} color:{tag.color_code.upper()})")
                else:
                    logger.info(f"Slot {tray_id} is already synced")
            else:
                logger.error(f"Slot {tray_id} has no tag")
        else:
            logger.error(f"Slot {tray_id} does not exist")


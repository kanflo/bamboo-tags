"""
A representation of a Bambootags RFID tag. Or, the payload of such a tag.

The format of a tag is as follows:

"FLMNT/<tag version>/<owner name>/<owner roll id>/<manufacturer>/<filament type>/<fancy color name>/<rgba color>/<temperature>/<bed temperature>/<hash>/END/"

The FLMNT and END markers and CRC are not represented here, they are handled by the tag reader firmware.
"""

from enum import Enum

import logging

logger = logging.getLogger(__name__)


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
    _uid: str|None
    _filament_desc: str
    _color_name: str
    _color_code: str
    _type_code: str
    _maker: str
    _owner: str|None

    def __init__(self, state: TagState = TagState.NOT_PRESENT, data: str|None = None, uid: str|None = None):
        self._state = state
        self._data = data
        self._uid = uid
        self._parse_tag_data()

    def _parse_tag_data(self):
        if self._data is None or self._data == "":
            self._version: str = "v1"
            self._owner = None
            self._owner_serial: str = ""
            self._maker: str = ""
            self._type_code: str = "GFL99"
            self._color_name: str = ""
            self._color_code: str = ""
            self._print_temp: str = ""
            self._bed_temp: str = ""
            self._filament_description: str = ""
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
            # TODO: Handle this
            #filaments = read_filaments()
            #filament = filaments[self._type_code]
            ## If the filament is labeled as "Generic Something" but the user has entered the maker
            ## of the filament into the tag, display the maker name.
            #if "Generic" in filament and len(self._maker) > 0:
            #    self._filament_desc = f"{self._maker} {filament.replace('Generic ', '')}"
            #else:
            #    self._filament_desc = filament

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
    def uid(self) -> str|None:
        return self._uid

    @uid.setter
    def uid(self, uid: str|None):
        self._uid = uid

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
    def owner(self) -> str|None:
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
        self.uid = tag.uid
        self._parse_tag_data()

    def __repr__(self) -> str:
        #assert False
        return f"state:{self._state} data:{self._data} uid:{self._uid}"

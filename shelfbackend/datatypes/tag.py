"""
A representation of a Bambootags RFID tag. Or, the payload of such a tag.

The format of a tag is as follows:

"FLMNT/<tag version>/<owner name>/<owner roll id>/<manufacturer>/<filament type>/<fancy color name>/<rgba color>/<temperature>/<bed temperature>/<hash>/END/"

The FLMNT and END markers and CRC are not represented here, they are handled by the tag reader firmware.
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# The filament types (type code -> description), the list of the ha-bambulab submodule, which
# is kept up to date with Bambu's filaments
FILAMENTS_PATH = Path(__file__).parent.parent.resolve() / "pybambu" / "filaments.json"


class Tag:
    def __init__(self, uid: str, data: str|None = None):
        self._version: str = "v1"
        self._data: str|None = data  # The raw data from the tag or None if the tag is invalid
        self._uid: str = uid  # UID of the tag, as read from the RFID chip. Always present.
        self._filament_description: str = ""
        self._color_name: str = ""
        self._color_code: str = ""
        self._type_code: str = ""
        self._maker: str = ""
        self._owner: str = ""
        self._owner_serial: str = ""
        self._print_temperature: str = "0" # TODO: Fetch this from a "temperature database"
        self._bed_temperature: str = "0"

        self._parse_tag_data()

    def _parse_tag_data(self):
        if self._data is None:
            return
            self._version: str = "v1"
            self._owner = None
            self._owner_serial: str = ""
            self._maker: str = ""
            self._type_code: str = "GFL99"
            self._color_name: str = ""
            self._color_code: str = ""
            self._print_temperature: str = ""
            self._bed_temperature: str = ""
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
            self._print_temperature = "250" if parts[7] == "" else parts[7]
            self._bed_temperature = "50" if parts[8] == "" else parts[8]
            self._update_filament_description()

    def _update_filament_description(self):
        """Set the filament description from the maker and type code"""
        # TODO: Handle this elsewhere
        filaments: dict[str, str] = self.read_filaments()
        if self._type_code not in filaments:
            self._filament_description = self._type_code
            return
        filament = filaments[self._type_code]
        # If the filament is labeled as "Generic Something" but the user has entered the maker
        # of the filament into the tag, display the maker name.
        if "Generic" in filament and len(self._maker) > 0:
            self._filament_description = f"{self._maker} {filament.replace('Generic ', '')}"
        else:
            self._filament_description = filament

    def _update(self):
        """Update filament data, See esp32-tags/main/tag.h for a description of the format
        Note that we do not deal with the CRC, that is internal to the tag reader"""
        # v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50
        tag_data: str = f"{self._version}/{self._owner}/{self._owner_serial}/{self._maker}/{self._type_code}/{self._color_name}/{self._color_code}/{self._print_temperature}/{self._bed_temperature}"
        self._data = tag_data
        # The maker or type code may have changed
        self._update_filament_description()

    @property
    def is_valid(self) -> bool:
        return self._data is not None

    @property
    def data(self) -> str|None:
        return self._data

    @data.setter
    def data(self, data: str):
        self._data = data
        logger.info(f"Setting tag data {data}")
        self._parse_tag_data()

    @property
    def uid(self) -> str:
        return self._uid

    @uid.setter
    def uid(self, uid: str):
        self._uid = uid

    @property
    def filament_description(self) -> str:
        return self._filament_description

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

    @property
    def print_temperature(self) -> int:
        return int(self._print_temperature)

    @print_temperature.setter
    def print_temperature(self, print_temperature: int):
        self._print_temperature = print_temperature
        self._update()

    @property
    def bed_temperature(self) -> int:
        return int(self._bed_temperature)

    @bed_temperature.setter
    def bed_temperature(self, bed_temperature: int):
        self._bed_temperature = bed_temperature
        self._update()

    def copy(self, tag: "Tag"):
        logger.info(f"Making a copy of {tag}")
        self._data = tag._data
        self._uid = tag._uid
        self._parse_tag_data()

    def __repr__(self) -> str:
        return f"data:{self._data} uid:{self._uid}"

    @staticmethod
    def read_filaments() -> dict[str, str]:
        """The filament types, type code -> description"""
        with open(FILAMENTS_PATH) as f:
            filaments = json.load(f)
        return filaments

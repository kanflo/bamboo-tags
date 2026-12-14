"""
A representation of a Bambootags RFID tag. Or, the payload of such a tag.

The format of a tag is described in esp32-tags/main/tag.h. The tag reader adds "FLMNT/" before the
data and "/<crc16>" after it, here the data is from the version on:

v1/t=GFL99/c=00FF00FF/m=Polyterra/cn=Forest Green/nt=190-230/bt=55/ct=45/k=0.02,0.032@0.6/d=1.75
"""

import json
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

# The filament types (type code -> description), the list of the ha-bambulab submodule, which
# is kept up to date with Bambu's filaments
FILAMENTS_PATH = Path(__file__).parent.parent.resolve() / "pybambu" / "filaments.json"

TAG_VERSION = "v1"
# Added by the tag reader around the data
TAG_START = "FLMNT/"
# The nozzle diameter of a K factor without one, and the filament diameter if none is given
DEFAULT_NOZZLE_DIAMETER = 0.4
DEFAULT_FILAMENT_DIAMETER = 1.75

# The keys of the fields, written in this order
KEY_TYPE = "t"
KEY_COLOR = "c"
KEY_MAKER = "m"
KEY_COLOR_NAME = "cn"
KEY_NOZZLE_TEMP = "nt"
KEY_BED_TEMP = "bt"
KEY_CHAMBER_TEMP = "ct"
KEY_K = "k"
KEY_DIAMETER = "d"
KNOWN_KEYS = [KEY_TYPE, KEY_COLOR, KEY_MAKER, KEY_COLOR_NAME, KEY_NOZZLE_TEMP, KEY_BED_TEMP,
              KEY_CHAMBER_TEMP, KEY_K, KEY_DIAMETER]


def escape(value: str) -> str:
    """A value as written on the tag, "/" separates the fields"""
    return value.replace("%", "%25").replace("/", "%2F")


def unescape(value: str) -> str:
    """A value as read from the tag"""
    return re.sub(r"%(2[Ff]|25)", lambda m: "%" if m.group(1) == "25" else "/", value)


def strip_frame(data: str) -> str:
    """The tag data without what the tag reader adds, "FLMNT/" and the CRC. Data without "FLMNT/"
    is returned as it is."""
    if not data.startswith(TAG_START):
        return data
    return data[len(TAG_START):].rsplit("/", 1)[0]


def format_number(value: float) -> str:
    """A number as short as possible, eg. 0.02 and 1.75"""
    return f"{value:g}"


def parse_k_factors(text: str) -> dict[float, float]:
    """K factors per nozzle diameter from eg. "0.02,0.032@0.6". Raises ValueError."""
    factors: dict[float, float] = {}
    for entry in text.split(","):
        entry = entry.strip()
        if entry == "":
            continue
        k, _, nozzle = entry.partition("@")
        factors[float(nozzle) if nozzle else DEFAULT_NOZZLE_DIAMETER] = float(k)
    return factors


def format_k_factors(factors: dict[float, float]) -> str:
    """K factors as written on the tag, the default nozzle diameter first and without "@" """
    entries: list[str] = []
    for nozzle in sorted(factors, key=lambda n: (n != DEFAULT_NOZZLE_DIAMETER, n)):
        k = format_number(factors[nozzle])
        entries.append(k if nozzle == DEFAULT_NOZZLE_DIAMETER else f"{k}@{format_number(nozzle)}")
    return ",".join(entries)


# A temperature range in °C, (low, high), low == high for a single temperature
TemperatureRange = tuple[int, int]


def parse_temperature(text: str) -> TemperatureRange:
    """A temperature or a range from eg. "220" or "190-230". Raises ValueError."""
    low, dash, high = text.strip().partition("-")
    low_value = int(low.strip())
    return (low_value, int(high.strip()) if dash else low_value)


def format_temperature(temperature: TemperatureRange|None) -> str:
    """A temperature range as written on the tag, a single value if low and high are the same"""
    if temperature is None:
        return ""
    low, high = temperature
    return str(low) if low == high else f"{low}-{high}"


class Tag:
    def __init__(self, uid: str, data: str|None = None):
        self._data: str|None = None  # The data from the tag or None if the tag is invalid
        self._uid: str = uid  # UID of the tag, as read from the RFID chip. Always present.
        self._filament_description: str = ""
        self._color_name: str = ""
        self._color_code: str = ""
        self._type_code: str = ""
        self._maker: str = ""
        self._nozzle_temp: TemperatureRange|None = None
        self._bed_temp: TemperatureRange|None = None
        self._chamber_temp: TemperatureRange|None = None
        self._k_factors: dict[float, float] = {}
        self._diameter: float|None = None
        # Fields with keys this version does not know, (key, value as on the tag), written back as they are
        self._unknown_fields: list[tuple[str, str]] = []
        if data is not None:
            self._data = strip_frame(data)
            self._parse_tag_data()

    def _parse_tag_data(self):
        if self._data is None:
            return
        fields = self._data.split("/")
        if fields[0] != TAG_VERSION:
            logger.warning(f"Tag {self._uid} has version {fields[0]}, reading it as {TAG_VERSION}")
        self._parse_fields(fields[1:])
        self._update_filament_description()

    def _parse_fields(self, fields: list[str]):
        for field in fields:
            if field == "":
                continue
            key, _, raw = field.partition("=")
            value = unescape(raw)
            try:
                if key == KEY_TYPE:
                    self._type_code = value
                elif key == KEY_COLOR:
                    self._color_code = value
                elif key == KEY_MAKER:
                    self._maker = value
                elif key == KEY_COLOR_NAME:
                    self._color_name = value
                elif key == KEY_NOZZLE_TEMP:
                    self._nozzle_temp = parse_temperature(value)
                elif key == KEY_BED_TEMP:
                    self._bed_temp = parse_temperature(value)
                elif key == KEY_CHAMBER_TEMP:
                    self._chamber_temp = parse_temperature(value)
                elif key == KEY_K:
                    self._k_factors = parse_k_factors(value)
                elif key == KEY_DIAMETER:
                    self._diameter = float(value)
                else:
                    self._unknown_fields.append((key, raw))
            except ValueError:
                logger.warning(f"Tag {self._uid}: Cannot read the field {field}, skipping it")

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

    def encode(self) -> str:
        """The tag data in the current format, see esp32-tags/main/tag.h. The tag reader adds the
        start marker and the CRC."""
        diameter = ""
        if self._diameter is not None and self._diameter != DEFAULT_FILAMENT_DIAMETER:
            diameter = format_number(self._diameter)
        values: list[tuple[str, str]] = [
            (KEY_TYPE, self._type_code),
            (KEY_COLOR, self._color_code),
            (KEY_MAKER, self._maker),
            (KEY_COLOR_NAME, self._color_name),
            (KEY_NOZZLE_TEMP, format_temperature(self._nozzle_temp)),
            (KEY_BED_TEMP, format_temperature(self._bed_temp)),
            (KEY_CHAMBER_TEMP, format_temperature(self._chamber_temp)),
            (KEY_K, format_k_factors(self._k_factors)),
            (KEY_DIAMETER, diameter),
        ]
        fields = [TAG_VERSION] + [f"{key}={escape(value)}" for key, value in values if value != ""]
        fields += [f"{key}={raw}" for key, raw in self._unknown_fields]
        return "/".join(fields)

    def _update(self):
        """The data changed"""
        self._data = self.encode()
        # The maker or type code may have changed
        self._update_filament_description()

    @property
    def is_valid(self) -> bool:
        return self._data is not None

    @property
    def data(self) -> str|None:
        """The tag data, as read from the tag or as edited"""
        return self._data

    @data.setter
    def data(self, data: str):
        logger.info(f"Setting tag data {data}")
        self.__init__(self._uid, data)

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
    def color_name(self) -> str:
        return self._color_name

    @color_name.setter
    def color_name(self, color_name: str):
        self._color_name = color_name
        self._update()

    @property
    def color_code(self) -> str:
        """Return color code as 'RRGGBBAA' """
        return self._color_code

    @color_code.setter
    def color_code(self, color_code: str):
        self._color_code = color_code
        self._update()

    @property
    def nozzle_temp(self) -> TemperatureRange|None:
        """Nozzle temperature range in °C, None if not on the tag"""
        return self._nozzle_temp

    @nozzle_temp.setter
    def nozzle_temp(self, temperature: TemperatureRange|None):
        self._nozzle_temp = temperature
        self._update()

    @property
    def nozzle_temp_min(self) -> int|None:
        """Lowest nozzle temperature in °C, None if not on the tag"""
        return self._nozzle_temp[0] if self._nozzle_temp is not None else None

    @property
    def nozzle_temp_max(self) -> int|None:
        """Highest nozzle temperature in °C, None if not on the tag"""
        return self._nozzle_temp[1] if self._nozzle_temp is not None else None

    @property
    def bed_temp(self) -> TemperatureRange|None:
        """Bed temperature range in °C, None if not on the tag"""
        return self._bed_temp

    @bed_temp.setter
    def bed_temp(self, temperature: TemperatureRange|None):
        self._bed_temp = temperature
        self._update()

    @property
    def chamber_temp(self) -> TemperatureRange|None:
        """Chamber temperature range in °C, None if not on the tag"""
        return self._chamber_temp

    @chamber_temp.setter
    def chamber_temp(self, temperature: TemperatureRange|None):
        self._chamber_temp = temperature
        self._update()

    @property
    def k_factors(self) -> dict[float, float]:
        """Pressure advance K factor per nozzle diameter in mm"""
        return dict(self._k_factors)

    @k_factors.setter
    def k_factors(self, k_factors: dict[float, float]):
        self._k_factors = dict(k_factors)
        self._update()

    @property
    def diameter(self) -> float:
        """Filament diameter in mm"""
        return self._diameter if self._diameter is not None else DEFAULT_FILAMENT_DIAMETER

    @diameter.setter
    def diameter(self, diameter: float|None):
        self._diameter = diameter
        self._update()

    def copy(self, tag: "Tag"):
        logger.info(f"Making a copy of {tag}")
        self.__init__(tag._uid, tag._data)

    def __repr__(self) -> str:
        return f"data:{self._data} uid:{self._uid}"

    def __setstate__(self, state: dict[str, object]):
        """Unpickled, eg. from a message. Read from the data, the attributes may be those of
        another version of this class."""
        data = state.get("_data")
        self.__init__(str(state.get("_uid", "")), data if isinstance(data, str) else None)

    @staticmethod
    def read_filaments() -> dict[str, str]:
        """The filament types, type code -> description"""
        with open(FILAMENTS_PATH) as f:
            filaments = json.load(f)
        return filaments

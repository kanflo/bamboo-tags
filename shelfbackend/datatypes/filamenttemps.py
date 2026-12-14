"""
Known temperatures of the filament types, to check the temperatures entered for a tag.

The nozzle temperature range of a filament is that of Bambu's filament profile, from the filament
details of the ha-bambulab submodule. Bambu's details do not have bed and chamber temperatures,
the ranges below are the usual ones for the material on a textured PEI plate.
"""

import json
import logging
from pathlib import Path
from typing import Any

from datatypes.tag import TemperatureRange

logger = logging.getLogger(__name__)

# The filament details of ha-bambulab, next to its pybambu
FILAMENT_DETAILS_PATH = (Path(__file__).parent.parent / "pybambu").resolve().parent / "filaments_detail.json"

# The material of a filament type in the details, eg. "PA6-CF" -> "PA", by the part before "-"
MATERIAL_ALIASES: dict[str, str] = {"PA6": "PA", "PPA": "PA", "PET": "PETG", "PCTG": "PETG"}

# Bed temperature range per material
BED_TEMPERATURES: dict[str, TemperatureRange] = {
    "PLA": (35, 65), "PETG": (60, 85), "ABS": (80, 110), "ASA": (80, 110), "PC": (90, 120),
    "PA": (80, 110), "TPU": (30, 65), "PVA": (35, 65), "BVOH": (35, 65), "PHA": (35, 65),
    "HIPS": (80, 110), "PP": (60, 100), "PPS": (90, 120),
}

# Highest chamber temperature per material. Above it, eg. PLA softens and clogs the extruder.
CHAMBER_MAX: dict[str, int] = {
    "PLA": 35, "PVA": 35, "BVOH": 35, "PHA": 35, "TPU": 35, "PETG": 40,
    "ABS": 65, "ASA": 65, "PC": 65, "PA": 65, "HIPS": 65, "PP": 65, "PPS": 65,
}

_details: dict[str, dict[str, Any]]|None = None


def filament_details() -> dict[str, dict[str, Any]]:
    """Bambu's details per type code, eg. "GFL99" -> {"name": "Generic PLA", "filament_type": "PLA",
    "nozzle_temperature_range_low": 190, ...}. Empty if they cannot be read."""
    global _details
    if _details is None:
        try:
            with open(FILAMENT_DETAILS_PATH) as f:
                details = json.load(f)
            _details = details if isinstance(details, dict) else {}
        except (OSError, ValueError) as e:
            logger.error(f"Cannot read the filament details from {FILAMENT_DETAILS_PATH}: {e}")
            _details = {}
    return _details


def material(type_code: str) -> str|None:
    """The material of a filament, eg. "PA" for PA6-CF, None if unknown"""
    filament_type = filament_details().get(type_code, {}).get("filament_type")
    if not isinstance(filament_type, str) or filament_type == "":
        return None
    base = filament_type.split("-")[0].upper()
    return MATERIAL_ALIASES.get(base, base)


def nozzle_temperatures(type_code: str) -> TemperatureRange|None:
    """The nozzle temperature range of Bambu's profile of the filament, None if unknown"""
    detail = filament_details().get(type_code, {})
    low, high = detail.get("nozzle_temperature_range_low"), detail.get("nozzle_temperature_range_high")
    if isinstance(low, int) and isinstance(high, int) and 0 < low <= high:
        return (low, high)
    return None


def bed_temperatures(type_code: str) -> TemperatureRange|None:
    """The usual bed temperature range of the filament's material, None if unknown"""
    m = material(type_code)
    return BED_TEMPERATURES.get(m) if m is not None else None


def _range_text(r: TemperatureRange) -> str:
    return f"{r[0]}–{r[1]} °C"


def temperature_warnings(type_code: str, nozzle: TemperatureRange|None, bed: TemperatureRange|None,
                         chamber: TemperatureRange|None) -> list[str]:
    """Warnings for temperatures outside those known for the filament, none for a filament that is
    not known"""
    warnings: list[str] = []
    name = filament_details().get(type_code, {}).get("name") or type_code
    known = nozzle_temperatures(type_code)
    if nozzle is not None and known is not None and (nozzle[0] < known[0] or nozzle[1] > known[1]):
        warnings.append(f"The nozzle temperature is outside {_range_text(known)}, the range of Bambu's {name} profile")
    m = material(type_code)
    known = BED_TEMPERATURES.get(m) if m is not None else None
    if bed is not None and known is not None and (bed[0] < known[0] or bed[1] > known[1]):
        warnings.append(f"The bed temperature is outside {_range_text(known)}, the usual range for {m}")
    highest = CHAMBER_MAX.get(m) if m is not None else None
    if chamber is not None and highest is not None and chamber[1] > highest:
        warnings.append(f"The chamber temperature is above {highest} °C, too warm for {m}")
    return warnings

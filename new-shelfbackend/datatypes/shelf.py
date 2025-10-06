"""
The backend part of the shelf that keeps the state of the shelf and the printer.
"""
import time
import random
import logging
from typing import Dict, Any, Type

from datatypes.amsslot import AMSSlot
from datatypes.tag import Tag, TagState

logger = logging.getLogger(__name__)

from datatypes.slot import Slot

class FilamentShelf:
    """The entire filament shelf with multiple slots."""
    def __init__(self, num_slots: int):
        self._printer_is_connected = False
        self._printer_name = "Bambu Printer"
        self._status = "unknown"
        self._esp32_connected = False
        self._slots: list[Slot] = []
        for i in range(num_slots):
            self._slots.append(Slot(i))
        self._last_update: float = 0

    @property
    def last_update(self) -> float:
        """Return the timestamp of the last update."""
        return self._last_update

    @property
    def slot_count(self) -> int:
        """Return the number of slots in the shelf."""
        return len(self._slots)

    def slot(self, slot_index: int) -> Slot:
        """Return the slot at the given index."""
        assert slot_index < len(self._slots)
        return self._slots[slot_index]

    @property
    def printer_name(self) -> str:
        """Return the name of the connected printer."""
        return self._printer_name

    @property
    def esp32_is_connected(self) -> bool:
        return self._esp32_connected

    def set_esp32_connected(self, connected: bool):
        self._esp32_connected = connected
        self.refresh()

    @property
    def printer_is_connected(self) -> bool:
        return self._printer_is_connected

    def set_printer_connected(self, connected: bool):
        self._printer_is_connected = connected
        self.refresh()

    def set_printer_name(self, printer_name: str):
        """Set the name of the connected printer."""
        if self._printer_name != printer_name:
            self._printer_name = printer_name
            logger.info(f"Setting printer name to {printer_name}")
            self.refresh()

    def set_printjob_status(self, status: str):
        """Set print job status"""
        if self._status != status:
            self._status = status
            logger.info(f"Setting print job status to {status}")
            self.refresh()

    def ams_update(self, ams_data: AMSSlot):
        """Update the shelf with data from the AMS."""
        self._slots[ams_data.tray_id].ams_update(ams_data)
        self.refresh()

    def refresh(self):
        """Mark the shelf as refreshed."""
        self._last_update = time.time()
        logger.info(f"⚪ Refreshing shelf: {self._last_update}")

    def set_slot_tag(self, slot_index: int, tag: Tag):
        """Set the tag in the given slot."""
        assert slot_index < len(self._slots)
        self._slots[slot_index].set_tag(tag)
        self.refresh()

    def clear_slot_tag(self, slot_index: int):
        """Clear the tag in the given slot."""
        assert slot_index < len(self._slots)
        self._slots[slot_index].clear_tag()
        self.refresh()

    def __repr__(self) -> str:
        s = ""
        s += f"Printer: {self._printer_name} ({'online' if self._printer_is_connected else 'offline'}, printing:{self._status})\n"
        s += f"Tag reader online: {'yes' if self._esp32_connected else 'no'}\n"
        s += f"Last update: {self._last_update}\n"
        for slot in self._slots:
            s += f"{slot}\n"
        return s

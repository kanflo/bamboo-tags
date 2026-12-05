"""
The backend part of the shelf that keeps the state of the shelf and the printer.
"""
import time
import logging
from datatypes.amsslot import AMSSlot
from datatypes.tag import Tag
from datatypes.slot import Slot

logger = logging.getLogger(__name__)

# The number of slots in the shelf, one per AMS slot. The tag reader numbers them 1..4.
SHELF_SLOT_COUNT = 4

# Print job (gcode) states of the printer that mean a print job is in progress
PRINTING_STATES = ["prepare", "slicing", "running", "pause"]


class FilamentShelf:
    """The entire filament shelf with multiple slots."""
    def __init__(self, num_slots: int):
        self._printer_is_connected = False
        self._printer_name = "Printer Offline"
        self._status = "unknown"
        self._esp32_connected: bool = False
        self._esp32_last_seen: float = 0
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
    def slots(self) -> list[Slot]:
        """Return all slots."""
        return self._slots

    @property
    def printer_name(self) -> str:
        """Return the name of the connected printer."""
        return self._printer_name

    @printer_name.setter
    def printer_name(self, printer_name: str):
        """Set the name of the connected printer."""
        if self._printer_name != printer_name:
            self._printer_name = printer_name
            logger.info(f"Setting printer name to {printer_name}")
            self.refresh()

    @property
    def esp32_is_connected(self) -> bool:
        return self._esp32_connected

    @property
    def esp32_last_seen(self) -> float:
        """When the shelf last sent a heartbeat (time.time()), 0 if it is not connected"""
        return self._esp32_last_seen

    @esp32_is_connected.setter
    def esp32_is_connected(self, connected: bool):
        self._esp32_connected = connected
        if connected:
            self._esp32_last_seen = time.time()
        else:
            self._esp32_last_seen = 0
        self.refresh()

    @property
    def printer_is_connected(self) -> bool:
        return self._printer_is_connected

    @printer_is_connected.setter
    def printer_is_connected(self, connected: bool):
        self._printer_is_connected = connected
        if not self._printer_is_connected:
            self._status = "unknown"
            for slot in self.slots:
                slot.ams_data = None
        self.refresh()

    @property
    def printjob_status(self) -> str:
        """The print job (gcode) state reported by the printer, eg. "idle" or "running"."""
        return self._status

    @property
    def is_printing(self) -> bool|None:
        """If the printer is printing, None if the print job state is unknown"""
        if self._status.lower() == "unknown":
            return None
        return self._status.lower() in PRINTING_STATES

    def set_printjob_status(self, status: str):
        """Set print job status"""
        if self._status != status:
            self._status = status
            logger.info(f"Setting print job status to {status}")
            self.refresh()

    def ams_update(self, ams_data: AMSSlot) -> bool:
        """Update the shelf with data from the AMS.
        Returns True if the slot now is synced, False otherwise"""
        self._slots[ams_data.tray_id].ams_update(ams_data)
        in_sync: bool = self.check_sync_state(ams_data.tray_id)
        self.refresh()
        return in_sync

    def refresh(self):
        """Mark the shelf as refreshed."""
        self._last_update = time.time()
        logger.debug(f"⚪ Refreshing shelf: {self._last_update}")

    def set_slot_tag(self, slot_index: int, tag: Tag) -> bool:
        """Set the tag in the given slot.
        Returns True if the slot now is synced, False otherwise"""
        assert slot_index < len(self._slots)
        self._slots[slot_index].set_tag(tag)
        in_sync: bool = self.check_sync_state(slot_index)
        self.refresh()
        return in_sync

    def clear_slot_tag(self, slot_index: int):
        """Clear the tag in the given slot."""
        assert slot_index < len(self._slots)
        self._slots[slot_index].clear_tag()
        self.refresh()

    def check_sync_state(self, slot_index: int) -> bool:
        """Set the sync state of the given slot based on available AMS and tag data.
        The data being compared are the filament color and type code.
        If they do not match, the slot is marked as syncing.
        Additionally, if there is a tag but no AMS data or an empty AMS slot, the slot is marked as syncing.
        Returns True when the slot went from syncing to synced, False otherwise"""
        slot: Slot = self._slots[slot_index]
        tag: Tag|None = slot.tag
        ams_data: AMSSlot|None = slot.ams_data

        if ams_data is None and tag is not None:
            # Tag present but no AMS data
            logger.debug(f"Slot {slot_index} has no AMS data, syncing")
            slot.is_syncing = True
            return False
        elif tag is None:
            # No tag present
            logger.debug(f"Slot {slot_index} has no tag, not syncing")
            slot.is_syncing = False
            return False
        elif ams_data is None:
            # Has not AMS data
            logger.debug(f"Slot {slot_index} has no AMS data, not syncing")
            slot.is_syncing = False
            return False
        # Tag and AMS data present, check if they match
        elif not tag.is_valid:
            logger.debug(f"Slot {slot_index} has no valid tag, not syncing")
            # Tag present but not valid
            slot.is_syncing = False
            return False
        elif not ams_data.tray_loaded:
            # The printer does not keep the setting of an empty AMS slot
            logger.debug(f"Slot {slot_index} has an empty AMS slot, syncing")
            slot.is_syncing = True
            return False

        temp_tag_color: str = tag.color_code
        if len(temp_tag_color) != len(ams_data.filament_color):
            # Strip alpha channel if present
            temp_tag_color = temp_tag_color[0:len(ams_data.filament_color)]
        temp_tag_color = temp_tag_color.lower()
        temp_ams_color = ams_data.filament_color.lower()

        if temp_tag_color != temp_ams_color:
            logger.debug(f"Slot {slot_index} has mismatch in colors {temp_tag_color} vs {temp_ams_color}")
            slot.is_syncing = True
            return False
        elif tag.type_code != ams_data.filament_type_code:
            logger.debug(f"Slot {slot_index} has mismatch in type code {tag.type_code} vs {ams_data.filament_type_code}")
            slot.is_syncing = True
            return False
        logger.debug(f"Slot {slot_index} is in sync")
        old_state = slot.is_syncing
        slot.is_syncing = False
        return old_state != slot.is_syncing

    def __repr__(self) -> str:
        s = ""
        esp_last_seen = f", last seen {int(time.time() - self._esp32_last_seen)}s ago" if self._esp32_last_seen != 0 else ""
        s += f"Printer: {self._printer_name} ({'online' if self._printer_is_connected else 'offline'}, printing:{self._status})\n"
        s += f"Tag reader online: {'yes' if self._esp32_connected else 'no'}{esp_last_seen}\n"
        s += f"Last update: {self._last_update}\n"
        for slot in self._slots:
            s += f"{slot}\n"
        return s

"""
A slot in a filament shelf
"""

import logging
import time

from datatypes.amsslot import AMSSlot
from datatypes.tag import Tag

logger = logging.getLogger(__name__)

# The states of a slot's tag reader, as the shelf reports them, see esp32-tags/main/reader.h
READER_OK = "ok"
READER_FAILING = "failing"
READER_DISABLED = "disabled"
READER_ABSENT = "absent"
READER_STATES = (READER_OK, READER_FAILING, READER_DISABLED, READER_ABSENT)


class Slot:
    """A single slot in the filament shelf."""
    # Slot index (0..3)
    #_slot_index: int
    # Slot is currently syncing with printer (TODO: Remove? This info is found in the Tag)
    #_is_syncing: bool
    # Tag present in this slot
    #_tag: Tag
    # Last synced AMS data
    #_ams_tray_loaded: bool = False
    #_ams_type_code: str|None = None
    #_ams_filament_name: str|None = None
    #_ams_color: str|None = None

    def __init__(self, slot_index: int):
        self._slot_index = slot_index  # Slot index (0..3)
        self._tag: Tag|None = None
        self._is_syncing: bool = False
        self._ams_data: AMSSlot|None = None
        # The filament would run out in the last print job
        self._runout_warning: bool = False

    def __repr__(self) -> str:
        r = ""
        r += f"Slot {self._slot_index}: syncing:{self._is_syncing}\n"
        r += f"  Tag data:{str(self._tag)}\n"
        r += f"  AMS data:{str(self._ams_data)}"
        return r

    def set_tag(self, tag: Tag):
        """Set the tag in this slot."""
        if self._tag is None or self._tag.uid != tag.uid:
            # Another spool, the runout warning was for the previous one
            self._runout_warning = False
        self._tag = tag
        self._is_syncing = True
        logger.info(f"Slot {self._slot_index} set tag: {tag}")

    def clear_tag(self):
        """Clear the tag in this slot."""
        self._tag = None
        self._is_syncing = False
        self._runout_warning = False
        logger.info(f"Slot {self._slot_index} clear tag")

    @property
    def reader_state(self) -> str:
        """The state of the slot's tag reader, one of READER_STATES"""
        # Not in shelves pickled before the reader state was added
        return getattr(self, "_reader_state", READER_OK)

    @property
    def reader_state_since(self) -> float:
        """When the tag reader got its state (time.time()), 0 if not known"""
        return getattr(self, "_reader_state_since", 0.0)

    def set_reader_state(self, state: str) -> bool:
        """Set the state of the slot's tag reader. True if it changed."""
        if state == self.reader_state:
            return False
        self._reader_state = state
        self._reader_state_since = time.time()
        return True

    @property
    def runout_warning(self) -> bool:
        """If the filament in this slot would run out in the last print job"""
        return getattr(self, "_runout_warning", False)

    @runout_warning.setter
    def runout_warning(self, runout_warning: bool):
        self._runout_warning = runout_warning

    @property
    def tag(self) -> Tag|None:
        """Get the tag in this slot."""
        return self._tag

    @property
    def is_syncing(self) -> bool:
        return self._is_syncing

    @is_syncing.setter
    def is_syncing(self, is_syncing: bool):
        self._is_syncing = is_syncing

    @property
    def ams_data(self) -> AMSSlot|None:
        return self._ams_data

    @ams_data.setter
    def ams_data(self, ams_data: AMSSlot|None):
        self._ams_data = ams_data

    #def update_tag(self, tag: Tag):
    #    self._tag.copy(tag)
    #    logger.info(f"Slot {self._slot_index} updated, {tag}")

    def tag_present(self) -> bool:
        return self._tag is not None # and self._tag.is_valid

    def tag_valid(self) -> bool:
        return self._tag is not None and self._tag.is_valid

    #def is_synced(self) -> bool:
    #    return self._tag.is_synced

    def get_color_code(self) -> str:
        if self._tag is not None:
            return self._tag.color_code
        return ""

    def get_color_name(self) -> str:
        if self._tag is not None:
            return self._tag.color_name
        return ""

    def get_filament_description(self) -> str:
        if self._tag is not None:
            return self._tag.filament_description
        return ""

    #def get_tag_data(self) -> str|None:
    #    return self._tag.data

    #def get_tag(self) -> Tag:
    #    return self._tag

    def ams_update(self, ams_data: AMSSlot):
        """Callback use when receiving printer updates for this slot"""
        logger.debug(f"Slot {self._slot_index} AMS: {ams_data}")
        self._ams_data = ams_data
        self._is_syncing = True
        # TODO: Check sync state

    #@property
    #def ams_filament_name(self) -> str|None:
    #    return self._ams_filament_name

    #@property
    #def ams_color(self) -> str|None:
    #    return self._ams_color


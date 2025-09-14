"""
A slot in a filament shelf
"""

import logging

from tag import Tag, TagState

logger = logging.getLogger(__name__)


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



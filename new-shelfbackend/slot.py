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
    # Last synced AMS data
    _ams_tray_loaded: bool = False
    _ams_type_code: str|None = None
    _ams_filament_name: str|None = None
    _ams_color: str|None = None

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



    def ams_update(self, tray_loaded: bool, type_code: str|None = None, filament_name: str|None = None, color: str|None = None):
        # Callback use when receiving printer updates for this slot
        self._ams_tray_loaded = tray_loaded
        self._ams_type_code = type_code
        self._ams_filament_name = filament_name
        self._ams_color = color

    @property
    def ams_filament_name(self) -> str|None:
        return self._ams_filament_name

    @property
    def ams_color(self) -> str|None:
        return self._ams_color


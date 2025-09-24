"""
The backend part of the shelf that keeps the state of the shelf and the printer.
"""
import multiprocessing
from multiprocessing.synchronize import Lock as LockBase
from multiprocessing.managers import BaseManager
import time
import random
import logging
from typing import Dict, Any, Type

logger = logging.getLogger(__name__)

from slot import Slot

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

    def ams_update(self, tray_id: int, tray_loaded: bool, type_code: str, filament_name: str, color: str):
        self._slots[tray_id].ams_update(tray_loaded, type_code, filament_name, color)
        self.refresh()


    @property
    def printer_name(self) -> str:
        return self._printer_name

    def refresh(self):
        self._last_update = time.time()
        logger.info(f"⚪⚪⚪⚪⚪⚪ Refreshing shelf: {self._last_update}")

    def __repr__(self) -> str:
        s = f"Last update: {self._last_update}\n"
        for slot in self._slots:
            s += f"{slot}\n"
        return s

class Shelf:
    def __init__(self, slot_index: int):
        self._slot_index = slot_index
        self._is_syncing = False

    def __repr__(self) -> str:
        return f"Slot {self._slot_index}"


BackendDataType = Dict[int, FilamentShelf]

class ShelfBackend:
    backend_data: BackendDataType

    def __init__(self, num_slots: int, manager: BaseManager) -> None:
        self.backend_data: BackendDataType = manager.dict()
        self.backend_data[0] = FilamentShelf(num_slots)
        self.backend_data[1] = 0
        self.lock: LockBase = manager.Lock()

    def ams_update(self, tray_id: int, tray_loaded: bool, type_code: str, filament_name: str, color: str):
        with self.lock:
            logger.info(f"AMS update: {tray_id}, {tray_loaded}, {type_code}, {filament_name}, {color}")
            self.backend_data[0].ams_update(tray_id, tray_loaded, type_code, filament_name, color)
            self.backend_data[1] += 1

    #def update_data(self, worker_id: int) -> None:
    #    """Update the shared data for a specific worker."""
    #    with self.lock:
    #        self.backend_data[worker_id] += 1

    def get_shelf(self) -> FilamentShelf:
        with self.lock:
            return self.backend_data[0]

    def get_last_ams_update(self) -> float:
        with self.lock:
            return self.backend_data[0].last_update

    def get_data(self) -> int:
        """Retrieve the shared data for a specific worker."""
        with self.lock:
            return self.backend_data[1]

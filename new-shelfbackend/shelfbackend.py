"""
The backend part of the shelf that keeps the state of the shelf and the printer.
"""
import multiprocessing
import time
import random
import logging
from typing import Dict, Any, Type

logger = logging.getLogger(__name__)

from slot import Slot

SharedDataType = Dict[str, Any]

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

    @property
    def printer_name(self) -> str:
        return self._printer_name

    def refresh(self):
        logger.info("Refreshing shelf")
        self._last_update = time.time()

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


class ShelfBackend:
    shared_data: SharedDataType

    def __init__(self, manager: multiprocessing.Manager) -> None:
        self.shared_data = manager.dict()
        self.lock: multiprocessing.Lock = manager.Lock()

    def initialize_data(self, num_workers: int) -> None:
        """Initialize shared data for each worker."""
        for i in range(num_workers):
            self.shared_data[i] = 0

    def update_data(self, worker_id: int) -> None:
        """Update the shared data for a specific worker."""
        with self.lock:
            self.shared_data[worker_id] += 1

    def get_data(self, worker_id: int) -> int:
        """Retrieve the shared data for a specific worker."""
        with self.lock:
            return self.shared_data[worker_id]

"""Keeps the AMS slots of the printer in sync with the tags in the shelf.

A tag is sent to the printer (the printer app sets the AMS slot) when it is read, but that may
not stick: the printer may be offline, the printer app may not be connected to the backend,
the AMS slot may be empty (the printer then drops the setting) or the AMS may overwrite the
setting when a spool is loaded. So the backend calls PrinterSync.check() every few seconds and
sends the tag again until the AMS slot matches it.

The LED of the slot tells how it goes:
  ams_updating  waiting for the printer to come online, for a spool in the AMS slot, or for the
                printer to take the setting
  ams_synced    the AMS slot matches the tag
  ams_error     the printer did not take the setting after ERROR_AFTER attempts (attempts go on,
                less often, in case it was the printer being busy)
"""

import logging
from dataclasses import dataclass

from datatypes.shelf import FilamentShelf

logger = logging.getLogger(__name__)

# Seconds to wait for the AMS to report the new setting before sending the tag again
RESEND_INTERVAL = 15.0
# Attempts before the LED shows an error
ERROR_AFTER = 3
# Seconds between attempts after that
SLOW_RESEND_INTERVAL = 60.0

LED_UPDATING = "ams_updating"
LED_SYNCED = "ams_synced"
LED_ERROR = "ams_error"
# Set by the backend only for a slot whose tag was removed, the tag reader turns it off itself
LED_OFF = "off"


@dataclass
class _SlotState:
    # The tag data the attempts are for, a new tag starts over
    tag_data: str|None = None
    attempts: int = 0
    last_sent: float = 0.0
    tray_loaded: bool = False

    def restart(self):
        """Send at once and count attempts from zero"""
        self.attempts = 0
        self.last_sent = 0.0


class PrinterSync:
    """Decides when to send the tag of a slot to the printer, and the LED of each slot"""

    def __init__(self, slot_count: int):
        self._slots: list[_SlotState] = [_SlotState() for _ in range(slot_count)]

    def restart(self, slot_index: int|None = None):
        """Send the tag of a slot (or of all slots) at the next check, eg. when the printer
        has come online"""
        for i, state in enumerate(self._slots):
            if slot_index is None or i == slot_index:
                state.restart()

    def attempts(self, slot_index: int) -> int:
        return self._slots[slot_index].attempts

    def check(self, shelf: FilamentShelf, now: float) -> tuple[list[int], dict[int, str]]:
        """Returns the slots whose tag should be sent to the printer now, and the LED state
        each slot with a tag should have. Slots without a written tag get no LED state, the
        tag reader sets their LED itself."""
        to_send: list[int] = []
        leds: dict[int, str] = {}
        for i, state in enumerate(self._slots):
            slot = shelf.slot(i)
            tag = slot.tag
            if tag is None or not tag.is_valid:
                state.tag_data = None
                state.restart()
                continue
            if tag.data != state.tag_data:
                state.tag_data = tag.data
                state.restart()

            ams = slot.ams_data
            if not shelf.printer_is_connected or ams is None:
                # Nothing to do until the printer is online and has reported the AMS
                leds[i] = LED_UPDATING
                continue
            if ams.tray_loaded and not state.tray_loaded:
                # A spool was loaded, the AMS may have reset the slot. Also the first report.
                state.restart()
            state.tray_loaded = ams.tray_loaded

            if not slot.is_syncing:
                if state.attempts > 0:
                    logger.info(f"Slot {i} is in sync with the AMS after {state.attempts} attempt(s)")
                # If it goes out of sync later (eg. changed in Bambu Studio), send at once
                state.restart()
                leds[i] = LED_SYNCED
                continue
            if not ams.tray_loaded:
                # The printer does not keep the setting of an empty AMS slot, wait for a spool
                leds[i] = LED_UPDATING
                continue

            interval = RESEND_INTERVAL if state.attempts < ERROR_AFTER else SLOW_RESEND_INTERVAL
            if now - state.last_sent >= interval:
                state.attempts += 1
                state.last_sent = now
                to_send.append(i)
            # The last of the first ERROR_AFTER attempts has had its time, or the slow ones have begun
            failed = state.attempts > ERROR_AFTER or (state.attempts == ERROR_AFTER and now - state.last_sent >= RESEND_INTERVAL)
            leds[i] = LED_ERROR if failed else LED_UPDATING
        return to_send, leds

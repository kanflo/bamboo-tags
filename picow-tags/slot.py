#from typing import Union
from machine import Pin
from mfrc522 import MFRC522, SPIBus
from tag import FilamentTag

def enum(**enums: int):
    return type("Enum", (), enums)

LEDState = enum(OFF=1, ON=2, FLASH_SLOW=3, FLASH_FAST=4, FLASH_ALTERNATE=5, CRITICAL_ERROR=6)

class Slot:
    def __init__(self, slot_index: int, bus: SPIBus, rst: int, cs: int, green_led: int|None = None, red_led: int|None = None):
        self.slot_index = slot_index
        self.tag_data: str|None = None
        self.tag = FilamentTag(bus, rst, cs, slot_index)
        if self.tag.sw_version() == 0:
            print(f"[slt{self.slot_index} Error initializing tag reader in slot {self.slot_index}")
            self.green_led_state = LEDState.CRITICAL_ERROR
            self.red_led_state = LEDState.CRITICAL_ERROR
        else:
            self.green_led_state = LEDState.OFF
            self.red_led_state = LEDState.OFF
        self.previous_uuid: str|None = None
        self.current_uuid: str|None = None
        print(f"[slt{self.slot_index} Slot {self.slot_index}, rst:{rst} cs:{cs}")
        self.green_led = Pin(green_led, Pin.OPEN_DRAIN)
        self.green_led.high()
        if red_led:
            self.red_led = Pin(red_led, Pin.OPEN_DRAIN)
            self.red_led.high()
        else:
            self.red_led = None

    def readTag(self): # -> Union[int, str|None, str|None]:
        """Read tag and if found return uuid and tag data or uuid and None if tag is unwritten

        Returns:
            Union[int, str|None, str|None]: _description_
        """
        #if self.previous_uuid != self.current_uuid:
        #    print(f"[slot] N {self.slot_index} {self.current_uuid} -> {self.previous_uuid}")
        self.previous_uuid = self.current_uuid
        # Sometimes reads fail so we make a few attempts before determining
        # the tag was removed from the reader.
        (tag_status, uuid, tag_data) = self.tag.readTag(1 if self.current_uuid is None else 3)
#        if tag_status != self.tag.OK:
#            if uuid is None and self.previous_uuid is not None:
#                self.setGreenState(LEDState.OFF)
#                self.setRedState(LEDState.FLASH_SLOW)
#            else:
#                if tag_data is None:
#                    # Unformatted tag
#                    self.setGreenState(LEDState.FLASH_FAST)  # FLASH_ALTERNATE
#                    self.setRedState(LEDState.FLASH_FAST)  # FLASH_ALTERNATE
#                else:
#                    # Formatted tag
#                    self.setGreenState(LEDState.FLASH_SLOW)
#                    self.setRedState(LEDState.OFF)
        #if uuid != self.current_uuid:
        #    print(f"[slot] O {self.slot_index} {uuid} -> {self.current_uuid}")
        self.current_uuid = uuid
        self.tag_data = tag_data
        return (tag_status, uuid, tag_data)

    def isNewTag(self) -> bool:
        """Return True if the current read tag is a different one than the previous read

        Returns:
            bool: True if we just read a new tag
        """
        return self.previous_uuid != self.current_uuid

    def writeTag(self, tag: str) -> int:
        return self.tag.writeTag(tag)

    def flushTag(self):
        self.previous_uuid = None
        self.current_uuid = None
        self.tag_data = None
        self.tag.flush()
        print(f"[slt{self.slot_index}] Flushed {self.previous_uuid}")

    def setGreenLed(self, on: bool) -> None:
        if self.green_led is not None:
            self.green_led.value(0 if on else 1)

    def setGreenState(self, state: LEDState) -> None:
        print(f"[slt{self.slot_index}] Green LED state = {state}")
        self.green_led_state = state

    def getGreenState(self) -> LEDState:
        return self.green_led_state

    def setRedLed(self, on: bool) -> None:
        if self.red_led is not None:
            self.red_led.value(0 if on else 1)

    def setRedState(self, state: LEDState) -> None:
        self.red_led_state = state

    def getRedState(self) -> LEDState:
        return self.red_led_state

    def getErrorCounter(self) -> int:
        return self.tag.getErrorCounter()

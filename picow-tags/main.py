# Install
# - micropython-url_encode
# - urequests
# - micropython-typing

# Replace the following with your WIFI Credentials
SSID: str = "<wifi ssid>"
SSID_PASSWORD: str = "<wifi password>"
FILAMENT_SERVER: str = "192.0.2.138:31313"

# TODO: Current HW implementation causes LEDs to starve the readers :D
NO_LEDS: bool = True
DEBUGGABLE_LED_TASK: bool = True

# cs1   GP13 (pin 17)   yellow
# sck   GP18 (pin 24)   white
# mosi  GP19 (pin 25)   grey
# miso  GP16 (pin 21)   purple
# irq   GP5  (pin  7)   green (can be skipped)
# GND        (pin  3)   black
# rst   GP15 (pin 20)   orange
# 3V3        (pin 36)   red

"""
Server is on port 31313:

curl -v "http://192.0.2.146:31313/led/green/1/on"

curl -v "http://192.0.2.146:31313/writetag/1/FLMNT%2Fv1%2FKalle%20Kula%2F0001%2FPolyterra%2FGFL99%2FCrimson%20Red%2Fff0000ff%2F220%2F50%2FEND%2F"

curl -v "http://192.0.2.146:31313/writetag/1/FLMNT%2Fv1%2FKalle%20Kula%2F0001%2FPolyterra%2FGFL99%2FForest%20Green%2F00ff00ff%2F220%2F50%2FEND%2F"
"""

import utime
import math
import urequests as requests
import network
import uasyncio as asyncio
import socket
import time
import random
import sys
from machine import Pin
import _thread
from Url_encode import url_encode

from mfrc522 import SPIBus
from tag import FilamentTag
from slot import Slot, LEDState

url = url_encode()


slots: list[Slot] = []

# You shouldn't have to change these
sck_pin: int = 18
miso_pin: int = 16
mosi_pin: int = 19
rst_pin: int = 15

cs1_pin: int = 13
led_green1: int = 9

cs2_pin: int = 12
led_green2: int = 8

cs3_pin: int = 11
led_green3: int = 7

cs4_pin: int = 10
led_green4: int = 6


REST_SERVER_PORT: int = 31313

supported_tag_versions: list[str] = ["v1"]


# TODO: Currently not used
html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Raspberry Pi Pico Web Server</title>
  <style>
    html {
      font-family: Arial;
      display: inline-block;
      margin: 0px auto;
      text-align: center;
    }
    h1 {
      font-family: Arial;
      color: #2551cc;
    }
    .button1,
    .button2 {
      border: none;
      color: white;
      padding: 15px 32px;
      text-align: center;
      text-decoration: none;
      display: inline-block;
      font-size: 16px;
      margin: 4px 2px;
      cursor: pointer;
      border-radius: 10px;
    }
    .button1 {
      background: #339966;
    }
    .button2 {
      background: #993300;
    }
  </style>
</head>
<body>
  <h1>Bamboo Tags</h1>
  <p>%s</p>
  <p>
    <a href="/led/on"><button class="button1">LED On</button></a>
  </p>
  <p>
    <a href="/led/off"><button class="button2">LED Off</button></a>
  </p>
</body>
</html>
"""





class RestServer:
    """A REST server running on port 31313"""
    def __init__(self, slots: list[Slot]):
        self._slots = slots
        self._lock = asyncio.Lock()

    def handle_default_request(self) -> tuple[int, str, str]:
        body: str = "<h1>Status</h1>\n"
#        body += "<b>Green LEDs</b><br>\n"
        for slot in slots:
            body += f"{slot.slot_index} : {slot.current_uuid}  {slot.tag_data}  errors:{slot.getErrorCounter()}, {slot.getGreenState()} {slot.getRedState()}"
#            state = green_states[0]
#            if state == LEDState.ON:
#                body += "on"
#            elif state == LEDState.OFF:
#                body += "off"
#            elif state == LEDState.BLINK_SLOW:
#                body += "blink slow"
#            elif state == LEDState.BLINK_FAST:
#                body += "blink fast"
            body += "<br>\n"

        return (200, "OK", body)

    def handle_led_request(self, resources: list[str]) -> tuple[int, str]:
        # GET /led/<color>/<slot index>/<state>
        if len(resources) != 3:
            return (404, "Incomplete request")
        else:
            color: str = resources[0]
            index: int = int(resources[1]) - 1
            state_str: str = resources[2]
            state : LEDState|None = None
            if index < 0:
                return (404, "Slot index starts at 1")
            if state_str == "on":
                state = LEDState.ON
            elif state_str == "off":
                state = LEDState.OFF
            elif state_str == "blinkslow":
                state = LEDState.FLASH_SLOW
            elif state_str == "blinkfast":
                state = LEDState.FLASH_FAST
            if state is None:
                return (404, "Illegal LED state")
            elif index < 0 or index >= len(slots):
                return (404, "Illegal LED index")
            else:
                if color == "green":
                    slots[index].setGreenState(state)
                elif color == "red":
                    slots[index].setRedState(state)
                else:
                    return (404, "Illegal LED color")
            return (200, "OK")

    def handle_write_tag_request(self, resources: list[str]) -> tuple[int, str]:
        # GET /writetag/<slot index>/<data>
        index: int = int(resources[0]) - 1
        if index < 0:
            return (404, "Slot index starts at 1")
        if index >= len(slots):
            return (404, f"Illegal slot index {index}")
        data: bytes = resources[1]
        data: str = unquote(data).decode("utf-8")
        parts: list[str] = data.split("/")
        if len(parts) != 9:
            return (403, f"Bad tag format {data}")
        if parts[0] not in supported_tag_versions:
            return (403, f"Unsupported tag version {parts[0]}")
        res = slots[index].writeTag(data)
        print(f"[srv ] Write tag, slot {index} data '{data}' res {res}")
        if res == FilamentTag.OK:
            slots[index].flushTag()
            return (200, "OK")
        else:
            return (503, "Tag write failed")

    def parse_request(self, request_line: bytes) -> tuple[int|None, str|None, list[str]|None]:
        """Parse the incoming request

        Args:
            request_line (bytes): Request from the client

        Returns:
            tuple[
                int|None : HTTP response code, None if legal request
                str|None : HTTP response, None if legal request
                list[str]|None : Request (None if illegal request)
            ]
        """
        request = request_line.decode("utf-8").rstrip()
        request_parts: list[str] = request.split(" ")
        print(f"[req ] Request : '{request_parts}'")
        if len(request_parts) < 3:
            return (400, "Illegal request", None)
        elif request_parts[0] != "GET":
            return (400, f"Method {request_parts[0]} not supported", None)
        else:  # Seems legit
            if request_parts[1][0] == "/":
                request_parts[1] = request_parts[1][1:]
            resources: list[str] = request_parts[1].split("/")
            return (None, None, resources)


    async def handle_client(self, reader, writer):
        print("[req ] Client connected")  # Print message when client is connected
        request_line = await reader.readline()  # Read the HTTP request line
        # Skip HTTP request headers
        while await reader.readline() != b"\r\n":
            pass

        try:
            body: str = ""
            (code, response, resources) = self.parse_request(request_line)
            if code is None and response is None and resources is not None:
                if resources[0] == "":  # GET /
                    code, response, body = self.handle_default_request()
                elif resources[0] == "led":
                    code, response = self.handle_led_request(resources[1:])
                elif resources[0] == "tags":  # GET /tags/<slot index>
                    code = "404"
                    response = "Not implemented"
                elif resources[0] == "writetag":
                    code, response = self.handle_write_tag_request(resources[1:])
                else:
                    code = 404
                    response = f"{resources[0]} not found"
        except Exception as e:
            sys.print_exception(e)
            code = 503
            response = f"Server error: {e}"

        if code == 200:
            print(f"[req ] <<OK, {code}, {response}>>")
        else:
            print(f"[req ] <<NOK, {code}, {response}>>")
        writer.write(f"HTTP/1.0 {code} {response}\r\nContent-type: text/html\r\n\r\n")
        if len(body) > 0:
            writer.write(body)

        await writer.drain()     # Drain the writer buffer
        await writer.wait_closed()  # Wait until writer is closed
        print("[req ] Client disconnected")  # Print message when client is disconnected


# https://forum.micropython.org/viewtopic.php?t=3076
_hextobyte_cache: dict = None
def unquote(string):
    """unquote("abc%20def") -> b"abc def"."""
    global _hextobyte_cache

    # Note: strings are encoded as UTF-8. This is only an issue if it contains
    # unescaped non-ASCII characters, which URIs should not.
    if not string:
        return b""

    if isinstance(string, str):
        string = string.encode("utf-8")

    bits = string.split(b"%")
    if len(bits) == 1:
        return string

    res = [bits[0]]
    append = res.append

    # Build cache for hex to char mapping on-the-fly only for codes
    # that are actually used
    if _hextobyte_cache is None:
        _hextobyte_cache = {}

    for item in bits[1:]:
        try:
            code = item[:2]
            char = _hextobyte_cache.get(code)
            if char is None:
                char = _hextobyte_cache[code] = bytes([int(code, 16)])
            append(char)
            append(item[2:])
        except KeyError:
            append(b"%")
            append(item)

    return b"".join(res)

# TODO: https://randomnerdtutorials.com/raspberry-pi-pico-w-asynchronous-web-server-micropython/
def wifi_connect():
    counter: int = 0
    sta_if = network.WLAN(network.STA_IF)
    if not sta_if.isconnected():
        sta_if.active(True)
        sta_if.connect(SSID, SSID_PASSWORD)
        slots[counter % len(slots)].setGreenLed(True)
        while not sta_if.isconnected():
            print(f"[wifi] Attemp {counter} to connect to {SSID}...")
            slots[counter % len(slots)].setGreenLed(True)
            utime.sleep(0.25)
            slots[counter % len(slots)].setGreenLed(False)
            counter += 1
    print(f"[wifi] Connected, network config: {sta_if.ifconfig()}")

# TODO: Use second core: https://github.com/raspberrypi/pico-micropython-examples/blob/master/multicore/multicore.py
def led_thread():
    print("[led ] LED thread running")
    while True:
        for slot in slots:
            state: LEDState = slot.getGreenState()
            slot.setGreenLed(state == LEDState.ON or state == LEDState.FLASH_SLOW or state == LEDState.FLASH_FAST)
            state = slot.getRedState()
            slot.setRedLed(state == LEDState.ON or state == LEDState.FLASH_SLOW or state == LEDState.FLASH_FAST)
        time.sleep(0.25)

        for slot in slots:
            state: LEDState = slot.getGreenState()
            slot.setGreenLed(state == LEDState.ON or state == LEDState.FLASH_SLOW)
            state = slot.getRedState()
            slot.setRedLed(state == LEDState.ON or state == LEDState.FLASH_SLOW)
        time.sleep(0.25)

        for slot in slots:
            state: LEDState = slot.getGreenState()
            slot.setGreenLed(state == LEDState.ON or state == LEDState.FLASH_FAST)
            state = slot.getRedState()
            slot.setRedLed(state == LEDState.ON or state == LEDState.FLASH_FAST)
        time.sleep(0.25)

        for slot in slots:
            state: LEDState = slot.getGreenState()
            slot.setGreenLed(state == LEDState.ON)
            state = slot.getRedState()
            slot.setRedLed(state == LEDState.ON)
        time.sleep(0.25)



async def led_task():
    print("[led ] LED task running")
    while True:
        for slot in slots:
            state: LEDState = slot.getGreenState()
            slot.setGreenLed(state == LEDState.ON or state == LEDState.FLASH_SLOW or state == LEDState.FLASH_FAST)
            state = slot.getRedState()
            slot.setRedLed(state == LEDState.ON or state == LEDState.FLASH_SLOW or state == LEDState.FLASH_FAST)
        await asyncio.sleep(0.25)

        for slot in slots:
            state: LEDState = slot.getGreenState()
            slot.setGreenLed(state == LEDState.ON or state == LEDState.FLASH_SLOW)
            state = slot.getRedState()
            slot.setRedLed(state == LEDState.ON or state == LEDState.FLASH_SLOW)
        await asyncio.sleep(0.25)

        for slot in slots:
            state: LEDState = slot.getGreenState()
            slot.setGreenLed(state == LEDState.ON or state == LEDState.FLASH_FAST)
            state = slot.getRedState()
            slot.setRedLed(state == LEDState.ON or state == LEDState.FLASH_FAST)
        await asyncio.sleep(0.25)

        for slot in slots:
            state: LEDState = slot.getGreenState()
            slot.setGreenLed(state == LEDState.ON)
            state = slot.getRedState()
            slot.setRedLed(state == LEDState.ON)
        await asyncio.sleep(0.25)


def set_ams_slot(slot, uuid: str, tag_data: list[str]):
    try:
        ams_url: str = f"http://{FILAMENT_SERVER}/ams/slot/{slot.slot_index}?tag_id={url.encode(uuid)}&tag_data={url.encode("@".join(tag_data))}"
        print(f"[nfc ] {ams_url}")
        data = requests.get(ams_url)
        if data.status_code == 200:
            print("[nfc ] AMS set OK")
        else:
            print(f"[nfc ] AMS set caused {data.status_code}")
            slot.setRedLed(LEDState.FLASH_SLOW)
    except OSError as e:
        print(f"[nfc ] AMS request caused exception: {e}")


async def nfc_reader_task(reader):
    print("")
    print("[nfc ] Reader task ready")
    print("")

    while True:
        for slot in slots:
            #slot.setGreenLed(True)
            (tag_status, uuid, tag_data) = slot.readTag()
            if tag_status == slot.tag.TAG_ERROR:
                print(f"[nfc ] Read {slot.slot_index} : Tag read error")
            elif tag_status == slot.tag.NONE:
                #print(f"[nfc ] Read {slot.slot_index} : No tag found")
                pass
            elif tag_status == slot.tag.OLD:
                #print(f"[nfc ] Read {slot.slot_index} : Same old tag found")
                pass
            elif tag_status == slot.tag.NEW:
                print(f"[nfc ] slot{slot.slot_index} : New tag {uuid} {tag_data}")
                slot.setGreenState(LEDState.FLASH_SLOW)
                slot.setRedState(LEDState.OFF)
                set_ams_slot(slot, uuid, tag_data)
            elif tag_status == slot.tag.UNFORMATTED:
                print(f"[nfc ] slot{slot.slot_index} : New unformatted tag {uuid}")
                slot.setGreenState(LEDState.FLASH_FAST)
                slot.setRedState(LEDState.OFF)
            elif tag_status == slot.tag.REMOVED:
                print(f"[nfc ] slot{slot.slot_index} : Removed tag")
                slot.setGreenState(LEDState.OFF)
                slot.setRedState(LEDState.OFF)
            else:
                print(f"[nfc ] slot{slot.slot_index} : Unknown read status {tag_status}")
#            if uuid is not None:
#                if slot.isNewTag():
#                    if tag_data is None:
#                        print(f"[nfc ] {slot.slot_index} : New unformatted tag {uuid}")
#                    else:
#                        print(f"[nfc ] {slot.slot_index} : New tag {uuid} {tag_data}")
                        #try:
                        #    data = requests.get(f"http://{FILAMENT_SERVER}/ams/slot/0?tag_id={url.encode(uuid)}&tag_data={url.encode('/'.join(tag_data))}")
                        #    if data.status_code == 200:
                        #        print("[nfc ] OK")
                        #    else:
                        #        print(f"[nfc ] AMS set caused {data.status_code}")
                        #        # TODO: LED indication
                        #except OSError as e:
                        #    print(f"[nfc ] Request caused exception: {e}")
                #slot.setGreenLed(False)
        await asyncio.sleep(0.050)


async def main():
    spi: SPIBus = SPIBus(sck_pin, mosi_pin, miso_pin)
    slots.append(Slot(1, spi, rst_pin, cs1_pin, led_green1))
    slots.append(Slot(2, spi, rst_pin, cs2_pin, led_green2))
    slots.append(Slot(3, spi, rst_pin, cs3_pin, led_green3))
    slots.append(Slot(4, spi, rst_pin, cs4_pin, led_green4))

    wifi_connect()

    ctx = RestServer(slots)

    if not NO_LEDS:
        if DEBUGGABLE_LED_TASK:
            asyncio.create_task(led_task())
        else:
            # Not possible to halt the board if starting a thread.
            new_thread = _thread.start_new_thread(led_thread, ())

    asyncio.create_task(nfc_reader_task(slots))
    asyncio.create_task(asyncio.start_server(ctx.handle_client, "0.0.0.0", REST_SERVER_PORT))

    while True:  # Loop to continuously check Wi-Fi connection
        #if not wlan.isconnected():  # If not connected to Wi-Fi
        #    wlan.disconnect()       # Disconnect from current Wi-Fi network
        #    connect_to_network()    # Reconnect to Wi-Fi network
        await asyncio.sleep(0.1)   # Sleep for 0.1 seconds


if __name__ == "__main__":
    try:
        asyncio.run(main())  # Run the main asynchronous function
    finally:
        asyncio.new_event_loop() # Create a new event loop
    print("[main] Exited")

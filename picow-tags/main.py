# Install
# - micropython-url_encode
# - urequests

# cs    GP15 (pin 20)   yellow
# sck   GP18 (pin 24)   white
# mosi  GP19 (pin 25)   grey
# miso  GP16 (pin 21)   purple
# irq   GP5  (pin  7)   green (can be skipped)
# GND        (pin  3)   black
# rst   GP14 (pin 19)   orange
# 3V3        (pin 36)   red

"""
Server is on port 31313:

curl -v "http://192.0.2.146:31313/led/green/1/on"

curl -v "http://192.0.2.146:31313/writetag/1/FLMNT%2Fv1%2FKalle%20Kula%2F0001%2FPolyterra%2FPLA%2FCrimson%20Red%2Fff0000ff%2F220%2F50%2FEND%2F"

curl -v "http://192.0.2.146:31313/writetag/1/FLMNT%2Fv1%2FKalle%20Kula%2F0001%2FPolyterra%2FPLA%2FForest%20Green%2F00ff00ff%2F220%2F50%2FEND%2F"
"""

from mfrc522 import MFRC522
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


url = url_encode()


def enum(**enums: int):
    return type('Enum', (), enums)

LEDState = enum(OFF=1, ON=2, FLASH_SLOW=3, FLASH_FAST=4)


# Replace the following with your WIFI Credentials
SSID = "<wifi ssid>"
SSID_PASSWORD = "<wifi password>"
MQTT_BROKER = "192.0.2.100"
FILAMENT_SERVER = "192.0.2.138:31313"

# Number of slots we are monitoring (equals to number of readers)
slot_count: int = 1

# SPI chip selects for all slots. Must match `slot_count`
reader_chip_selects: list[int] = [15]

# Green and red LEDS for all slots. Must match `slot_count`
green_leds: list[Pin] = [Pin("LED", Pin.OUT, value=0)]
red_leds: list[Pin] = [Pin("LED", Pin.OUT, value=0)]
green_states = [LEDState.OFF for x in range(len(green_leds))]
red_states = [LEDState.OFF for x in range(len(red_leds))]

filament_status: list[str|None] = [None for _ in range(slot_count)]

# You shouldn't have to change these
sck_pin: int = 18
miso_pin: int = 16
mosi_pin: int = 19
rst_pin: int = 14


# Currently not used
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
  <h1>Raspberry Pi Pico Web Server</h1>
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


class FilamentTag(MFRC522):
    tag_sector_start = 1
    tag_block_start = 0
    def __init__(self, sck: int, mosi: int, miso: int, rst: int, cs : int|list[int], baudrate: int=1000000, spi_id: int=0):
        super().__init__(sck, mosi, miso, rst, cs, baudrate, spi_id)
        self.start_block: int = 4
        self.burst_size: int = 4
        self.block_size: int = 4
        self.block_count: int = 0x2c
        self.max_size: int = self.block_size * self.block_count


    # TODO: Add reader index
    def readTag(self) -> List[int, list[str]|None]:
        tag: str = ""
        err: int = 0
        for block in range(self.start_block, self.block_count - 1 - self.burst_size, self.burst_size):
            err, data = self.read(0, block)
            if err != MFRC522.OK:
                  return err, None
            temp = ""
            if data is not None:
                for x in data:
                    if x == 0:
                        break
                    temp += chr(x if x > 31 and x < 128 else ord('.'))
                #print(temp)
                tag += temp
        parts = tag.split("/")
        try:
            end_index: int = parts.index("END")
        except ValueError:
            return err, ""
        parts = parts[:end_index+1]
        print(parts)
        if parts[0] == "FLMNT" and parts[-1] == "END":
            return err, parts
        else:
            return err, ""

    # TODO: Add reader index
    def writeTag(self, tag: str) -> int:
        tag_data: bytes = tag.encode("utf-8")
        if tag_data[-1] != 0:
            tag_data += b"\x00"
        if len(tag_data) > self.max_size:
            return MFRC522.ERR
        print(f"Writing {tag}")
        for block in range(0, math.ceil(len(tag) / self.block_size)):
            chunk = tag_data[self.block_size * block: self.block_size * (block + 1)]
            chunk += b"." * (16 - len(chunk))
            #print(f"{block} {chunk}")
            err = self.write(0, self.start_block + block, chunk)
            if err != MFRC522.OK:
                return err
        return MFRC522.OK


class RestServer:
    def __init__(self, reader: FilamentTag):
        self._reader = reader
        self._lock = asyncio.Lock()

    def handle_default_request(self) -> tuple[int, str, str]:
        global filament_status1
        body: str = "<h1>Status</h1>\n"
        body += "<b>Green LEDs</b><br>\n"
        for i in range(slot_count):
            body += f"{i+1} : "
            state = green_states[0]
            if state == LEDState.ON:
                body += "on"
            elif state == LEDState.OFF:
                body += "off"
            elif state == LEDState.BLINK_SLOW:
                body += "blink slow"
            elif state == LEDState.BLINK_FAST:
                body += "blink fast"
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
            elif index < 0 or index >= slot_count:
                return (404, "Illegal LED index")
            else:
                if color == "green":
                    green_states[index] = state
                elif color == "red":
                    red_states[index] = state
                else:
                    return (404, "Illegal LED color")
            return (200, "OK")

    def handle_write_tag_request(self, resources: list[str]) -> tuple[int, str]:
        # GET /writetag/<slot index>/<data>
        index = int(resources[0]) - 1
        if index < 0:
            return (404, "Slot index starts at 1")
        data = resources[1]
        data = unquote(data).decode("utf'8")
        res = self._reader.writeTag(data)
        print(f"Write tag, slot {index} data '{data}' res {res}")
        if res == MFRC522.OK:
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
        print(f"Request : '{request_parts}'")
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
        global filament_status1

        print("Client connected")  # Print message when client is connected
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
            print(f"<<OK, {code}, {response}>>")
        else:
            print(f"<<NOK, {code}, {response}>>")
        writer.write(f"HTTP/1.0 {code} {response}\r\nContent-type: text/html\r\n\r\n")
        if len(body) > 0:
            writer.write(body)

        await writer.drain()     # Drain the writer buffer
        await writer.wait_closed()  # Wait until writer is closed
        print("Client disconnected")  # Print message when client is disconnected


# https://forum.micropython.org/viewtopic.php?t=3076
_hextobyte_cache = None
def unquote(string):
    """unquote('abc%20def') -> b'abc def'."""
    global _hextobyte_cache

    # Note: strings are encoded as UTF-8. This is only an issue if it contains
    # unescaped non-ASCII characters, which URIs should not.
    if not string:
        return b''

    if isinstance(string, str):
        string = string.encode('utf-8')

    bits = string.split(b'%')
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
            append(b'%')
            append(item)

    return b''.join(res)

# TODO: https://randomnerdtutorials.com/raspberry-pi-pico-w-asynchronous-web-server-micropython/
def wifi_connect():
    counter: int = 0
    sta_if = network.WLAN(network.STA_IF)
    if not sta_if.isconnected():
        sta_if.active(True)
        sta_if.connect(SSID, SSID_PASSWORD)
        while not sta_if.isconnected():
            print(f"Attemp {counter} to connect to {SSID}...")
            utime.sleep(1)
            counter += 1
    print('Connected! Network config:', sta_if.ifconfig())

def led_thread():
    while True:
        for i in range(slot_count):
            state = green_states[i]
            green_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_SLOW or state == LEDState.FLASH_FAST)
            #state = red_states[i]
            #red_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_SLOW or state == LEDState.FLASH_FAST)
        time.sleep(0.25)

        for i in range(slot_count):
            state = green_states[i]
            green_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_SLOW)
            #state = red_states[i]
            #red_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_SLOW)
        time.sleep(0.25)

        for i in range(slot_count):
            state = green_states[i]
            green_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_FAST)
            #state = red_states[i]
            #red_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_FAST)
        time.sleep(0.25)

        for i in range(slot_count):
            state = green_states[i]
            green_leds[i].value(state == LEDState.ON)
            #state = red_states[i]
            #red_leds[i].value(state == LEDState.ON)
        time.sleep(0.25)



async def led_task():
    while True:
        for i in range(slot_count):
            state = green_states[i]
            green_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_SLOW or state == LEDState.FLASH_FAST)
            #state = red_states[i]
            #red_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_SLOW or state == LEDState.FLASH_FAST)
        await asyncio.sleep(0.25)

        for i in range(slot_count):
            state = green_states[i]
            green_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_SLOW)
            #state = red_states[i]
            #red_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_SLOW)
        await asyncio.sleep(0.25)

        for i in range(slot_count):
            state = green_states[i]
            green_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_FAST)
            #state = red_states[i]
            #red_leds[i].value(state == LEDState.ON or state == LEDState.FLASH_FAST)
        await asyncio.sleep(0.25)

        for i in range(slot_count):
            state = green_states[i]
            green_leds[i].value(state == LEDState.ON)
            #state = red_states[i]
            #red_leds[i].value(state == LEDState.ON)
        await asyncio.sleep(0.25)

async def nfc_reader_task(reader):
    global filament_status1

    print("")
    print("Place card into reader")
    print("")
    no_card_counter = 0
    no_card_threshold = 3
    PreviousCard = [0]

    while True:
        reader.init()
        (stat, tag_type) = reader.request(0, reader.REQIDL)
        if stat == reader.OK:
            (stat, uid) = reader.SelectTagSN(0)
            if stat == reader.OK and uid != PreviousCard:
                PreviousCard = uid
                uid_str = hex(int.from_bytes(bytes(uid), 'little', False)).lower()
                print(f"Card detected {uid_str}")
                # TODO: Handle unformatted tags
                # TODO: Handle tag removal
                # TODO: Handle tag read "debounce" where a placed tag suddenly gets read again
                err, tag_data = reader.readTag()
                print(f"Read status: {err}")
                filament_status1 = f"{uid_str} {tag_data}"
                if tag_data is not None:
                    print(f"Found tag: {tag_data}")
                    try:
                        data = requests.get(f"http://{FILAMENT_SERVER}/ams/slot/0?tag_id={url.encode(uid_str)}&tag_data={url.encode('/'.join(tag_data))}")
                        if data.status_code == 200:
                            print("OK")
                        else:
                            print(f"AMS set caused {data.status_code}")
                            # TODO: LED indication
                    except OSError as e:
                        print(f"Request caused exception: {e}")

                #data = "FLMNT/v1/Kalle Kula/0001/Polyterra/PLA/Crimson Red/ff0000ff/220/50/END/"
                #err = reader.writeTag(data)
                #print(f"Write error:{err}")
            else:
                #print("Same card")
                pass
        else:
            no_card_counter += 1
            if no_card_counter == no_card_threshold:
                filament_status1 = None
                no_card_counter = 0
                PreviousCard=[0]
        await asyncio.sleep(0.050)

async def main():
    wifi_connect()


    reader = FilamentTag(spi_id=0, sck=sck_pin, miso=miso_pin, mosi=mosi_pin, cs=reader_chip_selects, rst=rst_pin)
    ctx = RestServer(reader)

    if True:
        asyncio.create_task(led_task())
    else:
        # Not possible to halt the board if starting a thread.
        new_thread = _thread.start_new_thread(led_thread, ())

    asyncio.create_task(nfc_reader_task(reader))
    asyncio.create_task(asyncio.start_server(ctx.handle_client, "0.0.0.0", 31313))

    while True:  # Loop to continuously check Wi-Fi connection
        #if not wlan.isconnected():  # If not connected to Wi-Fi
        #    wlan.disconnect()       # Disconnect from current Wi-Fi network
        #    connect_to_network()    # Reconnect to Wi-Fi network
        await asyncio.sleep(0.1)   # Sleep for 0.1 seconds


if __name__ == "__main__":
    try:
        asyncio.run(main())  # Run the main asynchronous function
    finally:
        asyncio.new_event_loop() #Create a new event loop
    print("Exited")


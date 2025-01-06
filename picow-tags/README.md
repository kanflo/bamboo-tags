# PicoW Tags

This is the firmware for the tag reader. It is written in Micro Python and you need a Raspberry Pi Pico W.

WIP!

Starta Thonny

Tools > Manage Packages

Sök på umqtt > installera
 - micropython-umqtt.robust
 - micropython-umqtt.simple


umqtt/robust.py
umqtt/simple.py
urequests

SSID = "<your ssid>"
SSID_PASSWORD = "<your ssid>"
FILAMENT_SERVER = "<ip of filemant database>:31313"

Bugs and improvememts:
 1. Ignore filamentd LED changes to empty slots
 2. Implement heartbeat (send it to filamentd)
 3. Implement remove logging to filamentd

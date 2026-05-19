#!/bin/bash
#
# A bash script that starts the entire platform with each service in its own tab in Terminal
#

gnome-terminal --tab --title="Backend" -- bash -c "cd shelfbackend && ./launch_backend.sh ; exec bash" &
sleep 0.5
gnome-terminal --tab --title="Rest" -- bash -c "cd shelfbackend && ./launch_rest.sh ; exec bash" &
sleep 0.5
gnome-terminal --tab --title="Remi" -- bash -c "cd shelfbackend && ./launch_remi.sh ; exec bash" &
sleep 0.5
gnome-terminal --tab --title="CLI" -- bash -c "cd shelfbackend && ./launch_cli.sh ; exec bash" &
sleep 0.5
gnome-terminal --tab --title="Printer" -- bash -c "cd shelfbackend && ./launch_printer.sh ; exec bash" &
sleep 0.5
gnome-terminal --tab --title="ESP32" -- bash -c "pyserial-miniterm /dev/ttyUSB0 115200 ; exec bash" &
sleep 0.5
gnome-terminal --tab --title="git"
code shelfbackend
code esp32-tags
google-chrome "http://127.0.0.1:8080/"

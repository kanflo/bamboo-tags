#!/bin/bash
#
# A bash script that starts the entire platform with each service in its own tab in Terminal
#

gnome-terminal --tab --title="Backend" -- fish -c "cd shelfbackend && ./launch_backend.sh ; exec fish" &
sleep 0.5
gnome-terminal --tab --title="Rest" -- fish -c "cd shelfbackend && ./launch_rest.sh ; exec fish" &
sleep 0.5
gnome-terminal --tab --title="Remi" -- fish -c "cd shelfbackend && ./launch_remi.sh ; exec fish" &
sleep 0.5
gnome-terminal --tab --title="Snitch" -- fish -c "cd shelfbackend && ./launch_snitch.sh ; exec fish" &
sleep 0.5
gnome-terminal --tab --title="Shelf Log" -- fish -c "cd shelfbackend && ./launch_shelflog.sh ; exec fish" &
sleep 0.5
gnome-terminal --tab --title="CLI" -- fish -c "cd shelfbackend && ./launch_cli.sh ; exec fish" &
sleep 0.5
gnome-terminal --tab --title="Printer" -- fish -c "cd shelfbackend && ./launch_printer.sh ; exec fish" &
sleep 0.5
gnome-terminal --tab --title="ESP32" -- fish -c "cd esp32-tags && pyserial-miniterm /dev/ttyUSB0 115200 ; exec fish" &
sleep 0.5
gnome-terminal --tab --title="git"
code shelfbackend
code esp32-tags
google-chrome "http://127.0.0.1:8080/"

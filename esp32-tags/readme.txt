This is the tag reader running on an ESP32.

[ ] Add led task for indicating that we have not connected to the backend yet
    This cab be similar to the wifi led task but with the reverse scrolling

Check the following on the ESP32:

[ ] OTA (seems straight forward, see technologies/ota/)
[ ] Generic SPI (seems straight forward, see technologies/spi_master/)
[ ] SPI driver for MFCR522 (see technologies/esp-idf-rc522/)
    Or even better: technologies/esp-idf-rc522/examples/multiple_scanners :D

Wifi provisioning
-----------------
See esp32-tags/technologies/provisioning/wifi_prov_mgr

Install "ESP SoftAP Prov" from AppStore. The QR code does generated a connection error
but pressing the "I don't have a QR code" button did the trick.


Bash hints
----------
Query the REST API:

clear ; wget --quiet "192.0.2.156/ping?query1=bar" -O /tmp/req && cat /tmp/req

Start simple REST API:

cd /home/johkan/temp
. .venv/bin/activate.fish
python -m http.server


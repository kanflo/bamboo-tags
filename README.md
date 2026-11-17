# Bamboo Tags for your AMS equipped Bambu Lab printer

The RFID tags on the Bambu Lab filament is a great idea but the filament is a tad bit pricy isn't it?

For obvious reasons, Bambu Lab will never disclose the format and encryption used on their tags for us to create our own (the reason is spelled "business model"). While there have been efforts in decoding the tags, a home made tag could easily be killed with the next firmware upgrade.

Luckily, the AMS can be configured using Bambu Studio which means that this door (probably) never will be closed. That door means that we can create an eco system with our own tags and tag readers (in an open format :smirk:). My end game is placing the tag readers inside the AMS. Given time constraints I opted for placing them outside of the AMS, on the shelf where I place the empty filament boxes. Putting RFID tags on the boxes and placing the boxes in the same order as the filament is placed inside the AMS provides all the information we need to configure the AMS with the correct filament type and color.

## Shopping list

You need a RaspberryPi Pico W, 4x [NFC tag readers](https://www.amazon.se/s?k=arduino+rfid+mfrc522+spi&crid=2KXHZE01SNNIT&sprefix=arduino+rfid+mfrc522+spi%2Caps%2C73&ref=nb_sb_noss) and a bunch of [NTAG213 NFC-tags](https://www.amazon.se/s?k=NTAG213&crid=2DNSWP0PV46RW&sprefix=ntag213%2Caps%2C92&ref=nb_sb_noss_1) [Amazon links, no affiliation]. A few LEDs, some wiring and breadboards are needed too. And a computer that can host your filament tag database (a Python script).

## Theory of operation

When you place a roll of filament in the AMS and the tag equipped box on the shelf (in the corresponding "slot") the tag will be read and sent to the tag database. The content is synchronized with the AMS on the printer and once completed, the tag database will inform the Pico W that the slot has been synchronized. The status will be indicated with LEDs on the shelf.

If a tag is unwritten, you will have the option of formatting it and writing the relevant information for the roll of filament the box holds.

## (Scary) Software

As not all 3d printer enthusiast are software engineers, I have made my best effort in creating something that requires zero knowledge of coding. The trickiest part is getting the firmware on the Pico W (and adding your WiFi credentials) but the ample documentation should assist you.

## System Design

The system contains of two parts, one of them having two sub parts. First we have the "shelf" with the tag readers running on the EPS32. The "shelf" also has a REST API for controlling the LEDs and a few other things. Second we have the tag server that can run on any computer including a Raspberry Pi. This contains of the "frontend" (the web application) for interacting with the tags. It also contains the "backend" that is the "keeper of tag state" and is responsible for interacting with your Bambu printer.

When a valid tag is read, the tag reader starts flashing the corresponding LED in "sync mode" and sends the tag to the backend. The backend will attempt to syncronize the tag information with the corresponding AMS slot. When successful, the backend will call the REST API on the shelf and light the corresponding LED.

When a user connects to the frontend, it will query the backend for the current state of all tag readers. Additionally, when the backend starts it will do the same for the tag reader. As the frontend is designed, it is not running when noone is connected meaning it cannot hold any state.

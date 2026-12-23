# BOM of filament-shelf

Generated from `filament-shelf.kicad_sch`, `filament-shelf-yd-esp32-s3.kicad_sch` and `tme-parts.csv` by `hw/kicad_bom.py`, do not edit by hand.

| Qty | References | Value | Footprint | TME | Manufacturer part | Note |
| ---: | --- | --- | --- | --- | --- | --- |
| 1 | C1 | 10uF | C_0603_1608Metric | [CL10A106MP8NNNC](https://www.tme.eu/en/details/cl10a106mp8nnnc/0603-mlcc-smd-capacitors/samsung/) | Samsung CL10A106MP8NNNC |  |
| 1 | C2 | 0.1uF | C_0603_1608Metric | [0603B104K500CT](https://www.tme.eu/en/details/0603b104k500ct/mlcc-smd-capacitors/walsin/) | Walsin 0603B104K500CT |  |
| 4 | D1, D3, D5, D7 | Green | LED_D3.0mm | [N0G30L85](https://www.tme.eu/en/details/n0g30l85/tht-leds-round/brightek-europe/) | Brightek N0G30L85 |  |
| 4 | D2, D4, D6, D8 | Red | LED_D3.0mm | [L-34ID](https://www.tme.eu/en/details/l-34id/tht-leds-round/kingbright-electronic/) | Kingbright L-34ID |  |
| 1 | D9 | [SKL16](https://www.tme.eu/en/details/skl16-dio/smd-schottky-diodes/diotec-semiconductor/skl16/) | D_SOD-123 | [SKL16-DIO](https://www.tme.eu/en/details/skl16-dio/smd-schottky-diodes/diotec-semiconductor/skl16/) | Diotec SKL16 |  |
| 1 | J1 | Barrel_Jack | BarrelJack_GCT_DCJ200-10-A_Horizontal | [PC-GK2.1](https://www.tme.eu/en/details/pc-gk2.1/dc-power-connectors/ninigi/) | Ninigi PC-GK2.1 | 5.5/2.1 mm. |
| 4 | J2, J3, J4, J5 | RC522 1, RC522 2, RC522 3, RC522 4 | PinSocket_1x08_P2.54mm_Vertical | [ZL262-8SG](https://www.tme.eu/en/details/zl262-8sg/pin-headers/connfly/ds1023-1-8s21/) | Connfly DS1023-1*8S21 | Usually comes with the RC522 module. |
| 1 | J6 | Conn_02x12_Odd_Even | PinSocket_2x12_P2.54mm_Vertical | [ZL262-24DG](https://www.tme.eu/en/details/zl262-24dg/pin-headers/connfly/ds1023-2-12s21/) | Connfly DS1023-2*12S21 |  |
| 1 | J7 | Debug UART | PinHeader_1x06_P2.54mm_Vertical |  |  |  |
| 4 | R1, R3, R5, R7 | 180 | R_0603_1608Metric | [SMD0603-180R-1%](https://www.tme.eu/en/details/smd0603-180r-1%25/smd-resistors/royalohm/0603saf1800t5e/) | Royalohm 0603SAF1800T5E |  |
| 4 | R2, R4, R6, R8 | 120 | R_0603_1608Metric | [SMD0603-120R-1%](https://www.tme.eu/en/details/smd0603-120r-1%25/smd-resistors/royalohm/0603saf1200t5e/) | Royalohm 0603SAF1200T5E |  |
| 2 | R9, R10 | 10k | R_0603_1608Metric | [SMD0603-10K](https://www.tme.eu/en/details/smd0603-10k/smd-resistors/royalohm/0603saj0103t5e/) | Royalohm 0603SAJ0103T5E |  |
| 2 | SW1, SW2 | [nReset](https://www.te.com/en/product-1-1825027-7.datasheet.pdf), [nWiFi Clear](https://www.te.com/en/product-1-1825027-7.datasheet.pdf) | 118250277 | [1-1825027-7](https://www.tme.eu/en/details/1-1825027-7/microswitches-tact/te-connectivity/) | TE 1-1825027-7 |  |
| 1 | U2 | [AMS1117-3.3](http://www.advanced-monolithic.com/pdf/ds1117.pdf) | SOT-223-3_TabPin2 | [AZ1117H-3.3TRE1](https://www.tme.eu/en/details/az1117h-3.3tre1/ldo-fixed-voltage-regulators/diodes-incorporated/) | Diodes AZ1117H-3.3TRE1 |  |

31 parts in 14 lines.

## filament-shelf-yd-esp32-s3

| Qty | References | Value | Footprint | TME | Manufacturer part | Note |
| ---: | --- | --- | --- | --- | --- | --- |
| 1 | J2 | Conn_02x12_Odd_Even | PinHeader_2x12_P2.54mm_Horizontal | [1-826634-2](https://www.tme.eu/en/details/1-826634-2/pin-headers/te-connectivity/) | TE 1-826634-2 | Angled 2x12 male header, plugs into J6 of the shelf PCB. |
| 1 | U1 | YD-ESP32-S3 | YD-ESP32-S3 |  | VCC-GND Studio YD-ESP32-S3 | The shelf's ESP32-S3 board. Also sold by its module's name, ESP32-S3-WROOM-1-N16R8: get the variant with 2x22 pins and two USB-C connectors, see [the ESP32-S3 board](../../docs/esp32/README.md). From [Amazon](https://www.amazon.se/s?k=ESP32-S3-WROOM-1-N16R8) for example, no affiliation. |

2 parts in 2 lines.

## Other parts

| Part | TME | Manufacturer part | Note |
| --- | --- | --- | --- |
| 5V power supply | [POS05100A-H](https://www.tme.eu/en/details/pos05100a-h/plug-in-power-supplies/pos/) | POS POS05100A-H | 5 V 1 A plug-in supply with a 5.5/2.1 mm plug, for J1. |
| Acrylic rods |  | Acrylic rod, 3 mm x 30 cm | 4 needed, light guides for the LEDs of the shelf PCB. From [Amazon](https://www.amazon.se/dp/B0DL59BF82) for example, no affiliation. |
| RC522 reader |  | MFRC522 module | 4 needed, plug into J2–J5. From [Amazon](https://www.amazon.se/s?k=arduino+rfid+mfrc522+spi) for example, no affiliation. |
| NTAG 213 stickers (lots of them :) |  | NTAG213 NFC tag | One per filament box. From [Amazon](https://www.amazon.se/s?k=NTAG213) for example, no affiliation. |

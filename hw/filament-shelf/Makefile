# Regenerate bom.md after changing a schematic or tme-parts.csv: make -C hw/filament-shelf
# The ESP32 adapter board, which plugs into J6, is listed in a section of its own
ADAPTER := ../filament-shelf-yd-esp32-s3/filament-shelf-yd-esp32-s3.kicad_sch

bom.md: filament-shelf.kicad_sch $(ADAPTER) tme-parts.csv ../kicad_bom.py
	python3 ../kicad_bom.py filament-shelf.kicad_sch --board $(ADAPTER) --parts tme-parts.csv > $@

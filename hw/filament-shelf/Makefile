# Regenerate bom.md after changing the schematic or tme-parts.csv: make -C hw/filament-shelf
bom.md: filament-shelf.kicad_sch tme-parts.csv ../kicad_bom.py
	python3 ../kicad_bom.py filament-shelf.kicad_sch --parts tme-parts.csv > $@

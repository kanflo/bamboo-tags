# Builds the portable macOS app for this Mac's processor type, see README.md:
#   make -C portable/macos
# Another Python than python3.12: make -C portable/macos PYTHON=/path/to/python3

ROOT := $(abspath ../..)
BUILD := $(ROOT)/build/macos
DIST := $(ROOT)/dist
VENV_PYTHON := $(BUILD)/venv/bin/python
REQUIREMENTS := $(ROOT)/shelfbackend/requirements.txt
BUILD_REQUIREMENTS := pyinstaller==6.22.3 pyobjc-framework-Cocoa==13.1
UV ?= $(shell command -v uv 2>/dev/null || echo $(HOME)/.local/bin/uv)
# Python 3.12 for the venv, only looked for when the venv is made
PYTHON ?= $(shell command -v python3.12 2>/dev/null || $(UV) python find 3.12 2>/dev/null)

# The date and hash of the last commit, eg. "2026-12-23 312c6a3"
VERSION = $(shell git -C $(ROOT) log -1 --format='%cd %h' --date=format:%Y-%m-%d)
# The processor type of the venv's Python, which the app gets
ARCH = $(shell $(VENV_PYTHON) -c "import platform; print(platform.machine())")
ZIP = $(DIST)/BambooTags-$(subst $() ,-,$(VERSION))-macos-$(ARCH).zip

.PHONY: help all app zip pybambu venv icons clean
.DEFAULT_GOAL := all

help: ## Show this help
	@grep -E '^[a-z0-9]+:.*## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-8s\033[0m %s\n", $$1, $$2}'

all: zip ## Build BambooTags.app and its zip in dist/ (the default)

pybambu:
	git -C $(ROOT) submodule update --init shelfbackend/ha-bambulab

# The build venv, its packages installed again when the requirements change
$(VENV_PYTHON):
	@test -n "$(PYTHON)" || { echo "Python 3.12 not found, install it or name another with PYTHON="; exit 1; }
	"$(PYTHON)" -m venv $(BUILD)/venv

$(BUILD)/venv/.installed: $(VENV_PYTHON) $(REQUIREMENTS) Makefile
	$(VENV_PYTHON) -m pip install --disable-pip-version-check -r $(REQUIREMENTS) $(BUILD_REQUIREMENTS)
	touch $@

venv: $(BUILD)/venv/.installed ## Make the build venv in build/macos/

app: pybambu venv ## Build dist/BambooTags.app
	cd $(ROOT) && BAMBOOTAGS_VERSION="$(VERSION)" $(VENV_PYTHON) -m PyInstaller portable/bambootags.spec \
		--noconfirm --distpath $(DIST) --workpath $(BUILD)/work

# zip and Finder's Compress do not always keep the links and signature of an app, ditto does
zip: app ## Build the app and zip it in dist/
	rm -f "$(ZIP)"
	ditto -c -k --keepParent $(DIST)/BambooTags.app "$(ZIP)"
	@echo "Built $(ZIP)"

icons: ## Make the icons again from the logo, see portable/icons/make_icons.py
	python3 $(ROOT)/portable/icons/make_icons.py

clean: ## Remove the build folder and the app (keeps the zips and the venv's Python)
	rm -rf $(BUILD)/work $(DIST)/BambooTags.app $(DIST)/BambooTags

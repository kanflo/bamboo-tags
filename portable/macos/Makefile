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

# The app is signed with this certificate in the login keychain if it is there, made by
# 'make certificate'. Else it is signed ad hoc, and macOS asks for local network access again
# after each build, as it takes it for another app.
CERTIFICATE := Bamboo Tags Code Signing
SIGN_IDENTITY ?= $(shell security find-certificate -c "$(CERTIFICATE)" >/dev/null 2>&1 && echo "$(CERTIFICATE)")
# Where 'make certificate' makes the certificate before it is imported, deleted after that
CERTIFICATE_TMP := $(BUILD)/certificate

# The date and hash of the last commit, eg. "2026-12-23 312c6a3"
VERSION = $(shell git -C $(ROOT) log -1 --format='%cd %h' --date=format:%Y-%m-%d)
# The processor type of the venv's Python, which the app gets
ARCH = $(shell $(VENV_PYTHON) -c "import platform; print(platform.machine())")
ZIP = $(DIST)/BambooTags-$(subst $() ,-,$(VERSION))-macos-$(ARCH).zip

.PHONY: help all app zip pybambu venv icons certificate clean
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
	@echo "Signing with $(if $(SIGN_IDENTITY),the certificate '$(SIGN_IDENTITY)',an ad hoc signature, 'make certificate' makes a lasting one)"
	cd $(ROOT) && BAMBOOTAGS_VERSION="$(VERSION)" BAMBOOTAGS_CODESIGN_IDENTITY="$(SIGN_IDENTITY)" $(VENV_PYTHON) -m PyInstaller portable/bambootags.spec \
		--noconfirm --distpath $(DIST) --workpath $(BUILD)/work

# zip and Finder's Compress do not always keep the links and signature of an app, ditto does
zip: app ## Build the app and zip it in dist/
	rm -f "$(ZIP)"
	ditto -c -k --keepParent $(DIST)/BambooTags.app "$(ZIP)"
	@echo "Built $(ZIP)"

icons: ## Make the icons again from the logo, see portable/icons/make_icons.py
	python3 $(ROOT)/portable/icons/make_icons.py

# A self-signed certificate is enough for macOS to know the app again after a build. Other Macs do
# not trust it: as one signed ad hoc, an app from the zip is opened the first time with Open Anyway
# in System Settings > Privacy & Security. A Developer ID would avoid that, with notarization, and
# is used with SIGN_IDENTITY="Developer ID Application: ...". codesign may use the key without
# asking (-T).
certificate: ## Make a code signing certificate in the login keychain, the app then keeps its permissions across builds
	@if security find-certificate -c "$(CERTIFICATE)" >/dev/null 2>&1; then \
		echo "The certificate '$(CERTIFICATE)' is already in the keychain"; \
	else \
		mkdir -p $(CERTIFICATE_TMP) && \
		openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=$(CERTIFICATE)" \
			-addext "keyUsage=critical,digitalSignature" -addext "extendedKeyUsage=critical,codeSigning" \
			-addext "basicConstraints=critical,CA:false" \
			-keyout $(CERTIFICATE_TMP)/key.pem -out $(CERTIFICATE_TMP)/cert.pem 2>/dev/null && \
		openssl pkcs12 -export -inkey $(CERTIFICATE_TMP)/key.pem -in $(CERTIFICATE_TMP)/cert.pem \
			-name "$(CERTIFICATE)" -out $(CERTIFICATE_TMP)/certificate.p12 -passout pass:bambootags && \
		security import $(CERTIFICATE_TMP)/certificate.p12 -k "$(HOME)/Library/Keychains/login.keychain-db" \
			-P bambootags -T /usr/bin/codesign; \
		status=$$?; \
		rm -f $(CERTIFICATE_TMP)/key.pem $(CERTIFICATE_TMP)/cert.pem $(CERTIFICATE_TMP)/certificate.p12; \
		test $$status -eq 0 && echo "Made the certificate '$(CERTIFICATE)', valid for 10 years"; \
	fi

clean: ## Remove the build folder and the app (keeps the zips and the venv's Python)
	rm -rf $(BUILD)/work $(DIST)/BambooTags.app $(DIST)/BambooTags

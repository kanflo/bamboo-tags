SERVICES := backend rest printer remi snitch
UNITS := bambootags.slice bambootags.target $(addprefix bambootags-,$(addsuffix .service,$(SERVICES)))
UNIT_DIR := /etc/systemd/system
# The services run in place from this checkout, using the venvs in shelfbackend/
APP_DIR := $(CURDIR)/shelfbackend
CONFIG_DIR := /etc/bambootags
CONFIG := $(CONFIG_DIR)/bambootags.conf
PYTHON ?= python3
# uv, used to install Python 3.11 when the system has none (see 'make python311')
UV ?= $(shell command -v uv 2>/dev/null || echo $(HOME)/.local/bin/uv)
# Python 3.11 for venv311: the system python3.11 if there is one, else the one installed by uv
PYTHON311 ?= $(shell command -v python3.11 2>/dev/null || $(UV) python find 3.11 2>/dev/null)
SUDO ?= sudo

# Filled into the unit files on install; the services run as the owner of this directory
RUN_USER := $(shell stat -c %U $(CURDIR) 2>/dev/null)
RUN_GROUP := $(shell stat -c %G $(CURDIR) 2>/dev/null)

# Debian/Raspberry Pi OS packages needed to build systemd-python when pip installs it
APT_DEPS := build-essential pkg-config libsystemd-dev python3-dev python3-venv

.PHONY: help deps python311 venv install start stop restart status uninstall viewlog
.DEFAULT_GOAL := help

help: ## Show this help
	@grep -E '^[a-z0-9]+:.*## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

deps: ## Install the system packages needed by 'make venv' (Debian/Raspberry Pi OS)
	$(SUDO) apt-get install -y $(APT_DEPS)

python311: ## Install Python 3.11 with uv, for systems without python3.11 (installs uv if missing)
	@test -x $(UV) || { echo "Installing uv to ~/.local/bin"; curl -LsSf https://astral.sh/uv/install.sh | sh; }
	$(UV) python install 3.11
	@echo "Python 3.11 installed: $$($(UV) python find 3.11)"

venv: ## Create the Python venvs in shelfbackend/ (run as yourself, not root)
	@if [ "$$(uname -s)" = Linux ] && ! pkg-config --exists libsystemd 2>/dev/null; then \
		echo "pkg-config or libsystemd-dev missing, needed to build systemd-python. Run 'make deps' first"; exit 1; fi
	@test -n "$(PYTHON311)" || { echo "Python 3.11 not found, run 'make python311' first"; exit 1; }
	cd $(APP_DIR) && $(PYTHON) -m venv venv && venv/bin/pip install -r requirements.txt
	cd $(APP_DIR) && $(PYTHON311) -m venv venv311 && venv311/bin/pip install -r requirements.txt

install: ## Install config (if missing) and units, enable on boot and (re)start all services
	@test -x $(APP_DIR)/venv/bin/python -a -x $(APP_DIR)/venv311/bin/python || \
		{ echo "Python venvs missing, run 'make venv' first"; exit 1; }
	$(SUDO) install -d -m 755 $(CONFIG_DIR)
	@if [ -e $(CONFIG) ]; then echo "Keeping existing $(CONFIG)"; \
		else echo "Installing sample config to $(CONFIG)"; $(SUDO) install -m 644 system/bambootags.conf $(CONFIG); fi
	for f in $(UNITS); do \
		sed -e 's|@DIR@|$(APP_DIR)|g' -e 's|@CONFIG@|$(CONFIG)|g' -e 's|@USER@|$(RUN_USER)|g' -e 's|@GROUP@|$(RUN_GROUP)|g' system/systemd/$$f \
			| $(SUDO) tee $(UNIT_DIR)/$$f > /dev/null; \
	done
	$(SUDO) systemctl daemon-reload
	$(SUDO) systemctl enable bambootags.target
	$(SUDO) systemctl restart bambootags.target

start: ## Start all services
	$(SUDO) systemctl start bambootags.target

stop: ## Stop all services
	$(SUDO) systemctl stop bambootags.target

restart: ## Restart all services
	$(SUDO) systemctl restart bambootags.target

status: ## Show status of all services
	-systemctl status --no-pager bambootags.slice bambootags.target

uninstall: ## Stop, disable and remove the units (keeps the config in /etc/bambootags)
	-$(SUDO) systemctl disable --now bambootags.target $(addprefix bambootags-,$(addsuffix .service,$(SERVICES)))
	$(SUDO) rm -f $(addprefix $(UNIT_DIR)/,$(UNITS))
	$(SUDO) systemctl daemon-reload

viewlog: ## Follow the combined log of all services
	journalctl APP=bambootags -f

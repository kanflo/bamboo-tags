SERVICES := backend rest printer web shelflog snitch
# Services that were replaced, removed by 'make install' if still installed: remi was the web UI before
# the NiceGUI app (web) replaced it
OLD_SERVICES := remi
OLD_UNITS := $(addprefix bambootags-,$(addsuffix .service,$(OLD_SERVICES)))
# The services in 'make viewlog', i.e. all but the snitch and the shelf log, which have their own logs
TARGET_SERVICES := $(filter-out snitch shelflog,$(SERVICES))
UNITS := bambootags.slice bambootags.target $(addprefix bambootags-,$(addsuffix .service,$(SERVICES)))
UNIT_DIR := /etc/systemd/system
# The services run in place from this checkout, using the venvs in shelfbackend/
APP_DIR := $(CURDIR)/shelfbackend
CONFIG_DIR := /etc/bambootags
CONFIG := $(CONFIG_DIR)/bambootags.conf
# Lets the service user start/stop/restart the services, used by Developer Tools in the web app
POLKIT_RULE := /etc/polkit-1/rules.d/50-bambootags.rules
PYTHON ?= python3
# uv, used to install Python 3.11 when the system has none (see 'make python311')
UV ?= $(shell command -v uv 2>/dev/null || echo $(HOME)/.local/bin/uv)
# Python 3.11 for venv311: the system python3.11 if there is one, else the one installed by uv
PYTHON311 ?= $(shell command -v python3.11 2>/dev/null || $(UV) python find 3.11 2>/dev/null)
# Python 3.12 for venvtest, as the services' python3 on the Pi. Eg. macOS has an older python3.
# The system python3.12 if there is one, else one installed by uv.
PYTHON312 ?= $(shell command -v python3.12 2>/dev/null || $(UV) python find 3.12 2>/dev/null)
SUDO ?= sudo

# Filled into the unit files on install; the services run as the owner of this directory
RUN_USER := $(shell stat -c %U $(CURDIR) 2>/dev/null)
RUN_GROUP := $(shell stat -c %G $(CURDIR) 2>/dev/null)

# Debian/Raspberry Pi OS packages needed to build systemd-python when pip installs it
APT_DEPS := build-essential pkg-config libsystemd-dev python3-dev python3-venv
# venv311 builds systemd-python too. A python3.11 from apt (eg. next to Python 3.10 on Ubuntu 22.04)
# has its own headers package, python3-dev only has those of the default python3.
# (A Python 3.11 installed by 'make python311' brings its headers.)
ifneq ($(wildcard /usr/bin/python3.11),)
APT_DEPS += python3.11-dev python3.11-venv
endif

.PHONY: help deps python311 pybambu venv install start stop restart status uninstall cli test startsnitch stopsnitch viewlog alllog snitchlog shelflog
.DEFAULT_GOAL := help

help: ## Show this help
	@grep -E '^[a-z0-9]+:.*## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

deps: ## Install the system packages needed by 'make venv' (Debian/Raspberry Pi OS)
	$(SUDO) apt-get install -y $(APT_DEPS)

python311: ## Install Python 3.11 with uv, for systems without python3.11 (installs uv if missing)
	@test -x $(UV) || { echo "Installing uv to ~/.local/bin"; curl -LsSf https://astral.sh/uv/install.sh | sh; }
	$(UV) python install 3.11
	@echo "Python 3.11 installed: $$($(UV) python find 3.11)"

pybambu: ## Fetch pybambu, the ha-bambulab submodule (shelfbackend/pybambu links into it)
	git submodule update --init shelfbackend/ha-bambulab

venv: pybambu ## Fetch pybambu and create the Python venvs in shelfbackend/ (run as yourself, not root)
	@if [ "$$(uname -s)" = Linux ] && ! pkg-config --exists libsystemd 2>/dev/null; then \
		echo "pkg-config or libsystemd-dev missing, needed to build systemd-python. Run 'make deps' first"; exit 1; fi
	@test -n "$(PYTHON311)" || { echo "Python 3.11 not found, run 'make python311' first"; exit 1; }
	cd $(APP_DIR) && $(PYTHON) -m venv venv && venv/bin/pip install -r requirements.txt
	cd $(APP_DIR) && $(PYTHON311) -m venv venv311 && venv311/bin/pip install -r requirements.txt

install: ## Install units, the polkit rule and copy the sample config to /etc (never overwritten), does not start anything
	@test -x $(APP_DIR)/venv/bin/python -a -x $(APP_DIR)/venv311/bin/python || \
		{ echo "Python venvs missing, run 'make venv' first"; exit 1; }
	@for f in $(OLD_UNITS); do \
		if [ -e $(UNIT_DIR)/$$f ]; then \
			echo "Removing $$f, it has been replaced"; \
			$(SUDO) systemctl disable --now $$f; \
			$(SUDO) rm -f $(UNIT_DIR)/$$f; \
		fi; \
	done
	for f in $(UNITS); do \
		sed -e 's|@DIR@|$(APP_DIR)|g' -e 's|@CONFIG@|$(CONFIG)|g' -e 's|@USER@|$(RUN_USER)|g' -e 's|@GROUP@|$(RUN_GROUP)|g' system/systemd/$$f \
			| $(SUDO) tee $(UNIT_DIR)/$$f > /dev/null; \
	done
	$(SUDO) systemctl daemon-reload
	$(SUDO) mkdir -p $(dir $(POLKIT_RULE))
	sed -e 's|@USER@|$(RUN_USER)|g' system/polkit/50-bambootags.rules | $(SUDO) tee $(POLKIT_RULE) > /dev/null
	$(SUDO) install -d -m 755 $(CONFIG_DIR)
	@if [ -e $(CONFIG) ]; then \
		echo; \
		echo "$(CONFIG) already exists, skipped copying the sample config."; \
		echo "Compare it with system/bambootags.conf for new options:"; \
		echo "  diff $(CONFIG) system/bambootags.conf"; \
		echo; \
		echo "Then 'make start' (or 'make restart' if the services are already running)."; \
	else \
		$(SUDO) install -m 644 system/bambootags.conf $(CONFIG); \
		echo; \
		echo "Copied the sample config to $(CONFIG)."; \
		echo "Edit it before starting the services:"; \
		echo "  sudo $${EDITOR:-nano} $(CONFIG)"; \
		echo; \
		echo "Then 'make start'."; \
	fi

start: ## Start all services and enable them on boot
	$(SUDO) systemctl enable --now bambootags.target

stop: ## Stop all services (they start again on boot, 'make uninstall' disables them)
	$(SUDO) systemctl stop bambootags.target

restart: ## Restart all services
	$(SUDO) systemctl restart bambootags.target

status: ## Show status of all services
	-systemctl status --no-pager bambootags.slice bambootags.target

uninstall: ## Stop, disable and remove the units (keeps the config in /etc/bambootags)
	-$(SUDO) systemctl disable --now bambootags.target $(addprefix bambootags-,$(addsuffix .service,$(SERVICES)))
	-$(SUDO) systemctl disable --now $(OLD_UNITS) 2>/dev/null
	$(SUDO) rm -f $(addprefix $(UNIT_DIR)/,$(UNITS) $(OLD_UNITS)) $(POLKIT_RULE)
	$(SUDO) systemctl daemon-reload

cli: ## Run the interactive CLI against the running backend (extra arguments: CLI_ARGS=--full-log)
	@test -x $(APP_DIR)/venv/bin/python || { echo "Python venv missing, run 'make venv' first"; exit 1; }
	cd $(APP_DIR) && venv/bin/python app_cli.py $$([ -e $(CONFIG) ] && echo --config $(CONFIG)) $(CLI_ARGS)

# The test venv, rebuilt when the requirements change. Apart from venv, so that the services do not
# get pytest.
$(APP_DIR)/venvtest/bin/pytest: $(APP_DIR)/requirements.txt $(APP_DIR)/requirements-test.txt
	@test -n "$(PYTHON312)" || { echo "Python 3.12 not found, install it or run: $(UV) python install 3.12"; exit 1; }
	cd $(APP_DIR) && rm -rf venvtest && $(PYTHON312) -m venv venvtest && venvtest/bin/pip install -r requirements-test.txt

test: pybambu $(APP_DIR)/venvtest/bin/pytest ## Run the backend tests in a venv of their own, made on first use (extra arguments: TEST_ARGS=-v)
	cd $(APP_DIR) && venvtest/bin/pytest tests $(TEST_ARGS)

startsnitch: ## Start the snitch, which logs copies of all messages (not started by 'make start')
	$(SUDO) systemctl start bambootags-snitch

stopsnitch: ## Stop the snitch
	$(SUDO) systemctl stop bambootags-snitch

# APP=bambootags matches what the services log through JournalHandler (also when run from a
# terminal), the units match everything systemd captures from the services' stdout/stderr,
# such as tracebacks from crashes and import errors. '+' means OR, matches on the same field
# are ORed too. The snitch and the shelf log are left out: they log with APP=bambootags-snitch
# and APP=bambootags-shelflog, see snitchlog and shelflog. alllog adds the shelf log.
viewlog: ## Follow the combined log of all services, including crashes (not the snitch)
	journalctl APP=bambootags + $(foreach s,$(TARGET_SERVICES),_SYSTEMD_UNIT=bambootags-$(s).service) -f

snitchlog: ## Follow the snitch log, including crashes
	journalctl -t bambootags-snitch -f

shelflog: ## Follow the log of the shelf (ESP32), including crashes of the listener
	journalctl -t bambootags-shelflog -f

alllog: ## Follow the log of all services and the shelf (ESP32), including crashes (not the snitch)
	journalctl APP=bambootags + APP=bambootags-shelflog + $(foreach s,$(TARGET_SERVICES) shelflog,_SYSTEMD_UNIT=bambootags-$(s).service) -f

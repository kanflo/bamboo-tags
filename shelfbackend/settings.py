"""A module for handling setting"""

from enum import Enum
import json
import logging
import os

from bambooconfig import cfg
from safefile import write_atomically

logger = logging.getLogger(__name__)

# The Bambu Cloud region, anything but "China" uses the global servers
BAMBU_REGION = "Global"

# Enums for the various setting types. Keys with leading underscore are considered
# sensitive and should not be logged or sent using the GetSettings message.
class SettingType(Enum):
    # IP address of the ESP32
    SHELF_ADDRESS = "shelf_address"
    # Bambu API key for accessing the Bambu Cloud API
    BAMBU_API_KEY = "bambu_api_key"
    # Bambu credentials for accessing the Bambu Cloud API, if the user wants to save them
    BAMBU_USER_EMAIL = "_bambu_user_email"
    BAMBU_USER_PASSWORD = "_bambu_user_password"
    # User signature for storing in the filament tags
    USER_SIGNATURE = "user_signature"
    # For connecting to your local Bambu printer.
    PRINTER_LOCAL_MQTT = "_printer_local_mqtt"
    PRINTER_DEVICE_TYPE = "_printer_device_type"
    PRINTER_SERIAL = "_printer_serial"
    PRINTER_HOST = "_printer_host"
    PRINTER_USERNAME = "_printer_username"
    PRINTER_ACCESS_CODE = "_printer_access_code"
    # "True" to pause a print that would make a filament run out
    PREVENT_FILAMENT_RUNOUT = "prevent_filament_runout"
    # "True" to show the developer tools, only used with developer_mode in the [web] section
    # of the config file
    DEVELOPER_MODE = "developer_mode"
    # "True" for verbose logging in all services, removed when turned off so that -v still works
    DEBUG_MODE = "debug_mode"
    # "True" for debug log lines from the shelf
    SHELF_DEBUG_MODE = "shelf_debug_mode"
    # "True" to log the shelf's rc522 debug lines too, they are most of its debug log. Read by
    # the shelf log app.
    SHELF_LOG_RC522 = "shelf_log_rc522"


# Settings that are often not set, off or empty: not an error when asked for
OPTIONAL_SETTINGS: frozenset[SettingType] = frozenset({
    SettingType.SHELF_ADDRESS, SettingType.PREVENT_FILAMENT_RUNOUT, SettingType.DEVELOPER_MODE,
    SettingType.DEBUG_MODE, SettingType.SHELF_DEBUG_MODE, SettingType.SHELF_LOG_RC522,
})





class BackendSettings:
    """Class for handling settings in the backend."""
    def __init__(self):
        self._settings: dict[SettingType, str] = {}

    def set(self, key: SettingType, value: str):
        """Set a setting value.

        Args:
            key (SettingType): The key of the setting.
            value (str): The value of the setting.
        """
        self._settings[key] = value

    def remove(self, key: SettingType):
        """Remove a setting, as if it had never been set"""
        self._settings.pop(key, None)

    def get(self, key: SettingType) -> str|None:
        """Get a setting value.

        Args:
            key (SettingType): The key of the setting.

        Returns:
            str|None: The value of the setting, None if the setting is not set.
        """
        return self._settings.get(key, None)

    def is_sensitive(self, key: SettingType) -> bool:
        """Check if a setting is sensitive.

        Args:
            key (SettingType): The key of the setting.
        Returns:
            bool: True if the setting is sensitive, False otherwise.
        """
        # str() of an enum member is "SettingType.NAME", check the value
        return str(key.value if isinstance(key, SettingType) else key).startswith("_")

    def defaults(self):
        """Set default values for settings if they are not already set."""
        # No shelf address: each shelf has its own name, eg. bambootags-a1b2c3.local. The backend uses
        # the shelf it finds on the network if there is only one, otherwise it is set in the web app.
        self.set(SettingType.BAMBU_API_KEY, "")
        self.set(SettingType.BAMBU_USER_EMAIL, "")
        self.set(SettingType.BAMBU_USER_PASSWORD, "")
        self.set(SettingType.USER_SIGNATURE, "Bamboo User")
        self.set(SettingType.PRINTER_LOCAL_MQTT, "False")
        self.set(SettingType.PRINTER_DEVICE_TYPE, "")
        self.set(SettingType.PRINTER_SERIAL, "")
        self.set(SettingType.PRINTER_HOST, "")
        self.set(SettingType.PRINTER_USERNAME, "")
        self.set(SettingType.PRINTER_ACCESS_CODE, "")
        self.set(SettingType.PREVENT_FILAMENT_RUNOUT, "False")

    def load(self):
        """Load settings from a file or database."""
        settings: dict[SettingType, str] = {}
        self._settings = {}

        try:
            with open(cfg.settings_file, "r") as f:
                settings = json.load(f)
            if not isinstance(settings, dict):
                raise ValueError(f"a {type(settings).__name__}, not an object")
        except FileNotFoundError:
            logger.info("Settings file not found, creating new empty one.")
            self.defaults()
            self.save()
        except ValueError as e:
            # Not JSON (json.JSONDecodeError), not text (UnicodeDecodeError) or not an object. Kept
            # for a look or to put back by hand, the defaults replace it.
            corrupt = f"{cfg.settings_file}.corrupt"
            os.replace(cfg.settings_file, corrupt)
            logger.error(f"🔴 The settings file is corrupted ({e}), starting from the default settings. "
                         f"The corrupted file is kept as {corrupt}")
            self.defaults()
            self.save()
        else:
            for key, value in settings.items():
                try:
                    setting_type = SettingType(key)
                    self._settings[setting_type] = value
                except ValueError:
                    logger.warning(f"Discarded unknown setting type: {key}")

    def save(self):
        """Save settings to a file or database."""
        settings: dict[str, str] = {}
        for key, value in self._settings.items():
            settings[key.value] = value
        write_atomically(cfg.settings_file, json.dumps(settings, indent=4))

from enum import Enum
from typing import Any

from datatypes.shelf import FilamentShelf
from datatypes.amsslot import AMSSlot
from datatypes.tag import Tag
from datatypes.client import Client

from settings import SettingType

class BambuCloudState(Enum):
    """The backend's access to Bambu Cloud with the saved token"""
    # Still checking the saved token
    UNKNOWN = 1
    # No token, or the token did not work
    LOGGED_OUT = 2
    LOGGED_IN = 5

# Not written to the log, shown as ****
SECRET_FIELDS = {"password", "username", "printer_access_code", "serial_number", "printer_host"}


def is_secret_setting(setting: Any) -> bool:
    """The value of the setting is not written to the log: the sensitive settings, whose names start
    with an underscore (see BackendSettings.is_sensitive), and the Bambu token"""
    if setting == SettingType.BAMBU_API_KEY:
        return True
    name = setting.value if isinstance(setting, SettingType) else setting
    return isinstance(name, str) and name.startswith("_")

# Lists and dicts longer than this are shown by their length
REPR_MAX_ITEMS = 3

class Message:
    """The base class used for messages exchanged between client and server."""
    def __init__(self):
        self._source: str = ""
        self._destination: str = ""

    def __repr__(self) -> str:
        """The class name and the fields, eg. "GetShelfAddressResponse(shelf_address=..., ...)", for
        log lines. A subclass with its own __repr__ adds its fields to the class name returned here."""
        name: str = type(self).__name__
        if type(self).__repr__ is not Message.__repr__:
            return name
        fields: dict[str, Any] = {key.lstrip("_"): value for key, value in vars(self).items()
                                  if key not in ("_source", "_destination")}
        secret_setting: bool = is_secret_setting(fields.get("setting"))
        parts: list[str] = []
        for field, value in fields.items():
            if value is not None and (field in SECRET_FIELDS or (secret_setting and field == "value")):
                shown = "****"
            elif isinstance(value, (list, tuple, dict, set)) and len(value) > REPR_MAX_ITEMS:
                shown = f"<{len(value)} items>"
            else:
                shown = repr(value) if isinstance(value, str) else str(value)
            parts.append(f"{field}={shown}")
        return f"{name}({', '.join(parts)})" if parts else name

    @property
    def source(self) -> str:
        return self._source

    @source.setter
    def source(self, source: str):
        self._source = source

    @property
    def destination(self) -> str:
        return self._destination

    @destination.setter
    def destination(self, destination: str):
        self._destination = destination


class BackendResponse(Message):
    """The base class for responses from the backend server."""
    def __init__(self, status: str = "OK"):
        super().__init__()
        self._status = status

    @property
    def status(self) -> str:
        return self._status

class Hello(Message):
    """The Hello message sent from client to server to identify itself.
    The `push_updates` parameter will cause the backend to push an update message when there has been an update"""
    def __init__(self, client_name: str, push_updates: bool = False):
        super().__init__()
        self._client_name: str = client_name
        self._push_updates: bool = push_updates

    @property
    def client_name(self) -> str:
        return self._client_name

    @property
    def push_updates(self) -> bool:
        return self._push_updates

    def __repr__(self) -> str:
        return super().__repr__() + f"(client_name={self.client_name}, push_updates={self.push_updates})"

class HelloResponse(BackendResponse):
    """Response to Hello. debug_mode is the debug mode set with SetDebugMode, None if it has not been set."""
    def __init__(self, debug_mode: bool|None):
        super().__init__()
        self._debug_mode = debug_mode

    @property
    def debug_mode(self) -> bool|None:
        return self._debug_mode

class SetDebugMode(Message):
    """Message for enabling (log level DEBUG) or disabling (log level INFO) debug mode. Sent to the backend,
    which forwards it to all clients requesting push updates and to clients connecting later in HelloResponse.
    The shelf's log level is set with SetShelfDebugMode. Responded to with a BackendResponse."""
    def __init__(self, enabled: bool):
        super().__init__()
        self._enabled = enabled

    @property
    def enabled(self) -> bool:
        return self._enabled

    def __repr__(self) -> str:
        return super().__repr__() + f"(enabled={self.enabled})"

class Login(Message):
    """The Login message sent from client to server to authenticate."""
    def __init__(self, username: str, password: str):
        super().__init__()
        self._username = username
        self._password = password

    @property
    def username(self) -> str:
        return self._username

    @property
    def password(self) -> str:
        return self._password

    def __repr__(self) -> str:
        return super().__repr__() + "(username=****, password=****)"

class ShelfState(BackendResponse):
    """The ShelfState message sent from server to client to convey the current state of the shelf."""
    def __init__(self, shelf: FilamentShelf|None = None):
        super().__init__()
        self._shelf = shelf

    @property
    def shelf(self) -> FilamentShelf|None:
        return self._shelf

    def __repr__(self) -> str:
        return super().__repr__() + f"(state={self._shelf})"

class AMSUpdate(Message):
    """Message to update a single slot with AMS data."""
    def __init__(self, ams_data: AMSSlot):
        super().__init__()
        self.ams_data = ams_data

    def __repr__(self) -> str:
        return super().__repr__() + str(self.ams_data)

class PrinterConnected(Message):
    """Message indicating that the printer has connected."""
    def __init__(self, printer_name: str):
        super().__init__()
        self._printer_name = printer_name

    def __repr__(self) -> str:
        return super().__repr__() + "(PrinterConnected)"

    @property
    def printer_name(self) -> str:
        return self._printer_name

class PrinterDisconnected(Message):
    """Message indicating that the printer has disconnected."""
    def __init__(self):
        super().__init__()

    def __repr__(self) -> str:
        return super().__repr__() + "(PrinterDisconnected)"

class PrintJobStatus(Message):
    """Message indicating the current print job status, and how far the print job has come."""
    def __init__(self, status: str, progress: int|None = None):
        super().__init__()
        self._status = status
        # Percent done as the printer reports it, None if not known
        self._progress = progress

    def __repr__(self) -> str:
        return f"{self._status} {self.progress}%" if self.progress is not None else f"{self._status}"

    @property
    def status(self) -> str:
        return self._status

    @property
    def progress(self) -> int|None:
        # Missing in messages from a printer app older than the backend
        return getattr(self, "_progress", None)

class TagFound(Message):
    """Message indicating that a tag has been found in a slot."""
    def __init__(self, slot_index: int, tag: Tag):
        super().__init__()
        self._slot_index = slot_index # Slot index starts from 0
        self._tag = tag

    @property
    def slot_index(self) -> int:
        return self._slot_index

    @property
    def tag(self) -> Tag:
        return self._tag

    def __repr__(self) -> str:
        return f"(slot_index={self.slot_index}, tag={self.tag})"

class PausePrint(Message):
    """Message from the backend to the printer app to pause the current print. No response."""
    def __init__(self, reason: str):
        super().__init__()
        self._reason = reason

    @property
    def reason(self) -> str:
        return self._reason

    def __repr__(self) -> str:
        return super().__repr__() + f"(reason={self.reason})"

class TagReaderRebooted(Message):
    """Message indicating that the tag reader has rebooted, sent by the REST app.
    Responded to with a BackendResponse."""
    def __init__(self):
        super().__init__()

class SyncShelfTags(Message):
    """Message asking the backend to query the tag reader for the tags in the shelf and update its state.
    Responded to with a BackendResponse before the tag reader is queried."""
    def __init__(self):
        super().__init__()

class TagRemoved(Message):
    """Message indicating that a tag has been removed from a slot."""
    def __init__(self, slot_index: int):
        super().__init__()
        self._slot_index = slot_index # Slot index starts from 0

    @property
    def slot_index(self) -> int:
        return self._slot_index

    def __repr__(self) -> str:
        return f"(slot_index={self.slot_index})"

class UnformattedTagFound(Message):
    """Message indicating that an unformatted tag has been found in a slot."""
    def __init__(self, slot_index: int, tag: Tag):
        super().__init__()
        self._slot_index = slot_index # Slot index starts from 0
        self._tag: Tag = tag

    @property
    def slot_index(self) -> int:
        return self._slot_index

    @property
    def tag(self) -> Tag:
        return self._tag

    def __repr__(self) -> str:
        return f"(slot_index={self.slot_index}, tag={self._tag})"

class ReaderStateChanged(Message):
    """The state of a slot's tag reader changed: ok, failing, disabled or absent, see
    esp32-tags/main/reader.h. by_user: disabled by the user, not because it failed. Responded to with
    a BackendResponse."""
    def __init__(self, slot_index: int, state: str, by_user: bool = False):
        super().__init__()
        self._slot_index = slot_index
        self._state = state
        self._by_user = by_user

    @property
    def by_user(self) -> bool:
        return getattr(self, "_by_user", False)

    @property
    def slot_index(self) -> int:
        return self._slot_index

    @property
    def state(self) -> str:
        return self._state

class TagReaderHeartbeat(Message):
    """Heartbeat message to let the backend the RESP API is connected to the tag reader."""
    def __init__(self, is_beating: bool = True):
        super().__init__()
        self._is_beating = is_beating

    @property
    def is_beating(self) -> bool:
        return self._is_beating

    def __repr__(self) -> str:
        return f"(Heart is {'beating' if self._is_beating else 'not beating'})"

# The reset reasons of a shelf health report (esp32-tags/main/health.c) that mean it crashed
SHELF_CRASH_REASONS = ("panic", "interrupt watchdog", "task watchdog", "watchdog", "brownout")

class ShelfHealth(Message):
    """The health report the shelf sends every 5 minutes and at start: uptime, restarts and crashes,
    memory, stack headroom, WiFi and tag reader counters. See esp32-tags/main/health.c for the fields.
    Responded to with a BackendResponse."""
    def __init__(self, report: dict[str, Any]):
        super().__init__()
        self._report = report

    @property
    def report(self) -> dict[str, Any]:
        return self._report

    def __repr__(self) -> str:
        return super().__repr__() + f"(uptime_s={self._report.get('uptime_s')}, starts={self._report.get('starts')})"

class GetShelfHealth(Message):
    """Query the latest health report of the shelf, responded to with ShelfHealthResponse"""
    def __init__(self):
        super().__init__()

class ResetShelfCounters(Message):
    """Start the shelf's restart and crash counters over, as shown in the web app. The shelf keeps
    counting since power on, the backend keeps the counts at the reset and shows the difference.
    Responded to with a BackendResponse, "No report" if no health report has arrived."""
    def __init__(self):
        super().__init__()

# The counters of the shelf's health report that ResetShelfCounters starts over
SHELF_RESET_COUNTERS = ("starts", "panics", "watchdogs", "brownouts", "network_restarts")

class ResetReaderCounters(Message):
    """Start the tag readers' fault counters over, as shown in the web app. The shelf counts since
    it started, the backend keeps the counts at the reset and shows the difference until the shelf
    restarts. Responded to with a BackendResponse, "No report" if no health report has arrived."""
    def __init__(self):
        super().__init__()

# The counters of each slot in the shelf's health report that ResetReaderCounters starts over
READER_RESET_COUNTERS = ("reader_errors", "disabled_count")

class ShelfHealthResponse(Message):
    """Response to GetShelfHealth: the latest report and when it arrived (time.time()), both None
    if no report has arrived since the backend started. last_crash is the last crash reported, kept
    over restarts of the backend: {"crash": the report's "crash", "received_at": time.time(),
    "version": the firmware that crashed}, None if none."""
    def __init__(self, report: dict[str, Any]|None, received_at: float|None, last_crash: dict[str, Any]|None = None,
                 counters_reset: dict[str, Any]|None = None, reader_counters_reset: dict[str, Any]|None = None):
        super().__init__()
        self._report = report
        self._received_at = received_at
        self._last_crash = last_crash
        self._counters_reset = counters_reset
        self._reader_counters_reset = reader_counters_reset

    @property
    def counters_reset(self) -> dict[str, Any]|None:
        """The counters when they were reset, {"reset_at": time.time(), "starts": ..., "panics": ...},
        None if never reset or the shelf has been powered off since"""
        return getattr(self, "_counters_reset", None)

    @property
    def reader_counters_reset(self) -> dict[str, Any]|None:
        """The readers' fault counters when they were reset, {"reset_at": time.time(), "starts": ...,
        "uptime_s": ..., "slots": [{"reader_errors": ..., "disabled_count": ...}, ...]}, None if
        never reset or the shelf has restarted since"""
        return getattr(self, "_reader_counters_reset", None)

    @property
    def last_crash(self) -> dict[str, Any]|None:
        return self._last_crash

    @property
    def report(self) -> dict[str, Any]|None:
        return self._report

    @property
    def received_at(self) -> float|None:
        return self._received_at

    def __repr__(self) -> str:
        return super().__repr__() + f"(received_at={self._received_at})"

class ShelfUpdated(Message):
    """A message sent to the clients when the shelf has been updated containing the current shelf update time"""

    def __init__(self, timestamp: float):
        super().__init__()
        self._timestamp: float = timestamp

    @property
    def timestamp(self) -> float:
        return self._timestamp

    def __repr__(self) -> str:
        return f"Shelf updated {self._timestamp}"

class ListClients(Message):
    """A message sent to the backend to retrieve the list of connected clients.
    The same message is used as response"""

    def __init__(self, clients: list[Client]|None = None):
        super().__init__()
        self._clients: list[Client]|None = clients

    @property
    def clients(self) -> list[Client]|None:
        return self._clients

    def __repr__(self) -> str:
        if not self.clients:
            return "No clients"
        r: str = f"{len(self.clients)} client{'s' if len(self.clients) != 1 else ''}:\n"
        for client in self.clients:
            r += f" {client}\n"
        return r

class BambuGetCloudState(Message):
    """Message for querying the Bambu Cloud state of the backend. Responded to with BambuGetCloudStateResponse."""
    def __init__(self):
        super().__init__()

class BambuGetCloudStateResponse(Message):
    """Response to BambuGetCloudState"""
    def __init__(self, state: BambuCloudState):
        super().__init__()
        self._state = state

    def __repr__(self) -> str:
        return super().__repr__() + f"(BambuGetCloudStateResponse:{self.state})"

    @property
    def state(self) -> BambuCloudState:
        return self._state

class SetShelfAddress(Message):
    """Message for setting the shelf address of the tag reader."""
    def __init__(self, address: str):
        super().__init__()
        self._address = address

    @property
    def address(self) -> str:
        return self._address

class SetShelfDebugMode(Message):
    """Make the shelf send its debug log lines to the shelf log (enabled), or only info lines and more
    severe. Kept by the backend for a restarted or new shelf. Responded to with a BackendResponse."""
    def __init__(self, enabled: bool):
        super().__init__()
        self._enabled = enabled

    @property
    def enabled(self) -> bool:
        return self._enabled

    def __repr__(self) -> str:
        return super().__repr__() + f"(enabled={self.enabled})"

class GetShelfDebugMode(Message):
    """Query the shelf debug mode set with SetShelfDebugMode, responded to with ShelfDebugModeResponse"""
    def __init__(self):
        super().__init__()

class ShelfDebugModeResponse(Message):
    """Response to GetShelfDebugMode"""
    def __init__(self, enabled: bool):
        super().__init__()
        self._enabled = enabled

    @property
    def enabled(self) -> bool:
        return self._enabled

    def __repr__(self) -> str:
        return super().__repr__() + f"(enabled={self.enabled})"

class GetShelfAddress(Message):
    """Message for querying the address of the shelf."""
    def __init__(self):
        super().__init__()

class GetShelfAddressResponse(Message):
    """Message for responding to GetShelfAddress with the address of the shelf."""
    def __init__(self, shelf_address: str|None, rest_api_address: str|None):
        super().__init__()
        self._shelf_address = shelf_address
        self._rest_api_address = rest_api_address

    @property
    def shelf_address(self) -> str|None:
        return self._shelf_address

    @property
    def rest_api_address(self) -> str|None:
        """The address and port the tag reader calls the backend REST API at, None if not known"""
        return self._rest_api_address

class GetSetting(Message):
    """Message for querying a setting."""
    def __init__(self, setting: SettingType):
        super().__init__()
        self._setting = setting
        self._value: str|None = None

    @property
    def setting(self) -> SettingType:
        return self._setting

    @property
    def value(self) -> str|None:
        return self._value

class GetSettingResponse(Message):
    """Message for responding to GetSetting with the value of the requested setting."""
    def __init__(self, setting: SettingType, value: str|None = None, error_message: str|None = None):
        super().__init__()
        self._setting = setting
        self._value: str|None = value
        self._error_message: str|None = error_message

    @property
    def setting(self) -> SettingType:
        return self._setting

    @property
    def value(self) -> str|None:
        return self._value

    @property
    def error_message(self) -> str|None:
        return self._error_message

class UpdateSetting(Message):
    """Message for updating a setting."""
    def __init__(self, setting: SettingType, value: str):
        super().__init__()
        self._setting = setting
        self._value = value

    @property
    def setting(self) -> SettingType:
        return self._setting

    @property
    def value(self) -> str:
        return self._value

class UpdateSettingResponse(Message):
    """Message for responding to UpdateSetting with the result of the update."""
    def __init__(self, setting: SettingType, success: bool, error_message: str|None = None):
        super().__init__()
        self._setting = setting
        self._success = success
        self._error_message = error_message

    @property
    def setting(self) -> SettingType:
        return self._setting

    @property
    def success(self) -> bool:
        return self._success

    @property
    def error_message(self) -> str|None:
        return self._error_message

class UpdatePrinterSettings(Message):
    """Message sent from backend to printer service when the printer settings have been updated."""
    def __init__(self, serial_number: str, printer_host: str, printer_access_code: str, local_mqtt: bool):
        super().__init__()
        self._serial_number = serial_number
        self._printer_host = printer_host
        self._printer_access_code = printer_access_code
        self._local_mqtt = local_mqtt

    @property
    def serial_number(self) -> str:
        return self._serial_number

    @property
    def printer_host(self) -> str:
        return self._printer_host

    @property
    def printer_access_code(self) -> str:
        return self._printer_access_code

    @property
    def local_mqtt(self) -> bool:
        return self._local_mqtt

class PrinterSettingsValidated(Message):
    """Message sent from printer to backend when the printer settings have been verified."""
    def __init__(self, success: bool, serial_number: str = "", printer_host: str = "", printer_access_code: str = "", local_mqtt: bool = False):
        super().__init__()
        self._success = success
        self._serial_number = serial_number
        self._printer_host = printer_host
        self._printer_access_code = printer_access_code
        self._local_mqtt = local_mqtt

    @property
    def success(self) -> bool:
        return self._success

    @property
    def serial_number(self) -> str:
        return self._serial_number

    @property
    def printer_host(self) -> str:
        return self._printer_host

    @property
    def printer_access_code(self) -> str:
        return self._printer_access_code

    @property
    def local_mqtt(self) -> bool:
        return self._local_mqtt

class OTAStart(Message):
    """Message indicating that the OTA process has started."""
    def __init__(self):
        super().__init__()

    def __repr__(self) -> str:
        return super().__repr__() + "(OTAStart)"

class OTAProgress(Message):
    """Message indicating the progress of the OTA process."""
    def __init__(self, progress: int):
        super().__init__()
        self._progress = progress

    @property
    def progress(self) -> int:
        return self._progress

    def __repr__(self) -> str:
        return super().__repr__() + f"(OTAPROGRESS:{self.progress}%)"

class OTAFinish(Message):
    """Message indicating that the OTA process has finished."""
    def __init__(self, success: bool):
        super().__init__()
        self._success = success

    @property
    def success(self) -> bool:
        return self._success

    def __repr__(self) -> str:
        return super().__repr__() + f"(OTAFINISH:{'SUCCESS' if self.success else 'FAILURE'})"

class OTACancel(Message):
    """Cancel the running upgrade of the shelf. The backend answers the shelf's next progress report
    with CANCEL, the shelf then stops and restarts on its current firmware. Responded to with a
    BackendResponse, "No upgrade" if none runs."""
    def __init__(self):
        super().__init__()

class GetOTAState(Message):
    """Message for querying the current OTA state."""
    def __init__(self):
        super().__init__()

class GetOTAStateResponse(Message):
    """Message for responding to GetOTAState with the current OTA state."""
    def __init__(self, in_progress: bool, progress: int|None = None, success: bool|None = None,
                 cancelled: bool = False):
        super().__init__()
        self._in_progress = in_progress
        self._progress = progress
        self._success = success
        self._cancelled = cancelled

    @property
    def cancelled(self) -> bool:
        """The upgrade was cancelled with OTACancel: if in_progress, it ends with the shelf's next
        progress report"""
        return getattr(self, "_cancelled", False)

    @property
    def in_progress(self) -> bool:
        return self._in_progress

    @property
    def progress(self) -> int:
        return 0 if self._progress is None else self._progress

    @property
    def success(self) -> bool|None:
        return self._success


class GetFilamentsMessage(Message):
    """Message for querying the current filaments in the tag database."""
    def __init__(self):
        super().__init__()

class GetFilamentsResponse(Message):
    """Message for responding to GetFilamentsMessage with the current filaments in the tag database."""
    def __init__(self, filaments: list[dict[str, str]]):
        super().__init__()
        self._filaments = filaments

    @property
    def filaments(self) -> list[dict[str, str]]:
        return self._filaments

class UpdateFilamentMessage(Message):
    """Message for updating a filament in the tag database. The filament is identified by its 'id'
    and has the same format as the filaments in GetFilamentsResponse. Responded to with a BackendResponse."""
    def __init__(self, filament: dict[str, Any]):
        super().__init__()
        self._filament = filament

    @property
    def filament(self) -> dict[str, Any]:
        return self._filament

class SetFilamentWeightMessage(Message):
    """Message for setting the remaining filament weight, the empty spool weight and the filament weight
    of the full roll of the filament with tag 'uid'. A weight of None leaves the stored value untouched.
    Responded to with a BackendResponse."""
    def __init__(self, uid: str, weight: int|None, empty_spool_weight: int|None, initial_weight: int|None = None):
        super().__init__()
        self._uid = uid
        self._weight = weight
        self._empty_spool_weight = empty_spool_weight
        self._initial_weight = initial_weight

    @property
    def uid(self) -> str:
        return self._uid

    @property
    def weight(self) -> int|None:
        return self._weight

    @property
    def empty_spool_weight(self) -> int|None:
        return self._empty_spool_weight

    @property
    def initial_weight(self) -> int|None:
        # Not in messages from a client older than this field
        return getattr(self, "_initial_weight", None)

class GetSpoolWeightsMessage(Message):
    """Message for querying the empty spool weights per maker and filament type."""
    def __init__(self):
        super().__init__()

class GetSpoolWeightsResponse(Message):
    """Response to GetSpoolWeightsMessage. Each entry has 'maker', 'type_code' ("" is the maker default) and 'empty_weight'."""
    def __init__(self, spool_weights: list[dict[str, Any]]):
        super().__init__()
        self._spool_weights = spool_weights

    @property
    def spool_weights(self) -> list[dict[str, Any]]:
        return self._spool_weights

class SaveSpoolWeightMessage(Message):
    """Message for saving the empty spool weight of a maker and filament type. If overwrite is False an
    existing value is kept. Responded to with a BackendResponse."""
    def __init__(self, maker: str, type_code: str, empty_weight: int, overwrite: bool):
        super().__init__()
        self._maker = maker
        self._type_code = type_code
        self._empty_weight = empty_weight
        self._overwrite = overwrite

    @property
    def maker(self) -> str:
        return self._maker

    @property
    def type_code(self) -> str:
        return self._type_code

    @property
    def empty_weight(self) -> int:
        return self._empty_weight

    @property
    def overwrite(self) -> bool:
        return self._overwrite

class DeleteFilamentMessage(Message):
    """Message for deleting a filament from the tag database by its 'id'. Responded to with a BackendResponse."""
    def __init__(self, filament_id: int):
        super().__init__()
        self._filament_id = filament_id

    @property
    def filament_id(self) -> int:
        return self._filament_id

"""Messages used for testing below"""

class TestPush(Message):
    """A test message that will cause the server to push a message to the client"""

    def __init__(self):
        super().__init__()

class TestQuit(Message):
    """A test message that will cause the server send the TestQuit messages to all connected clients and then quit"""

    def __init__(self):
        super().__init__()


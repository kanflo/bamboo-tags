from datatypes.shelf import FilamentShelf
from datatypes.amsslot import AMSSlot
from datatypes.tag import Tag
from datatypes.client import Client


class Message:
    """The base class used for messages exchanged between client and server."""
    def __init__(self):
        pass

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
        return super().__repr__() + f"(username={self.username}, password=****)"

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
    """Message indicating the current print job status."""
    def __init__(self, status: str):
        super().__init__()
        self._status = status

    def __repr__(self) -> str:
        return f"{self._status}"

    @property
    def status(self) -> str:
        return self._status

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


"""Messages used for testing below"""

class TestPush(Message):
    """A test message that will cause the server to push a message to the client"""

    def __init__(self):
        super().__init__()

class TestQuit(Message):
    """A test message that will cause the server send the TestQuit messages to all connected clients and then quit"""

    def __init__(self):
        super().__init__()


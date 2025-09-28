from datatypes.shelf import FilamentShelf
from datatypes.amsslot import AMSSlot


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
    """The Hello message sent from client to server to identify itself."""
    def __init__(self, client_name: str):
        super().__init__()
        self._client_name = client_name

    @property
    def client_name(self) -> str:
        return self._client_name

    def __repr__(self) -> str:
        return super().__repr__() + f"(client_name={self.client_name})"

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

class ShelfState(Message):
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
    def __init__(self):
        super().__init__()

    def __repr__(self) -> str:
        return super().__repr__() + "(PrinterConnected)"

class PrinterDisconnected(Message):
    """Message indicating that the printer has disconnected."""
    def __init__(self):
        super().__init__()

    def __repr__(self) -> str:
        return super().__repr__() + "(PrinterDisconnected)"

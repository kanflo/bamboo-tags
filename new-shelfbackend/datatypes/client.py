"""A class that describes a client connected to the backend"""

import time

class Client:
    def __init__(self, addr: tuple[str, int], client_name: str = "Unknown"):
        self._addr: tuple[str, int] = addr
        self._client_name: str = client_name
        self._last_seen: float = time.time()
        self._push_requested: bool = False

    def was_seen(self):
        self._last_seen = time.time()

    @property
    def addr(self) -> tuple[str, int]:
        return self._addr

    @property
    def client_name(self) -> str:
        return self._client_name

    @client_name.setter
    def client_name(self, client_name: str):
        self._client_name = client_name

    @property
    def last_seen(self) -> float:
        return self._last_seen

    @property
    def push_requested(self) -> bool:
        return self._push_requested

    @push_requested.setter
    def push_requested(self, push_requested: bool):
        self._push_requested = push_requested

    def __repr__(self) -> str:
        return f"{self._client_name:15s} last seen: {int(time.time() - self.last_seen)}s ago, push:{'yes' if self.push_requested else 'no'}"
#        return f"{self._client_name:15s} last seen: {time.ctime(self._last_seen)}, push:{'yes' if self.push_requested else 'no'}"

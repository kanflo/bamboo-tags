"""Helpers for the tests: a FilamentBackend without its sockets and threads, and fakes for the shelf"""
import queue

from app_backend import FilamentBackend
from settings import BackendSettings


class StopThread(Exception):
    """Raised by StoppingQueue to end a thread loop under test"""


class StoppingQueue(queue.Queue):
    """A queue whose get() raises StopThread when it is empty instead of waiting"""
    def get(self, block=True, timeout=None):
        if self.empty():
            raise StopThread
        return super().get(block=False)


class FakeReader:
    """Stands in for ReaderAPI, records the LED states set"""
    reader_address = "127.0.0.1:8000"

    def __init__(self, ok: bool = True, named_tags: bool = True):
        self.ok = ok
        self.named_tags = named_tags
        self.leds: list[tuple[int, str]] = []
        self.log_levels: list[str] = []
        # (slot number, data, uid) of the written tags
        self.written: list[tuple[int, str, str|None]] = []

    def writes_named_tags(self) -> bool:
        return self.named_tags

    def write_tag(self, slot_number: int, tag_data: str, uid: str|None = None) -> bool:
        self.written.append((slot_number, tag_data, uid))
        return self.ok

    def set_led(self, slot_number: int, state: str) -> bool:
        self.leds.append((slot_number, state))
        return self.ok

    def set_log_level(self, level: str) -> bool:
        self.log_levels.append(level)
        return self.ok


class FakeShelf:
    esp32_is_connected = False

    def clear_slot_tag(self, slot_index: int):
        pass


def make_backend() -> FilamentBackend:
    """A FilamentBackend with the state the message handling needs, made without __init__ so that
    nothing is listened on or connected to. Sent messages are collected in backend.sent."""
    backend = FilamentBackend.__new__(FilamentBackend)
    backend.led_queue = StoppingQueue()
    backend.reader = FakeReader()
    backend.shelf = FakeShelf()
    backend.clients = {}
    backend.debug_mode = None
    backend.shelf_debug_mode = False
    backend.shelf_health = None
    backend.shelf_health_at = None
    backend.shelf_crash = None
    backend.shelf_counters_reset = None
    backend.reader_counters_reset = None
    backend.settings = BackendSettings()
    backend.ota_in_progress = False
    backend.tag_rewrites = {}
    backend.forget_leds()
    backend.sent = []
    backend.send_message = lambda sock, message: backend.sent.append(message) or True
    return backend


def run_led_thread(backend: FilamentBackend):
    """Send the queued LED states, then return"""
    try:
        backend._led_thread()
    except StopThread:
        pass

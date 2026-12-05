"""Finds shelves on the local network over mDNS.

Each shelf advertises its REST API as a _bambootags._tcp service under its own hostname, eg.
bambootags-a1b2c3.local (see initialise_mdns() in esp32-tags/main/bambootags.c).
"""

import logging
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

SERVICE_TYPE = "_bambootags._tcp.local."
# The port of the shelf REST API, an address without a port gets it (see ReaderAPI)
DEFAULT_PORT = 8000


def find_shelves(timeout: float = 5.0) -> list[str]|None:
    """The addresses of the shelves that answer within timeout seconds, sorted, eg.
    ["bambootags-a1b2c3.local"]. None if the zeroconf package is missing."""
    try:
        from zeroconf import ServiceListener, Zeroconf, ServiceBrowser
    except ImportError:
        logger.warning("The zeroconf package is missing, cannot look for shelves. Run 'make venv'")
        return None

    found: set[str] = set()
    lock = threading.Lock()

    class Listener(ServiceListener):
        def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            info = zc.get_service_info(type_, name, timeout=2000)
            if info is None or not info.server:
                logger.debug(f"No details for the shelf service {name}")
                return
            # The server is the hostname with a trailing dot, eg. "bambootags-a1b2c3.local."
            address = info.server.rstrip(".")
            if info.port != DEFAULT_PORT:
                address = f"{address}:{info.port}"
            with lock:
                found.add(address)

        def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            pass

        def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            pass

    zc = Zeroconf()
    try:
        browser: Any = ServiceBrowser(zc, SERVICE_TYPE, Listener())
        time.sleep(timeout)
        browser.cancel()
    finally:
        zc.close()
    with lock:
        return sorted(found)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(find_shelves())

"""The tray icon of the Windows version, used by app_portable.py. Needs pystray, which only the
Windows build has (see portable/windows/build.ps1). As the macOS menu bar item: the exe has no
window, the icon's menu opens the web app and the data folder and quits."""

import ctypes
import os
import sys
import threading
from pathlib import Path
from typing import Callable

import pystray  # pyright: ignore[reportMissingImports]
from PIL import Image

# Seconds between checks of the services
POLL_INTERVAL = 0.5
ICON_FILE = "BambooTags.ico"


def icon_image() -> Image.Image:
    """The app icon, next to the program in the build (see portable/bambootags.spec), else from
    portable/icons/ of the source"""
    bundled = Path(getattr(sys, "_MEIPASS", "")) / ICON_FILE
    source = Path(__file__).resolve().parent.parent / "portable" / "icons" / ICON_FILE
    # Pillow opens the largest image of the .ico, Windows scales it to the tray
    return Image.open(bundled if bundled.exists() else source)


def run(poll: Callable[[], None], stop: Callable[[], None], url: str, folder: Path):
    """Show the tray icon and call poll now and then, until Quit. Calls stop before returning."""
    quitting = threading.Event()
    polled = threading.Event()  # Set when poll is no longer called

    def open_web_app():
        os.startfile(url)  # pyright: ignore[reportAttributeAccessIssue]

    def show_folder():
        os.startfile(folder)  # pyright: ignore[reportAttributeAccessIssue]

    def quit_app(icon: pystray.Icon):
        quitting.set()
        icon.stop()

    def poll_services(icon: pystray.Icon):
        try:
            icon.visible = True
            while not quitting.wait(POLL_INTERVAL):
                poll()
        finally:
            polled.set()

    menu = pystray.Menu(
        # The default item is chosen by clicking the icon
        pystray.MenuItem("Open Bamboo Tags", open_web_app, default=True),
        pystray.MenuItem("Show Data Folder", show_folder),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Bamboo Tags", quit_app),
    )
    icon = pystray.Icon("BambooTags", icon_image(), f"Bamboo Tags\n{url}", menu)
    try:
        # Runs poll_services in a thread of its own, returns when the icon is stopped
        icon.run(setup=poll_services)
    finally:
        quitting.set()
        # Not stopped while a service is being started
        polled.wait(10)
        stop()


def show_error(title: str, text: str):
    MB_ICONERROR = 0x10
    ctypes.windll.user32.MessageBoxW(None, text, title, MB_ICONERROR)  # pyright: ignore[reportAttributeAccessIssue]

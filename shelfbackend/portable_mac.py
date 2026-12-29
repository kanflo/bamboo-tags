"""The menu bar item of the macOS app, used by app_portable.py. Needs pyobjc-framework-Cocoa, which
only the macOS build has."""

import signal
from pathlib import Path
from typing import Callable

import objc  # pyright: ignore[reportMissingImports]
from AppKit import (  # pyright: ignore[reportMissingImports]
    NSAlert, NSApplication, NSApplicationActivationPolicyAccessory, NSImage, NSMenu, NSMenuItem, NSStatusBar,
    NSVariableStatusItemLength, NSWorkspace,
)
from Foundation import NSURL, NSObject, NSTimer  # pyright: ignore[reportMissingImports]

import portable

# Seconds between checks of the services
POLL_INTERVAL = 0.5
# The icon in points, the menu bar is 22 or higher
ICON_SIZE = 18


class AppDelegate(NSObject):
    """Set poll, stop, url and folder before the app runs"""

    def applicationDidFinishLaunching_(self, _notification):
        menu = NSMenu.alloc().init()
        for title, action, key in (("Open Bamboo Tags", "openWebApp:", "o"),
                                   ("Show Data Folder", "showFolder:", ""),
                                   (None, None, None),
                                   ("Quit Bamboo Tags", "quit:", "q")):
            if title is None:
                menu.addItem_(NSMenuItem.separatorItem())
                continue
            item = menu.addItemWithTitle_action_keyEquivalent_(title, action, key)
            item.setTarget_(self)
        # Kept in self, the item goes away with its last reference
        self.status_item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        icon = NSImage.alloc().initWithContentsOfFile_(str(portable.tray_icon()))
        icon.setSize_((ICON_SIZE, ICON_SIZE))
        self.status_item.button().setImage_(icon)
        self.status_item.button().setToolTip_("Bamboo Tags")
        self.status_item.setMenu_(menu)
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            POLL_INTERVAL, self, "tick:", None, True)

    def tick_(self, _timer):
        # Python also runs its signal handlers here, Cocoa's event loop does not
        self.poll()

    def openWebApp_(self, _sender):
        NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(self.url))

    def showFolder_(self, _sender):
        NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(self.folder))

    def quit_(self, _sender):
        NSApplication.sharedApplication().terminate_(None)

    @objc.typedSelector(b"Z@:@Z")
    def applicationShouldHandleReopen_hasVisibleWindows_(self, _app, _visible):
        """The app was opened again while it runs"""
        self.openWebApp_(None)
        return False

    def applicationWillTerminate_(self, _notification):
        """Quit, or the user logs out"""
        self.stop()


def run(poll: Callable[[], None], stop: Callable[[], None], url: str, folder: Path):
    """Show the menu bar item and call poll now and then. Ends the program after calling stop."""
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    delegate = AppDelegate.alloc().init()
    delegate.poll, delegate.stop, delegate.url, delegate.folder = poll, stop, url, str(folder)
    app.setDelegate_(delegate)
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: app.terminate_(None))
    app.run()


def show_error(title: str, text: str):
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    app.activateIgnoringOtherApps_(True)
    alert = NSAlert.alloc().init()
    alert.setMessageText_(title)
    alert.setInformativeText_(text)
    alert.runModal()

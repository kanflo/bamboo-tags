# -*- coding: utf-8 -*-

"""The filament shelf web app, built with NiceGUI."""

import argparse
import logging
import socket

from nicegui import app, ui

import bambooconfig
import journallog
from bambooconfig import cfg
from webapp.backendlink import link
from webapp.mainpage import MainPage
from webapp.filamentspage import FilamentsPage
from webapp.settingspage import SettingsPage
from webapp.widgets import STATIC_DIR, STATIC_URL

logger = logging.getLogger(__name__)


@ui.page("/")
def main_page():
    MainPage()


@ui.page("/filaments")
async def filaments_page():
    await FilamentsPage().load()


@ui.page("/settings")
def settings_page(choose_shelf: bool = False):
    """choose_shelf opens the shelf address dialog, for the link on the main page"""
    SettingsPage(choose_shelf)


def app_url() -> str:
    """The URL of the app. When listening on all interfaces, the mDNS name of the host."""
    host = cfg.web_address
    if host in ("", "0.0.0.0", "::"):
        host = socket.gethostname()
        if "." not in host:
            host += ".local"
    return f"http://{host}:{cfg.web_port}"


def main():
    parser = argparse.ArgumentParser(description="This is the BambooTags web app")
    parser.add_argument("-v", "--verbose", help="Increase output verbosity", action="store_true")
    parser.add_argument("--short-log", help="Log without file and line number", action="store_true")
    parser.add_argument("-b", "--browser", help="Open the app in a browser", action="store_true")
    parser.add_argument("--reload", help="Restart when the code changes, for development", action="store_true")
    bambooconfig.add_argument(parser)
    args = parser.parse_args()
    level = logging.DEBUG if args.verbose else logging.INFO

    journallog.setup("bambootags-web", level, journallog.SHORT_FORMAT if args.short_log else journallog.LONG_FORMAT)
    bambooconfig.load(args.config)

    logging.info("🔵 Started web app")
    app.add_static_files(STATIC_URL, STATIC_DIR)
    app.on_startup(link.start)
    logger.info(f"Listening on {cfg.web_address}:{cfg.web_port}, open {app_url()}")
    # The icon of a shortcut on a phone's home screen. iOS reads apple-touch-icon, Android the manifest.
    ui.add_head_html(f'''
<link rel="apple-touch-icon" href="{STATIC_URL}/apple-touch-icon.png">
<link rel="manifest" href="{STATIC_URL}/manifest.json">
<meta name="apple-mobile-web-app-title" content="Bamboo Tags">
''', shared=True)
    ui.run(host=cfg.web_address, port=cfg.web_port, title="BambooTags", favicon=STATIC_DIR / "favicon.png",
           show=args.browser, reload=args.reload, show_welcome_message=False)


if __name__ in {"__main__", "__mp_main__"}:
    main()

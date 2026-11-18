# -*- coding: utf-8 -*-

"""The filament shelf web app, built with NiceGUI. Replaces the REMI app (app_remi.py)."""

import argparse
import logging

from nicegui import app, ui

import bambooconfig
import journallog
from bambooconfig import cfg
from webapp.backendlink import link
from webapp.mainpage import MainPage
from webapp.filamentspage import FilamentsPage
from webapp.settingspage import SettingsPage

logger = logging.getLogger(__name__)


@ui.page("/")
def main_page():
    MainPage()


@ui.page("/filaments")
async def filaments_page():
    await FilamentsPage().load()


@ui.page("/settings")
def settings_page():
    SettingsPage()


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
    app.on_startup(link.start)
    logger.info(f"App on http://127.0.0.1:{cfg.web_port}")
    ui.run(host=cfg.web_address, port=cfg.web_port, title="BambooTags", favicon="🎋",
           show=args.browser, reload=args.reload, show_welcome_message=False)


if __name__ in {"__main__", "__mp_main__"}:
    main()

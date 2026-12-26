"""Building blocks shared by the pages of the web app."""

from pathlib import Path
from typing import Any, Callable

from nicegui import ui

from webapp.backendlink import link

PRIMARY_COLOR = "#3a7d44"
# The images of the web app, served by app_web.py
STATIC_DIR = Path(__file__).parent / "static"
STATIC_URL = "/static"

CSS = """
body:not(.body--dark) { background: #f4f5f3; }
.spool { position: relative; border-radius: 9999px; border: 2px solid rgba(0,0,0,0.15);
         display: flex; align-items: center; justify-content: center; }
.body--dark .spool { border-color: rgba(255,255,255,0.25); }
.spool-hole { border-radius: 9999px; background: #fff; border: 2px solid rgba(0,0,0,0.15); }
.body--dark .spool-hole { background: #1d1d1d; border-color: rgba(255,255,255,0.25); }
.spool-empty { border-style: dashed; background: transparent; }
.swatch { width: 100%; height: 100%; display: block; }
.swatch-track { stroke: rgba(0,0,0,0.08); }
.body--dark .swatch-track { stroke: rgba(255,255,255,0.12); }
.swatch-fill { stroke: rgba(0,0,0,0.15); stroke-width: 1.5; }
.body--dark .swatch-fill { stroke: rgba(255,255,255,0.25); }
.remaining-bar { width: 4rem; height: 4px; border-radius: 2px; margin-top: 3px; background: rgba(0,0,0,0.08); overflow: hidden; }
.body--dark .remaining-bar { background: rgba(255,255,255,0.12); }
.remaining-bar > div { height: 100%; border-radius: 2px; }
.header-chip { background: rgba(255, 255, 255, 0.2) !important; }
.header-chip .q-chip__icon { color: inherit; }
.attention-badge { min-height: 12px; height: 12px; width: 12px; padding: 0; top: 3px; right: 3px; border: 2px solid #fff; }
.attention-dot { display: inline-block; width: 10px; height: 10px; border-radius: 9999px; background: var(--q-negative); flex-shrink: 0; }
/* The sides of the header share the room beside the logo equally, which centers it. It moves aside
   for a wide side instead of overlapping it, and is hidden when the title and buttons need the room. */
.header-side { flex: 1 1 0; }
.header-side:last-child { min-width: max-content; }
.header-logo { height: 36px; flex: none; pointer-events: none; }
@media (max-width: 767px) {
  .header-logo { display: none; }
  .header-side:last-child { flex: none; }
}
.slot-card { transition: box-shadow .2s; }
.slot-card:hover { box-shadow: 0 4px 16px rgba(0,0,0,0.12); }
"""


class Frame:
    """What frame() returns: the title label, a row after it and a row on the right side of the header"""
    def __init__(self, title: ui.label, after_title: ui.row, right: ui.row):
        self.title = title
        self.after_title = after_title
        self.right = right


def frame(title: str = "", back: bool = False) -> Frame:
    """The common page frame: colors, header and the backend connection banner"""
    ui.colors(primary=PRIMARY_COLOR)
    ui.dark_mode(None)  # Follow the browser
    ui.add_css(CSS)

    with ui.header(elevated=True).classes("p-0"), ui.column().classes("w-full gap-0"):
        with ui.row().classes("w-full items-center gap-2 no-wrap px-3 py-2"):
            with ui.row().classes("header-side items-center gap-2 no-wrap min-w-0"):
                if back:
                    ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to("/")).props("flat round color=white")
                title_label = ui.label(title).classes("text-h6 ellipsis min-w-0")
                after_title = ui.row().classes("items-center gap-2 no-wrap")
            ui.element("img").props(f'src="{STATIC_URL}/logo.svg" alt="Bamboo Tags"').classes("header-logo")
            right = ui.row().classes("header-side items-center justify-end gap-1 no-wrap")
        banner = ui.label("⚠ Lost connection to the backend, reconnecting…") \
            .classes("w-full bg-negative text-white text-center font-bold p-2")
    banner.visible = link.connection_lost
    ui.timer(0.5, lambda: banner.set_visibility(link.connection_lost))
    return Frame(title_label, after_title, right)


def header_button(label: str, icon: str, on_click: Callable[..., Any]) -> ui.button:
    """A header button that shows only its icon on phones"""
    with ui.button(icon=icon, on_click=on_click).props("flat color=white no-caps") as button:
        ui.label(label).classes("gt-xs ml-1")
    return button


def attention_badge(button: ui.button) -> ui.badge:
    """A red dot on the corner of button, eg. a setting that needs attention. Hidden, set its visibility."""
    with button:
        badge = ui.badge().props("floating rounded color=negative").classes("attention-badge")
    badge.visible = False
    return badge


def attention_dot() -> ui.element:
    """A red dot to put next to a value that needs attention. Hidden, set its visibility."""
    dot = ui.element("span").classes("attention-dot")
    dot.visible = False
    return dot


def content() -> ui.column:
    """The centered column the page content goes in"""
    return ui.column().classes("w-full max-w-5xl mx-auto p-3 sm:p-6 gap-4")


class FormDialog:
    """A dialog with a title, a body for the inputs (use `with dialog.body:`), a status line with
    a spinner and buttons at the bottom. It is deleted when closed."""

    def __init__(self, host: ui.element, title: str, width: str = "30rem"):
        with host:
            self.dialog = ui.dialog()
        self.dialog.on("hide", self._on_hide)
        self.on_closed: list[Callable[[], Any]] = []
        with self.dialog, ui.card().classes("p-5 gap-3").style(f"width: {width}; max-width: 95vw"):
            ui.label(title).classes("text-h6")
            self.body = ui.column().classes("w-full gap-1")
            with ui.row().classes("w-full items-center gap-2 no-wrap min-h-[1.5rem]"):
                self.spinner = ui.spinner(size="sm")
                self.spinner.visible = False
                self.status = ui.label("").classes("text-sm opacity-80")
            with ui.row().classes("w-full items-center gap-2"):
                self.left_buttons = ui.row().classes("gap-2")
                ui.space()
                self.buttons = ui.row().classes("gap-2")
        self._all_buttons: list[ui.button] = []

    def _on_hide(self):
        for handler in self.on_closed:
            handler()
        self.dialog.delete()

    def open(self):
        self.dialog.open()

    def close(self):
        self.dialog.close()

    def add_button(self, label: str, on_click: Callable[..., Any], primary: bool = False, left: bool = False, color: str|None = None) -> ui.button:
        with self.left_buttons if left else self.buttons:
            button = ui.button(label, on_click=on_click).props("no-caps" + ("" if primary else " flat"))
            if color is not None:
                button.props(f"color={color}")
        self._all_buttons.append(button)
        return button

    def add_close_button(self, label: str = "Cancel") -> ui.button:
        return self.add_button(label, self.close)

    def busy(self, message: str):
        """Show a spinner and a message, the user cannot close the dialog by clicking outside it"""
        self.spinner.visible = True
        self.status.text = message
        self.dialog.props("persistent")

    def done(self, message: str = ""):
        self.spinner.visible = False
        self.status.text = message
        self.dialog.props(remove="persistent")

    def set_buttons_enabled(self, enabled: bool):
        for button in self._all_buttons:
            button.set_enabled(enabled)


class Quiet:
    """Set the value of inputs without triggering their change handlers, which in NiceGUI are also
    called when the value is set from code. Handlers return early `if quiet.active`."""

    def __init__(self):
        self.active = False

    def set(self, element: Any, value: Any):
        if element.value == value:
            return
        self.active = True
        try:
            element.value = value
        finally:
            self.active = False


def setting_item(label: str, value: str = "...", on_click: Callable[..., Any]|None = None) -> tuple[ui.item, ui.label]:
    """A row in a settings list, clickable with a chevron if on_click is given. Returns the item and the value label."""
    with ui.item(on_click=on_click).classes("px-4") as item:
        with ui.item_section():
            ui.item_label(label)
        with ui.item_section().props("side"):
            value_label = ui.label(value).classes("text-right")
        if on_click is not None:
            with ui.item_section().props("side"):
                ui.icon("chevron_right")
    if on_click is None:
        item.props(remove="clickable")
    return item, value_label

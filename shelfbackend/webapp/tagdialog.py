"""The dialog for writing a tag in a slot"""

import json
import logging
from typing import Any

from nicegui import run, ui

from bambooconfig import cfg
from safefile import write_atomically
from datatypes.filamenttemps import bed_temperatures, nozzle_temperatures, temperature_warnings
from datatypes.tag import Tag, TemperatureRange, format_temperature, parse_temperature
import messages
from webapp.backendlink import link
from webapp.common import FRESH_ROLL_FILAMENT_WEIGHT, MAX_TAG_DATA_BYTES, get_spool_weights, lookup_spool_weight, tag_bytes, write_tag
from webapp.widgets import FormDialog, Quiet

logger = logging.getLogger(__name__)


def _load_last_tag_file() -> dict[str, Any]:
    try:
        with open(cfg.last_tag_file, "r") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        logger.warning(f"{cfg.last_tag_file} is corrupted, starting without the last tag: {e}")
        return {}
    return data if isinstance(data, dict) else {}


def _load_last_tag() -> Tag|None:
    """The last written tag, offered when writing the next one"""
    data = _load_last_tag_file()
    if not data:
        return None
    tag = Tag(data.get("uid", "0"))
    tag.data = data.get("data", "")
    return tag


def _save_last_tag(tag: Tag):
    """Save the written tag, the next new tag starts from it"""
    write_atomically(cfg.last_tag_file, json.dumps({"uid": tag.uid, "data": tag.data}, indent=2) + "\n")


# The nozzle diameters with a K factor input, the common Bambu nozzles
K_NOZZLES: list[float] = [0.2, 0.4, 0.6, 0.8]
# Limits of the inputs
MAX_TEMPERATURE = 400
MAX_K = 2.0


def _float(value: Any) -> float|None:
    """The value of a number input with decimals, None if empty"""
    if value is None or str(value).strip() == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _temperature(value: Any) -> TemperatureRange|None:
    """The temperature or range of a temperature input, None if empty. Raises ValueError."""
    if value is None or str(value).strip() == "":
        return None
    return parse_temperature(str(value))


def _temperature_or_none(value: Any) -> TemperatureRange|None:
    """The temperature or range of a temperature input, None if empty or not readable"""
    try:
        return _temperature(value)
    except ValueError:
        return None


def _int(value: Any) -> int|None:
    """The value of a number input, None if empty"""
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


class TagDialog:
    """Edit and write the tag in a slot. For a new (unwritten) tag, the weights can be entered too."""

    def __init__(self, host: ui.element, slot_index: int, tag: Tag):
        self.slot_index = slot_index
        self.fresh_tag: bool = not tag.is_valid
        self.tag = Tag("0")  # Illegal UID, set by copy()
        self.tag.copy(tag)
        self.quiet = Quiet()
        self.spool_weights: list[dict[str, Any]] = []
        self.spool_weight_edited = False
        # The total weight is prefilled from filament and spool weight until the user edits it
        self.total_weight_edited = False

        self.filaments: dict[str, str] = Tag.read_filaments()
        options = sorted(self.filaments.values())
        if self.tag.type_code != "" and self.tag.type_code not in self.filaments:
            # In case our filament list is out of sync
            options.insert(0, f"Unknown ({self.tag.type_code})")

        old_tag = _load_last_tag()
        if self.fresh_tag and old_tag is not None:
            # Start from the previously written tag, the next spool is often the same filament
            self.tag.maker = old_tag.maker
            self.tag.type_code = old_tag.type_code
            self.tag.nozzle_temp = old_tag.nozzle_temp
            self.tag.bed_temp = old_tag.bed_temp
            self.tag.chamber_temp = old_tag.chamber_temp
            self.tag.k_factors = old_tag.k_factors

        color_code = self.tag.color_code or "000000"
        color_code = f"#{color_code[:6]}"
        if self.tag.type_code in self.filaments:
            selected = self.filaments[self.tag.type_code]
        elif self.tag.type_code != "":
            selected = f"Unknown ({self.tag.type_code})"
        else:
            selected = "Generic PLA" if "Generic PLA" in options else options[0]

        self.d = FormDialog(host, f"{'Write new' if self.fresh_tag else 'Edit'} filament in slot {slot_index+1}", width="34rem")
        with self.d.body:
            self.type = ui.select(options, label="Filament type", value=selected, with_input=True,
                                  on_change=self._on_maker_or_type_changed).classes("w-full")
            self.maker = ui.input("Maker", value=self.tag.maker, on_change=self._on_maker_or_type_changed).classes("w-full")
            with ui.row().classes("w-full gap-3 no-wrap"):
                self.color_name = ui.input("Color", value=self.tag.color_name,
                                           on_change=self._update_size).classes("flex-1")
                self.color = ui.color_input("Color code", value=color_code, preview=True).classes("w-40")

            ui.label("Temperatures (°C)").classes("text-subtitle2 mt-2")
            with ui.element("div").classes("grid grid-cols-3 gap-x-3 w-full"):
                self.nozzle = self._temperature_input("Nozzle", self.tag.nozzle_temp)
                self.bed = self._temperature_input("Bed", self.tag.bed_temp)
                self.chamber = self._temperature_input("Chamber", self.tag.chamber_temp)
            self.temperature_hint = ui.label("").classes("text-xs opacity-70")
            self.temperature_warning = ui.label("").classes("text-xs text-warning whitespace-pre-line")
            ui.label("Pressure advance K factor, per nozzle diameter").classes("text-subtitle2 mt-2")
            k_factors = self.tag.k_factors
            with ui.element("div").classes("grid grid-cols-2 sm:grid-cols-4 gap-x-3 w-full"):
                self.k_inputs: dict[float, ui.number] = {
                    nozzle: self._number(f"{nozzle} mm", k_factors.get(nozzle), 3) for nozzle in K_NOZZLES
                }
            self.size_label = ui.label("").classes("text-xs opacity-70")
            if self.fresh_tag:
                ui.separator().classes("my-2")
                # On by default, most new tags go on new rolls
                self.fresh_roll = ui.switch("Fresh roll", value=True, on_change=self._on_fresh_roll_changed)
                with ui.element("div").classes("grid grid-cols-1 sm:grid-cols-3 gap-3 w-full"):
                    self.total_weight = ui.number("Total weight (g)", min=0, precision=0,
                                                  on_change=self._on_total_weight_changed)
                    self.filament_weight = ui.number("Filament weight (g)", min=0, precision=0,
                                                     on_change=lambda: self._update_weights())
                    self.spool_weight = ui.number("Spool weight (g)", min=0, precision=0,
                                                  on_change=self._on_spool_weight_changed)
                self._on_fresh_roll_changed()
                ui.label("For a fresh roll, weigh it to learn the weight of the empty spool.").classes("text-xs opacity-70")
        self.d.add_close_button()
        self.save_button = self.d.add_button("Write tag", self.save, primary=True)
        self._update_size()

    def _temperature_input(self, label: str, value: TemperatureRange|None) -> ui.input:
        """A text input for a temperature or a range"""
        return ui.input(label, value=format_temperature(value), on_change=self._update_size)

    def _number(self, label: str, value: float|None, decimals: int) -> ui.number:
        """A number input that updates the size of the tag data"""
        return ui.number(label, value=value, min=0, precision=decimals, on_change=self._update_size)

    def _edited_tag(self) -> Tag:
        """A copy of the tag with the values of the dialog"""
        tag = Tag("0")
        tag.copy(self.tag)
        # The format of the color code is RRGGBBAA, the color input has no alpha
        tag.color_code = str(self.color.value or "#000000").lower().replace("#", "")[:6] + "ff"
        tag.color_name = str(self.color_name.value)
        tag.maker = str(self.maker.value)
        tag.type_code = self._selected_type_code()
        tag.nozzle_temp = _temperature_or_none(self.nozzle.value)
        tag.bed_temp = _temperature_or_none(self.bed.value)
        tag.chamber_temp = _temperature_or_none(self.chamber.value)
        # K factors of other nozzle diameters on the tag are kept
        k_factors = tag.k_factors
        for nozzle, element in self.k_inputs.items():
            k = _float(element.value)
            if k is None:
                k_factors.pop(nozzle, None)
            else:
                k_factors[nozzle] = k
        tag.k_factors = k_factors
        return tag

    def _validate(self) -> str|None:
        """An error message for values that cannot be written, or None"""
        for name, element in [("nozzle", self.nozzle), ("bed", self.bed), ("chamber", self.chamber)]:
            try:
                temperature = _temperature(element.value)
            except ValueError:
                return f"The {name} temperature must be a temperature or a range, eg. 190-230"
            if temperature is None:
                continue
            low, high = temperature
            if not 0 < low <= MAX_TEMPERATURE or not 0 < high <= MAX_TEMPERATURE:
                return f"The {name} temperature must be between 1 and {MAX_TEMPERATURE} °C"
            if low > high:
                return f"The {name} temperature range goes down, write the lowest first"
        for nozzle, element in self.k_inputs.items():
            k = _float(element.value)
            if k is not None and not 0 < k <= MAX_K:
                return f"The K factor for {nozzle} mm must be between 0 and {MAX_K}"
        return None

    def _update_size(self):
        """Show how much of the tag the data takes"""
        if not hasattr(self, "size_label"):
            # Called while the dialog is being built
            return
        self._update_temperature_hints()
        size = tag_bytes(self._edited_tag())
        self.size_label.text = f"{size} of {MAX_TAG_DATA_BYTES} bytes on the tag"
        self.size_label.classes(replace="text-xs " + ("text-negative" if size > MAX_TAG_DATA_BYTES else "opacity-70"))

    def _update_temperature_hints(self):
        """Show the usual ranges of the filament, and warn about temperatures outside them"""
        type_code = self._selected_type_code()
        usual = [f"{name} {format_temperature(known)}" for name, known in
                 [("nozzle", nozzle_temperatures(type_code)), ("bed", bed_temperatures(type_code))] if known is not None]
        self.temperature_hint.text = "A temperature or a range, eg. 190-230." + \
            (f" Usual for {self.type.value}: {', '.join(usual)} °C." if usual else "")
        warnings = temperature_warnings(type_code, _temperature_or_none(self.nozzle.value),
                                        _temperature_or_none(self.bed.value), _temperature_or_none(self.chamber.value))
        self.temperature_warning.text = "\n".join(warnings)
        self.temperature_warning.set_visibility(bool(warnings))

    async def open(self):
        self.d.open()
        if self.fresh_tag:
            self.spool_weights = await run.io_bound(get_spool_weights, link.client)
            self.quiet.set(self.spool_weight, lookup_spool_weight(self.spool_weights, self.tag.maker, self._selected_type_code()))
            # A fresh roll gets its total weight from the spool weight
            self._update_weights()

    def _selected_type_code(self) -> str:
        name = str(self.type.value)
        for code, description in self.filaments.items():
            if description == name:
                return code
        return self.tag.type_code

    def _on_fresh_roll_changed(self):
        self.total_weight.set_enabled(self.fresh_roll.value)
        if self.fresh_roll.value:
            self.quiet.set(self.filament_weight, FRESH_ROLL_FILAMENT_WEIGHT)
            self._update_weights()

    def _on_total_weight_changed(self):
        if self.quiet.active:
            return
        self.total_weight_edited = True
        self._update_weights()

    def _on_spool_weight_changed(self):
        if self.quiet.active:
            return
        self.spool_weight_edited = True
        # The spool weight was entered by hand, derive the total weight from it
        self.total_weight_edited = False
        self._update_weights()

    def _on_maker_or_type_changed(self):
        """Follow the known spool weight for the maker and filament type unless the user has edited it"""
        self._update_size()
        if not self.fresh_tag or self.spool_weight_edited:
            return
        self.quiet.set(self.spool_weight, lookup_spool_weight(self.spool_weights, str(self.maker.value), self._selected_type_code()))
        self._update_weights()

    def _update_weights(self):
        """For a fresh roll, prefill the total weight from the filament and known spool weight, or once
        the user has entered the total weight, compute the spool weight as total minus filament weight"""
        if self.quiet.active or not self.fresh_tag or not self.fresh_roll.value:
            return
        filament = _int(self.filament_weight.value)
        if filament is None:
            return
        if not self.total_weight_edited:
            spool = _int(self.spool_weight.value)
            if spool is not None:
                self.quiet.set(self.total_weight, filament + spool)
            return
        total = _int(self.total_weight.value)
        if total is None or total < filament:
            return
        self.quiet.set(self.spool_weight, total - filament)
        # A measured spool weight, save it to the spool weight table
        self.spool_weight_edited = True

    async def save(self):
        error = self._validate()
        if error is not None:
            self.d.done(error)
            return
        self.d.set_buttons_enabled(False)
        self.d.busy("Writing filament tag...")

        self.tag = self._edited_tag()
        filament_weight = _int(self.filament_weight.value) if self.fresh_tag else None
        spool_weight = _int(self.spool_weight.value) if self.fresh_tag else None
        # The filament weight of a fresh roll is what 100% left means
        initial_weight = filament_weight if self.fresh_tag and self.fresh_roll.value else None

        logger.info(f"Writing tag {self.tag} in slot {self.slot_index+1}")
        try:
            error = await run.io_bound(write_tag, link.client, self.slot_index, self.tag)
        except Exception as e:
            logger.error("Error writing tag", exc_info=e)
            error = "Failed to write tag"
        if error is not None:
            self.d.done(error)
            self.d.set_buttons_enabled(True)
            return

        _save_last_tag(self.tag)
        published: bool = await run.io_bound(self._publish, filament_weight, spool_weight, initial_weight)
        self.d.close()
        if published:
            ui.notify(f"Wrote the tag in slot {self.slot_index+1}", type="positive")
        else:
            # Newer shelf firmware reports the written tag to the backend too
            ui.notify(f"Wrote the tag in slot {self.slot_index+1}, but the backend did not answer. "
                      "The printer gets the filament when the backend hears about the tag from the shelf.", type="warning")

    def _publish(self, filament_weight: int|None, spool_weight: int|None, initial_weight: int|None) -> bool:
        """Let the backend know about the new tag, which it sends to the printer, and save the
        weights. False if the backend did not take the tag."""
        client = link.client
        response = client.exchange_message(messages.TagFound(self.slot_index, self.tag))
        published: bool = isinstance(response, messages.BackendResponse) and response.status == "OK"
        if published:
            logger.info(f"Published tag to backend: {response}")
        else:
            logger.warning(f"The backend did not take the written tag: {response}")
        if filament_weight is not None or spool_weight is not None:
            response = client.exchange_message(messages.SetFilamentWeightMessage(self.tag.uid, filament_weight, spool_weight, initial_weight))
            logger.info(f"Saved filament weight {filament_weight}g, spool weight {spool_weight}g: {response}")
        known = lookup_spool_weight(self.spool_weights, self.tag.maker, self.tag.type_code)
        if self.spool_weight_edited and spool_weight is not None and spool_weight != known and len(self.tag.maker.strip()) > 0:
            response = client.exchange_message(messages.SaveSpoolWeightMessage(self.tag.maker, self.tag.type_code, spool_weight, True))
            logger.info(f"Saved spool weight {self.tag.maker}/{self.tag.type_code} = {spool_weight}g: {response}")
        return published

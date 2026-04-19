
class AMSSlot():
    """A single AMS slot in the connected printer."""
    def __init__(self, tray_id: int, tray_loaded: bool, filament_type_code: str, filament_type: str, filament_name: str, filament_color: str):
        self._tray_id: int = tray_id  # Tray ID (0..3)
        self._tray_loaded: bool = tray_loaded
        self._filament_type_code: str = filament_type_code
        self._filament_type: str = filament_type
        self._filament_name: str = filament_name
        self._filament_color: str = filament_color
        self._last_update: float = 0

    def __repr__(self) -> str:
        return f"Tray_id={self._tray_id}, loaded={self._tray_loaded}, type_code={self._filament_type_code}, filament_name={self._filament_name}, color={self._filament_color}"

    @property
    def tray_id(self) -> int:
        return self._tray_id

    @property
    def tray_loaded(self) -> bool:
        return self._tray_loaded

    @property
    def filament_type_code(self) -> str:
        return self._filament_type_code

    @property
    def filament_type(self) -> str:
        return self._filament_type

    @property
    def filament_name(self) -> str:
        return self._filament_name

    @property
    def filament_color(self) -> str:
        return self._filament_color

    @property
    def last_update(self) -> float:
        return self._last_update

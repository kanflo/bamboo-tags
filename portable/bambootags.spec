# PyInstaller spec of the portable version, for the system it is run on. Run by windows/build.ps1,
# by hand:
#   pyinstaller portable/bambootags.spec --distpath DIR --workpath DIR
import os
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).parent
SOURCE = ROOT / "shelfbackend"
BAMBU_LAB = SOURCE / "ha-bambulab" / "custom_components" / "bambu_lab"
if not (BAMBU_LAB / "pybambu").is_dir():
    raise SystemExit("The ha-bambulab submodule is missing, run: git submodule update --init shelfbackend/ha-bambulab")

MAC = sys.platform == "darwin"
WINDOWS = sys.platform == "win32"
# Made by icons/make_icons.py
ICONS = ROOT / "portable" / "icons"
VERSION = os.environ.get("BAMBOOTAGS_VERSION", "development build")

# The source is copied with a real pybambu folder: Git for Windows may check out the symlink as a
# text file. The bambu_lab folder cannot be on the module path instead, its select.py would hide
# Python's select module.
stage = Path(workpath) / "stage"
shutil.rmtree(stage, ignore_errors=True)
stage.mkdir(parents=True)
for file in SOURCE.glob("*.py"):
    shutil.copy(file, stage)
no_cache = shutil.ignore_patterns("__pycache__", "mock_data")
for folder in ("datatypes", "webapp"):
    shutil.copytree(SOURCE / folder, stage / folder, ignore=no_cache)
shutil.copytree(BAMBU_LAB / "pybambu", stage / "pybambu", ignore=no_cache)
(stage / "version.txt").write_text(VERSION, encoding="utf-8")

datas = [
    (str(stage / "version.txt"), "."),
    (str(ROOT / "system" / "bambootags.conf"), "."),
    (str(stage / "webapp" / "static"), "webapp/static"),
    # The menu bar item or tray icon, see portable.tray_icon()
    (str(ICONS / "TrayIcon.png"), "."),
    # Read from the folder above pybambu, as in ha-bambulab
    (str(BAMBU_LAB / "filaments_detail.json"), "."),
    (str(BAMBU_LAB / "manifest.json"), "."),
]
# The data files of pybambu, eg. filaments.json, the certificates and the error texts
for file in (stage / "pybambu").rglob("*"):
    if file.is_file() and file.suffix != ".py":
        datas.append((str(file), str(file.parent.relative_to(stage))))

# NiceGUI has its JavaScript in the package and imports its elements when they are used
nicegui_datas, binaries, hiddenimports = collect_all("nicegui")
if WINDOWS:
    # For the tray icon, see portable_win.py. pystray picks its backend when it is imported.
    hiddenimports.append("pystray._win32")

a = Analysis(
    [str(stage / "app_portable.py")],
    pathex=[str(stage)],
    datas=datas + nicegui_datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest"],
)
exe = EXE(
    PYZ(a.pure), a.scripts, [("X utf8", None, "OPTION")],
    exclude_binaries=True,
    name="BambooTags",
    # No window: the Windows exe has a tray icon (portable_win.py), the macOS app a menu bar item
    # (portable_mac.py)
    console=False,
    icon=str(ICONS / "BambooTags.ico") if WINDOWS else None,
    # The identity of a certificate in the keychain, see macos/Makefile. Else signed ad hoc.
    codesign_identity=os.environ.get("BAMBOOTAGS_CODESIGN_IDENTITY") or None,
    # Needed by Python with the hardened runtime, which PyInstaller turns on with an identity
    entitlements_file=str(ROOT / "portable" / "macos" / "entitlements.plist") if MAC else None,
    upx=False,
)
folder = COLLECT(exe, a.binaries, a.datas, name="BambooTags", upx=False)

if MAC:
    BUNDLE(
        folder,
        name="BambooTags.app",
        icon=str(ICONS / "BambooTags.icns"),
        bundle_identifier="se.kanflo.bambootags",
        info_plist={
            "CFBundleDisplayName": "Bamboo Tags",
            "CFBundleGetInfoString": VERSION,
            # Only in the menu bar, not in the Dock
            "LSUIElement": True,
            # The services must run on while no window is shown
            "LSAppNapIsDisabled": True,
            # macOS asks before a program may use the local network
            "NSLocalNetworkUsageDescription": "Bamboo Tags talks to the filament shelf and the printer on your network.",
            "NSBonjourServices": ["_bambootags._tcp"],
        },
    )

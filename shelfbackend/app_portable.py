"""The portable version: one program that runs all services, for computers without systemd.

portable/ has the build files, of BambooTags.exe for Windows and BambooTags.app for macOS. The
config file, data and logs are in the folder of the exe, or for the macOS app in
~/Library/Application Support/BambooTags. Started without --service it is the launcher, which starts itself once per service, starts
a service again if it stops and opens the web app in the browser.

The services stop when the launcher does, however it ends: each has a connection to the launcher
and exits when that is closed.
"""

import argparse
import configparser
import logging
import multiprocessing
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, BinaryIO, Callable

import bambooconfig
import journallog
import portable
from bambooconfig import cfg

logger = logging.getLogger("launcher")

CONFIG_FILE = "bambootags.conf"
LOCK_FILE = "launcher.lock"
# Started in this order, the others wait for the backend
SERVICES: list[str] = ["backend", "rest", "printer", "web", "shelflog"]
# Seconds before a service that stopped is started again, as RestartSec in system/systemd/
RESTART_DELAY = 5.0
# Seconds the services get to stop
STOP_TIMEOUT = 5.0
# Seconds to wait for the web app before giving up on opening the browser
WEB_START_TIMEOUT = 60.0

FROZEN: bool = getattr(sys, "frozen", False)
# The macOS app has a menu bar item instead of a terminal window, see portable_mac.py
MAC_APP: bool = FROZEN and sys.platform == "darwin"
# The Windows exe has a tray icon instead of a console window, see portable_win.py
WIN_APP: bool = FROZEN and sys.platform == "win32"
MAC_FOLDER = "~/Library/Application Support/BambooTags"


class LauncherError(Exception):
    """The services cannot be started, the message is for the user"""


def default_folder() -> Path:
    """The folder of the exe, or of this file when run from the source. Not in the macOS app: it is
    replaced as a whole by an upgrade, and macOS may run it from a read-only place."""
    if MAC_APP:
        return Path(MAC_FOLDER).expanduser()
    return Path(sys.executable if FROZEN else __file__).resolve().parent


def sample_config() -> Path:
    source = Path(__file__).resolve().parent
    return source / CONFIG_FILE if FROZEN else source.parent / "system" / CONFIG_FILE


# The services

def service_main(service: str) -> Callable[[], None]:
    """The main function of a service. Imported here, each process only needs its own. Written out
    so that PyInstaller finds them."""
    if service == "backend":
        import app_backend as app
    elif service == "rest":
        import app_rest as app
    elif service == "printer":
        import app_printer as app
    elif service == "web":
        import app_web as app
    elif service == "shelflog":
        import app_shelflog as app
    else:
        raise ValueError(f"Unknown service {service}")
    return app.main


def follow_launcher(port: int):
    """Exit when the launcher does. The connection closes also if it is killed."""
    connection = socket.create_connection(("127.0.0.1", port), timeout=10)
    connection.settimeout(None)

    def wait():
        try:
            while connection.recv(1):
                pass
        except OSError:
            pass
        # As systemd's SIGTERM: files are saved atomically and the database is transactional
        os._exit(0)

    threading.Thread(target=wait, name="follow-launcher", daemon=True).start()


def run_service(service: str, config: str):
    port = os.environ.get(portable.LAUNCHER_PORT_VARIABLE)
    if port is not None:
        follow_launcher(int(port))
    sys.argv = [f"app_{service}.py", "--config", config]
    service_main(service)()


# The launcher

def lock(path: Path) -> BinaryIO|None:
    """Lock the file for as long as it is open, None if another launcher has it"""
    file = open(path, "a+b")
    try:
        if sys.platform == "win32":
            import msvcrt
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        file.close()
        return None
    return file


def port_is_free(address: str, port: int, kind: socket.SocketKind = socket.SOCK_STREAM) -> bool:
    with socket.socket(socket.AF_INET, kind) as s:
        if sys.platform == "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        elif kind == socket.SOCK_STREAM:
            # Not in use because of connections that were just closed
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((address, port))
        except OSError:
            return False
    return True


def busy_ports() -> list[str]:
    """The ports of the config that cannot be listened on, eg. "8080 (web)" """
    ports = [("backend", cfg.backend_host, cfg.backend_port, socket.SOCK_STREAM),
             ("rest", cfg.rest_address, cfg.rest_port, socket.SOCK_STREAM),
             ("web", cfg.web_address, cfg.web_port, socket.SOCK_STREAM),
             ("shelflog", cfg.shelflog_address, cfg.shelflog_port, socket.SOCK_DGRAM)]
    return [f"{port} ({section})" for section, address, port, kind in ports if not port_is_free(address, port, kind)]


def web_host() -> str:
    """The address of the web app on this computer"""
    return "localhost" if cfg.web_address in ("", "0.0.0.0", "::") else cfg.web_address


def web_url() -> str:
    return f"http://{web_host()}:{cfg.web_port}"


def prepare_folder(folder: Path) -> Path:
    """Make folder the working directory, which the paths in the config are relative to, load the
    config, made from the sample if missing, and create the folders. Returns the config file."""
    config = folder / CONFIG_FILE
    try:
        if MAC_APP:
            folder.mkdir(parents=True, exist_ok=True)
        os.chdir(folder)
        if not config.exists():
            shutil.copyfile(sample_config(), config)
        bambooconfig.load(str(config))
        os.makedirs(cfg.log_dir, exist_ok=True)
        for used in (cfg.data_dir, cfg.log_dir):
            # os.access() does not tell on Windows
            test = Path(used) / ".write-test"
            test.write_bytes(b"")
            test.unlink()
    except OSError as e:
        raise LauncherError(f"Cannot write to {e.filename or folder}: {e.strerror}.\n" +
                            ("Check the permissions of the folder." if MAC_APP else
                               "Move the BambooTags folder to a place you can write to, eg. C:\\BambooTags.")) from e
    except (ValueError, configparser.Error) as e:
        raise LauncherError(f"There is an error in {config}:\n{e}") from e
    return config


class Launcher:
    """Runs the services until stop()"""

    def __init__(self, commands: dict[str, list[str]], log_dir: str, restart_delay: float = RESTART_DELAY):
        self.commands = commands
        self.log_dir = os.path.abspath(log_dir)
        self.restart_delay = restart_delay
        self.processes: dict[str, subprocess.Popen[bytes]] = {}
        # When to start the services that are not running (time.monotonic())
        self.start_at: dict[str, float] = {service: 0.0 for service in commands}
        # The services connect to this, see follow_launcher()
        self.server = socket.create_server(("127.0.0.1", 0))
        self.connections: list[socket.socket] = []
        threading.Thread(target=self._accept, name="services", daemon=True).start()

    def _accept(self):
        while True:
            try:
                connection, _ = self.server.accept()
            except OSError:
                # Closed by stop()
                return
            self.connections.append(connection)

    def _start(self, service: str):
        env = {**os.environ, portable.LOG_DIR_VARIABLE: self.log_dir,
               portable.LAUNCHER_PORT_VARIABLE: str(self.server.getsockname()[1]), "PYTHONUNBUFFERED": "1"}
        options: dict[str, Any] = {}
        if sys.platform == "win32":
            # Not in the launcher's window, where Ctrl+C would stop them before the launcher knows
            options["creationflags"] = subprocess.CREATE_NO_WINDOW
        else:
            options["start_new_session"] = True
        process = subprocess.Popen(self.commands[service], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, **options)
        self.processes[service] = process
        threading.Thread(target=self._log_output, args=(service, process), name=f"{service}-output", daemon=True).start()
        logger.info(f"Started {service}, process {process.pid}")

    def _log_output(self, service: str, process: subprocess.Popen[bytes]):
        """What a service prints is not in its log file, eg. the traceback of a crash"""
        assert process.stdout is not None
        for line in process.stdout:
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                logger.info(f"[{service}] {text}")

    def poll(self):
        """Start the services that are not running, call this now and then"""
        for service in self.commands:
            process = self.processes.get(service)
            if process is not None:
                if process.poll() is None:
                    continue
                logger.error(f"{service} stopped with exit code {process.returncode}, "
                             f"starting it again in {self.restart_delay:g} seconds")
                del self.processes[service]
                self.start_at[service] = time.monotonic() + self.restart_delay
            if time.monotonic() >= self.start_at[service]:
                try:
                    self._start(service)
                except OSError as e:
                    logger.error(f"Cannot start {service}: {e}")
                    self.start_at[service] = time.monotonic() + self.restart_delay

    def stop(self):
        logger.info("Stopping")
        self.server.close()
        for process in self.processes.values():
            process.terminate()
        deadline = time.monotonic() + STOP_TIMEOUT
        for service, process in self.processes.items():
            try:
                process.wait(max(0.0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                logger.warning(f"{service} did not stop, killing it")
                process.kill()
                process.wait()
        for connection in self.connections:
            connection.close()


def open_browser_when_ready():
    deadline = time.monotonic() + WEB_START_TIMEOUT
    while time.monotonic() < deadline:
        try:
            socket.create_connection((web_host(), cfg.web_port), timeout=1).close()
        except OSError:
            time.sleep(0.5)
            continue
        webbrowser.open(web_url())
        return
    logger.error("The web app did not start, not opening the browser")


def launch(folder: Path, browser: bool):
    # The first start in this folder, the config file is made from the sample
    first_start = not (folder / CONFIG_FILE).exists()
    config = prepare_folder(folder)
    lock_file = lock(Path(cfg.log_dir) / LOCK_FILE)
    if lock_file is None:
        print(f"Bamboo Tags is already running, see {web_url()}")
        if browser:
            webbrowser.open(web_url())
        return
    with lock_file:
        busy = busy_ports()
        if busy:
            raise LauncherError(f"These ports are used by another program: {', '.join(busy)}.\n"
                                f"Close that program, or change the ports in {config}.")
        logging.getLogger().setLevel(logging.INFO)
        journallog.add_log_file(cfg.log_dir, "launcher", journallog.SHORT_FORMAT)
        logger.info(f"Bamboo Tags {portable.build_version()} in {folder}")

        program = [sys.executable] if FROZEN else [sys.executable, "-X", "utf8", os.path.abspath(__file__)]
        launcher = Launcher({s: [*program, "--service", s, "--config", str(config)] for s in SERVICES}, cfg.log_dir)
        print(f"Bamboo Tags is running.\n\n"
              f"  Web app:  {web_url()}\n"
              f"  Data:     {os.path.abspath(cfg.data_dir)}\n"
              f"  Logs:     {os.path.abspath(cfg.log_dir)}\n\n"
              f"Press Ctrl+C to stop.", flush=True)
        if browser:
            threading.Thread(target=open_browser_when_ready, name="browser", daemon=True).start()
        if MAC_APP:
            import portable_mac
            # Does not return, the program ends with the app
            portable_mac.run(launcher.poll, launcher.stop, web_url(), folder)
        if WIN_APP:
            import portable_win
            # Returns after Quit, having stopped the services
            portable_win.run(launcher.poll, launcher.stop, web_url(), folder, first_start)
            return
        try:
            while True:
                launcher.poll()
                time.sleep(0.5)
        except KeyboardInterrupt:
            print("Stopping")
        finally:
            launcher.stop()


def main():
    parser = argparse.ArgumentParser(description="Runs all Bamboo Tags services")
    parser.add_argument("--folder", type=Path, default=default_folder(),
                        help="The folder of the config file, data and logs (default: the folder of the program)")
    parser.add_argument("--no-browser", help="Do not open the web app in the browser", action="store_true")
    parser.add_argument("--service", choices=SERVICES, help=argparse.SUPPRESS)
    parser.add_argument("--config", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.service is not None:
        run_service(args.service, args.config)
        return
    try:
        launch(args.folder.resolve(), not args.no_browser)
    except LauncherError as e:
        print(f"Bamboo Tags cannot start.\n\n{e}", file=sys.stderr)
        if MAC_APP:
            import portable_mac
            portable_mac.show_error("Bamboo Tags cannot start", str(e))
        elif WIN_APP:
            import portable_win
            portable_win.show_error("Bamboo Tags cannot start", str(e))
        sys.exit(1)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()

import argparse
import select
import sys
import time
import logging
import messages
from collections.abc import Callable


from client import ShelfClient, set_debug_mode
import bambooconfig
from datatypes.amsslot import AMSSlot
from datatypes.tag import Tag


logger = logging.getLogger(__name__)


def spinning_cursor():
    while True:
        for cursor in "⢿⣻⣽⣾⣷⣯⣟⡿":
            yield cursor

class Command:
    def __init__(self, command: list[str], help: str, func: Callable):
        self.command = command
        self.help = help
        self.func: Callable = func


class BackendCommand(Command):
    def __init__(self, command: list[str], help: str, func: Callable):
        super().__init__(command, help, func)


def cmd_hello(c: ShelfClient, args: list[str]) -> messages.Message|None|bool:
    return c.exchange_message(messages.Hello("Test" if not len(args) else args[0]))


def cmd_server_quit(c: ShelfClient, args: list[str]) -> messages.Message|None|bool:
    del args
    return c.exchange_message(messages.TestQuit())


def cmd_shelf(c: ShelfClient, args: list[str]) -> messages.Message|None|bool:
    del args
    return c.exchange_message(messages.ShelfState())


def cmd_push(c: ShelfClient, args: list[str]) -> messages.Message|None|bool:
    del args
    return c.exchange_message(messages.TestPush())


def cmd_clients(c: ShelfClient, args: list[str]) -> messages.Message|None|bool:
    del args
    return c.exchange_message(messages.ListClients())


def cmd_ams_update(c: ShelfClient, args: list[str]) -> messages.Message|None|bool:
    ams_data: AMSSlot|None = None
    if len(args) != 2:
        print("Usage: ams <slot number> <filament index>")
        print("Filament 1: Red PLA")
        print("         2: Green PLA")
        print("         3: Blue PLA")
        print("         4: Filament removed")
        return False

    filaments: dict[str, AMSSlot] = {
        "1": AMSSlot(int(args[0])-1, True, "GFL99", "PLA", "PLA", "FF0000"),
        "2": AMSSlot(int(args[0])-1, True, "GFL99", "PLA", "PLA", "00FF00"),
        "3": AMSSlot(int(args[0])-1, True, "GFL99", "PLA", "PLA", "0000FF"),
        "4": AMSSlot(int(args[0])-1, False, "", "", "", ""),
    }
    if args[1] in filaments:
        ams_data = filaments[args[1]]
        return c.exchange_message(messages.AMSUpdate(ams_data))
    print(f"Unknown filament {args[1]}")
    return False


def cmd_tag_update(c: ShelfClient, args: list[str]) -> messages.Message|None|bool:
    cmd: messages.Message|None = None
    if len(args) != 2:
        print("Usage: tag <slot number> <tag index>")
        print("Tag index 1: Tag with red PLA")
        print("          2: Tag with green PLA")
        print("          3: Tag with blue PLA")
        print("          4: Tag removed")
        print("          5: Unwritten tag")
        return False

    tags: dict[str, messages.Message] = {
        "1": messages.TagFound(int(args[0])-1, Tag("11 22 33 55", "v1/Bart Simpson/0001/Polyterra/GFL99/Lovely Red/ff0000ff/220/50")),
        "2": messages.TagFound(int(args[0])-1, Tag("11 22 33 66", "v1/Bart Simpson/0002/Polyterra/GFL99/Forest Green/00ff00ff/220/50")),
        "3": messages.TagFound(int(args[0])-1, Tag("11 22 33 77", "v1/Bart Simpson/0003/Polyterra/GFL99/Heavenly Blue/0000ffff/220/50")),
        "4": messages.TagRemoved(int(args[0])-1),
        "5": messages.UnformattedTagFound(int(args[0])-1, Tag("11 22 33 44")),
    }

    if args[1] in tags:
        cmd = tags[args[1]]
        return c.exchange_message(cmd)
    print(f"Unknown tag {args[1]}")
    return False


def cmd_debug(c: ShelfClient, args: list[str]) -> messages.Message|None|bool:
    if len(args) != 1 or args[0] not in ["on", "off"]:
        print("Usage: debug on|off")
        print("Sets the log level of the backend and all clients to DEBUG (on) or INFO (off).")
        print("Kept over restarts until it is turned off, as the Backend switch in the web app")
        return False
    enabled: bool = args[0] == "on"
    set_debug_mode(enabled)
    return c.exchange_message(messages.SetDebugMode(enabled))


def cmd_shelfdebug(c: ShelfClient, args: list[str]) -> messages.Message|None|bool:
    if len(args) != 1 or args[0] not in ["on", "off"]:
        print("Usage: shelfdebug on|off")
        print("Makes the shelf send debug log lines (on) or only info lines and more severe (off) to the shelf log.")
        print("Kept over restarts until it is turned off, as the Shelf switch in the web app")
        return False
    return c.exchange_message(messages.SetShelfDebugMode(args[0] == "on"))


def cmd_help(c: ShelfClient, args: list[str]) -> messages.Message|None|bool:
    del c
    del args
    for command in commands:
        print(f"  {', '.join(command.command):20s} {command.help}")
    return False


def cmd_exit(c: ShelfClient, args: list[str]):
    del c
    del args
    sys.exit(0)


commands: list[Command] = [
    Command(["help", "h"], "Help", cmd_help),
    BackendCommand(["hello"], "Send Hello to server", cmd_hello),
    BackendCommand(["shelf", "s"], "Query shelf state", cmd_shelf),
    BackendCommand(["clients", "c"], "List backend clients", cmd_clients),
    BackendCommand(["a", "ams"], "Send AMS update", cmd_ams_update),
    BackendCommand(["t", "tag"], "Send tag update", cmd_tag_update),
    BackendCommand(["serverquit", "sq"], "Tell server to tell all clients to quit", cmd_server_quit),
    BackendCommand(["push", "p"], "Test push message to all clients", cmd_push),
    BackendCommand(["debug", "d"], "Set debug mode on or off for backend and all clients, kept over restarts", cmd_debug),
    BackendCommand(["shelfdebug"], "Set debug log lines from the shelf on or off, kept over restarts", cmd_shelfdebug),
    Command(["q", "quit"], "Quit CLI", cmd_exit),
]

def prompt():
    sys.stdout.write("> ")
    sys.stdout.flush()

def main():
    parser = argparse.ArgumentParser(description="This is the BambooTag CLI")
    parser.add_argument("--full-log", help="Log with file and line number", action="store_true")
    bambooconfig.add_argument(parser)
    args = parser.parse_args()
    if args.full_log:
        # Log with file, line number etc.
        logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    else:
        logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.DEBUG)
    logging.info("🔵 Started CLI App")
    bambooconfig.load(args.config)

    first_attempt = True
    spinner = spinning_cursor()
    while True:
        c = ShelfClient(client_name="CliClient")
        start_time = time.time()
        while time.time() - start_time < 10 and not c.is_connected():
            if first_attempt:
                logger.info(f"Connecting to server...")
            else:
                sys.stdout.write(next(spinner))
                sys.stdout.write('\b')
                sys.stdout.flush()
                time.sleep(0.1)

            if c.connect(log_errors=first_attempt):
                break
            time.sleep(0.5)
            first_attempt = False

        if not c.is_connected():
            logger.error("Failed to connect to server")
            sys.exit(1)

        """
        Commands:
        Set debug level
        List clients
        Server info

        Add settings update piggyback message to the response (messages.Message)
        This can be used to change logging level etc.
        """

        prompt()
        while c.is_connected():
            # Use select to wait for the socket or stdin to be ready
            try:
                readable, _, _ = select.select([c.socket, sys.stdin], [], [])
            except KeyboardInterrupt:
                sys.exit()
            for s in readable:
                if s == c.socket:
                    # Data is available from the server, there may be more than one message
                    response_obj = c.recv_message()
                    while response_obj is not None:
                        print("")
                        logger.info(f"Received from server: {response_obj}")
                        response_obj = c.recv_message() if c.has_buffered_message() else None
                    prompt()
                else:
                    # User input is available
                    input = sys.stdin.readline().strip()
                    if input != "":
                        resp: messages.Message|None|bool = None
                        found: bool = False
                        cmd = input.split(" ")[0]
                        args = input.split(" ")[1:]
                        rover: Command|BackendCommand
                        for rover in commands:
                            if cmd in rover.command:
                                found = True
                                resp = rover.func(c, args)
                                break
                        if found:
                            if isinstance(resp, bool):
                                pass
                            elif isinstance(rover, BackendCommand):
                                if not resp:
                                    logger.info(f"Timeout")
                                elif isinstance(resp, messages.BackendResponse) and resp.status == "OK":
                                    for line in str(resp).split("\n"):
                                        logger.info(f"| {line}")
                                else:  # TODO: Why did I create the class BackendResponse?
                                    for line in str(resp).split("\n"):
                                        logger.info(f"| {line}")
                        else:
                            logger.info("Unknown command, try 'help'")

                    prompt()

if __name__ == "__main__":
    main()

import select
import sys
import socket
import time
import logging
import pickle
import messages
from collections.abc import Callable

from client import ShelfClient
from datatypes.amsslot import AMSSlot
from datatypes.tag import Tag, TagState


logger = logging.getLogger(__name__)


class Command:
    def __init__(self, command: list[str], help: str, func: Callable):
        self.command = command
        self.help = help
        self.func = func


class BackendCommand(Command):
    def __init__(self, command: list[str], help: str, func: Callable):
        super().__init__(command, help, func)


def cmd_hello(c: ShelfClient, args: list[str]):
    return c.send_request(messages.Hello("Test" if not len(args) else args[0]))


def cmd_server_quit(c: ShelfClient, args: list[str]):
    del args
    return c.send_request(messages.TestQuit())


def cmd_shelf(c: ShelfClient, args: list[str]):
    del args
    return c.send_request(messages.ShelfState())


def cmd_push(c: ShelfClient, args: list[str]):
    del args
    return c.send_request(messages.TestPush())


def cmd_ams_update(c: ShelfClient, args: list[str]):
    ams_data: AMSSlot|None = None
    if len(args) != 2:
        logger.error("Usage: ams <slot> <empty> or ams <slot> <color>")
        return None
    if args[1].lower() in ["empty", "e"]:
        ams_data = AMSSlot(int(args[0]), False, "", "", "", "")
    else:
        ams_data = AMSSlot(int(args[0]), True, "GFL99", "PLA", "PLA", args[1])
    if ams_data:
        return c.send_request(messages.AMSUpdate(ams_data))
    return None


def cmd_tag_update(c: ShelfClient, args: list[str]):
    cmd: messages.Message|None = None
    if len(args) != 2:
        logger.error("Usage: tag <slot> <empty> or ams <slot> <tag index>")
        logger.error("Tag index 0: Unwritten tag")
        logger.error("          1: Tag with red PLA")
        logger.error("          2: Tag with green PLA")
        logger.error("          3: Tag with blue PLA")
        return None
    if args[1].lower() in ["empty", "e"]:
        cmd = messages.TagRemoved(int(args[0]))
    elif args[1] == "0":
        cmd = messages.UnformattedTagFound(int(args[0]), "11 22 33 44")
    elif args[1] == "1":
        cmd = messages.TagFound(int(args[0]), Tag(TagState.SYNCING, "v1/Bart Simpson/0001/Polyterra/GFL99/Lovely Red/ff0000ff/220/50", "11 22 33 55"))
    elif args[1] == "2":
        cmd = messages.TagFound(int(args[0]), Tag(TagState.SYNCING, "v1/Bart Simpson/0002/Polyterra/GFL99/Forest Green/00ff00ff/220/50", "11 22 33 66"))
    elif args[1] == "3":
        cmd = messages.TagFound(int(args[0]), Tag(TagState.SYNCING, "v1/Bart Simpson/0003/Polyterra/GFL99/Heavenly Blue/0000ffff/220/50", "11 22 33 77"))   
    if cmd:
        return c.send_request(cmd)
    return None


def cmd_help(c: ShelfClient, args: list[str]):
    del c
    del args
    for command in commands:
        print(f"  {', '.join(command.command):20s} {command.help}")


def cmd_exit(c: ShelfClient, args: list[str]):
    del c
    del args
    sys.exit(0)


commands: list[Command] = [
    Command(["help", "h"], "Help", cmd_help),
    BackendCommand(["hello"], "Send Hello to server", cmd_hello),
    BackendCommand(["shelf", "s"], "Query shelf state", cmd_shelf),
    BackendCommand(["ams"], "Send AMS update", cmd_ams_update),
    BackendCommand(["tag"], "Send tag update", cmd_tag_update),
    BackendCommand(["serverquit", "sq"], "Tell server to tell all clients to quit", cmd_server_quit),
    BackendCommand(["push", "p"], "Test push message to all clients", cmd_push),
    Command(["q", "quit"], "Quit CLI", cmd_exit),
]

def prompt():
    sys.stdout.write("> ")
    sys.stdout.flush()

def main():
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.DEBUG)
    #logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    logging.info("🔵 Started CLI App")

    while True:
        c = ShelfClient(client_name="CliClient")
        start_time = time.time()
        while time.time() - start_time < 5 and not c.is_connected():
            logger.info(f"Connecting to server...")
            if c.connect():
                break
            time.sleep(1)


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
                    # Data is available from the server
                    response_data = c.socket.recv(4096)
                    if not response_data:
                        logger.info("Disconnected from server.")
                        c.disconnect()
                        time.sleep(1)
                        continue
                    response_obj = pickle.loads(response_data)
                    print("")
                    logger.info(f"Received from server: {response_obj}")
                    prompt()
                else:
                    # User input is available
                    input = sys.stdin.readline().strip()
                    if input != "":
                        resp: messages.Message|None = None
                        found: bool = False
                        cmd = input.split(" ")[0]
                        args = input.split(" ")[1:]
                        for rover in commands:
                            if cmd in rover.command:
                                found = True
                                resp = rover.func(c, args)
                                break
                        if found:
                            if isinstance(rover, BackendCommand):
                                if not resp:
                                    logger.info(f"Timeout")
                                elif isinstance(resp, messages.BackendResponse) and resp.status == "OK":
                                    for line in str(resp).split("\n"):
                                        logger.info(f"| {line}")
                        else:
                            logger.info("Unknown command, try 'help'")

                    prompt()

if __name__ == "__main__":
    main()

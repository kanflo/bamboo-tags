import math
#from typing import Union
from mfrc522 import MFRC522, SPIBus


class FilamentTag(MFRC522):
    tag_sector_start = 1
    tag_block_start = 0

    def __init__(self, bus: SPIBus, rst: int, cs: int):
        super().__init__(bus, rst, cs)
        self.start_block: int = 4
        self.burst_size: int = 4
        self.block_size: int = 4
        self.block_count: int = 0x2c
        self.max_size: int = self.block_size * self.block_count
        # Sometimes reads fail so we make a few attempts before determining
        # the tag was removed from the reader.
        self.read_attempts: int = 3
        self.previous_uuid: bytes = b""


    def readTagData(self) -> list[int, list[str]|None]:
        tag: str = ""
        err: int = 0
        for block in range(self.start_block, self.block_count - 1 - self.burst_size, self.burst_size):
            err, data = self.read(block)
            if err != MFRC522.OK:
                  return err, None
            temp = ""
            if data is not None:
                for x in data:
                    if x == 0:
                        break
                    temp += chr(x if x > 31 and x < 128 else ord("."))
                #print(temp)
                tag += temp
        parts = tag.split("/")
        try:
            end_index: int = parts.index("END")
        except ValueError:
            return err, ""
        parts = parts[:end_index+1]
        #print(parts)
        if parts[0] == "FLMNT" and parts[-1] == "END":
            return err, parts
        else:
            return err, ""

    def readTag(self) -> list[int, str|None, str|None]:
        """Read tag and if found return uuid and tag data or uuid and None if tag is unwritten

        Returns:
            list[int, str|None, str|None]: Error code
        """
        for _ in range(self.read_attempts):
            self.init()
            (stat, tag_type) = self.request(self.REQIDL)
            if stat == self.OK:
                (stat, uid) = self.SelectTagSN()
                if stat == self.OK and uid != self.previous_uuid:
                    self.previous_uuid = uid
                    uid_str = hex(int.from_bytes(bytes(uid), "little", False)).lower()
                    print(f"Card detected {uid_str}")
                    # TODO: Handle unformatted tags
                    # TODO: Handle tag removal
                    # TODO: Handle tag read "debounce" where a placed tag suddenly gets read again
                    err, tag_data = self.readTagData()
                    #print(f"Read status: {err}")
                    if err != self.OK:
                        self.previous_uuid = b""
                        return (err, None, None)
                    if tag_data is not None:
                        #print(f"Found tag: {tag_data}")
                        return (self.OK, uid_str, tag_data)
                    return (self.OK, uid_str, None)  # Unformatted tag

                    #data = "FLMNT/v1/Kalle Kula/0001/Polyterra/PLA/Crimson Red/ff0000ff/220/50/END/"
                    #err = self.writeTag(data)
                    #print(f"Write error:{err}")
            # TODO: Sleep here for scheduling?
            #await asyncio.sleep(0.050)

        return(stat, None, None)

    def writeTag(self, data: str) -> int:
        tag_data: bytes = data.encode("utf-8")
        if tag_data[-1] != 0:
            tag_data += b"\x00"
        if len(tag_data) > self.max_size:
            return MFRC522.ERR
        print(f"Writing {data}")
        for block in range(0, math.ceil(len(tag) / self.block_size)):
            chunk = tag_data[self.block_size * block: self.block_size * (block + 1)]
            chunk += b"." * (16 - len(chunk))
            #print(f"{block} {chunk}")
            err = self.write(self.start_block + block, chunk)
            if err != MFRC522.OK:
                return err
        return MFRC522.OK

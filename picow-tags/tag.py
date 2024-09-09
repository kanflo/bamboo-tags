import math
#from typing import Union
from mfrc522 import MFRC522, SPIBus
import binascii
import hashlib


"""
A tag contains the following data:

FLMNT/<tag version>/<owner name>/<owner roll id>/<manufacturer>/<filament type>/<fancy color name>/<rgba color>/<temperature>/<bed temperature>/<hash>/END/

The FLMNT and END markers are used to find the filament data
<tag version> : version of tag data, v1 for now
<owner name> : name of owner, may be kept blank but isn't it fancy to be able to track a filament you borrowed?
<owner roll id> : a owner defined roll ID, probably useless and may be left blank
<manufacturer> : name of manufacturer, optional
<filament type> : Bambulab style filament type, eg. 'GFL99' for plain PLA. A mandatory field
<fancy color name> : Fancy name of color, optional
<rgba color> : Color in hex, plain red would as you might guess FF0000FF
<temperature> : Filament integer temperature in degrees Centigrade, optional
<bed temperature> : Bed integer temperature in degrees Centigrade, optional
<hash> The lower 8 characters of the MD5 sum of all data between FLMNT/ and the bed temperature. Makes sure we don't get any read errors and use PETG settings for a PLA print (try it, it's a great learning experience)

or perhaps an example:

FLMNT/v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50/ec0066ab/END/

and to make sure there are no ambiguities regarding the hash calculation:

>>> tag = "v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50"
>>> hasher = hashlib.sha1()
>>> hasher.update(tag.encode("utf-8"))
>>> binascii.hexlify(hasher.digest()).decode("utf-8")[-8:]
'ec0066ab'
"""

class FilamentTag(MFRC522):
    tag_sector_start = 1
    tag_block_start = 0

    TAG_ERROR: int = -1 # Reader returned error
    OLD: int = 0   # Read successful, old tag
    NEW: int = 1  # Read successful, new tag
    UNFORMATTED: int = 2  # Read successful, unformatted tag
    REMOVED: int = 3  # Tag removed
    NONE: int = 4  # No tag found

    def __init__(self, bus: SPIBus, rst: int, cs: int, slot_index: int):
        super().__init__(bus, rst, cs)
        self.start_block: int = 4
        self.burst_size: int = 4
        self.block_size: int = 4
        self.block_count: int = 0x2c
        self.max_size: int = self.block_size * self.block_count
        self.previous_uuid_str: str|None = None
        self.previous_tag_data: str|None = None
        self.slot_index: int = slot_index
        self.error_counter: int = 0


    def readTagData(self) -> list[int, list[str]|None]:
        tag: str = ""
        err: int = 0
        for block in range(self.start_block, self.block_count - 1 - self.burst_size, self.burst_size):
            err, data = self.read(block)
            if err != MFRC522.OK:
                self.error_counter += 1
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
            return err, None
        parts = parts[:end_index+1]
        print(tag)
        #print(parts)
        # TODO: Handle other versions
        # TODO: Calculate and check CRC
        if len(parts) == 13 and parts[0] == "FLMNT" and parts[1] == "v1" and parts[-1] == "END":
            return err, parts
        else:
            return err, None

    def readTag(self, num_retries: int = 1) -> list[int, str|None, str|None]:
        """Read tag and if found return uuid and tag data or if tag is unwritten return uuid and None

        Returns:
            list[int, str|None, str|None]: Error code
        """
        # TODO: read_attempts should be a parameter
        for _ in range(num_retries):
            self.init()
            (request_stat, tag_type) = self.request(self.REQIDL)
            if request_stat == self.OK:
                (select_stat, uid) = self.SelectTagSN()
                if select_stat != self.OK:
                    print(f"[tag{self.slot_index}] Select status: {select_stat}")
                    self.error_counter += 1
                else:
                    uid_str = hex(int.from_bytes(bytes(uid), "little", False)).lower()
                    if uid_str == self.previous_uuid_str:
                        return (self.OLD, self.previous_uuid_str, self.previous_tag_data)
                    else:
                        self.previous_uuid_str = uid_str
                        print(f"[tag{self.slot_index}] Tag detected {uid_str}")
                        # TODO: Handle unformatted tags
                        # TODO: Handle tag removal
                        # TODO: Handle tag read "debounce" where a placed tag suddenly gets read again
                        err, tag_data = self.readTagData()
                        #print(f"Read status: {err}")
                        if err == self.ERR:
                            self.previous_uuid_str = None
                            self.previous_tag_data = None
                            continue
                            #return (err, None, None)
                        if True:
                            if tag_data is None:
                                tag_status = self.UNFORMATTED
                                #print("[tag{self.slot_index}] Found unformatted tag")
                            else:
                                tag_status = self.NEW
                                #print(f"[tag{self.slot_index}] Found tag: {tag_data}")
                            #return (self.OK, uid_str, tag_data)
                        self.previous_tag_data = tag_data
                        return (tag_status, uid_str, tag_data)

            # TODO: Sleep here for scheduling?
            #await asyncio.sleep(0.050)

        if self.previous_uuid_str is not None:
            print(f"[tag{self.slot_index}] Tag {self.previous_uuid_str} removed")
            self.previous_uuid_str = None
            self.previous_tag_data = None
            return(self.REMOVED, None, None)
        else:
            return(self.NONE, None, None)

    def writeTag(self, data: str) -> int:
        """Write tag data, eg. 'v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50' """
        hasher = hashlib.sha1()
        hasher.update(data.encode("utf-8"))
        hash_str: str = binascii.hexlify(hasher.digest()).decode("utf-8")[-8:]
        tag_data: str = f"FLMNT/{data}/{hash_str}/END/"
        tag_bytes: bytes = tag_data.encode("utf-8")
        if tag_bytes[-1] != 0:
            tag_bytes += b"\x00"
        if len(tag_bytes) > self.max_size:
            return MFRC522.ERR
        print(f"[tag{self.slot_index}] Writing {tag_bytes}")
        for block in range(0, math.ceil(len(tag_bytes) / self.block_size)):
            chunk = tag_bytes[self.block_size * block: self.block_size * (block + 1)]
            chunk += b"." * (16 - len(chunk))
            #print(f"[tag{self.slot_index}] {block} {chunk}")
            err = self.write(self.start_block + block, chunk)
            if err != MFRC522.OK:
                return err
        return MFRC522.OK

    def flush(self):
        self.previous_uuid_str = None
        self.previous_tag_data = None

    def getErrorCounter(self) -> int:
        return self.error_counter

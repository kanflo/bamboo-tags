#ifndef __TAG_H_
#define __TAG_H_

#include <stdio.h>
#include <stdint.h>
#include "driver/spi_master.h"
#include "driver/gpio.h"
#include "rc522.h"

/*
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
*/

#define SUPPORTED_TAG_VERSION   (1)

typedef enum {
    tag_ok = 0,
    tag_esyntax = -1,
    tag_eversion = -2,
    tag_eincomplete = -3,
    tag_ecrc = -4,
} tag_parse_status_t;

typedef enum {
    TAG_ERROR = -1, // Reader returned error
    OLD = 0,   // Read successful, old tag
    NEW = 1,  // Read successful, new tag
    UNFORMATTED = 2,  // Read successful, unformatted tag
    REMOVED = 3,  // Tag removed
    NONE = 4,  // No tag found
} tag_status_t;

typedef struct {
    spi_device_handle_t spi;
    uint32_t cs_pin;
} tag_t;

void init_tag(tag_t *tag, spi_device_handle_t spi, uint32_t cs_pin);

#endif // __TAG_H_

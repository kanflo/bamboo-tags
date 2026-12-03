#ifndef __TAG_H__
#define __TAG_H__

#include <stdio.h>
#include <stdint.h>

//#include "driver/spi_master.h"
#include "driver/gpio.h"

#include "rc522.h"
#include "rc522_types.h"
//#include "rc522_picc.h"

#include "config.h"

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
<crc16> CRC16 CCITT-FALSE of all data between FLMNT/ and the bed temperature. Makes sure we don't get any read errors and use PETG settings for a PLA print (try it, it's a great learning experience)

or perhaps an example:

FLMNT/v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50/354a/END/

and to make sure there are no ambiguities regarding the hash calculation:

char *tag = "v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50";
uint16_t crc = crc16(tag, strlen(tag));
printf("crc:%04x\n", crc)
% crc:354a

*/

#define SUPPORTED_TAG_VERSION   (1)

// Bytes read from a tag, from its first user page. Tag data longer than this cannot be read.
#define MAX_TAG_DATA_LENGTH     (160)

typedef enum {
    tag_ok = 0,             // Tag is valid
    tag_esyntax = 1,        // Tag has syntax error
    tag_eversion = 2,       // Tag has unsupported version
    tag_eincomplete = 3 ,   // Tag data is incomplete
    tag_ecrc = 4,           // Tag has CRC error
} tag_parse_status_t;

typedef enum {
    tag_status_ok = 0,      // No error in read/write
    tag_status_read_ok,     // Formatted tag read and parsed ok
    tag_status_unformatted, // Unformatted tag read
    tag_error,              // Error reading or writing tag
    tag_error_too_long,     // The data does not fit in the user memory of the tag
} tag_status_t;

typedef struct {
    uint32_t index;           // Tag index (0..CONFIG_READER_COUNT-1)
    rc522_handle_t scanner;   // Scanner handle
    rc522_picc_t *picc;       // PICC handle, discovered in tag picc callback, need for reading/writing. A valid PICC indicates a tag is present
    SemaphoreHandle_t rc522_mutex;
                              // SPI bus mutex, only needed because of the rc522 implementation
    uint8_t *tag_data;        // Current tag data as null terminated string. NULL if none present of if tag is not foramatted
    uint16_t tag_data_length; // Length of current tag data. 0 if none present
    uint8_t uid_str[RC522_PICC_UID_STR_BUFFER_SIZE_MAX];
} tag_t;


void tag_init_slot(uint32_t index, rc522_handle_t scanner, SemaphoreHandle_t rc522_mutex);
void tag_set_picc(uint32_t index, rc522_picc_t *picc);
void tag_clear_picc(uint32_t index);
void tag_clear_data(uint32_t index);
tag_status_t tag_read(uint32_t index);
tag_status_t tag_read_internal(uint32_t index);
tag_status_t tag_write(uint32_t index, uint8_t *data, uint16_t length);
tag_status_t tag_erase(uint32_t index);
uint16_t crc16(char *data, uint16_t length);
bool tag_present(uint32_t index);
bool tag_valid(uint32_t index);
void tag_set_uid(uint32_t index, rc522_picc_uid_t *uid);
uint8_t *tag_get_uid(uint32_t index);
tag_t *tag_get(uint32_t index);


#endif // __TAG_H__

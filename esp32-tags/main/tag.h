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
A tag contains the following data, as a null terminated string:

FLMNT/v1/<key>=<value>/<key>=<value>/.../<crc16>

FLMNT is the start marker, v1 the version of the format. The fields are named by short keys:

t   Bambu filament type code, eg. GFL99 for Generic PLA. Required
c   Color as RGBA hex, eg. 00FF00FF. Required
m   Maker
cn  Color name
nt  Nozzle temperature in degrees Centigrade, "min-max" or a single value, eg. 190-230
bt  Bed temperature
ct  Chamber temperature
k   Pressure advance K factor, comma separated for several nozzle diameters with "@<diameter>",
    eg. 0.020,0.032@0.6. A value without a diameter is for a 0.4 mm nozzle
d   Filament diameter in mm, 1.75 if left out

Only fields that are set are written, in the order above. Readers skip keys they do not know. A value
cannot contain "/", it is written as "%2F" and "%" as "%25". The tag reader does not decode values,
it only checks that the type and color are there.

<crc16> is the CRC16 CCITT-FALSE of the data between "FLMNT/" and "/<crc16>", 4 hex digits. It is
always the last field, a tag that was cut short does not end in a matching CRC.

An example, and the CRC calculation:

FLMNT/v1/t=GFL99/c=00FF00FF/m=Polyterra/cn=Forest Green/nt=190-230/bt=55/k=0.02/85d6

char *tag = "v1/t=GFL99/c=00FF00FF/m=Polyterra/cn=Forest Green/nt=190-230/bt=55/k=0.02";
uint16_t crc = crc16(tag, strlen(tag));

The old format had the fields in fixed positions and an end marker:

FLMNT/v1/<owner>/<roll id>/<maker>/<type code>/<color name>/<rgba color>/<temperature>/<bed temperature>/<crc16>/END/

Tags in the old format are still read, and the backend has the shelf rewrite them in the new
format. TODO: Remove the old format once all tags have been rewritten.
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
    tag_error_invalid,      // The data to write would not read back as a valid tag
} tag_status_t;

typedef struct {
    uint32_t index;           // Tag index (0..CONFIG_READER_COUNT-1)
    rc522_handle_t scanner;   // Scanner handle
    rc522_picc_t *picc;       // PICC handle, discovered in tag picc callback, need for reading/writing. A valid PICC indicates a tag is present
    SemaphoreHandle_t rc522_mutex;
                              // SPI bus mutex, only needed because of the rc522 implementation
    uint8_t *tag_data;        // Current tag data as null terminated string. NULL if none present of if tag is not foramatted
    uint16_t tag_data_length; // Length of current tag data string, without the null terminator. 0 if none present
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

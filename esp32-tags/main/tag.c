#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#include "tag.h"


static uint16_t crc16(char *ptr, uint16_t count)
{
   uint16_t crc;
   uint16_t i;
   crc = 0xffff;
   int32_t temp = count;
   while (--temp >= 0) {
      crc = crc ^ (int) *ptr++ << 8;
      i = 8;
      do {
         if (crc & 0x8000) {
            crc = crc << 1 ^ 0x1021;
         } else {
            crc = crc << 1;
         }
      } while(--i);
   }
   return crc;
}

#define TAG_DELIMITER "/"
#define TAG_START_MARKER "FLMNT"
#define TAG_END_MARKER "END"

typedef enum {
    fStartMarker = 0,
    fVersion,
    fOwner,
    fID,
    fManufacturer,
    fBambuFilamentID,
    fHumanColor,
    fColorCode,
    fTemp,
    fBedTemp,
    fCRC,
    fEndMarker,
} tag_field_t;


tag_parse_status_t parse_tag(char *tag)
{
    tag_parse_status_t tag_status = tag_ok;
    bool valid = true;
    uint32_t i = 0;
    uint32_t tag_version = 0;
    uint16_t data_start_offset = 0;
    uint32_t tag_crc = 0, calc_crc;
    char *token, *str, *tofree;
    uint16_t tag_data_len = 0;
    tofree = str = strdup(tag);  // We own str's memory now.
    while ((token = strsep(&str, TAG_DELIMITER))) {
        printf("%02" PRIu32 " : %-15s\n", i, token);
        if (i < fVersion) {
            data_start_offset += strlen(token) + 1;
        }
        if (i > fStartMarker && i < fCRC) {
            tag_data_len += 1 + strlen(token);
        }
        switch (i) {
            case fStartMarker:
                if (strcmp(token, TAG_START_MARKER) != 0) {
                    valid = false;
                    tag_status = tag_esyntax;
                    printf("  Start syntax error\n");
                }
                break;
            case fVersion:
                if (token[0] == 'v') {
                    tag_version = strtol(&token[1], NULL, 8);
                    if (tag_version == 0 || tag_version > SUPPORTED_TAG_VERSION) {
                        valid = false;
                        tag_status = tag_eversion;
                        printf("  Version error\n");
                    }
                } else {
                    valid = false;
                    tag_status = tag_esyntax;
                    printf("  Version syntax error\n");
                }
                break;
            case fBambuFilamentID:
            case fColorCode:
                if (strlen(token) == 0) {
                    printf("  Tag incomplete\n");
                    tag_status = tag_eincomplete;
                    valid = false;
                }
                break;
            case fCRC:
                tag_crc = (uint32_t) strtol(token, NULL, 16);
                break;
            case fEndMarker:
                if (strcmp(token, TAG_END_MARKER) != 0) {
                    tag_status = tag_esyntax;
                    printf("  End syntax error\n");
                    valid = false;
                }
                break;
            }
        i++;
    }
    free(tofree);

    tag_data_len--;  // Strip the last /
    char *data_start = &tag[data_start_offset];
    for (size_t i = 0; i < tag_data_len; i++) {
        printf("%c", data_start[i]);
    }
    printf("\n");
    calc_crc = crc16(data_start, tag_data_len);
    if (calc_crc != tag_crc) {
        tag_status = tag_ecrc;
        valid = false;
        printf("  CRC error\n");
    }

    if (valid) {
        printf("Tag is valid, version=%" PRIu32 " crc=0x%04" PRIx32 " calc crc=0x%04" PRIx32 "\n", tag_version, tag_crc, calc_crc);
    } else {
        printf("Tag is invalid or unsupported (error %" PRIi16 ")\n", tag_status);
    }
    return tag_status;
}

#ifdef __TAG_TESTING__
void main()
{
    uint8_t *valid_tag = "FLMNT/v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50/354a/END";
    uint8_t *version_tag = "FLMNT/v2/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50/479d/END";
    uint8_t *syntax_tag = "FLMT/v2/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50/479d/END";
    //printf("%04x\n", crc16(tag, strlen(tag)));
    (void) parse_tag(valid_tag);
    printf("---\n");
    (void) parse_tag(version_tag);
    printf("---\n");
    (void) parse_tag(syntax_tag);
}
#endif // __TAG_TESTING__

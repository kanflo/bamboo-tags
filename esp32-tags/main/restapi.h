#ifndef __RESTAPI_H_
#define __RESTAPI_H_

/*
 * The tag reader has the following API ([*] indicates API is implemented):
 *
 *  [*] /ping                  Returns "pong\n"
 *  [*] /init/<tag server ip>  Set IP address of TagServer
 *  [ ] /led/<num>&<state>     Set led (num:1..4, state:[on, off, flash, flashslow]), returns "OK\n" or "ERROR\n"
 *  [ ] /tagread/<num>         Read tag (num:1..4), returns "<tag data>\n", "NONE\n" or "ERROR\n"
 *  [*] /writetag/<num>&<data> Write tag led (num:1..4, data:url encoded tag data), returns "OK\n" or , "ERROR\n"
 *  [ ] /status                Return reader status, including present tags
 */

#include <stdio.h>
#include <stdint.h>


void restapi_init(void);
void restapi_http_get_test(void);
bool restapi_tag_found(uint16_t tag_number, uint8_t *tag_data, uint8_t *uid);
bool restapi_unformatted_tag_found(uint16_t tag_number, uint8_t *uid);
bool restapi_tag_removed(uint16_t tag_number);

#endif // __RESTAPI_H_

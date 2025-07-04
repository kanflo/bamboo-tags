#ifndef __RESTAPI_H_
#define __RESTAPI_H_

/*
 * The tag reader has the following API ([*] indicates API is implemented):
 *
 *  [*] /ping                  Returns "pong\n"
 *  [*] /init/server=<server>&port=<port>
 *                             Set IP address and port of backend server
 *  [*] /led/<num>&<state>     Set led (num:1..4, state:[on, off, flash, flashslow]), returns "OK\n" or "ERROR\n"
 *  [ ] /tagread/<num>         Read tag (num:1..4), returns "<tag data>\n", "NONE\n" or "ERROR\n"
 *  [*] /writetag/<num>&<data> Write tag led (num:1..4, data:url encoded tag data), returns "OK\n" or , "ERROR\n"
 *  [*] /status                Return reader status, including present tags
 */

#include <stdio.h>
#include <stdint.h>


void restapi_init(void);
bool restapi_tag_found(uint16_t tag_number);
bool restapi_unformatted_tag_found(uint16_t tag_number);
bool restapi_tag_removed(uint16_t tag_number);
bool restapi_reboot(void);

#endif // __RESTAPI_H_

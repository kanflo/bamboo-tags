#ifndef __RESTAPI_H_
#define __RESTAPI_H_

/*
 * The tag reader has the following API:
 *
 *  /ping
 *    Returns "pong\n"
 *  /init/server=<server>&port=<port>
 *    Set IP address and port of backend server
 *  /led?slot=<slot>&state=<state>
 *    Set led (slot:1..4, state:[ams_updating, ams_synced, ams_error]), returns "OK\n" or "ERROR\n"
 *  /writetag?slot=<slot>&tag=<data>
 *    Write tag led (slot:1..4, tag:url encoded tag data), returns "OK\n" or , "ERROR\n"
 *  /status
 *    Return reader status, including present tags
 */

#include <stdio.h>
#include <stdint.h>

/* These are endpoints the device can call on the backend */
void restapi_init(void);
bool backend_tag_found(uint16_t tag_number);
bool backend_unformatted_tag_found(uint16_t tag_number);
bool backend_tag_removed(uint16_t tag_number);
bool backend_reboot(void);

#endif // __RESTAPI_H_

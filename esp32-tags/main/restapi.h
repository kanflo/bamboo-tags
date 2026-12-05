#ifndef __RESTAPI_H_
#define __RESTAPI_H_

/*
 * The tag reader has the following API:
 *
 *  /ping
 *    Returns "pong\n"
 *  /identify
 *    Returns "rogerroger\n"
 *  /init?server=<server>&port=<port>
 *    Set IP address and port of backend server
 *  /rename?name=<server>
 *    Rename the device, reflected in mDNS hostname. Causes a reboot. Returns "OK\n" or "ERROR\n"
 *  /led?slot=<slot>&state=<state>
 *    Set led (slot:1..4, state:[off, ams_updating, ams_synced, ams_error]), returns "OK\n" or "ERROR\n"
 *  /writetag?slot=<slot>&tag=<data>
 *    Write tag led (slot:1..4, tag:url encoded tag data), returns "OK\n" or , "ERROR\n"
 *  /status
 *    Return reader status, including present tags
 *  /version
 *    Return reader version, including build timestamp and git revision
 *  /restart
 *    Reboot the device
 *  /ota?firmware=<firmware>
 *    Initiate OTA update with the specified firmware
 *
 * Please keep this API and ../../shelfbackend/readerapi.py in sync
 */

#include <stdio.h>
#include <stdint.h>

/* The port of the REST API, also advertised over mDNS */
#define REST_API_PORT (8000)

void restapi_init(char *backend_address, uint32_t backend_port);
void restapi_deinit(void);

#endif // __RESTAPI_H_

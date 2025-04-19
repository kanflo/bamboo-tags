#ifndef __RESTAPI_H_
#define __RESTAPI_H_

/*
 * The tag reader has the following API:
 *
 *  /ping                  Returns pong\n
 *  /led/<num>&<state>     Set led (num:1..4, state:[on, off, flash, flashslow]), returns "OK\n" or "ERROR\n"
 *  /tagread/<num>         Read tag (num:1..4), returns "<tag data>\n", "NONE\n" or , "ERROR\n"
 *  /tagwrite/<num>&<data> Write tag led (num:1..4, data:url encoded tag data), returns "OK\n" or , "ERROR\n"
 *  /status                Return reader status (TBD)
 */


#include <stdio.h>
#include <stdint.h>


void restapi_init(void);

#endif // __RESTAPI_H_

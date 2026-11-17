#ifndef __UDPLOG_H__
#define __UDPLOG_H__

#include <stdint.h>

// The port the shelf log listener (shelfbackend/app_shelflog.py) receives on
#define UDPLOG_PORT  (5555)

void udplog_init(void);
void udplog_set_target(const char *host, uint16_t port);

#endif // __UDPLOG_H__

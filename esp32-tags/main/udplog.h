#ifndef __UDPLOG_H__
#define __UDPLOG_H__

#include <stdint.h>
#include "esp_log.h"

// The port the shelf log listener (shelfbackend/app_shelflog.py) receives on
#define UDPLOG_PORT  (5555)

// Lines below this level are only written to the UART, see udplog_set_level()
#define UDPLOG_DEFAULT_LEVEL  (ESP_LOG_WARN)

void udplog_init(void);
void udplog_set_target(const char *host, uint16_t port);
void udplog_set_level(esp_log_level_t level);
esp_log_level_t udplog_get_level(void);

#endif // __UDPLOG_H__

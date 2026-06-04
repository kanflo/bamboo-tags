#ifndef __BACKEND_H_
#define __BACKEND_H_

#include <stdio.h>
#include <stdint.h>

void backend_init(char *backend_address, uint32_t backend_port);
void backend_deinit(void);
bool backend_tag_found(uint16_t tag_number);
bool backend_unformatted_tag_found(uint16_t tag_number);
bool backend_tag_removed(uint16_t tag_number);
bool backend_reboot(void);
bool backend_heartbeat(void);

#endif // __BACKEND_H_

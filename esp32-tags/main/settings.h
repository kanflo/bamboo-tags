/* A module for managing device settings */
#ifndef __SETTINGS_H__
#define __SETTINGS_H__

#include <stdio.h>
#include <stdint.h>

#define SETTINGS_VERSION  (1)

#define DEFAULT_MDNS_HOSTNAME "bambootags"
#define DEFAULT_BACKEND_PORT  (8000)

typedef enum {
    settings_item_version = 0,
    settings_item_ssid,
    settings_item_password,
    settings_item_mdns_hostname,
    settings_item_backend_address,
    settings_item_backend_port,
    settings_item_count,
} settings_item_id_t;


/* Initialize the settings module */
void settings_init(void);
/* Reset all settings to default values */
void settings_reset(void);
/* Set a string value for a setting */
void settings_set_string(settings_item_id_t item_id, const char* value);
/* Set a uint32 value for a setting */
void settings_set_uint32(settings_item_id_t item_id, uint32_t value);
/* Get a string value for a setting */
bool settings_get_string(settings_item_id_t item_id, char* value, size_t max_len);
/* Get a uint32 value for a setting */
bool settings_get_uint32(settings_item_id_t item_id, uint32_t* value);

#endif // __SETTINGS_H__

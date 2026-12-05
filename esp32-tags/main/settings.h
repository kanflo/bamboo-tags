/* A module for managing device settings */
#ifndef __SETTINGS_H__
#define __SETTINGS_H__

#include <stdio.h>
#include <stdint.h>

#define SETTINGS_VERSION  (1)

/* The default hostname is this prefix and the last three bytes of the MAC, eg. "bambootags-a1b2c3",
 * so that shelves do not share a name. The WiFi setup hotspot has the same name. */
#define DEFAULT_HOSTNAME_PREFIX "bambootags-"
#define DEFAULT_HOSTNAME_LENGTH (sizeof(DEFAULT_HOSTNAME_PREFIX) - 1 + 6)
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
/* The default hostname of this shelf, eg. "bambootags-a1b2c3", max_len should be at least
 * DEFAULT_HOSTNAME_LENGTH + 1 */
void settings_default_hostname(char* hostname, size_t max_len);

#endif // __SETTINGS_H__

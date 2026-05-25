/* A module for managing device settings */
#include <stdio.h>
#include <stdint.h>
#include <string.h>

#include <esp_check.h>
#include <esp_log.h>
#include <nvs_flash.h>
#include <nvs.h>
#include "esp_system.h"
#include "esp_wifi.h"

#include "settings.h"

#define TAG "settings"
#define SETTINGS_NAMESPACE "storage"


static const char* prefs_tag(uint32_t num);
static void default_settings(void);


/* Initialize the settings module */
void settings_init(void)
{
    ESP_LOGI(TAG, "Settings init");
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_LOGI(TAG, "Reformatting settings");
        // If the NVS partition is full, erase it and initialize again
        ESP_ERROR_CHECK(nvs_flash_erase());
        // @todo: save mdns hostname and backend address/port before erasing, and restore after re-initializing
        ret = nvs_flash_init();
        default_settings();
    }
    ESP_ERROR_CHECK(ret);
}

/* Reset all settings to default values, must be called after settings_init */
void settings_reset(void)
{
    ESP_LOGI(TAG, "Settings reset");
    ESP_ERROR_CHECK(nvs_flash_erase());
    esp_err_t ret = nvs_flash_init();
    ESP_ERROR_CHECK(ret);
}

/* Set a string value for a setting */
void settings_set_string(settings_item_id_t item_id, const char* value)
{
    ESP_LOGI(TAG, "Settings set string(%"PRIu32", '%s')", (uint32_t) item_id, value);
    nvs_handle_t nvs_h;
    ESP_ERROR_CHECK(nvs_open(SETTINGS_NAMESPACE, NVS_READWRITE, &nvs_h));
    ESP_ERROR_CHECK(nvs_set_blob(nvs_h, prefs_tag(item_id), value, strlen(value)+1));
    ESP_ERROR_CHECK(nvs_commit(nvs_h));
    nvs_close(nvs_h);
}

/* Set a uint32 value for a setting */
void settings_set_uint32(settings_item_id_t item_id, uint32_t value)
{
    ESP_LOGI(TAG, "Settings set integer(%"PRIu32", %"PRIu32")", (uint32_t) item_id, value);
    nvs_handle_t nvs_h;
    ESP_ERROR_CHECK(nvs_open(SETTINGS_NAMESPACE, NVS_READWRITE, &nvs_h));
    ESP_ERROR_CHECK(nvs_set_u32(nvs_h, prefs_tag(item_id), value));
    ESP_ERROR_CHECK(nvs_commit(nvs_h));
    nvs_close(nvs_h);
}

/* Get a string value for a setting. The parameter value is expected to be a buffer of size max_len */
bool settings_get_string(settings_item_id_t item_id, char* value, size_t max_len)
{
    ESP_LOGI(TAG, "Settings get string(%"PRIu32")", (uint32_t) item_id);
    nvs_handle_t nvs_h;
    esp_err_t err = nvs_open(SETTINGS_NAMESPACE, NVS_READONLY, &nvs_h);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Error opening NVS handle: %s", esp_err_to_name(err));
        return false;
    }
    bool result = false;
    err = nvs_get_blob(nvs_h, prefs_tag(item_id), value, &max_len);
    switch (err) {
        case ESP_OK:
            ESP_LOGI(TAG, "Retrieved value: %s\n", value);
            result = true;
            break;
        case ESP_ERR_NVS_NOT_FOUND:
            ESP_LOGI(TAG, "The value is not found\n");
            break;
        default:
            ESP_LOGE(TAG, "Error reading from NVS\n");
            break;
    }
    nvs_close(nvs_h);
    return result;
}

/* Get a uint32 value for a setting */
bool settings_get_uint32(settings_item_id_t item_id, uint32_t* value)
{
    ESP_LOGI(TAG, "Settings get integer(%"PRIu32")", (uint32_t) item_id);
    nvs_handle_t nvs_h;
    esp_err_t err = nvs_open(SETTINGS_NAMESPACE, NVS_READONLY, &nvs_h);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Error opening NVS handle: %s", esp_err_to_name(err));
        return false;
    }
    bool result = false;
    *value = 0;
    //size_t required_size = sizeof(value);
    err = nvs_get_u32(nvs_h, prefs_tag(item_id), value);
    switch (err) {
        case ESP_OK:
            ESP_LOGI(TAG, "Retrieved value: %"PRIu32"\n", *value);
            result = true;
            break;
        case ESP_ERR_NVS_NOT_FOUND:
            ESP_LOGI(TAG, "The value is not found\n");
            break;
        default:
            ESP_LOGE(TAG, "Error reading from NVS\n");
            break;
    }
    nvs_close(nvs_h);
    return result;
}

/* Just a little something to create a tag for preferences */
static const char* prefs_tag(uint32_t num) {
    static char buffer[50];
    snprintf(buffer, sizeof(buffer), "prefs-%lu", (unsigned long)num);
    return buffer;
}

/* Set default settings */
static void default_settings(void)
{
    uint8_t mac[6];
    char default_mdns_hostname[strlen(DEFAULT_MDNS_HOSTNAME) + 8];
    esp_wifi_get_mac(ESP_IF_WIFI_STA, mac);
    snprintf(default_mdns_hostname, sizeof(default_mdns_hostname), "%s-%02x%02x%02x", DEFAULT_MDNS_HOSTNAME, mac[3], mac[4], mac[5]);

    ESP_LOGI(TAG, "Creating default settings");
    settings_set_uint32(settings_item_version, SETTINGS_VERSION);
    settings_set_string(settings_item_mdns_hostname, default_mdns_hostname);
    settings_set_string(settings_item_backend_address, "");
    settings_set_uint32(settings_item_backend_port, 8001);
    settings_set_string(settings_item_ssid, "");
    settings_set_string(settings_item_password, "");
}


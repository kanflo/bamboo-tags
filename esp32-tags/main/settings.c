/* A module for managing device settings */
#include <stdio.h>
#include <stdint.h>
#include <string.h>

#include <esp_check.h>
#include <esp_log.h>
#include <nvs_flash.h>
#include <nvs.h>
#include "esp_system.h"
#include "esp_mac.h"

#include "settings.h"

#define TAG "settings"
#define SETTINGS_NAMESPACE "storage"


static const char* prefs_tag(uint32_t num);
static void default_settings(void);
static bool is_secret(settings_item_id_t item_id);
static bool item_exists(settings_item_id_t item_id);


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
    }
    ESP_ERROR_CHECK(ret);
    // Fill in any settings missing, e.g. on a freshly flashed device
    default_settings();
}

/* Reset all settings to default values, must be called after settings_init */
void settings_reset(void)
{
    ESP_LOGI(TAG, "Settings reset");
    ESP_ERROR_CHECK(nvs_flash_erase());
    esp_err_t ret = nvs_flash_init();
    ESP_ERROR_CHECK(ret);
    default_settings();
}

/* Set a string value for a setting */
void settings_set_string(settings_item_id_t item_id, const char* value)
{
    ESP_LOGI(TAG, "Settings set string(%"PRIu32", '%s')", (uint32_t) item_id, is_secret(item_id) ? "***" : value);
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
    ESP_LOGD(TAG, "Settings get string(%"PRIu32")", (uint32_t) item_id);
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
            ESP_LOGD(TAG, "Retrieved value: %s\n", is_secret(item_id) ? "***" : value);
            result = true;
            break;
        case ESP_ERR_NVS_NOT_FOUND:
            ESP_LOGW(TAG, "The value is not found\n");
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

/* Settings whose values must not end up in the log */
static bool is_secret(settings_item_id_t item_id)
{
    return item_id == settings_item_ssid || item_id == settings_item_password;
}

/* Just a little something to create a tag for preferences */
static const char* prefs_tag(uint32_t num) {
    static char buffer[50];
    snprintf(buffer, sizeof(buffer), "prefs-%lu", (unsigned long)num);
    return buffer;
}

/* Check if a setting has been stored */
static bool item_exists(settings_item_id_t item_id)
{
    nvs_handle_t nvs_h;
    if (nvs_open(SETTINGS_NAMESPACE, NVS_READONLY, &nvs_h) != ESP_OK) {
        // The namespace does not exist until something has been written to it
        return false;
    }
    nvs_type_t type;
    bool exists = nvs_find_key(nvs_h, prefs_tag(item_id), &type) == ESP_OK;
    nvs_close(nvs_h);
    return exists;
}

/* The default hostname of this shelf, the prefix and the last three bytes of the WiFi station MAC */
void settings_default_hostname(char* hostname, size_t max_len)
{
    uint8_t mac[6];
    // Read from eFuse, works before WiFi is started
    ESP_ERROR_CHECK(esp_read_mac(mac, ESP_MAC_WIFI_STA));
    snprintf(hostname, max_len, DEFAULT_HOSTNAME_PREFIX "%02x%02x%02x", mac[3], mac[4], mac[5]);
}

/* Set default values for settings that have not been stored, existing settings are kept */
static void default_settings(void)
{
    if (!item_exists(settings_item_version)) {
        ESP_LOGI(TAG, "Creating default settings");
        settings_set_uint32(settings_item_version, SETTINGS_VERSION);
    }
    if (!item_exists(settings_item_mdns_hostname)) {
        // The backend finds the shelf by its hostname, so each shelf gets its own
        char hostname[DEFAULT_HOSTNAME_LENGTH + 1];
        settings_default_hostname(hostname, sizeof(hostname));
        settings_set_string(settings_item_mdns_hostname, hostname);
    }
    if (!item_exists(settings_item_backend_address)) {
        settings_set_string(settings_item_backend_address, "");
    }
    if (!item_exists(settings_item_backend_port)) {
        settings_set_uint32(settings_item_backend_port, DEFAULT_BACKEND_PORT);
    }
    if (!item_exists(settings_item_ssid)) {
        settings_set_string(settings_item_ssid, "");
    }
    if (!item_exists(settings_item_password)) {
        settings_set_string(settings_item_password, "");
    }
}


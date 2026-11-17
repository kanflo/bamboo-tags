/*
 * A module providing functions for interacting with the RESP API of the backend.
 */
#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include <esp_check.h>
#include "esp_log.h"

#include "protocol_examples_common.h"
#include "protocol_examples_utils.h"
#include "esp_http_client.h"

#include "backend.h"
#include "config.h"
#include "tag.h"
#include "delay.h"
#include "leds.h"
#include "udplog.h"

static const char *TAG = "backend";

#define HEARTBEAT_DELAY_S  (30)

static char g_backend_address[MAX_BACKEND_ADDRESS];
static uint32_t g_backend_port = 0;
static bool heartbeat_task_running = false;
static TaskHandle_t heartbeat_handle;


static void backend_heartbeat_task(void *arg)
{
    while (heartbeat_task_running) {
        bool success = false;
        if (backend_address_known() && backend_heartbeat()) {
            success = true;
        }
        delay_ms(success ? 1000 * HEARTBEAT_DELAY_S : 1000);
    }
    ESP_LOGI(TAG, "Backend heartbeat task exiting");
    vTaskDelete(NULL);
}

/**
 * @brief Check if the backend address is known, no API calls may be made until it is
 *
 * @return true If both address and port of the backend are set
 */
bool backend_address_known(void)
{
    return g_backend_address[0] != 0 && g_backend_port != 0;
}

/**
 * @brief Set the backend address and port
 *
 * @param backend_address Address to backend
 * @param backend_port Port number of backend
 */
void backend_init(char *backend_address, uint32_t backend_port)
{
    ESP_LOGI(TAG, "Backend init with address=%s, port=%" PRIu32, backend_address, backend_port);
    memset(g_backend_address, 0, sizeof(g_backend_address));
    strncpy(g_backend_address, backend_address, MAX_BACKEND_ADDRESS-1);
    g_backend_port = backend_port;
    if (g_backend_address[0] != 0) {
        // The shelf log listener runs on the backend host
        udplog_set_target(g_backend_address, UDPLOG_PORT);
    }
    if (!heartbeat_task_running) {
        ESP_LOGI(TAG, "Starting backend heartbeat task");
        heartbeat_task_running = true;
        xTaskCreate(backend_heartbeat_task, "heartbeat", 8*1024, NULL, 21, &heartbeat_handle);
    } else {
        ESP_LOGE(TAG, "Backend heartbeat task already running");
    }
}

void backend_deinit(void)
{
    ESP_LOGI(TAG, "Backend deinit");
    heartbeat_task_running = false;
    heartbeat_handle = NULL;
}
/**
 * @brief Called when a tag has been found, send tag data to backend
 *
 * @todo Use thread with a queue
 *
 * @param slot_number Slot number (1..4)
 * @param tag_data Tag data
 * @param uid Tag UUID
 * @return true If posting was successful
 * @return false If posting failed
 */
bool backend_tag_found(uint16_t slot_number)
{
    if (!backend_address_known()) {
        ESP_LOGE(TAG, "Address of backend not known");
        return false;
    }

    tag_t *tag = tag_get(slot_number-1);
    uint8_t *tag_data = tag->tag_data;
    uint8_t *uid = tag_get_uid(slot_number-1);

    bool success = true;
    esp_http_client_config_t config = {
        .host = (const char*) &g_backend_address,
        .port = g_backend_port,
        .path = "/tagfound",
        .event_handler = NULL,
    };

    char *tag_data_encoded = 0;
    char *uid_encoded = 0;
    char *query_string = 0;

    do {
        tag_data_encoded = (char*) malloc(2 * strlen((char*) tag_data));
        if (!tag_data_encoded) {
            ESP_LOGE(TAG, "Failed to allocate memory for tag");
            success = false;
            break;
        }
        uid_encoded = (char*) malloc(2 * strlen((char*) uid) + 1);
        if (!uid_encoded) {
            ESP_LOGE(TAG, "Failed to allocate memory for uid");
            success = false;
            break;
        }

        uint32_t tag_data_encoded_len = example_uri_encode(tag_data_encoded, (char*) tag_data, strlen((char*) tag_data));
        tag_data_encoded[tag_data_encoded_len] = 0;
        uint32_t uid_encoded_len = example_uri_encode(uid_encoded, (char*) uid, strlen((char*) uid));
        uid_encoded[uid_encoded_len] = 0;

        uint32_t query_len = 1 + strlen("slot=1&tag=&uid=") + strlen(tag_data_encoded) + strlen(uid_encoded);
        query_string = malloc(query_len);
        if (!query_string) {
            ESP_LOGE(TAG, "Failed to allocate %" PRIi32 " bytes of memory for query string", query_len);
            success = false;
            break;
        }

        snprintf(query_string, query_len, "slot=%" PRIu8 "&tag=%s&uid=%s", slot_number, tag_data_encoded, uid_encoded);
        ESP_LOG_BUFFER_HEXDUMP(TAG, query_string, strlen(query_string), ESP_LOG_INFO);
        config.query = query_string;

        esp_http_client_handle_t client = esp_http_client_init(&config);
        esp_err_t err = esp_http_client_perform(client);
        esp_http_client_cleanup(client);
        if (err == ESP_OK) {
            ESP_LOGI(TAG, "HTTP GET Status = %d, content_length = %"PRId64,
                    esp_http_client_get_status_code(client),
                    esp_http_client_get_content_length(client));
        } else {
            ESP_LOGE(TAG, "Tag found request failed: %s", esp_err_to_name(err));
            success = false;
            break;
        }
    } while(0);

    if (tag_data_encoded) free(tag_data_encoded);
    if (uid_encoded) free(uid_encoded);
    if (query_string) free(query_string);

    if (success) {
        led_global_set(led_global_state_none);
    } else {
        led_global_set(led_global_state_critical_error);
    }
    return success;
}

/**
 * @brief Inform the backend that an unformatted tag was found
 *
 * @param slot_number Slot number where the tag was found (1..N)
 * @return true Call success
 * @return false Call failed
 */
bool backend_unformatted_tag_found(uint16_t slot_number)
{
    if (!backend_address_known()) {
        ESP_LOGE(TAG, "Address of backend not known");
        return false;
    }

    uint8_t *uid = tag_get_uid(slot_number-1);

    ESP_LOGI(TAG, "UID for slot %" PRIu16 ":", slot_number);
    ESP_LOG_BUFFER_HEXDUMP(TAG, uid, strlen((char*) uid), ESP_LOG_INFO);

    bool success = true;
    esp_http_client_config_t config = {
        .host = (const char*) &g_backend_address,
        .port = g_backend_port,
        .path = "/unformattedtagfound",
        .event_handler = NULL,
    };

    char *uid_encoded = 0;
    char *query_string = 0;

    do {
        uid_encoded = (char*) malloc(2 * strlen((char*) uid) + 1);
        if (!uid_encoded) {
            ESP_LOGE(TAG, "Failed to allocate memory for uid");
            success = false;
            break;
        }

        uint32_t uid_encoded_len = example_uri_encode(uid_encoded, (char*) uid, strlen((char*) uid));
        uid_encoded[uid_encoded_len] = 0;

        uint32_t query_len = 1 + strlen("slot=1&uid=") + strlen(uid_encoded);
        query_string = malloc(query_len);
        if (!query_string) {
            ESP_LOGE(TAG, "Failed to allocate %" PRIi32 " bytes of memory for query string", query_len);
            success = false;
            break;
        }
        memset(query_string, 0, query_len);
        int written = snprintf(query_string, query_len, "slot=%" PRIu16 "&uid=%s", slot_number, uid_encoded);
        if (written < 0 || written >= query_len) {
            ESP_LOGE(TAG, "Failed to create query string, written=%d, query_len=%" PRIu32, written, query_len);
            success = false;
            break;
        }
        ESP_LOGI(TAG, "Creating query string for slot %" PRIu16 " and uid %s", slot_number, uid_encoded);
        ESP_LOG_BUFFER_HEXDUMP(TAG, query_string, strlen(query_string), ESP_LOG_INFO);
        config.query = query_string;

        esp_http_client_handle_t client = esp_http_client_init(&config);
        esp_err_t err = esp_http_client_perform(client);
        esp_http_client_cleanup(client);
        if (err == ESP_OK) {
            ESP_LOGI(TAG, "HTTP GET Status = %d, content_length = %"PRId64,
                    esp_http_client_get_status_code(client),
                    esp_http_client_get_content_length(client));
        } else {
            ESP_LOGE(TAG, "Unformatted tag request failed: %s", esp_err_to_name(err));
            success = false;
            break;
        }
    } while(0);

    if (uid_encoded) {
        free((void*) uid_encoded);
    }
    if (query_string) {
        free((void*) query_string);
    }

    if (success) {
        led_global_set(led_global_state_none);
    } else {
        led_global_set(led_global_state_critical_error);
    }
    return success;
}

/**
 * @brief Inform the backend that a tag was removed
 *
 * @param slot_number Slot number where the tag was found (1..N)
 * @return true Call success
 * @return false Call failed
 */
bool backend_tag_removed(uint16_t slot_number)
{
    if (!backend_address_known()) {
        ESP_LOGE(TAG, "Address of backend not known");
        return false;
    }

    bool success = true;

    esp_http_client_config_t config = {
        .host = (const char*) &g_backend_address,
        .port = g_backend_port,
        .path = "/tagremoved",
        .event_handler = NULL,
    };

    char *query_string = 0;
    do {
        uint32_t query_len = 1 + strlen("slot=1");
        query_string = malloc(query_len);
        if (!query_string) {
            ESP_LOGE(TAG, "Failed to allocate %" PRIi32 " bytes of memory for query string", query_len);
            success = false;
            break;
        }
        snprintf(query_string, query_len, "slot=%" PRIu8, slot_number);
        config.query = query_string;
        esp_http_client_handle_t client = esp_http_client_init(&config);
        esp_err_t err = esp_http_client_perform(client);
        esp_http_client_cleanup(client);
        if (err == ESP_OK) {
            ESP_LOGI(TAG, "HTTP GET Status = %d, content_length = %"PRId64,
                    esp_http_client_get_status_code(client),
                    esp_http_client_get_content_length(client));
        } else {
            ESP_LOGE(TAG, "Tag removed request failed: %s", esp_err_to_name(err));
            success = false;
            break;
        }
    } while(0);

    if (query_string) {
        free((void*) query_string);
    }

    if (success) {
        led_global_set(led_global_state_none);
    } else {
        led_global_set(led_global_state_critical_error);
    }
    return success;
}

/**
 * @brief Inform the backend that we have rebooted
 *
 * @return true Call success
 * @return false Call failed
 */
bool backend_reboot(void)
{
    if (!backend_address_known()) {
        ESP_LOGE(TAG, "Address of backend not known");
        return false;
    }

    bool success = true;

    esp_http_client_config_t config = {
        .host = (const char*) &g_backend_address,
        .port = g_backend_port,
        .path = "/reboot",
        .event_handler = NULL,
    };

    do {
        config.query = "";
        esp_http_client_handle_t client = esp_http_client_init(&config);
        esp_err_t err = esp_http_client_perform(client);
        esp_http_client_cleanup(client);
        if (err == ESP_OK) {
            ESP_LOGI(TAG, "HTTP GET Status = %d, content_length = %"PRId64,
                    esp_http_client_get_status_code(client),
                    esp_http_client_get_content_length(client));
        } else {
            ESP_LOGE(TAG, "Reboot request failed: %s", esp_err_to_name(err));
            success = false;
            break;
        }
    } while(0);

    if (success) {
        led_global_set(led_global_state_none);
    } else {
        led_global_set(led_global_state_critical_error);
    }
    return success;
}

/**
 * @brief Send heartbeat to backend
 * @return true Call success
 * @return false Call failed
 */
bool backend_heartbeat(void)
{
    ESP_LOGD(TAG, "Calling heartbeat API on backend %s:%" PRIu32, g_backend_address, g_backend_port);

    if (!backend_address_known()) {
        ESP_LOGE(TAG, "Address of backend not known");
        return false;
    }

    bool success = true;

    esp_http_client_config_t config = {
        .host = (const char*) &g_backend_address,
        .port = g_backend_port,
        .path = "/heartbeat",
        .event_handler = NULL,
    };

    do {
        config.query = "";
        esp_http_client_handle_t client = esp_http_client_init(&config);
        esp_err_t err = esp_http_client_perform(client);
        esp_http_client_cleanup(client);
        if (err == ESP_OK) {
            ESP_LOGI(TAG, "HTTP GET Status = %d, content_length = %"PRId64,
                    esp_http_client_get_status_code(client),
                    esp_http_client_get_content_length(client));
        } else {
            ESP_LOGE(TAG, "Heartbeat request failed: %s", esp_err_to_name(err));
            success = false;
            break;
        }
    } while(0);

    if (success) {
        led_global_set(led_global_state_none);
    } else {
        led_global_set(led_global_state_critical_error);
    }
    return success;
}

bool backend_ota_start(void)
{
    if (!backend_address_known()) {
        ESP_LOGE(TAG, "Address of backend not known");
        return false;
    }

    bool success = false;

    esp_http_client_config_t config = {
        .host = (const char*) &g_backend_address,
        .port = g_backend_port,
        .path = "/ota/start",
        .event_handler = NULL,
    };

    do {
        config.query = "";
        esp_http_client_handle_t client = esp_http_client_init(&config);
        esp_err_t err = esp_http_client_perform(client);
        esp_http_client_cleanup(client);
        if (err == ESP_OK) {
            success = true;
            ESP_LOGI(TAG, "HTTP GET Status = %d, content_length = %"PRId64,
                    esp_http_client_get_status_code(client),
                    esp_http_client_get_content_length(client));
        } else {
            ESP_LOGE(TAG, "OTA start request failed: %s", esp_err_to_name(err));
            break;
        }
    } while(0);
    return success;
}

bool backend_ota_progress(uint32_t progress)
{
    if (!backend_address_known()) {
        ESP_LOGE(TAG, "Address of backend not known");
        return false;
    }

    bool success = false;

    esp_http_client_config_t config = {
        .host = (const char*) &g_backend_address,
        .port = g_backend_port,
        .path = "/ota/progress",
        .event_handler = NULL,
    };

    do {
        char query[16];
        snprintf(query, sizeof(query), "progress=%" PRIu32, progress);
        config.query = query;
        esp_http_client_handle_t client = esp_http_client_init(&config);
        esp_err_t err = esp_http_client_perform(client);
        esp_http_client_cleanup(client);
        if (err == ESP_OK) {
            success = true;
            ESP_LOGI(TAG, "HTTP GET Status = %d, content_length = %"PRId64,
                    esp_http_client_get_status_code(client),
                    esp_http_client_get_content_length(client));
        } else {
            ESP_LOGE(TAG, "OTA progress request failed: %s", esp_err_to_name(err));
            break;
        }
    } while(0);
    return success;
}

bool backend_ota_finish(bool ota_success)
{
    if (!backend_address_known()) {
        ESP_LOGE(TAG, "Address of backend not known");
        return false;
    }

    bool success = false;

    esp_http_client_config_t config = {
        .host = (const char*) &g_backend_address,
        .port = g_backend_port,
        .path = "/ota/finish",
        .event_handler = NULL,
    };

    do {
        char query[16];
        snprintf(query, sizeof(query), "success=%s", ota_success ? "true" : "false");
        config.query = query;
        esp_http_client_handle_t client = esp_http_client_init(&config);
        esp_err_t err = esp_http_client_perform(client);
        esp_http_client_cleanup(client);
        if (err == ESP_OK) {
            success = true;
            ESP_LOGI(TAG, "HTTP GET Status = %d, content_length = %"PRId64,
                    esp_http_client_get_status_code(client),
                    esp_http_client_get_content_length(client));
        } else {
            ESP_LOGE(TAG, "OTA finish request failed: %s", esp_err_to_name(err));
            break;
        }
    } while(0);
    return success;
}

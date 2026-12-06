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
#include "freertos/queue.h"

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
#include "settings.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "health.h"
#include "wifi.h"

static const char *TAG = "backend";

#define HEARTBEAT_DELAY_S  (30)
// The backend REST API answers a shelf other than the one the backend uses with this status
#define HTTP_STATUS_REFUSED  (403)
// A shelf refused for this long, in seconds, forgets the backend
#define REFUSED_FORGET_S  (5 * 60)
// Between heartbeats the backend refuses, it will not change its mind every second. /init wakes the
// heartbeat task at once.
#define REFUSED_RETRY_S  (10)
// Between heartbeats that get no answer, doubled for each one up to the longest. The backend calls
// /init when it is back, which wakes the heartbeat task at once.
#define RETRY_DELAY_S  (1)
#define RETRY_DELAY_MAX_S  (30)
// How often the shelf sends its health report, the first goes with the first heartbeat answered
#define HEALTH_INTERVAL_S  (5 * 60)
// The backend has not answered for this long: reconnect to the WiFi. A link that is up but passes
// nothing is fixed by a restart, the shelf restarts later, see health_network_restart_after_s().
#define NETWORK_RECONNECT_S  (5 * 60)

static char g_backend_address[MAX_BACKEND_ADDRESS];
static uint32_t g_backend_port = 0;
static bool heartbeat_task_running = false;
static TaskHandle_t heartbeat_handle;

// Tag events are sent to the backend by backend_event_task, not by the scanner task that found
// them: that task holds the RC522 mutex shared by all scanners, a slow backend would stall them.
#define EVENT_QUEUE_LENGTH  (16)
// How long a scanner may wait for room in a full queue
#define EVENT_POST_TIMEOUT_MS  (100)

typedef enum {
    backend_event_tag_found,
    backend_event_unformatted_tag_found,
    backend_event_tag_removed,
    backend_event_reader_state,
} backend_event_type_t;

typedef struct {
    backend_event_type_t type;
    uint16_t slot_number;
    // The event's number among the events of its slot, see latest_event
    uint32_t sequence;
    char uid[RC522_PICC_UID_STR_BUFFER_SIZE_MAX];
    char tag_data[MAX_TAG_DATA_LENGTH];
    // For backend_event_reader_state, a static string, and if disabled by the user
    const char *reader_state;
    bool by_user;
} backend_event_t;

static QueueHandle_t event_queue = NULL;
// Sequence number of the latest event posted for each slot. A failed call only shows an error on
// the slot's LEDs if no newer event has been posted, eg. the tag has not been removed since.
static volatile uint32_t latest_event[CONFIG_READER_COUNT];

static bool send_tag_found(uint16_t slot_number, const char *tag_data, const char *uid);
static bool send_unformatted_tag_found(uint16_t slot_number, const char *uid);
static bool send_tag_removed(uint16_t slot_number);
static bool send_reader_state(uint16_t slot_number, const char *state, bool by_user);
static bool send_health(void);


/* The backend has not answered for silent_s seconds: reconnect to the WiFi, later restart */
static void check_network(int64_t silent_s, bool *reconnected)
{
    uint32_t restart_s = health_network_restart_after_s();
    if (silent_s >= restart_s) {
        ESP_LOGE(TAG, "No answer from the backend for %" PRId64 " min, restarting", silent_s / 60);
        health_network_restart();
        delay_ms(250);
        esp_restart();
    } else if (!*reconnected && silent_s >= NETWORK_RECONNECT_S) {
        ESP_LOGW(TAG, "No answer from the backend for %" PRId64 " min, restarting in %" PRId64 " min if none comes",
                 silent_s / 60, (restart_s - silent_s) / 60);
        *reconnected = true;
        wifi_reconnect();
    }
}

static void backend_heartbeat_task(void *arg)
{
    // Since when the backend has refused every heartbeat (HTTP 403), 0 if it has not
    int64_t refused_since_us = 0;
    // The wait after the next heartbeat that gets no answer
    uint32_t retry_delay_s = RETRY_DELAY_S;
    // When the health report was last sent, 0 if not since the start
    int64_t health_sent_us = 0;
    // When the backend last answered, a refusal too, or the task started
    int64_t answered_us = esp_timer_get_time();
    bool reconnected = false;
    while (heartbeat_task_running) {
        bool success = false;
        int http_status = 0;
        if (backend_address_known()) {
            success = backend_heartbeat(&http_status);
            if (success || http_status != 0) {
                // The network works
                answered_us = esp_timer_get_time();
                reconnected = false;
                health_network_answered();
            } else {
                check_network((esp_timer_get_time() - answered_us) / 1000000, &reconnected);
            }
            if (success || http_status != HTTP_STATUS_REFUSED) {
                // Answered, or not reached: a backend that is down keeps its shelf
                refused_since_us = 0;
            } else if (refused_since_us == 0) {
                refused_since_us = esp_timer_get_time();
            } else if (esp_timer_get_time() - refused_since_us > (int64_t) REFUSED_FORGET_S * 1000000) {
                // The backend uses another shelf, eg. this one was replaced. Wait for a backend that
                // wants this shelf, as after WiFi setup.
                ESP_LOGW(TAG, "The backend has refused this shelf for %d s, forgetting it", REFUSED_FORGET_S);
                settings_set_string(settings_item_backend_address, "");
                ESP_LOGI(TAG, "Restarting on purpose, the shelf then waits for a backend to call /init");
                delay_ms(250);
                esp_restart();
            }
        }
        if (success && (health_sent_us == 0 ||
                        esp_timer_get_time() - health_sent_us >= (int64_t) HEALTH_INTERVAL_S * 1000000)) {
            // Not retried until the next interval if it fails, eg. an older backend without /health
            (void) send_health();
            health_sent_us = esp_timer_get_time();
        }
        uint32_t delay_s;
        if (success) {
            delay_s = HEARTBEAT_DELAY_S;
            retry_delay_s = RETRY_DELAY_S;
        } else if (http_status == HTTP_STATUS_REFUSED) {
            delay_s = REFUSED_RETRY_S;
            retry_delay_s = RETRY_DELAY_S;
        } else if (!backend_address_known()) {
            delay_s = RETRY_DELAY_S;
        } else {
            // The backend is down or restarting, or the network is
            delay_s = retry_delay_s;
            retry_delay_s = retry_delay_s * 2 > RETRY_DELAY_MAX_S ? RETRY_DELAY_MAX_S : retry_delay_s * 2;
        }
        // Woken early by backend_init() with a new address, try often again
        if (ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(1000 * delay_s)) > 0) {
            retry_delay_s = RETRY_DELAY_S;
        }
    }
    ESP_LOGI(TAG, "Backend heartbeat task exiting");
    vTaskDelete(NULL);
}

static void backend_event_task(void *arg)
{
    backend_event_t event;
    while (true) {
        if (xQueueReceive(event_queue, &event, portMAX_DELAY) != pdTRUE) {
            continue;
        }
        bool success = false;
        switch (event.type) {
            case backend_event_tag_found:
                success = send_tag_found(event.slot_number, event.tag_data, event.uid);
                break;
            case backend_event_unformatted_tag_found:
                success = send_unformatted_tag_found(event.slot_number, event.uid);
                break;
            case backend_event_tag_removed:
                // Nothing to show if it fails, the slot is empty
                if (!send_tag_removed(event.slot_number)) {
                    ESP_LOGI(TAG, "Tag removed API call failed");
                }
                success = true;
                break;
            case backend_event_reader_state:
                // The slot's LED shows a disabled reader, and the backend reads the reader
                // states from /status after a restart or /init
                (void) send_reader_state(event.slot_number, event.reader_state, event.by_user);
                success = true;
                break;
        }
        if (!success && event.sequence == latest_event[event.slot_number - 1]) {
            led_set(event.slot_number - 1, led_state_ams_error);
        }
    }
}

static void post_event(backend_event_t *event)
{
    if (event->slot_number < 1 || event->slot_number > CONFIG_READER_COUNT) {
        ESP_LOGE(TAG, "Slot number %" PRIu16 " out of range", event->slot_number);
        return;
    }
    if (event_queue == NULL) {
        ESP_LOGE(TAG, "Backend not initialized, dropping event for slot %" PRIu16, event->slot_number);
        return;
    }
    if (event->type != backend_event_reader_state) {
        // Not a tag event, it does not replace the slot's latest
        event->sequence = ++latest_event[event->slot_number - 1];
    }
    if (xQueueSend(event_queue, event, pdMS_TO_TICKS(EVENT_POST_TIMEOUT_MS)) != pdTRUE) {
        ESP_LOGE(TAG, "Backend event queue full, dropping event for slot %" PRIu16, event->slot_number);
        if (event->type != backend_event_reader_state) {
            led_set(event->slot_number - 1, led_state_ams_error);
        }
    }
}

/**
 * @brief Tell the backend that a tag was found. Returns at once, the call is made by another task.
 *
 * @param slot_number Slot number (1..N)
 * @param tag_data Tag data, copied
 * @param uid Tag UID string, copied
 */
void backend_post_tag_found(uint16_t slot_number, const char *tag_data, const char *uid)
{
    backend_event_t event = { .type = backend_event_tag_found, .slot_number = slot_number };
    strlcpy(event.tag_data, tag_data, sizeof(event.tag_data));
    strlcpy(event.uid, uid, sizeof(event.uid));
    post_event(&event);
}

/**
 * @brief Tell the backend that an unformatted tag was found. Returns at once, the call is made
 *        by another task.
 *
 * @param slot_number Slot number (1..N)
 * @param uid Tag UID string, copied
 */
void backend_post_unformatted_tag_found(uint16_t slot_number, const char *uid)
{
    backend_event_t event = { .type = backend_event_unformatted_tag_found, .slot_number = slot_number };
    strlcpy(event.uid, uid, sizeof(event.uid));
    post_event(&event);
}

/**
 * @brief Tell the backend that a tag was removed. Returns at once, the call is made by another task.
 *
 * @param slot_number Slot number (1..N)
 */
void backend_post_tag_removed(uint16_t slot_number)
{
    backend_event_t event = { .type = backend_event_tag_removed, .slot_number = slot_number };
    post_event(&event);
}

void backend_post_reader_state(uint16_t slot_number, const char *state, bool by_user)
{
    backend_event_t event = { .type = backend_event_reader_state, .slot_number = slot_number, .reader_state = state,
                              .by_user = by_user };
    post_event(&event);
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
    if (event_queue == NULL) {
        event_queue = xQueueCreate(EVENT_QUEUE_LENGTH, sizeof(backend_event_t));
        assert(event_queue != NULL);
        xTaskCreate(backend_event_task, "backend_events", 8*1024, NULL, 10, NULL);
    }
    if (!heartbeat_task_running) {
        ESP_LOGI(TAG, "Starting backend heartbeat task");
        heartbeat_task_running = true;
        xTaskCreate(backend_heartbeat_task, "heartbeat", 8*1024, NULL, 21, &heartbeat_handle);
    } else {
        // Not an error: the task reads the address for each heartbeat, it uses the new one
        ESP_LOGI(TAG, "Backend heartbeat task already running, it now calls the new address");
        backend_wake();
    }
}

void backend_wake(void)
{
    if (heartbeat_handle != NULL) {
        xTaskNotifyGive(heartbeat_handle);
    }
}

void backend_deinit(void)
{
    ESP_LOGI(TAG, "Backend deinit");
    heartbeat_task_running = false;
    heartbeat_handle = NULL;
}

// Longest response body read, the backend REST API answers "OK", "NOK", or "CANCEL" to an OTA
// progress report of an upgrade cancelled in the web app
#define RESPONSE_MAX_LENGTH  (16)

/**
 * @brief Call an endpoint of the backend REST API. The call succeeds only if the backend answers
 *        200 with "OK", it answers "NOK" when it could not handle the call, eg. when the REST API
 *        could not reach the filament backend.
 *
 * @param path Path of the endpoint, eg. "/tagfound"
 * @param query Query string, without "?"
 * @param body JSON body, POSTed, or NULL for a GET
 * @param what What is called, for the log
 * @param answer_out The answer, at least RESPONSE_MAX_LENGTH + 1 bytes, or NULL. Empty if none.
 * @return true If the backend handled the call
 */
static bool backend_request_answer(const char *path, const char *query, const char *body, const char *what,
                                   int *http_status_out, char *answer_out)
{
    if (http_status_out != NULL) {
        *http_status_out = 0;
    }
    if (answer_out != NULL) {
        answer_out[0] = 0;
    }
    if (!backend_address_known()) {
        ESP_LOGE(TAG, "Address of backend not known");
        return false;
    }

    esp_http_client_config_t config = {
        .host = (const char*) &g_backend_address,
        .port = g_backend_port,
        .path = path,
        .query = query,
        .event_handler = NULL,
    };
    esp_http_client_handle_t client = esp_http_client_init(&config);
    if (client == NULL) {
        ESP_LOGE(TAG, "Failed to create HTTP client");
        return false;
    }

    bool success = false;
    int body_length = body != NULL ? strlen(body) : 0;
    if (body != NULL) {
        esp_http_client_set_method(client, HTTP_METHOD_POST);
        esp_http_client_set_header(client, "Content-Type", "application/json");
    }
    esp_err_t err = esp_http_client_open(client, body_length);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "%s request failed: %s", what, esp_err_to_name(err));
    } else if (body_length > 0 && esp_http_client_write(client, body, body_length) != body_length) {
        ESP_LOGE(TAG, "%s request failed, could not send the body", what);
    } else if (esp_http_client_fetch_headers(client) < 0) {
        ESP_LOGE(TAG, "%s request failed, no response", what);
    } else {
        int http_status = esp_http_client_get_status_code(client);
        if (http_status_out != NULL) {
            *http_status_out = http_status;
        }
        char response[RESPONSE_MAX_LENGTH + 1] = {0};
        int length = esp_http_client_read_response(client, response, RESPONSE_MAX_LENGTH);
        if (length < 0) {
            length = 0;
        }
        response[length] = 0;
        // Allow trailing whitespace, eg. a newline
        while (length > 0 && (response[length-1] == '\n' || response[length-1] == '\r' || response[length-1] == ' ')) {
            response[--length] = 0;
        }
        if (answer_out != NULL) {
            strlcpy(answer_out, response, RESPONSE_MAX_LENGTH + 1);
        }
        success = http_status == 200 && strcmp(response, "OK") == 0;
        if (http_status == 200 && strcmp(response, "CANCEL") == 0) {
            ESP_LOGW(TAG, "%s: cancelled by the backend", what);
        } else if (success) {
            if (strcmp(path, "/heartbeat") == 0 || strcmp(path, "/health") == 0) {
                // Every 30 s and 5 min, would fill the log
                ESP_LOGD(TAG, "%s: HTTP status %d, %s", what, http_status, response);
            } else {
                ESP_LOGI(TAG, "%s: HTTP status %d, %s", what, http_status, response);
            }
        } else {
            ESP_LOGE(TAG, "%s refused by the backend: HTTP status %d, %s", what, http_status, response);
        }
    }
    esp_http_client_close(client);
    esp_http_client_cleanup(client);
    return success;
}

static bool backend_request_status(const char *path, const char *query, const char *body, const char *what, int *http_status_out)
{
    return backend_request_answer(path, query, body, what, http_status_out, NULL);
}

static bool backend_request(const char *path, const char *query, const char *what)
{
    return backend_request_status(path, query, NULL, what, NULL);
}

/**
 * @brief Show the outcome of a backend call on the global LED state
 */
static bool show_result(bool success)
{
    led_global_set(success ? led_global_state_none : led_global_state_critical_error);
    return success;
}

/**
 * @brief Send the data of a found tag to the backend
 *
 * @param slot_number Slot number (1..4)
 * @param tag_data Tag data
 * @param uid Tag UUID
 * @return true If posting was successful
 * @return false If posting failed
 */
static bool send_tag_found(uint16_t slot_number, const char *tag_data, const char *uid)
{
    if (!backend_address_known()) {
        // Not an error, the shelf shows that it waits for a backend
        ESP_LOGW(TAG, "Address of backend not known");
        return false;
    }

    bool success = false;
    char *tag_data_encoded = 0;
    char *uid_encoded = 0;
    char *query_string = 0;

    do {
        // URI encoding turns a byte into at most 3 ("%2F")
        tag_data_encoded = (char*) malloc(3 * strlen((char*) tag_data) + 1);
        if (!tag_data_encoded) {
            ESP_LOGE(TAG, "Failed to allocate memory for tag");
            break;
        }
        uid_encoded = (char*) malloc(3 * strlen((char*) uid) + 1);
        if (!uid_encoded) {
            ESP_LOGE(TAG, "Failed to allocate memory for uid");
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
            break;
        }

        snprintf(query_string, query_len, "slot=%" PRIu8 "&tag=%s&uid=%s", slot_number, tag_data_encoded, uid_encoded);
        ESP_LOG_BUFFER_HEXDUMP(TAG, query_string, strlen(query_string), ESP_LOG_INFO);
        success = backend_request("/tagfound", query_string, "Tag found");
    } while(0);

    if (tag_data_encoded) free(tag_data_encoded);
    if (uid_encoded) free(uid_encoded);
    if (query_string) free(query_string);
    return show_result(success);
}

/**
 * @brief Inform the backend that an unformatted tag was found
 *
 * @param slot_number Slot number where the tag was found (1..N)
 * @return true Call success
 * @return false Call failed
 */
static bool send_unformatted_tag_found(uint16_t slot_number, const char *uid)
{
    if (!backend_address_known()) {
        // Not an error, the shelf shows that it waits for a backend
        ESP_LOGW(TAG, "Address of backend not known");
        return false;
    }

    ESP_LOGI(TAG, "UID for slot %" PRIu16 ":", slot_number);
    ESP_LOG_BUFFER_HEXDUMP(TAG, uid, strlen((char*) uid), ESP_LOG_INFO);

    bool success = false;
    char *uid_encoded = 0;
    char *query_string = 0;

    do {
        uid_encoded = (char*) malloc(3 * strlen((char*) uid) + 1);
        if (!uid_encoded) {
            ESP_LOGE(TAG, "Failed to allocate memory for uid");
            break;
        }

        uint32_t uid_encoded_len = example_uri_encode(uid_encoded, (char*) uid, strlen((char*) uid));
        uid_encoded[uid_encoded_len] = 0;

        uint32_t query_len = 1 + strlen("slot=1&uid=") + strlen(uid_encoded);
        query_string = malloc(query_len);
        if (!query_string) {
            ESP_LOGE(TAG, "Failed to allocate %" PRIi32 " bytes of memory for query string", query_len);
            break;
        }
        memset(query_string, 0, query_len);
        int written = snprintf(query_string, query_len, "slot=%" PRIu16 "&uid=%s", slot_number, uid_encoded);
        if (written < 0 || written >= query_len) {
            ESP_LOGE(TAG, "Failed to create query string, written=%d, query_len=%" PRIu32, written, query_len);
            break;
        }
        ESP_LOGI(TAG, "Creating query string for slot %" PRIu16 " and uid %s", slot_number, uid_encoded);
        ESP_LOG_BUFFER_HEXDUMP(TAG, query_string, strlen(query_string), ESP_LOG_INFO);
        success = backend_request("/unformattedtagfound", query_string, "Unformatted tag found");
    } while(0);

    if (uid_encoded) free(uid_encoded);
    if (query_string) free(query_string);
    return show_result(success);
}

/**
 * @brief Inform the backend that a tag was removed
 *
 * @param slot_number Slot number where the tag was found (1..N)
 * @return true Call success
 * @return false Call failed
 */
static bool send_tag_removed(uint16_t slot_number)
{
    char query[16];
    snprintf(query, sizeof(query), "slot=%" PRIu16, slot_number);
    return show_result(backend_request("/tagremoved", query, "Tag removed"));
}

static bool send_reader_state(uint16_t slot_number, const char *state, bool by_user)
{
    if (!backend_address_known()) {
        return false;
    }
    char query[48];
    // by_user=1 for a reader disabled with /reader, not because it failed
    snprintf(query, sizeof(query), "slot=%" PRIu16 "&state=%s%s", slot_number, state, by_user ? "&by_user=1" : "");
    return backend_request("/readerstate", query, "Reader state");
}

/**
 * @brief Inform the backend that we have rebooted
 *
 * @return true Call success
 * @return false Call failed
 */
bool backend_reboot(void)
{
    return show_result(backend_request("/reboot", "", "Reboot"));
}

/**
 * @brief Send heartbeat to backend
 * @return true Call success
 * @return false Call failed
 */
bool backend_heartbeat(int *http_status)
{
    ESP_LOGD(TAG, "Calling heartbeat API on backend %s:%" PRIu32, g_backend_address, g_backend_port);
    return show_result(backend_request_status("/heartbeat", "", NULL, "Heartbeat", http_status));
}

/**
 * @brief Send the health report to the backend, see health.h. Called by the heartbeat task.
 */
static bool send_health(void)
{
    char *json = malloc(HEALTH_JSON_MAX_LENGTH);
    if (json == NULL) {
        ESP_LOGE(TAG, "Failed to allocate memory for the health report");
        return false;
    }
    bool success = false;
    if (health_to_json(json, HEALTH_JSON_MAX_LENGTH) > 0) {
        ESP_LOGD(TAG, "Health: %s", json);
        // Not shown on the LEDs, the heartbeat shows whether the backend is reached
        success = backend_request_status("/health", "", json, "Health", NULL);
        if (success) {
            health_crash_reported();
        }
    }
    free(json);
    return success;
}

bool backend_ota_start(void)
{
    return backend_request("/ota/start", "", "OTA start");
}

backend_ota_progress_t backend_ota_progress(uint32_t progress)
{
    char query[24];
    char answer[RESPONSE_MAX_LENGTH + 1];
    snprintf(query, sizeof(query), "progress=%" PRIu32, progress);
    if (backend_request_answer("/ota/progress", query, NULL, "OTA progress", NULL, answer)) {
        return backend_ota_progress_ok;
    }
    // The answer to a progress report is how the web app cancels, the shelf's REST API is stopped
    return strcmp(answer, "CANCEL") == 0 ? backend_ota_progress_cancel : backend_ota_progress_failed;
}

bool backend_ota_finish(bool ota_success)
{
    char query[16];
    snprintf(query, sizeof(query), "success=%s", ota_success ? "true" : "false");
    return backend_request("/ota/finish", query, "OTA finish");
}

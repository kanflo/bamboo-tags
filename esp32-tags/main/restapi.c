/*
 * A module implementing the local RESP API.
 */
#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#include <ctype.h>

#include <esp_check.h>
#include <esp_log.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <freertos/semphr.h>
#include <esp_system.h>

static const char *TAG = "api";

#include <esp_http_server.h>
#include "protocol_examples_common.h"
#include "protocol_examples_utils.h"
#include "esp_http_client.h"

#include "backend.h"
#include "restapi.h"
#include "leds.h"
#include "tag.h"
#include "settings.h"
#include "shelfota.h"
#include "delay.h"
#include "config.h"
#include "udplog.h"
#include "health.h"
#include "reader.h"

#define EXAMPLE_HTTP_QUERY_KEY_MAX_LEN  (64)

// The longest DNS label, the hostname buffer in bambootags.c holds 64 characters
#define MAX_HOSTNAME_LENGTH (63)

#define MAX_URI_HANDLERS (20)

static char g_backend_address[MAX_BACKEND_ADDRESS];
static uint32_t g_backend_port;


static httpd_handle_t g_server = NULL;

static esp_err_t ping_handler(httpd_req_t *req);
static esp_err_t identify_handler(httpd_req_t *req);
static esp_err_t init_handler(httpd_req_t *req);
static esp_err_t writetag_handler(httpd_req_t *req);
static esp_err_t erasetag_handler(httpd_req_t *req);
static esp_err_t version_handler(httpd_req_t *req);
static esp_err_t health_handler(httpd_req_t *req);
static esp_err_t reader_handler(httpd_req_t *req);
static esp_err_t status_handler(httpd_req_t *req);
static esp_err_t led_handler(httpd_req_t *req);
static esp_err_t rename_handler(httpd_req_t *req);
static esp_err_t restart_handler(httpd_req_t *req);
static esp_err_t crash_handler(httpd_req_t *req);
static esp_err_t forgetbackend_handler(httpd_req_t *req);
static esp_err_t ota_handler(httpd_req_t *req);
static esp_err_t loglevel_handler(httpd_req_t *req);

// These are the available REST endpoints, and their handlers
static const httpd_uri_t ping_endpoint = {
    .uri       = "/ping",
    .method    = HTTP_GET,
    .handler   = ping_handler,
    .user_ctx  = "pong"
};

static const httpd_uri_t identify_endpoint = {
    .uri       = "/identify",
    .method    = HTTP_GET,
    .handler   = identify_handler,
    .user_ctx  = "rogerroger"
};

static const httpd_uri_t init_endpoint = {
    .uri       = "/init",
    .method    = HTTP_GET,
    .handler   = init_handler,
};

static const httpd_uri_t writetag_endpoint = {
    .uri       = "/writetag",
    .method    = HTTP_GET,
    .handler   = writetag_handler,
};

static const httpd_uri_t erasetag_endpoint = {
    .uri       = "/erasetag",
    .method    = HTTP_GET,
    .handler   = erasetag_handler,
};

static const httpd_uri_t status_endpoint = {
    .uri       = "/status",
    .method    = HTTP_GET,
    .handler   = status_handler,
};

static const httpd_uri_t version_endpoint = {
    .uri       = "/version",
    .method    = HTTP_GET,
    .handler   = version_handler,
};

static const httpd_uri_t led_endpoint = {
    .uri       = "/led",
    .method    = HTTP_GET,
    .handler   = led_handler,
};

static const httpd_uri_t rename_endpoint = {
    .uri       = "/rename",
    .method    = HTTP_GET,
    .handler   = rename_handler,
};

static const httpd_uri_t restart_endpoint = {
    .uri       = "/restart",
    .method    = HTTP_GET,
    .handler   = restart_handler,
};

static const httpd_uri_t crash_endpoint = {
    .uri       = "/crash",
    .method    = HTTP_GET,
    .handler   = crash_handler,
};

static const httpd_uri_t forgetbackend_endpoint = {
    .uri       = "/forgetbackend",
    .method    = HTTP_GET,
    .handler   = forgetbackend_handler,
};

static const httpd_uri_t ota_endpoint = {
    .uri       = "/ota",
    .method    = HTTP_GET,
    .handler   = ota_handler,
};

static const httpd_uri_t loglevel_endpoint = {
    .uri       = "/loglevel",
    .method    = HTTP_GET,
    .handler   = loglevel_handler,
};

// Enable or disable a slot's tag reader by the user, see reader.h
static const httpd_uri_t reader_endpoint = {
    .uri       = "/reader",
    .method    = HTTP_GET,
    .handler   = reader_handler,
};

// The health report the shelf also sends to the backend, see health.h
static const httpd_uri_t health_endpoint = {
    .uri       = "/health",
    .method    = HTTP_GET,
    .handler   = health_handler,
};

/**
 * @brief Convenient wrapper for httpd_resp_send_chunk.
 */
esp_err_t httpd_resp_send_str(httpd_req_t *req, char *str)
{
    return httpd_resp_send_chunk(req, str, strlen(str));
}

/**
 * @brief printf style wrapper for httpd_resp_send_chunk.
 */
esp_err_t httpd_resp_sendf(httpd_req_t *req, const char *format, ...)
{
    #define REST_BUF_STR_SIZE  (256)
    esp_err_t status;
    va_list args;
    char *buf = malloc(REST_BUF_STR_SIZE);
    if (!buf) {
        httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory");
        return ESP_ERR_NO_MEM;
    }
    va_start(args, format);
    (void) vsnprintf(buf, REST_BUF_STR_SIZE, format, args);
    status = httpd_resp_send_chunk(req, buf, strlen(buf));
    va_end(args);
    free(buf);
    return status;
}

/**
 * @brief Initialize the local REST API
 */
void restapi_init(char *backend_address, uint32_t backend_port)
{
    ESP_LOGI(TAG, "REST API init");

    httpd_config_t config = HTTPD_DEFAULT_CONFIG();
    config.max_uri_handlers = MAX_URI_HANDLERS;
    config.lru_purge_enable = true;
    config.server_port = REST_API_PORT;
    // The default 4 KB left only 260 bytes of headroom in the health report, an overflow restarts the shelf
    config.stack_size = 6 * 1024;
    // The web server of WiFi provisioning uses the default control port, and is still running for
    // a few seconds after the shelf has joined the network and this server is started
    config.ctrl_port = ESP_HTTPD_DEF_CTRL_PORT + 1;

    memset(g_backend_address, 0, sizeof(g_backend_address));
    strncpy(g_backend_address, backend_address, MAX_BACKEND_ADDRESS-1);
    g_backend_port = backend_port;

    // Start the httpd server
    ESP_LOGI(TAG, "Starting REST server on port %d", config.server_port);
    if (httpd_start(&g_server, &config) == ESP_OK) {
        // Set URI handlers
        ESP_LOGI(TAG, "Registering URI handlers");
        assert(httpd_register_uri_handler(g_server, &ping_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &identify_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &init_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &writetag_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &erasetag_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &status_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &led_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &version_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &rename_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &restart_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &crash_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &forgetbackend_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &ota_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &loglevel_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &health_endpoint) == ESP_OK);
        assert(httpd_register_uri_handler(g_server, &reader_endpoint) == ESP_OK);
#if CONFIG_EXAMPLE_BASIC_AUTH
        httpd_register_basic_auth(g_server);
#endif
    } else {
        ESP_LOGI(TAG, "Error starting REST API");
    }
}

void restapi_deinit(void)
{
    ESP_LOGI(TAG, "Stopping REST API");
    if (g_server == NULL) {
        return;
    }
    if (httpd_stop(g_server) == ESP_OK) {
        g_server = NULL;
        ESP_LOGI(TAG, "REST API stopped");
    } else {
        ESP_LOGI(TAG, "Error stopping REST API");
    }
}


/* The ping handler */
static esp_err_t ping_handler(httpd_req_t *req)
{
    const char* resp_str = (const char*) req->user_ctx;
    httpd_resp_send(req, resp_str, HTTPD_RESP_USE_STRLEN);
    return ESP_OK;
}

/* The identify handler */
static esp_err_t identify_handler(httpd_req_t *req)
{
    const char* resp_str = (const char*) req->user_ctx;
    led_global_set(led_global_state_identifying);
    httpd_resp_send(req, resp_str, HTTPD_RESP_USE_STRLEN);
    return ESP_OK;
}

// How long /status waits for the scanners to let go of the tags
#define STATUS_MUTEX_TIMEOUT_MS  (5000)

/* A copy of a slot for /status, taken while holding the RC522 mutex */
typedef struct {
    uint32_t index;
    bool present;
    bool valid;
    char uid[RC522_PICC_UID_STR_BUFFER_SIZE_MAX];
    char data[MAX_TAG_DATA_LENGTH];
} slot_status_t;

/* Send str as the contents of a JSON string, escaping what JSON requires */
static esp_err_t send_json_escaped(httpd_req_t *req, const char *str)
{
    char buf[64];
    size_t len = 0;
    esp_err_t status = ESP_OK;
    for (const unsigned char *p = (const unsigned char*) str; *p && status == ESP_OK; p++) {
        if (len > sizeof(buf) - 7) {
            status = httpd_resp_send_chunk(req, buf, len);
            len = 0;
        }
        if (*p == '"' || *p == '\\') {
            buf[len++] = '\\';
            buf[len++] = *p;
        } else if (*p < 0x20) {
            len += snprintf(&buf[len], sizeof(buf) - len, "\\u%04x", *p);
        } else {
            buf[len++] = *p;
        }
    }
    if (status == ESP_OK && len > 0) {
        status = httpd_resp_send_chunk(req, buf, len);
    }
    return status;
}

/* The reader status handler */
static esp_err_t status_handler(httpd_req_t *req)
{
    // The scanner tasks change the tags while holding the RC522 mutex, copy them holding it too
    slot_status_t *slots = calloc(CONFIG_READER_COUNT, sizeof(slot_status_t));
    if (!slots) {
        httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory");
        return ESP_ERR_NO_MEM;
    }
    // NULL until the scanners have been started, the backend may ask before that (after /reboot)
    // and there are no tags yet then
    SemaphoreHandle_t mutex = tag_get(0)->rc522_mutex;
    if (mutex != NULL && xSemaphoreTake(mutex, pdMS_TO_TICKS(STATUS_MUTEX_TIMEOUT_MS)) != pdTRUE) {
        free(slots);
        ESP_LOGE(TAG, "Failed to take RC522 semaphore");
        httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Tag readers busy");
        return ESP_FAIL;
    }
    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        tag_t *tag = tag_get(i);
        slots[i].index = tag->index;
        slots[i].present = tag_present(i);
        slots[i].valid = tag_valid(i);
        strlcpy(slots[i].uid, (char*) tag_get_uid(i), sizeof(slots[i].uid));
        if (slots[i].valid) {
            strlcpy(slots[i].data, (char*) tag->tag_data, sizeof(slots[i].data));
        }
    }
    if (mutex != NULL) {
        xSemaphoreGive(mutex);
    }

    esp_err_t status;
    status = httpd_resp_send_str(req, "{\n");
    status = httpd_resp_send_str(req, "  \"tags\": [\n");
    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        slot_status_t *slot = &slots[i];
        status = httpd_resp_send_str(req, "    {\n");
        status = httpd_resp_sendf(req, "      \"index\": %lu,\n", slot->index);
        status = httpd_resp_sendf(req, "      \"present\": %s,\n", slot->present ? "true" : "false");
        status = httpd_resp_sendf(req, "      \"valid\": %s,\n", slot->valid ? "true" : "false");
        reader_info_t reader;
        reader_get_info(i, &reader);
        status = httpd_resp_sendf(req, "      \"reader\": \"%s\",\n      \"reader_by_user\": %s,\n",
                                  reader_state_name(reader.state),
                                  reader.state == reader_state_disabled && reader.disabled_by_user ? "true" : "false");
        if (slot->present) {
            status = httpd_resp_send_str(req, "      \"uid\": \"");
            status = send_json_escaped(req, slot->uid);
            status = httpd_resp_send_str(req, "\",\n");
        } else {
            status = httpd_resp_send_str(req, "      \"uid\": null,\n");
        }
        if (slot->valid) {
            status = httpd_resp_send_str(req, "      \"data\": \"");
            status = send_json_escaped(req, slot->data);
            status = httpd_resp_send_str(req, "\"\n");
        } else {
            status = httpd_resp_send_str(req, "      \"data\": null\n");
        }
        if (i == CONFIG_READER_COUNT-1) {
            status = httpd_resp_send_str(req, "    }\n");
        } else {
            status = httpd_resp_send_str(req, "    },\n");
        }
    }
    status = httpd_resp_send_str(req, "  ]\n");
    status = httpd_resp_send_str(req, "}\n");

    status = httpd_resp_send_chunk(req, NULL, 0);
    free(slots);

    return status;
}

/* The reader handler: /reader?slot=N&enable=1 enables the slot's tag reader, enable=0 disables it */
static esp_err_t reader_handler(httpd_req_t *req)
{
    char query[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN] = {0};
    char slot_param[8] = {0};
    char enable_param[8] = {0};
    if (httpd_req_get_url_query_str(req, query, sizeof(query)) != ESP_OK ||
        httpd_query_key_value(query, "slot", slot_param, sizeof(slot_param)) != ESP_OK ||
        httpd_query_key_value(query, "enable", enable_param, sizeof(enable_param)) != ESP_OK) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing slot or enable parameter");
    }
    int slot_number = atoi(slot_param);
    if (slot_number < 1 || slot_number > CONFIG_READER_COUNT ||
        (strcmp(enable_param, "0") != 0 && strcmp(enable_param, "1") != 0)) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Slot or enable out of range");
    }
    if (!reader_set_enabled(slot_number - 1, strcmp(enable_param, "1") == 0)) {
        return httpd_resp_send_err(req, HTTPD_404_NOT_FOUND, "The slot's reader did not start");
    }
    return httpd_resp_send(req, "OK", HTTPD_RESP_USE_STRLEN);
}

/* The health handler, the report as JSON */
static esp_err_t health_handler(httpd_req_t *req)
{
    char *json = malloc(HEALTH_JSON_MAX_LENGTH);
    if (json == NULL) {
        return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory");
    }
    esp_err_t status;
    if (health_to_json(json, HEALTH_JSON_MAX_LENGTH) < 0) {
        status = httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Health report too long");
    } else {
        httpd_resp_set_type(req, "application/json");
        status = httpd_resp_send(req, json, HTTPD_RESP_USE_STRLEN);
    }
    free(json);
    return status;
}

/* The version handler */
static esp_err_t version_handler(httpd_req_t *req)
{
    char*  buf;
    size_t buf_len;
    char mdns_name[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN] = {0};


    /* Get header, extra byte for null termination */
    buf_len = httpd_req_get_hdr_value_len(req, "Host") + 1;
    if (buf_len > 1) {
        buf = malloc(buf_len);
        if (!buf) {
            httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory");
            return ESP_ERR_NO_MEM;
        }
        /* Copy null terminated value string into buffer */
        if (httpd_req_get_hdr_value_str(req, "Host", buf, buf_len) == ESP_OK) {
            ESP_LOGD(TAG, "Found header => Host: %s", buf);
        }
        free(buf);
    }

    esp_err_t status;
    if (!settings_get_string(settings_item_mdns_hostname, mdns_name, sizeof(mdns_name)) || strlen(mdns_name) == 0) {
        settings_default_hostname(mdns_name, sizeof(mdns_name));
    }
    (void) httpd_resp_send_str(req, "{\n");

    (void) httpd_resp_send_str(req, "  \"name\": \"");
    (void) httpd_resp_send_str(req, mdns_name);
    (void) httpd_resp_send_str(req, "\",\n");

    (void) httpd_resp_send_str(req, "  \"version\": \"");
    (void) httpd_resp_send_str(req, BUILD_FULL_REV);
    (void) httpd_resp_send_str(req, "\",\n");

    // Tags are written with named fields, see tag.h. The backend does not write tags to a shelf
    // without it, it would write them in a format the shelf cannot read back.
    (void) httpd_resp_send_str(req, "  \"named_tags\": true\n");

    (void) httpd_resp_send_str(req, "}\n");
    status = httpd_resp_send_chunk(req, NULL, 0);

    return status;
}

/**
 * @brief The init handler that among other things receives the backend address
 *
 * @param req The request
 * @return esp_err_t Status of call
 */
static esp_err_t init_handler(httpd_req_t *req)
{
    char*  buf;
    size_t buf_len;
    uint32_t new_backend_port = g_backend_port;

    // Read URL query string, extra byte for null termination.
    buf_len = httpd_req_get_url_query_len(req) + 1;
    if (buf_len > 1) {
        buf = malloc(buf_len);
        if (!buf) {
            httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory");
            return ESP_ERR_NO_MEM;
        }
        if (httpd_req_get_url_query_str(req, buf, buf_len) == ESP_OK) {
            ESP_LOGD(TAG, "Found URL query => %s", buf);
            char param[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN], dec_param[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN] = {0};
            /* Get value of expected key from query string */
            // @todo: this could look a lot cleaner
            if (httpd_query_key_value(buf, "port", param, sizeof(param)) == ESP_OK) {
                new_backend_port = atoi((char*) param);
                ESP_LOGD(TAG, "port=%" PRIu32, new_backend_port);
                if (new_backend_port == 0) {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Illegal port parameter");
                    free(buf);
                    return ESP_OK;
                }
            } else {
                httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing port parameter");
                free(buf);  // @todo: multiple free are not nice
                return ESP_OK;
            }
            if (httpd_query_key_value(buf, "server", param, sizeof(param)) == ESP_OK) {
                ESP_LOGD(TAG, "server=%s", param);
                example_uri_decode(dec_param, param, strnlen(param, EXAMPLE_HTTP_QUERY_KEY_MAX_LEN));
                ESP_LOGD(TAG, "Decoded server=%s", dec_param);
                if (strlen(dec_param) == 0) {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Empty server parameter");
                    free(buf);
                    return ESP_OK;
                } else if (strlen(dec_param) < sizeof(g_backend_address)) {
                    if (strcmp(dec_param, g_backend_address) != 0 || new_backend_port != g_backend_port) {
                        ESP_LOGI(TAG, "Backend address changed, reinitializing backend module");
                        strncpy((char*) g_backend_address, dec_param, sizeof(g_backend_address));
                        g_backend_port = new_backend_port;
                        settings_set_string(settings_item_backend_address, (char*) g_backend_address);
                        settings_set_uint32(settings_item_backend_port, g_backend_port);
                        backend_init((char*) g_backend_address, g_backend_port);
                    } else {
                        ESP_LOGI(TAG, "Backend address unchanged");
                        // The backend is back or wants this shelf again, answer it without waiting
                        backend_wake();
                    }
                } else {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Server parameter too long");
                    free(buf);
                    return ESP_OK;
                }
            } else {
                httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing server parameter");
                free(buf);  // @todo: multiple free are not nice
                return ESP_OK;
            }
        } else {
            httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing server/port parameters");
        }
        free(buf);  // @todo: multiple free are not nice
    }

    const char* resp_str = "OK";
    httpd_resp_send(req, resp_str, HTTPD_RESP_USE_STRLEN);

    return ESP_OK;
}

/* The write tag handler. Responds with 200 if writing was successful, 500 otherwise */
static esp_err_t writetag_handler(httpd_req_t *req)
{
    char *buf = 0;
    char *encoded_param_data = 0;
    char *tag_data = 0;
    char *write_data = 0;
    uint32_t slot_number = 0;
    size_t buf_len;
    bool request_ok = false;
    esp_err_t status = ESP_FAIL;
    tag_status_t tag_status = tag_error;
    // The UID the tag in the slot must have, empty for any tag
    char uid[RC522_PICC_UID_STR_BUFFER_SIZE_MAX] = {0};

    // Read URL query string, extra byte for null termination.
    buf_len = httpd_req_get_url_query_len(req) + 1;
    do {
        if (buf_len > 1) {
            buf = malloc(buf_len);
            if (!buf) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 1");
                status = ESP_ERR_NO_MEM;
                break;
            }
            encoded_param_data = malloc(buf_len);
            if (!encoded_param_data) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 2");
                status = ESP_ERR_NO_MEM;
                break;
            }
            tag_data = malloc(buf_len);
            if (!tag_data) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 3");
                status = ESP_ERR_NO_MEM;
                break;
            }

            memset(buf, 0, buf_len);
            memset(encoded_param_data, 0, buf_len);
            memset(tag_data, 0, buf_len);

            if (httpd_req_get_url_query_str(req, buf, buf_len) == ESP_OK) {
                ESP_LOGD(TAG, "Found URL query => %s", buf);
                /* Get value of expected key from query string */
                if (httpd_query_key_value(buf, "tag", encoded_param_data, buf_len) == ESP_OK) {
                    ESP_LOGD(TAG, "tag=%s", encoded_param_data);
                    example_uri_decode(tag_data, encoded_param_data, strnlen(encoded_param_data, buf_len));
                    ESP_LOGD(TAG, "Decoded tag=%s", tag_data);
                } else {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing tag parameter");
                    break;
                }
                if (httpd_query_key_value(buf, "slot", encoded_param_data, buf_len) == ESP_OK) {
                    slot_number = atoi((char*) encoded_param_data);
                    ESP_LOGD(TAG, "slot=%" PRIu32, slot_number);
                    if (slot_number < 1 || slot_number > CONFIG_READER_COUNT) {
                        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Slot number error");
                        break;
                    }
                } else {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing slot parameter");
                    break;
                }
                if (httpd_query_key_value(buf, "uid", encoded_param_data, buf_len) == ESP_OK) {
                    // Room for an encoded UID, the decoder does not null terminate
                    char decoded[3 * RC522_PICC_UID_STR_BUFFER_SIZE_MAX] = {0};
                    example_uri_decode(decoded, encoded_param_data, strnlen(encoded_param_data, sizeof(decoded) - 1));
                    strlcpy(uid, decoded, sizeof(uid));
                }
            } else {
                httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing slot/tag parameters");
                break;
            }
        } else {
            httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing parameters");
            break;
        }
        if (uid[0] != 0 && strcmp(uid, (char*) tag_get_uid(slot_number - 1)) != 0) {
            // Eg. the spool was swapped since the writer read the tag
            ESP_LOGW(TAG, "Not writing slot %" PRIu32 ", the tag is not %s", slot_number, uid);
            httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Another tag is in the slot");
            break;
        }
        request_ok = true;
    } while(0);

    if (request_ok) {
        // The format is described in tag.h
        size_t write_data_len = strlen(tag_data) + strlen("FLMNT//0000") + 1;
        write_data = malloc(write_data_len);
        if (write_data) {
            uint16_t crc = crc16(tag_data, strlen(tag_data));
            snprintf(write_data, write_data_len, "FLMNT/%s/%04x", tag_data, crc);
            ESP_LOGD(TAG, "write_data=%s", write_data);
            // Reads the tag back too, which updates the tag data /status reports
            tag_status = tag_write(slot_number - 1, (uint8_t*) write_data, write_data_len);
            ESP_LOGD(TAG, "status=%u", tag_status);
            status = tag_status == tag_status_ok ? ESP_OK : ESP_FAIL;
        }
    }

    if (buf) free(buf);
    if (encoded_param_data) free(encoded_param_data);
    if (tag_data) free(tag_data);
    if (write_data) free(write_data);

    if (status == ESP_OK) {
        const char* resp_str = "OK";
        httpd_resp_send(req, resp_str, HTTPD_RESP_USE_STRLEN);
        // Same as when a written tag is placed in the slot, so that the backend sends the new
        // filament to the printer also if the writer does not tell it. The data is as read back.
        tag_t *tag = tag_get(slot_number - 1);
        if (tag != NULL && tag->tag_data != NULL) {
            led_set(slot_number - 1, led_state_ams_updating);
            backend_post_tag_found(slot_number, (char*) tag->tag_data, (char*) tag_get_uid(slot_number - 1));
        } else {
            ESP_LOGW(TAG, "The tag in slot %" PRIu32 " was written but did not read back, not reported", slot_number);
        }
    } else if (request_ok && tag_status == tag_error_too_long) {
        ESP_LOGI(TAG, "Write tag API call errored, the data is too long");
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Tag data too long for the tag");
    } else if (request_ok && tag_status == tag_error_invalid) {
        ESP_LOGI(TAG, "Write tag API call errored, the data is not a valid tag");
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Not a valid tag, the filament type or color is missing");
    } else if (request_ok) {
        ESP_LOGI(TAG, "Write tag API call errored");
        httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Error writing tag");
    }

    ESP_LOGI(TAG, "Write tag API call ended");
    return status;
}

/* The erase tag handler, erases the tag in a slot so that it reads as unformatted.
 * Query: slot=1..CONFIG_READER_COUNT. Responds "OK" when erased.
 */
static esp_err_t erasetag_handler(httpd_req_t *req)
{
    char query[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN] = {0};
    char param[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN] = {0};
    uint32_t slot_number = 0;

    if (httpd_req_get_url_query_str(req, query, sizeof(query)) != ESP_OK ||
        httpd_query_key_value(query, "slot", param, sizeof(param)) != ESP_OK) {
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing slot parameter");
        return ESP_OK;
    }
    slot_number = atoi(param);
    ESP_LOGI(TAG, "Erase tag, slot=%" PRIu32, slot_number);
    if (slot_number < 1 || slot_number > CONFIG_READER_COUNT) {
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Slot number error");
        return ESP_OK;
    }
    if (!tag_present(slot_number - 1)) {
        httpd_resp_send_err(req, HTTPD_404_NOT_FOUND, "No tag in slot");
        return ESP_OK;
    }
    if (tag_erase(slot_number - 1) != tag_status_ok) {
        httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Error erasing tag");
        return ESP_FAIL;
    }
    httpd_resp_send(req, "OK", HTTPD_RESP_USE_STRLEN);

    // Same as when an unformatted tag is placed in the slot
    led_set(slot_number - 1, led_state_unformatted_tag);
    backend_post_unformatted_tag_found(slot_number, (char*) tag_get_uid(slot_number - 1));
    return ESP_OK;
}

// Log level names used by /loglevel, indexed by esp_log_level_t
static const char *log_level_names[] = {"none", "error", "warn", "info", "debug", "verbose"};

/* The log level handler: /loglevel?level=error|warn|info|debug sets the least severe level sent
 * to the shelf log listener (see udplog.c), without level it is unchanged. Responds with the level. */
static esp_err_t loglevel_handler(httpd_req_t *req)
{
    char query[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN] = {0};
    char param[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN] = {0};

    if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK &&
        httpd_query_key_value(query, "level", param, sizeof(param)) == ESP_OK) {
        int level = -1;
        for (int i = ESP_LOG_ERROR; i <= ESP_LOG_DEBUG; i++) {
            if (strcmp(param, log_level_names[i]) == 0) {
                level = i;
                break;
            }
        }
        if (level < 0) {
            httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Level must be error, warn, info or debug");
            return ESP_OK;
        }
        udplog_set_level((esp_log_level_t) level);
    }
    httpd_resp_send(req, log_level_names[udplog_get_level()], HTTPD_RESP_USE_STRLEN);
    return ESP_OK;
}

/* The LED handler */
static esp_err_t led_handler(httpd_req_t *req)
{
    char *buf = 0;
    char *encoded_param_data = 0;
    char *state = 0;
    uint32_t slot_number = 0;
    size_t buf_len;
    bool request_ok = false;
    esp_err_t status = ESP_FAIL;
    led_state_t led_state = led_state_off;

    ESP_LOGD(TAG, "Set LED");

    // Read URL query string, extra byte for null termination.
    buf_len = httpd_req_get_url_query_len(req) + 1;
    do {
        if (buf_len > 1) {
            buf = malloc(buf_len);
            if (!buf) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 1");
                status = ESP_ERR_NO_MEM;
                break;
            }
            encoded_param_data = malloc(buf_len);
            if (!encoded_param_data) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 2");
                status = ESP_ERR_NO_MEM;
                break;
            }
            state = malloc(buf_len);
            if (!state) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 3");
                status = ESP_ERR_NO_MEM;
                break;
            }

            memset(buf, 0, buf_len);
            memset(encoded_param_data, 0, buf_len);
            memset(state, 0, buf_len);

            if (httpd_req_get_url_query_str(req, buf, buf_len) == ESP_OK) {
                ESP_LOGD(TAG, "Found URL query => %s", buf);
                /* Get value of expected key from query string */
                if (httpd_query_key_value(buf, "state", encoded_param_data, buf_len) == ESP_OK) {
                    example_uri_decode(state, encoded_param_data, strnlen(encoded_param_data, buf_len));
                    ESP_LOGD(TAG, "state=%s", state);
                    if (strcmp(state, "off") == 0) {
                        led_state = led_state_off;
                    } else if (strcmp(state, "ams_updating") == 0) {
                        led_state = led_state_ams_updating;
                    } else if (strcmp(state, "ams_synced") == 0) {
                        led_state = led_state_ams_synced;
                    } else if (strcmp(state, "ams_error") == 0) {
                        led_state = led_state_ams_error;
                    } else {
                        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Illegal state parameter");
                        break;
                    }
                } else {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing state parameter");
                    break;
                }
                if (httpd_query_key_value(buf, "slot", encoded_param_data, buf_len) == ESP_OK) {
                    slot_number = atoi((char*) encoded_param_data);
                    ESP_LOGD(TAG, "slot=%" PRIu32, slot_number);
                    if (slot_number < 1 || slot_number > CONFIG_READER_COUNT) {
                        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Slot number error");
                        break;
                    }
                } else {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing slot parameter");
                    break;
                }
            } else {
                httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing parameters");
                break;
            }
        } else {
            httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing parameters");
            break;
        }
        request_ok = true;
    } while(0);

    if (request_ok) {
        status = ESP_OK;
        led_state_t current = led_get(slot_number - 1);
        if (reader_hold_led(slot_number - 1, led_state)) {
            ESP_LOGI(TAG, "Slot %" PRIu32 " LED shows the disabled reader, %s is shown when it is enabled", slot_number, state);
        } else if (led_state == led_state_off &&
            (current == led_state_unformatted_tag || current == led_state_scanner_error)) {
            // The backend turns off only the states it sets. Its off for a removed tag may arrive
            // after a new tag was put in, whose unformatted or reader error pattern stays.
            ESP_LOGI(TAG, "Slot %" PRIu32 " LED kept, off does not replace a state the shelf sets itself", slot_number);
        } else {
            ESP_LOGI(TAG, "Slot %" PRIu32 " LED set to %s", slot_number, state);
            led_set(slot_number-1, led_state);
        }
    } else {
        ESP_LOGW(TAG, "LED request NOK");
    }

    if (buf) free(buf);
    if (encoded_param_data) free(encoded_param_data);
    if (state) free(state);

    const char* resp_str = request_ok ? "OK" : "FAIL";
    httpd_resp_send(req, resp_str, HTTPD_RESP_USE_STRLEN);

    return status;
}

/* A name the shelf can use as its hostname (mDNS and DHCP): 1 to 63 letters, digits and
 * hyphens, not starting or ending with a hyphen. Longer names do not fit the hostname buffer. */
static bool valid_hostname(const char *name)
{
    size_t length = strlen(name);
    if (length == 0 || length > MAX_HOSTNAME_LENGTH || name[0] == '-' || name[length-1] == '-') {
        return false;
    }
    for (size_t i = 0; i < length; i++) {
        if (!isalnum((unsigned char) name[i]) && name[i] != '-') {
            return false;
        }
    }
    return true;
}

/* The rename handler */
static esp_err_t rename_handler(httpd_req_t *req)
{
    char *buf = 0;
    char *encoded_param_data = 0;
    char *name = 0;
    size_t buf_len;
    bool request_ok = false;

    ESP_LOGI(TAG, "Rename device");

    // Read URL query string, extra byte for null termination.
    buf_len = httpd_req_get_url_query_len(req) + 1;
    do {
        if (buf_len > 1) {
            buf = malloc(buf_len);
            if (!buf) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 1");
                break;
            }
            encoded_param_data = malloc(buf_len);
            if (!encoded_param_data) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 2");
                break;
            }
            name = malloc(buf_len);
            if (!name) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 3");
                break;
            }

            memset(buf, 0, buf_len);
            memset(encoded_param_data, 0, buf_len);
            memset(name, 0, buf_len);

            if (httpd_req_get_url_query_str(req, buf, buf_len) == ESP_OK) {
                ESP_LOGD(TAG, "Found URL query => %s", buf);
                /* Get value of expected key from query string */
                if (httpd_query_key_value(buf, "name", encoded_param_data, buf_len) == ESP_OK) {
                    example_uri_decode(name, encoded_param_data, strnlen(encoded_param_data, buf_len));
                    ESP_LOGD(TAG, "name=%s", name);
                    if (!valid_hostname(name)) {
                        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Illegal name, use up to 63 letters, digits and hyphens");
                        break;
                    }
                } else {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing name parameter");
                    break;
                }
            } else {
                httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing parameters");
                break;
            }
        } else {
            httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing parameters");
            break;
        }
        request_ok = true;
    } while(0);

    if (request_ok) {
        ESP_LOGI(TAG, "Rename request OK");
        settings_set_string(settings_item_mdns_hostname, name);
    } else {
        ESP_LOGI(TAG, "Rename request NOK");
    }

    if (buf) free(buf);
    if (encoded_param_data) free(encoded_param_data);
    if (name) free(name);

    // The error responses are sent above
    if (request_ok) {
        httpd_resp_send(req, "OK", HTTPD_RESP_USE_STRLEN);
        ESP_LOGI(TAG, "Restarting on purpose, with the new name");
        delay_ms(250);
        esp_restart(); // Reboots the ESP32
    }
    return ESP_FAIL; // Never reached in case of reboot
}

/* The rename handler */
static esp_err_t restart_handler(httpd_req_t *req)
{
    ESP_LOGI(TAG, "Restarting on purpose, the backend asked for it");
    const char* resp_str = "OK";
    httpd_resp_send(req, resp_str, HTTPD_RESP_USE_STRLEN);
    delay_ms(250);
    esp_restart(); // Reboots the ESP32
    return ESP_OK;
}

/* Crash on purpose, for testing the core dump and how the backend and the web app show a crash.
 * Needs ?sure=yes so that a browser prefetching links cannot crash the shelf. */
static esp_err_t crash_handler(httpd_req_t *req)
{
    char query[32] = {0};
    char sure[8] = {0};
    if (httpd_req_get_url_query_str(req, query, sizeof(query)) != ESP_OK ||
        httpd_query_key_value(query, "sure", sure, sizeof(sure)) != ESP_OK || strcmp(sure, "yes") != 0) {
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Add ?sure=yes to crash the shelf");
        return ESP_FAIL;
    }
    ESP_LOGW(TAG, "Crashing on purpose, the backend asked for it");
    httpd_resp_send(req, "OK", HTTPD_RESP_USE_STRLEN);
    delay_ms(250);
    // A store to address 0, a StoreProhibited panic like a real NULL pointer bug. Volatile so
    // that the compiler neither warns about nor removes it.
    static volatile uintptr_t crash_address = 0;
    *(volatile uint32_t *) crash_address = 0xdead;
    return ESP_OK; // Never reached
}

/* Forget the backend address and restart, as after WiFi setup. The shelf then waits for a backend
 * to call /init. For testing the setup, the WiFi details and the shelf name are kept. */
static esp_err_t forgetbackend_handler(httpd_req_t *req)
{
    ESP_LOGI(TAG, "The backend asked the shelf to forget it");
    settings_set_string(settings_item_backend_address, "");
    httpd_resp_send(req, "OK", HTTPD_RESP_USE_STRLEN);
    // Not a crash: the restart stops the heartbeat and the log to the old backend
    ESP_LOGI(TAG, "Restarting on purpose, the shelf then waits for a backend to call /init");
    delay_ms(250);
    esp_restart();
    return ESP_OK;
}

/* A firmware file name: letters, digits, '.', '-' and '_', not starting with '.'. It becomes
 * part of the download URL. */
static bool valid_firmware_name(const char *name)
{
    size_t length = strlen(name);
    if (length == 0 || name[0] == '.') {
        return false;
    }
    for (size_t i = 0; i < length; i++) {
        if (!isalnum((unsigned char) name[i]) && name[i] != '.' && name[i] != '-' && name[i] != '_') {
            return false;
        }
    }
    return true;
}

static esp_err_t ota_handler(httpd_req_t *req)
{
    ESP_LOGI(TAG, "OTA update requested");
    char *buf = 0;
    char *encoded_param_data = 0;
    char *firmware = 0;
    size_t buf_len;
    bool request_ok = false;

    // Read URL query string, extra byte for null termination.
    buf_len = httpd_req_get_url_query_len(req) + 1;
    do {
        // The firmware is downloaded from the backend
        if (!backend_address_known()) {
            ESP_LOGE(TAG, "Address of backend not known");
            httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Backend address not known");
            break;
        }
        if (buf_len > 1) {
            buf = malloc(buf_len);
            if (!buf) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 1");
                break;
            }
            encoded_param_data = malloc(buf_len);
            if (!encoded_param_data) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 2");
                break;
            }
            firmware = malloc(buf_len);
            if (!firmware) {
                httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory 3");
                break;
            }

            memset(buf, 0, buf_len);
            memset(encoded_param_data, 0, buf_len);
            memset(firmware, 0, buf_len);

            if (httpd_req_get_url_query_str(req, buf, buf_len) == ESP_OK) {
                ESP_LOGD(TAG, "Found URL query => %s", buf);
                /* Get value of expected key from query string */
                if (httpd_query_key_value(buf, "firmware", encoded_param_data, buf_len) == ESP_OK) {
                    example_uri_decode(firmware, encoded_param_data, strnlen(encoded_param_data, buf_len));
                    ESP_LOGD(TAG, "firmware=%s", firmware);
                    if (!valid_firmware_name(firmware)) {
                        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Illegal firmware parameter");
                        break;
                    }
                } else {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing firmware parameter");
                    break;
                }
            } else {
                httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing parameters");
                break;
            }
        } else {
            httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing parameters");
            break;
        }
        char ota_url[256];
        // Served by the backend REST API. Plain HTTP, the image is checked by its signature.
        int url_length = snprintf(ota_url, sizeof(ota_url), "http://%s:%" PRIu32 "/firmware/%s", g_backend_address, g_backend_port, firmware);
        if (url_length < 0 || (size_t) url_length >= sizeof(ota_url)) {
            httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Firmware name too long");
            break;
        }
        ESP_LOGI(TAG, "OTA URL: %s", ota_url);
        // The upgrade runs in a task of its own, which stops this server once this handler
        // has returned
        if (!shelfota_start(ota_url)) {
            httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Failed to start the upgrade");
            break;
        }
        request_ok = true;
    } while(0);

    // The error responses are sent above
    if (request_ok) {
        httpd_resp_send(req, "OK", HTTPD_RESP_USE_STRLEN);
    }

    if (buf) free(buf);
    if (encoded_param_data) free(encoded_param_data);
    if (firmware) free(firmware);
    return ESP_OK;
}

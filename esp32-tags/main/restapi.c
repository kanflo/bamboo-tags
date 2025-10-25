/*
 * A module implementing the RESP API and providing functions for interacting with the RESP API of the backend.
 */
#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>

#include <esp_check.h>
#include "esp_log.h"
static const char *TAG = "api";

#include <esp_http_server.h>
#include "protocol_examples_common.h"
#include "protocol_examples_utils.h"
#include "esp_http_client.h"

#include "restapi.h"
#include "leds.h"
#include "tag.h"

#define EXAMPLE_HTTP_QUERY_KEY_MAX_LEN  (64)

#define MAX_BACKEND_ADDRESS  (32)
char backend_address[MAX_BACKEND_ADDRESS] = "192.0.2.138";  // @todo: persist in flash
uint32_t backend_port = 8001;

uint32_t local_rest_port = 8000;


static esp_err_t ping_handler(httpd_req_t *req);
static esp_err_t init_handler(httpd_req_t *req);
static esp_err_t writetag_handler(httpd_req_t *req);
static esp_err_t status_handler(httpd_req_t *req);
static esp_err_t led_handler(httpd_req_t *req);

static const httpd_uri_t ping_endpoint = {
    .uri       = "/ping",
    .method    = HTTP_GET,
    .handler   = ping_handler,
    .user_ctx  = "pong"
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

static const httpd_uri_t status_endpoint = {
    .uri       = "/status",
    .method    = HTTP_GET,
    .handler   = status_handler,
};

static const httpd_uri_t led_endpoint = {
    .uri       = "/led",
    .method    = HTTP_GET,
    .handler   = led_handler,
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
void restapi_init(void)
{
    ESP_LOGI(TAG, "REST API init");

    httpd_handle_t server = NULL;
    httpd_config_t config = HTTPD_DEFAULT_CONFIG();
    config.lru_purge_enable = true;
    config.server_port = local_rest_port;

    // Start the httpd server
    ESP_LOGI(TAG, "Starting REST server on port %d", config.server_port);
    if (httpd_start(&server, &config) == ESP_OK) {
        // Set URI handlers
        ESP_LOGI(TAG, "Registering URI handlers");
        httpd_register_uri_handler(server, &ping_endpoint);
        httpd_register_uri_handler(server, &init_endpoint);
        httpd_register_uri_handler(server, &writetag_endpoint);
        httpd_register_uri_handler(server, &status_endpoint);
        httpd_register_uri_handler(server, &led_endpoint);
#if CONFIG_EXAMPLE_BASIC_AUTH
        httpd_register_basic_auth(server);
#endif
    } else {
        ESP_LOGI(TAG, "Error starting server!");
    }
}

/* The ping handler */
static esp_err_t ping_handler(httpd_req_t *req)
{
    const char* resp_str = (const char*) req->user_ctx;
    httpd_resp_send(req, resp_str, HTTPD_RESP_USE_STRLEN);
    return ESP_OK;
}

/* The init handler */
static esp_err_t status_handler(httpd_req_t *req)
{
    char*  buf;
    size_t buf_len;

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
            ESP_LOGI(TAG, "Found header => Host: %s", buf);
        }
        free(buf);
    }

    esp_err_t status;
    status = httpd_resp_send_str(req, "{\n");
    status = httpd_resp_send_str(req, "  \"tags\": [\n");
    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        tag_t *tag = tag_get(i);
        status = httpd_resp_send_str(req, "    {\n");
        status = httpd_resp_sendf(req, "      \"index\": %lu,\n", tag->index);
        status = httpd_resp_sendf(req, "      \"present\": %s,\n", tag_present(i) ? "true" : "false");
        status = httpd_resp_sendf(req, "      \"valid\": %s,\n", tag_valid(i) ? "true" : "false");
        if (tag_valid(i)) {
            status = httpd_resp_sendf(req, "      \"data\": \"%s\"\n", tag->tag_data);
        } else {
            status = httpd_resp_sendf(req, "      \"data\": null\n");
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

    return status;
}

/* The init handler */
static esp_err_t init_handler(httpd_req_t *req)
{
    char*  buf;
    size_t buf_len;

    // Read URL query string, extra byte for null termination.
    buf_len = httpd_req_get_url_query_len(req) + 1;
    if (buf_len > 1) {
        buf = malloc(buf_len);
        if (!buf) {
            httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory");
            return ESP_ERR_NO_MEM;
        }
        if (httpd_req_get_url_query_str(req, buf, buf_len) == ESP_OK) {
            ESP_LOGI(TAG, "Found URL query => %s", buf);
            char param[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN], dec_param[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN] = {0};
            /* Get value of expected key from query string */
            // @todo: this could look a lot cleaner
            if (httpd_query_key_value(buf, "server", param, sizeof(param)) == ESP_OK) {
                ESP_LOGI(TAG, "server=%s", param);
                example_uri_decode(dec_param, param, strnlen(param, EXAMPLE_HTTP_QUERY_KEY_MAX_LEN));
                ESP_LOGI(TAG, "Decoded server=%s", dec_param);
                if (strlen(dec_param) < sizeof(backend_address)) {
                    strncpy((char*) backend_address, dec_param, sizeof(backend_address));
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
            if (httpd_query_key_value(buf, "port", param, sizeof(param)) == ESP_OK) {
                backend_port = atoi((char*) param);
                ESP_LOGI(TAG, "port=%" PRIu32, backend_port);
            } else {
                httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing port parameter");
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

/* The write tag handler */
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
                ESP_LOGI(TAG, "Found URL query => %s", buf);
                /* Get value of expected key from query string */
                if (httpd_query_key_value(buf, "tag", encoded_param_data, buf_len) == ESP_OK) {
                    ESP_LOGI(TAG, "tag=%s", encoded_param_data);
                    example_uri_decode(tag_data, encoded_param_data, strnlen(encoded_param_data, buf_len));
                    ESP_LOGI(TAG, "Decoded tag=%s", tag_data);
                } else {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing tag parameter");
                    break;
                }
                if (httpd_query_key_value(buf, "slot", encoded_param_data, buf_len) == ESP_OK) {
                    slot_number = atoi((char*) encoded_param_data);
                    ESP_LOGI(TAG, "slot=%" PRIu32, slot_number);
                    if (slot_number < 1 || slot_number > CONFIG_READER_COUNT) {
                        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Slot number error");
                        break;
                    }
                } else {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing slot parameter");
                    break;
                }
            } else {
                httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing slot/tag parameters");
            }
        }
        request_ok = true;
    } while(0);

    if (request_ok) {
        size_t write_data_len = strlen(tag_data) + strlen("FLMNT//354a/END/") + 1;
        write_data = malloc(write_data_len);
        if (write_data) {
            uint16_t crc = crc16(tag_data, strlen(tag_data));
            snprintf(write_data, write_data_len, "FLMNT/%s/%04x/END/", tag_data, crc);
            ESP_LOGI(TAG, "write_data=%s", write_data);
            tag_status_t tag_status = tag_write(slot_number-1, (uint8_t*) write_data, write_data_len);
            ESP_LOGI(TAG, "status=%u", tag_status);
            // if (status != tag_status_ok)
            status = ESP_OK;
        }
    }

    if (buf) free(buf);
    if (encoded_param_data) free(encoded_param_data);
    if (tag_data) free(tag_data);
    if (write_data) free(write_data);

    const char* resp_str = "OK";
    httpd_resp_send(req, resp_str, HTTPD_RESP_USE_STRLEN);

    return status;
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

    ESP_LOGI(TAG, "Set LED");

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
                ESP_LOGI(TAG, "Found URL query => %s", buf);
                /* Get value of expected key from query string */
                if (httpd_query_key_value(buf, "state", encoded_param_data, buf_len) == ESP_OK) {
                    example_uri_decode(state, encoded_param_data, strnlen(encoded_param_data, buf_len));
                    ESP_LOGI(TAG, "state=%s", state);
                    if (strcmp(state, "ams_updating") == 0) {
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
                    ESP_LOGI(TAG, "slot=%" PRIu32, slot_number);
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
            }
        }
        request_ok = true;
    } while(0);

    if (request_ok) {
        ESP_LOGI(TAG, "LED request OK");
        status = ESP_OK;
        led_set(slot_number-1, led_state);
    } else {
        ESP_LOGI(TAG, "LED request NOK");
    }

    if (buf) free(buf);
    if (encoded_param_data) free(encoded_param_data);
    if (state) free(state);

    const char* resp_str = request_ok ? "OK" : "FAIL";
    httpd_resp_send(req, resp_str, HTTPD_RESP_USE_STRLEN);

    return status;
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
    tag_t *tag = tag_get(slot_number-1);
    uint8_t *tag_data = tag->tag_data;
    uint8_t *uid = tag_get_uid(slot_number-1);

    bool success = true;
    esp_http_client_config_t config = {
        .host = (const char*) backend_address,
        .port = backend_port,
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
        uid_encoded = (char*) malloc(3 * strlen((char*) uid));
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
            ESP_LOGE(TAG, "HTTP GET request failed: %s", esp_err_to_name(err));
            success = false;
            break;
        }
    } while(0);

    if (tag_data_encoded) free(tag_data_encoded);
    if (uid_encoded) free(uid_encoded);
    if (query_string) free(query_string);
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
    uint8_t *uid = tag_get_uid(slot_number-1);
    bool success = true;
    esp_http_client_config_t config = {
        .host = (const char*) backend_address,
        .port = backend_port,
        .path = "/unformattedtagfound",
        .event_handler = NULL,
    };

    char *uid_encoded = 0;
    char *query_string = 0;

    do {
        uid_encoded = (char*) malloc(2 * strlen((char*) uid));
        if (!uid_encoded) {
            ESP_LOGE(TAG, "Failed to allocate memory for uid");
            success = false;
            break;
        }

        uint32_t uid_encoded_len = example_uri_encode(uid_encoded, (char*) uid, strlen((char*) uid_encoded));
        uid_encoded[uid_encoded_len] = 0;

        uint32_t query_len = 1 + strlen("slot=1&uid=") + strlen(uid_encoded);
        query_string = malloc(query_len);
        if (!query_string) {
            ESP_LOGE(TAG, "Failed to allocate %" PRIi32 " bytes of memory for query string", query_len);
            success = false;
            break;
        }

        snprintf(query_string, query_len, "slot=%" PRIu8 "&uid=%s", slot_number, uid_encoded);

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
            ESP_LOGE(TAG, "HTTP GET request failed: %s", esp_err_to_name(err));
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
    bool success = true;

    esp_http_client_config_t config = {
        .host = (const char*) backend_address,
        .port = backend_port,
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
            ESP_LOGE(TAG, "HTTP GET request failed: %s", esp_err_to_name(err));
            success = false;
            break;
        }
    } while(0);

    if (query_string) {
        free((void*) query_string);
    }

    return success;
}

/**
 * @brief Inform the backend that we have rebooted
 *
 * @param slot_number Slot number where the tag was found (1..N)
 * @return true Call success
 * @return false Call failed
 */
bool backend_reboot(void)
{
    bool success = true;

    esp_http_client_config_t config = {
        .host = (const char*) backend_address,
        .port = backend_port,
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
            ESP_LOGE(TAG, "HTTP GET request failed: %s", esp_err_to_name(err));
            success = false;
            break;
        }
    } while(0);

    return success;
}

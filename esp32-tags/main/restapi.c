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

#include "restapi.h"

#define EXAMPLE_HTTP_QUERY_KEY_MAX_LEN  (64)

#define MAX_SERVER_ADDRESS  (32)
char server_address[MAX_SERVER_ADDRESS] = "192.0.2.138";  // @todo: persist in flash
uint32_t server_port = 8000;

/* The ping handler */
static esp_err_t ping_get_handler(httpd_req_t *req)
{
    char*  buf;
    size_t buf_len;

    /* Get header value string length and allocate memory for length + 1,
     * extra byte for null termination */
    buf_len = httpd_req_get_hdr_value_len(req, "Host") + 1;
    if (buf_len > 1) {
        buf = malloc(buf_len);
        ESP_RETURN_ON_FALSE(buf, ESP_ERR_NO_MEM, TAG, "buffer alloc failed");
        /* Copy null terminated value string into buffer */
        if (httpd_req_get_hdr_value_str(req, "Host", buf, buf_len) == ESP_OK) {
            ESP_LOGI(TAG, "Found header => Host: %s", buf);
        }
        free(buf);
    }

    buf_len = httpd_req_get_hdr_value_len(req, "Test-Header-2") + 1;
    if (buf_len > 1) {
        buf = malloc(buf_len);
        ESP_RETURN_ON_FALSE(buf, ESP_ERR_NO_MEM, TAG, "buffer alloc failed");
        if (httpd_req_get_hdr_value_str(req, "Test-Header-2", buf, buf_len) == ESP_OK) {
            ESP_LOGI(TAG, "Found header => Test-Header-2: %s", buf);
        }
        free(buf);
    }

    buf_len = httpd_req_get_hdr_value_len(req, "Test-Header-1") + 1;
    if (buf_len > 1) {
        buf = malloc(buf_len);
        ESP_RETURN_ON_FALSE(buf, ESP_ERR_NO_MEM, TAG, "buffer alloc failed");
        if (httpd_req_get_hdr_value_str(req, "Test-Header-1", buf, buf_len) == ESP_OK) {
            ESP_LOGI(TAG, "Found header => Test-Header-1: %s", buf);
        }
        free(buf);
    }

    // Read URL query string length and allocate memory for length + 1
    // (Extra byte for null termination)
    buf_len = httpd_req_get_url_query_len(req) + 1;
    if (buf_len > 1) {
        buf = malloc(buf_len);
        ESP_RETURN_ON_FALSE(buf, ESP_ERR_NO_MEM, TAG, "buffer alloc failed");
        if (httpd_req_get_url_query_str(req, buf, buf_len) == ESP_OK) {
            ESP_LOGI(TAG, "Found URL query => %s", buf);
            char param[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN], dec_param[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN] = {0};
            /* Get value of expected key from query string */
            if (httpd_query_key_value(buf, "query1", param, sizeof(param)) == ESP_OK) {
                ESP_LOGI(TAG, "Found URL query parameter => query1=%s", param);
                example_uri_decode(dec_param, param, strnlen(param, EXAMPLE_HTTP_QUERY_KEY_MAX_LEN));
                ESP_LOGI(TAG, "Decoded query parameter => %s", dec_param);
            }
            if (httpd_query_key_value(buf, "query3", param, sizeof(param)) == ESP_OK) {
                ESP_LOGI(TAG, "Found URL query parameter => query3=%s", param);
                example_uri_decode(dec_param, param, strnlen(param, EXAMPLE_HTTP_QUERY_KEY_MAX_LEN));
                ESP_LOGI(TAG, "Decoded query parameter => %s", dec_param);
            }
            if (httpd_query_key_value(buf, "query2", param, sizeof(param)) == ESP_OK) {
                ESP_LOGI(TAG, "Found URL query parameter => query2=%s", param);
                example_uri_decode(dec_param, param, strnlen(param, EXAMPLE_HTTP_QUERY_KEY_MAX_LEN));
                ESP_LOGI(TAG, "Decoded query parameter => %s", dec_param);
            }
        }
        free(buf);
    }

    /* Set some custom headers */
    httpd_resp_set_hdr(req, "Custom-Header-1", "Custom-Value-1");
    httpd_resp_set_hdr(req, "Custom-Header-2", "Custom-Value-2");

    /* Send response with custom headers and body set as the
     * string passed in user context*/
    const char* resp_str = (const char*) req->user_ctx;
    httpd_resp_send(req, resp_str, HTTPD_RESP_USE_STRLEN);

#if 0
    /* After sending the HTTP response the old HTTP request
     * headers are lost. Check if HTTP request headers can be read now. */
    if (httpd_req_get_hdr_value_len(req, "Host") == 0) {
        ESP_LOGI(TAG, "Request headers lost");
    }
#endif
    return ESP_OK;
}

static const httpd_uri_t ping = {
    .uri       = "/ping",
    .method    = HTTP_GET,
    .handler   = ping_get_handler,
    /* Let's pass response string in user
     * context to demonstrate it's usage */
    .user_ctx  = "pong"
};

/* The init handler */
static esp_err_t init_handler(httpd_req_t *req)
{
    char*  buf;
    size_t buf_len;

    // Read URL query string length and allocate memory for length + 1
    // (Extra byte for null termination)
    buf_len = httpd_req_get_url_query_len(req) + 1;
    if (buf_len > 1) {
        buf = malloc(buf_len);
        if (!buf) {
            httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory");
            return ESP_OK;
        }
        ESP_RETURN_ON_FALSE(buf, ESP_ERR_NO_MEM, TAG, "buffer alloc failed");
        if (httpd_req_get_url_query_str(req, buf, buf_len) == ESP_OK) {
            ESP_LOGI(TAG, "Found URL query => %s", buf);
            char param[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN], dec_param[EXAMPLE_HTTP_QUERY_KEY_MAX_LEN] = {0};
            /* Get value of expected key from query string */
            if (httpd_query_key_value(buf, "server", param, sizeof(param)) == ESP_OK) {
                ESP_LOGI(TAG, "server=%s", param);
                example_uri_decode(dec_param, param, strnlen(param, EXAMPLE_HTTP_QUERY_KEY_MAX_LEN));
                ESP_LOGI(TAG, "Decoded server=%s", dec_param);
                if (strlen(dec_param) < sizeof(server_address)) {
                    strncpy((char*) server_address, dec_param, sizeof(server_address));
                } else {
                    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Server parameter too long");
                    free(buf);
                    return ESP_OK;
                }
            } else {
                httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing server parameter");
                free(buf);
                return ESP_OK;
            }
            if (httpd_query_key_value(buf, "port", param, sizeof(param)) == ESP_OK) {
                server_port = atoi((char*) param);
                ESP_LOGI(TAG, "port=%" PRIu32, server_port);
            } else {
                httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing port parameter");
                free(buf);
                return ESP_OK;
            }
        }
        free(buf);
    }

    const char* resp_str = "OK";
    httpd_resp_send(req, resp_str, HTTPD_RESP_USE_STRLEN);

    return ESP_OK;
}

static const httpd_uri_t init = {
    .uri       = "/init",
    .method    = HTTP_GET,
    .handler   = init_handler,
};

void restapi_init(void)
{
    ESP_LOGI(TAG, "REST API init");

    httpd_handle_t server = NULL;
    httpd_config_t config = HTTPD_DEFAULT_CONFIG();
    config.lru_purge_enable = true;

    // Start the httpd server
    ESP_LOGI(TAG, "Starting server on port %d", config.server_port);
    if (httpd_start(&server, &config) == ESP_OK) {
        // Set URI handlers
        ESP_LOGI(TAG, "Registering URI handlers");
        httpd_register_uri_handler(server, &ping);
        httpd_register_uri_handler(server, &init);
        //httpd_register_uri_handler(server, &echo);
        //httpd_register_uri_handler(server, &ctrl);
        //httpd_register_uri_handler(server, &any);
#if CONFIG_EXAMPLE_BASIC_AUTH
        httpd_register_basic_auth(server);
#endif
    } else {
        ESP_LOGI(TAG, "Error starting server!");
    }
}


#include "esp_http_client.h"

// @todo: use thread with a queue

void restapi_tag_found(uint16_t tag_index, uint8_t *tag_data, uint8_t *uid)
{
    esp_http_client_config_t config = {
        .host = (const char*) server_address,
        .port = server_port,
        .path = "/tagfound",
        .event_handler = NULL,  // _http_event_handler,
    };

    char *tag_data_encoded = (char*) malloc(2 * strlen((char*) tag_data));
    if (!tag_data_encoded) {
        ESP_LOGE(TAG, "Failed to allocate memory for tag");
        return;
    }
    char *uid_encoded = (char*) malloc(2 * strlen((char*) uid));
    if (!uid_encoded) {
        ESP_LOGE(TAG, "Failed to allocate memory for uid");
        return;
    }

    uint32_t tag_data_encoded_len = example_uri_encode(tag_data_encoded, (char*) tag_data, strlen((char*) tag_data));
    uint32_t uid_encoded_len = example_uri_encode(uid_encoded, (char*) uid, strlen((char*) uid_encoded));
    tag_data_encoded[tag_data_encoded_len] = 0;
    uid_encoded[uid_encoded_len] = 0;

    uint32_t query_len = 1 + strlen("slot=1&tag=&uid=") + strlen(tag_data_encoded) + strlen(uid_encoded);
    char *query_string = malloc(query_len);
    if (!query_string) {
        free((void*) tag_data_encoded);
        free((void*) uid_encoded);
        ESP_LOGE(TAG, "Failed to allocate %" PRIi32 " bytes of memory for query string", query_len);
        return;
    }

    snprintf(query_string, query_len, "slot=%" PRIu8 "&tag=%s&uid=%s", tag_index, tag_data_encoded, uid_encoded);

    ESP_LOG_BUFFER_HEXDUMP(TAG, query_string, strlen(query_string), ESP_LOG_INFO);
    config.query = query_string;

    esp_http_client_handle_t client = esp_http_client_init(&config);
    esp_err_t err = esp_http_client_perform(client);
    if (err == ESP_OK) {
        ESP_LOGI(TAG, "HTTP GET Status = %d, content_length = %"PRId64,
                esp_http_client_get_status_code(client),
                esp_http_client_get_content_length(client));
    } else {
        ESP_LOGE(TAG, "HTTP GET request failed: %s", esp_err_to_name(err));
    }
    free((void*) tag_data_encoded);
    free((void*) uid_encoded);
    free((void*) query_string);
}

void restapi_tag_removed(uint16_t tag_index)
{
    esp_http_client_config_t config = {
        .host = (const char*) server_address,
        .port = server_port,
        .path = "/tagremoved",
        .event_handler = NULL,  // _http_event_handler,
    };

    uint32_t query_len = 1 + strlen("slot=1");
    char *query_string = malloc(query_len);
    if (!query_string) {
        ESP_LOGE(TAG, "Failed to allocate %" PRIi32 " bytes of memory for query string", query_len);
        return;
    }

    snprintf(query_string, query_len, "slot=%" PRIu8, tag_index);
    config.query = query_string;

    esp_http_client_handle_t client = esp_http_client_init(&config);
    esp_err_t err = esp_http_client_perform(client);
    if (err == ESP_OK) {
        ESP_LOGI(TAG, "HTTP GET Status = %d, content_length = %"PRId64,
                esp_http_client_get_status_code(client),
                esp_http_client_get_content_length(client));
    } else {
        ESP_LOGE(TAG, "HTTP GET request failed: %s", esp_err_to_name(err));
    }
    free((void*) query_string);
}

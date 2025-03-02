/*
 * My variant of ESP32 HTTPS OTA
 */
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/event_groups.h"
#include "esp_system.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_http_client.h"
#include "esp_https_ota.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "mqtt_client.h"
#include "protocol_examples_common.h"
#include "kanota.h"



/*

TODOs:

[ ] Send KANOTA_ALIVE periodically


*/
static const char *TAG = "kanota";

// Sent from the node when online
static const char *KANOTA_ONLINE = "kanota/online";
// App version sent from the node when online
static const char *KANOTA_VERSION = "kanota/version/";
// Sent to the node when it should start OTA
static const char *KANOTA_START = "kanota/start";
// Sent by the node when it is starting OTA
static const char *KANOTA_STARTING_OTA = "kanota/starting";
// Sent by the node if OTA failed
static const char *KANOTA_FAILED = "kanota/failed";
// Sent by the node if it is refusing OTA
static const char *KANOTA_REFUSING = "kanota/refusing";
// Sent by the node if OTA was sucessful
static const char *KANOTA_SUCCESS = "kanota/success";

// A ping request sent to the node
static const char *KANOTA_PING = "kanota/ping";
// A pong response sent by the node
static const char *KANOTA_PONG = "kanota/pong";
// Sent periodically by the node
static const char *KANOTA_ALIVE = "kanota/alive";


#define MQTT_ALIVE_PERIOD_S (5*60)

static SemaphoreHandle_t ota_mqtt_semaphone;
static SemaphoreHandle_t ota_operation_semaphone;
static esp_mqtt_client_handle_t ota_mqtt_client = NULL;
static char *g_node_id;

extern const uint8_t server_cert_pem_start[] asm("_binary_ca_cert_pem_start");
extern const uint8_t server_cert_pem_end[] asm("_binary_ca_cert_pem_end");

#define OTA_URL_SIZE 256

/**
 * @brief Error logging handler
 */
static void log_error_if_nonzero(const char *message, int error_code)
{
    if (error_code != 0) {
        ESP_LOGE(TAG, "Last error %s: 0x%x", message, error_code);
    }
}

static void kanota_mqtt_subscribe(esp_mqtt_client_handle_t client, char *topic)
{
    ESP_LOGI(TAG, "Taking OTA MQTT semaphore");
    if (xSemaphoreTake(ota_mqtt_semaphone, portMAX_DELAY)) {
        ESP_LOGI(TAG, "Got it");
        int msg_id = esp_mqtt_client_subscribe(client, topic, 0);
        ESP_LOGI(TAG, "Subscribed to %s, msg_id=%d", topic, (unsigned int) msg_id);
        xSemaphoreGive(ota_mqtt_semaphone);
    } else {
        ESP_LOGE(TAG, "Failed to get OTA semaphore");
    }
}

static void kanota_mqtt_publish(esp_mqtt_client_handle_t client, char *topic, char *message)
{
    ESP_LOGI(TAG, "Taking OTA MQTT semaphore");
    if (xSemaphoreTake(ota_mqtt_semaphone, portMAX_DELAY)) {
        ESP_LOGI(TAG, "Got it");
        int msg_id = esp_mqtt_client_publish(client, topic, message, 0, 1, 0);
        ESP_LOGI(TAG, "Publish %s/%s, msg_id=%d", topic, message, (unsigned int) msg_id);
        xSemaphoreGive(ota_mqtt_semaphone);
    } else {
        ESP_LOGE(TAG, "Failed to get OTA semaphore");
    }
}

static esp_err_t validate_image_header(esp_app_desc_t *new_app_info)
{
    if (new_app_info == NULL) {
        return ESP_ERR_INVALID_ARG;
    }

    const esp_partition_t *running = esp_ota_get_running_partition();
    esp_app_desc_t running_app_info;
    if (esp_ota_get_partition_description(running, &running_app_info) == ESP_OK) {
        ESP_LOGI(TAG, "Running firmware version: %s", running_app_info.version);
        ESP_LOGI(TAG, "New firmware version: %s", new_app_info->version);
    }

#ifndef CONFIG_KANOTA_SKIP_VERSION_CHECK
    if (memcmp(new_app_info->version, running_app_info.version, sizeof(new_app_info->version)) == 0) {

        ESP_LOGW(TAG, "Current running version is the same as a new. We will not continue the update.");
        return ESP_FAIL;
    }
//    if (new_app_info->version < running_app_info.version) {  // TODO: These are strings
//        ESP_LOGW(TAG, "Refusing downgrade from version .");
//        return ESP_FAIL;
//    }
#endif

    return ESP_OK;
}

static void kanota_task(void *args)
{
    (void) args;
    ESP_LOGI(TAG, "Starting Kanota");

    kanota_mqtt_publish(ota_mqtt_client, (char*) KANOTA_STARTING_OTA, g_node_id);
    ESP_LOGI(TAG, "Continuing");

    const esp_partition_t *update_partition = NULL;
    const esp_partition_t *configured = esp_ota_get_boot_partition();
    const esp_partition_t *running = esp_ota_get_running_partition();

    if (configured != running) {
        ESP_LOGW(TAG, "Configured OTA boot partition at offset 0x%08"PRIx32", but running from offset 0x%08"PRIx32,
                 configured->address, running->address);
        ESP_LOGW(TAG, "(This can happen if either the OTA boot data or preferred boot image become corrupted somehow.)");
    }
    ESP_LOGI(TAG, "Running partition type %d subtype %d (offset 0x%08"PRIx32")",
             running->type, running->subtype, running->address);

    esp_err_t ota_finish_err = ESP_OK;
    esp_http_client_config_t config = {
        .url = CONFIG_KANOTA_FIRMWARE_UPGRADE_URL,
        .cert_pem = (char *)server_cert_pem_start,
        .timeout_ms = CONFIG_KANOTA_OTA_RECV_TIMEOUT,
        .keep_alive_enable = true,
    };

#ifdef CONFIG_KANOTA_SKIP_COMMON_NAME_CHECK
    config.skip_cert_common_name_check = true;
#endif

    esp_https_ota_config_t ota_config = {
        .http_config = &config,
    };

    update_partition = esp_ota_get_next_update_partition(NULL);
    assert(update_partition != NULL);
    ESP_LOGI(TAG, "Writing to partition subtype %d at offset 0x%"PRIx32,
             update_partition->subtype, update_partition->address);

    esp_https_ota_handle_t https_ota_handle = NULL;
    esp_err_t err = esp_https_ota_begin(&ota_config, &https_ota_handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "ESP HTTPS OTA Begin failed");
        kanota_mqtt_publish(ota_mqtt_client, (char*) KANOTA_FAILED, g_node_id);
        vTaskDelete(NULL);
    }

    esp_app_desc_t app_desc;
    err = esp_https_ota_get_img_desc(https_ota_handle, &app_desc);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "esp_https_ota_read_img_desc failed");
        goto ota_end;
    }
    err = validate_image_header(&app_desc);
    if (err != ESP_OK) {
        kanota_mqtt_publish(ota_mqtt_client, (char*) KANOTA_REFUSING, g_node_id);
        ESP_LOGE(TAG, "image header verification failed");
        goto ota_end;
    }

    while (1) {
        err = esp_https_ota_perform(https_ota_handle);
        if (err != ESP_ERR_HTTPS_OTA_IN_PROGRESS) {
            break;
        }
        // esp_https_ota_perform returns after every read operation which gives user the ability to
        // monitor the status of OTA upgrade by calling esp_https_ota_get_image_len_read, which gives length of image
        // data read so far.
        ESP_LOGD(TAG, "Image bytes read: %d", esp_https_ota_get_image_len_read(https_ota_handle));
    }

    if (esp_https_ota_is_complete_data_received(https_ota_handle) != true) {
        // the OTA image was not completely received and user can customise the response to this situation.
        ESP_LOGE(TAG, "Complete data was not received.");
    }

ota_end:
    ota_finish_err = esp_https_ota_finish(https_ota_handle);
    if ((err == ESP_OK) && (ota_finish_err == ESP_OK)) {
        kanota_mqtt_publish(ota_mqtt_client, (char*) KANOTA_SUCCESS, g_node_id);
        ESP_LOGI(TAG, "ESP_HTTPS_OTA upgrade successful. Rebooting ...");
        vTaskDelay(500 / portTICK_PERIOD_MS);
        esp_restart();
    } else {
        if (ota_finish_err == ESP_ERR_OTA_VALIDATE_FAILED) {
            ESP_LOGE(TAG, "Image validation failed, image is corrupted");
        }
        ESP_LOGE(TAG, "ESP_HTTPS_OTA upgrade failed %d", ota_finish_err);
        kanota_mqtt_publish(ota_mqtt_client, (char*) KANOTA_FAILED, g_node_id);
        vTaskDelete(NULL);
    }
}

/*
 * @brief Event handler registered to receive MQTT events
 *
 *  This function is called by the MQTT client event loop.
 *
 * @param handler_args user data registered to the event.
 * @param base Event base for the handler(always MQTT Base in this example).
 * @param event_id The id for the received event.
 * @param event_data The data for the event, esp_mqtt_event_handle_t.
 */
static void kanota_mqtt_event_handler(void *handler_args, esp_event_base_t base, int32_t event_id, void *event_data)
{
    ESP_LOGD(TAG, "Event dispatched from event loop base=%s, event_id=%" PRIi32 "", base, event_id);
    esp_mqtt_event_handle_t event = event_data;
    esp_mqtt_client_handle_t client = event->client;
    int msg_id = 0;
    switch ((esp_mqtt_event_id_t)event_id) {
    case MQTT_EVENT_CONNECTED:
        ESP_LOGI(TAG, "MQTT_EVENT_CONNECTED");
        kanota_mqtt_subscribe(client, (char*) KANOTA_START);
        kanota_mqtt_subscribe(client, (char*) KANOTA_PING);
        kanota_mqtt_publish(client, (char*) KANOTA_ONLINE, g_node_id);

        esp_app_desc_t running_app_info;
        const esp_partition_t *running = esp_ota_get_running_partition();
        char *app_version;
        if (esp_ota_get_partition_description(running, &running_app_info) == ESP_OK) {
            app_version = running_app_info.version;
        } else {
            app_version = "unknown";
        }
        char topic[255];
        snprintf((char*) topic, sizeof(topic), "%s%s", KANOTA_VERSION, g_node_id);
        kanota_mqtt_publish(client, (char*) topic, app_version);
        break;
    case MQTT_EVENT_DISCONNECTED:
        ESP_LOGI(TAG, "MQTT_EVENT_DISCONNECTED");
        break;

    case MQTT_EVENT_SUBSCRIBED:
        ESP_LOGI(TAG, "MQTT_EVENT_SUBSCRIBED, msg_id=%d", (unsigned int) event->msg_id);
        ESP_LOGI(TAG, "sent publish successful, msg_id=%d", (unsigned int) msg_id);
        break;
    case MQTT_EVENT_UNSUBSCRIBED:
        ESP_LOGI(TAG, "MQTT_EVENT_UNSUBSCRIBED, msg_id=%d", (unsigned int) event->msg_id);
        break;
    case MQTT_EVENT_PUBLISHED:
        ESP_LOGI(TAG, "MQTT_EVENT_PUBLISHED, msg_id=%d", (unsigned int) event->msg_id);
        ESP_LOGI(TAG, "MQTT_EVENT_PUBLISHED, msg_id=%d", (unsigned int) event->msg_id);
        static bool has_cancelled_rollback = false;
        if (!has_cancelled_rollback) {
            esp_ota_mark_app_valid_cancel_rollback();
            has_cancelled_rollback = true;
        }
        break;
    case MQTT_EVENT_DATA:
        ESP_LOGI(TAG, "MQTT_EVENT_DATA");
        char temp[32];
        memset(temp, 0, sizeof(temp));
        memcpy(temp, event->data, sizeof(temp) < event->data_len ? sizeof(temp) : event->data_len);
        printf("TOPIC=%.*s (%d)\r\n", event->topic_len, event->topic, event->topic_len);
        bool for_me = strncmp(event->data, g_node_id, event->data_len) == 0 ||
                      strncmp(event->data, "*", event->data_len) == 0;
        if (for_me) {
            if (strncmp(event->topic, KANOTA_START, event->topic_len) == 0) {
                kanota_start();
            } else if (strncmp(event->topic, KANOTA_PING, event->topic_len) == 0) {
                kanota_mqtt_publish(client, (char*) KANOTA_PONG, g_node_id);
            } else {
                ESP_LOGE(TAG, "Unknown topic %s", event->topic);
            }
        }
        //printf("DATA=%.*s (%d)\r\n", event->data_len, event->data, event->data_len);
        //if (strncmp("ghost/color", event->topic, event->topic_len) == 0 && event->data_len == 7) {
        //    set_ghost_color(&temp[1]);
        //} else if (strncmp("ghost/fade", event->topic, event->topic_len) == 0 && event->data_len == 9) {
        //    set_ghost_fade(&temp[1]);
        //} else if (strncmp("ghost/program", event->topic, event->topic_len) == 0) {
        //    set_ghost_program(temp);
        //}
        break;
    case MQTT_EVENT_ERROR:
        ESP_LOGI(TAG, "MQTT_EVENT_ERROR");
        if (event->error_handle->error_type == MQTT_ERROR_TYPE_TCP_TRANSPORT) {
            log_error_if_nonzero("reported from esp-tls", event->error_handle->esp_tls_last_esp_err);
            log_error_if_nonzero("reported from tls stack", event->error_handle->esp_tls_stack_err);
            log_error_if_nonzero("captured as transport's socket errno",  event->error_handle->esp_transport_sock_errno);
            ESP_LOGI(TAG, "Last errno string (%s)", strerror(event->error_handle->esp_transport_sock_errno));

        }
        break;
    default:
        ESP_LOGI(TAG, "Other event id:%d", event->event_id);
        break;
    }
}

void kanota_init(char *node_id, char *mqtt_broker)
{
    g_node_id = node_id;
    esp_mqtt_client_config_t mqtt_cfg = {
        .broker.address.uri = mqtt_broker,
    };
    ESP_LOGI(TAG, "Kanota init broker:%s node:%s", mqtt_broker, g_node_id);
    ota_mqtt_semaphone = xSemaphoreCreateBinary();
    xSemaphoreGive(ota_mqtt_semaphone);
    ota_operation_semaphone = xSemaphoreCreateBinary();
    ota_mqtt_client = esp_mqtt_client_init(&mqtt_cfg);
    /* The last argument may be used to pass data to the event handler, in this example mqtt_event_handler */
    esp_mqtt_client_register_event(ota_mqtt_client, ESP_EVENT_ANY_ID, kanota_mqtt_event_handler, NULL);
    esp_mqtt_client_start(ota_mqtt_client);

}

void kanota_start(void)
{
#if 1
    kanota_task(0);
#else
    xTaskCreate(&kanota_task, "kanota_task", 1024 * 8, NULL, 5, NULL);
    if (xSemaphoreTake(ota_operation_semaphone, portMAX_DELAY)) {
        ESP_LOGE(TAG, "OTA failed, I am still here");
        kanota_mqtt_publish(ota_mqtt_client, (char*) KANOTA_FAILED, g_node_id);
    } else {
        ESP_LOGE(TAG, "Failed to get OTA operation semaphore");
    }
#endif
}

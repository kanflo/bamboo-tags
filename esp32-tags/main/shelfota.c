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
#include "esp_timer.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "mqtt_client.h"
#include "protocol_examples_common.h"

#include "shelfota.h"
#include "restapi.h"
#include "backend.h"
#include "backend.h"
#include "delay.h"
#include "leds.h"

// Give up an upgrade when no firmware data has arrived for this long, in seconds
#define OTA_STALL_TIMEOUT_S  (30)


#define OTA_IS_A_TASK

#define MAX_URL_SIZE 256

static const char *TAG = "shelfota";
static char g_url[MAX_URL_SIZE] = {0};
// Set when an upgrade is started, there is no way back except a restart
static volatile bool g_ota_started = false;

extern void app_stop_scanners(void);

/**
 * @brief Error logging handler
 */
static void log_error_if_nonzero(const char *message, int error_code)
{
    if (error_code != 0) {
        ESP_LOGE(TAG, "Last error %s: 0x%x", message, error_code);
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

#ifndef CONFIG_SHELFOTA_SKIP_VERSION_CHECK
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

static void shelfota_task(void *args)
{
    (void) args;
    bool download_successful = false;
    ESP_LOGI(TAG, "Starting Shelf OTA");

    if (!backend_ota_start()) {
        // Nothing has been stopped, the shelf keeps running
        ESP_LOGE(TAG, "Failed to notify backend about OTA start");
        led_global_set(led_global_state_none);
        g_ota_started = false;
        vTaskDelete(NULL);
        return;
    }
    // Stopped here and not in the /ota handler, httpd_stop waits for the server task and
    // must not be called from one of its handlers
    app_stop_scanners();
    restapi_deinit();
    backend_deinit();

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
    // Plain HTTP, the connection does not need to be trusted: the new image must be signed with
    // the same key as the running firmware, esp_https_ota_finish refuses it otherwise
    // (CONFIG_SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT, see esp32-tags/README.md)
    esp_http_client_config_t config = {
        .url = g_url,
        .timeout_ms = CONFIG_SHELFOTA_OTA_RECV_TIMEOUT,
        .keep_alive_enable = true,
    };

    esp_https_ota_config_t ota_config = {
        .http_config = &config,
    };

    update_partition = esp_ota_get_next_update_partition(NULL);
    assert(update_partition != NULL);
    ESP_LOGI(TAG, "Writing to partition subtype %d at offset 0x%"PRIx32,
             update_partition->subtype, update_partition->address);

    esp_https_ota_handle_t https_ota_handle = NULL;
    ESP_LOGI(TAG, "ESP HTTPS OTA Begin");
    esp_err_t err = esp_https_ota_begin(&ota_config, &https_ota_handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "ESP HTTPS OTA Begin failed");
        goto ota_end;
        //shelfota_mqtt_publish(ota_mqtt_client, (char*) shelfota_FAILED, g_node_id);
    }

    esp_app_desc_t app_desc;
    err = esp_https_ota_get_img_desc(https_ota_handle, &app_desc);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "esp_https_ota_read_img_desc failed");
        goto ota_end;
    }
    err = validate_image_header(&app_desc);
    if (err != ESP_OK) {
        //shelfota_mqtt_publish(ota_mqtt_client, (char*) shelfota_REFUSING, g_node_id);
        ESP_LOGE(TAG, "image header verification failed");
        goto ota_end;
    }

    ESP_LOGI(TAG, "Running");
    uint32_t chunk_report_size = 32 * 1024;
    uint32_t last_reported_size = 0;
    uint32_t image_size = esp_https_ota_get_image_size(https_ota_handle);
    // A read that times out also returns ESP_ERR_HTTPS_OTA_IN_PROGRESS, so a stalled download would
    // keep the shelf in this loop for ever, with its REST API stopped. Give up when no data arrives.
    uint32_t last_len_read = 0;
    int64_t last_data_us = esp_timer_get_time();
    while (1) {
        err = esp_https_ota_perform(https_ota_handle);
        if (err != ESP_ERR_HTTPS_OTA_IN_PROGRESS) {
            break;
        }
        // esp_https_ota_perform returns after every read operation which gives user the ability to
        // monitor the status of OTA upgrade by calling esp_https_ota_get_image_len_read, which gives length of image
        // data read so far.
        uint32_t image_len_read = esp_https_ota_get_image_len_read(https_ota_handle);
        if (image_len_read != last_len_read) {
            last_len_read = image_len_read;
            last_data_us = esp_timer_get_time();
        } else if (esp_timer_get_time() - last_data_us > (int64_t) OTA_STALL_TIMEOUT_S * 1000000) {
            ESP_LOGE(TAG, "No firmware data for %d s after %" PRIu32 " of %" PRIu32 " bytes, giving up",
                     OTA_STALL_TIMEOUT_S, image_len_read, image_size);
            goto ota_end;
        }
        if (image_len_read - last_reported_size >= chunk_report_size) {
            last_reported_size = image_len_read;
            uint32_t ota_progress = (image_size > 0) ? ((image_len_read * 100) / image_size) : 0;
            ESP_LOGI(TAG, "OTA Progress: %" PRIu32 " %%", ota_progress);
            if (backend_ota_progress(ota_progress) == backend_ota_progress_cancel) {
                ESP_LOGW(TAG, "The upgrade was cancelled after %" PRIu32 " of %" PRIu32 " bytes", image_len_read, image_size);
                goto ota_end;
            }
        }
    }

    ESP_LOGI(TAG, "Done");
    if (esp_https_ota_is_complete_data_received(https_ota_handle) != true) {
        // the OTA image was not completely received and user can customize the response to this situation.
        ESP_LOGE(TAG, "Complete data was not received.");
        goto ota_end;
    }
    ESP_LOGI(TAG, "Complete data was received.");
    download_successful = true;
    // Too late to cancel, the image is complete
    (void) backend_ota_progress(100);

ota_end:
    if (!download_successful) {
        if (https_ota_handle != NULL) {
            (void) esp_https_ota_abort(https_ota_handle);
        }
        (void) backend_ota_finish(false);
        ESP_LOGE(TAG, "OTA download failed");
    } else {
        ESP_LOGI(TAG, "Finishing");

#if 0
        esp_https_ota_t *handle = (esp_https_ota_t *)https_ota_handle;
        ota_finish_err = esp_ota_set_boot_partition(handle->update_partition);
#else
        ota_finish_err = esp_https_ota_finish(https_ota_handle);
#endif
        if ((err == ESP_OK) && (ota_finish_err == ESP_OK)) {
            (void) backend_ota_finish(true);
            //shelfota_mqtt_publish(ota_mqtt_client, (char*) shelfota_SUCCESS, g_node_id);
            ESP_LOGI(TAG, "ESP_HTTPS_OTA upgrade successful. Rebooting ...");
            vTaskDelay(500 / portTICK_PERIOD_MS);
            esp_restart();
        } else {
            (void) backend_ota_finish(false);
            if (ota_finish_err == ESP_ERR_OTA_VALIDATE_FAILED) {
                ESP_LOGE(TAG, "Image validation failed, the image is corrupted or not signed with the key of this firmware");
            }
            ESP_LOGE(TAG, "ESP_HTTPS_OTA upgrade failed %d", ota_finish_err);
            //shelfota_mqtt_publish(ota_mqtt_client, (char*) shelfota_FAILED, g_node_id);
        }
    }
    // The upgrade failed. The scanners, the REST API and the heartbeat are stopped, restart
    // to get the shelf running again on the current firmware.
    ESP_LOGE(TAG, "Restarting after the failed upgrade");
    vTaskDelay(500 / portTICK_PERIOD_MS);
    esp_restart();
}



bool shelfota_start(const char *url)
{
    if (g_ota_started) {
        ESP_LOGE(TAG, "OTA already started");
        return false;
    }
    if (strlen(url) >= MAX_URL_SIZE) {
        ESP_LOGE(TAG, "OTA URL too long: %s", url);
        return false;
    }
    strlcpy(g_url, url, MAX_URL_SIZE);
    g_ota_started = true;
    led_global_set(led_global_state_ota_updating);

#ifdef OTA_IS_A_TASK
    if (xTaskCreate(&shelfota_task, "shelfota_task", 1024 * 8, NULL, 5, NULL) != pdPASS) {
        ESP_LOGE(TAG, "Failed to create the OTA task");
        led_global_set(led_global_state_none);
        g_ota_started = false;
        return false;
    }
#else // OTA_IS_A_TASK
    shelfota_task(0);
#endif // OTA_IS_A_TASK
    return true;
}

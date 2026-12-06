/* A module for managing the Wi-Fi connection and provisioning */
#include <stdio.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "esp_check.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_wifi.h"
#include "esp_system.h"
#include "driver/gpio.h"
#include "wifi_provisioning/manager.h"
#include "wifi_provisioning/scheme_softap.h"

#include "config.h"
#include "delay.h"
#include "leds.h"
#include "settings.h"
#include "wifi.h"
#include "health.h"

#define TAG "wifi"

#define WIFI_CONNECTED_BIT  BIT0

#define BUTTON_POLL_MS  (50)

#define SSID_BUF_LEN      (sizeof(((wifi_sta_config_t*) 0)->ssid) + 1)
#define PASSWORD_BUF_LEN  (sizeof(((wifi_sta_config_t*) 0)->password) + 1)

static EventGroupHandle_t wifi_event_group;
static esp_netif_t *sta_netif;
/* Credentials received during provisioning, saved to settings once we have connected */
static char prov_ssid[SSID_BUF_LEN];
static char prov_password[PASSWORD_BUF_LEN];


static void event_handler(void *arg, esp_event_base_t event_base, int32_t event_id, void *event_data)
{
    if (event_base == WIFI_PROV_EVENT) {
        switch (event_id) {
            case WIFI_PROV_START:
                ESP_LOGI(TAG, "Provisioning started");
                break;
            case WIFI_PROV_CRED_RECV: {
                wifi_sta_config_t *cfg = (wifi_sta_config_t*) event_data;
                // Note: the fields are not necessarily NUL terminated
                memset(prov_ssid, 0, sizeof(prov_ssid));
                memset(prov_password, 0, sizeof(prov_password));
                memcpy(prov_ssid, cfg->ssid, sizeof(cfg->ssid));
                memcpy(prov_password, cfg->password, sizeof(cfg->password));
                ESP_LOGI(TAG, "Received credentials for '%s'", prov_ssid);
                break;
            }
            case WIFI_PROV_CRED_FAIL: {
                wifi_prov_sta_fail_reason_t *reason = (wifi_prov_sta_fail_reason_t*) event_data;
                ESP_LOGE(TAG, "Provisioning failed: %s",
                         (*reason == WIFI_PROV_STA_AUTH_ERROR) ? "authentication failed" : "access point not found");
                // Allow the user to retry with new credentials
                wifi_prov_mgr_reset_sm_state_on_failure();
                break;
            }
            case WIFI_PROV_CRED_SUCCESS:
                ESP_LOGI(TAG, "Provisioning successful, saving credentials for '%s'", prov_ssid);
                settings_set_string(settings_item_ssid, prov_ssid);
                settings_set_string(settings_item_password, prov_password);
                memset(prov_password, 0, sizeof(prov_password));
                break;
            case WIFI_PROV_END:
                ESP_LOGI(TAG, "Provisioning ended");
                wifi_prov_mgr_deinit();
                break;
            default:
                break;
        }
    } else if (event_base == WIFI_EVENT) {
        switch (event_id) {
            case WIFI_EVENT_STA_START:
                esp_wifi_connect();
                break;
            case WIFI_EVENT_STA_DISCONNECTED: {
                wifi_event_sta_disconnected_t *disconnected = (wifi_event_sta_disconnected_t*) event_data;
                ESP_LOGI(TAG, "Disconnected (reason %u), reconnecting", disconnected->reason);
                health_count_wifi_disconnect(disconnected->reason);
                xEventGroupClearBits(wifi_event_group, WIFI_CONNECTED_BIT);
                esp_wifi_connect();
                break;
            }
            case WIFI_EVENT_AP_STACONNECTED:
                ESP_LOGI(TAG, "Client connected to provisioning hotspot");
                break;
            case WIFI_EVENT_AP_STADISCONNECTED:
                ESP_LOGI(TAG, "Client disconnected from provisioning hotspot");
                break;
            default:
                break;
        }
    } else if (event_base == IP_EVENT && event_id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *event = (ip_event_got_ip_t*) event_data;
        ESP_LOGI(TAG, "Got IP address " IPSTR, IP2STR(&event->ip_info.ip));
        xEventGroupSetBits(wifi_event_group, WIFI_CONNECTED_BIT);
    }
}

/* Start the SoftAP provisioning hotspot */
void wifi_reconnect(void)
{
    ESP_LOGW(TAG, "Reconnecting to the WiFi");
    // The disconnect event connects again
    esp_err_t err = esp_wifi_disconnect();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Failed to disconnect: %s", esp_err_to_name(err));
        (void) esp_wifi_connect();
    }
}

static void start_provisioning(void)
{
    wifi_prov_mgr_config_t config = {
        .scheme = wifi_prov_scheme_softap,
        .scheme_event_handler = WIFI_PROV_EVENT_HANDLER_NONE,
    };
    ESP_ERROR_CHECK(wifi_prov_mgr_init(config));

    // The default hostname, also when the shelf has been renamed, as the QR code for setup has it
    char service_name[DEFAULT_HOSTNAME_LENGTH + 1];
    settings_default_hostname(service_name, sizeof(service_name));

    ESP_LOGI(TAG, "Starting provisioning hotspot '%s'", service_name);
    led_global_set(led_global_state_wifi_provisioning);
    // Security 1 without proof of possession and an open hotspot (no service key)
    ESP_ERROR_CHECK(wifi_prov_mgr_start_provisioning(WIFI_PROV_SECURITY_1, NULL, service_name, NULL));
}

/* Connect as station using stored credentials */
static void start_station(const char *ssid, const char *password)
{
    wifi_config_t wifi_config = { 0 };
    strncpy((char*) wifi_config.sta.ssid, ssid, sizeof(wifi_config.sta.ssid));
    strncpy((char*) wifi_config.sta.password, password, sizeof(wifi_config.sta.password));
    wifi_config.sta.scan_method = WIFI_ALL_CHANNEL_SCAN;
    wifi_config.sta.sort_method = WIFI_CONNECT_AP_BY_SIGNAL;

    ESP_LOGI(TAG, "Connecting to '%s'", ssid);
    led_global_set(led_global_state_wifi_connecting);
    // Settings is our source of truth, no need for the Wi-Fi driver to store a copy
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi_config));
    ESP_ERROR_CHECK(esp_wifi_start());
}

esp_netif_t* wifi_connect(const char *hostname)
{
    wifi_event_group = xEventGroupCreate();

    sta_netif = esp_netif_create_default_wifi_sta();
    esp_netif_create_default_wifi_ap();
    // Must be set before DHCP starts for the hostname to be included in the request
    ESP_ERROR_CHECK(esp_netif_set_hostname(sta_netif, hostname));

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));

    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_PROV_EVENT, ESP_EVENT_ANY_ID, &event_handler, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &event_handler, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &event_handler, NULL));

    char ssid[SSID_BUF_LEN];
    char password[PASSWORD_BUF_LEN];
    bool configured = settings_get_string(settings_item_ssid, ssid, sizeof(ssid)) && strlen(ssid) > 0;
    if (configured && !settings_get_string(settings_item_password, password, sizeof(password))) {
        password[0] = 0;
    }

    if (configured) {
        start_station(ssid, password);
    } else {
        ESP_LOGI(TAG, "Wi-Fi not configured");
        start_provisioning();
    }

    xEventGroupWaitBits(wifi_event_group, WIFI_CONNECTED_BIT, pdFALSE, pdTRUE, portMAX_DELAY);
    return sta_netif;
}

/* Monitor the Wi-Fi clear button, showing the hold progress on the LEDs */
static void wifi_clear_button_task(void *arg)
{
    while (1) {
        if (gpio_get_level(GPIO_WIFI_nCLR) != 0) {
            delay_ms(BUTTON_POLL_MS);
            continue;
        }

        ESP_LOGI(TAG, "Wi-Fi clear button pressed");
        uint32_t held_ms = 0;
        while (gpio_get_level(GPIO_WIFI_nCLR) == 0 && held_ms < WIFI_CLEAR_HOLD_MS) {
            // Light one more LED per second (with 4 LEDs and 4 s), the first one immediately
            led_progress_set(1 + (held_ms * CONFIG_READER_COUNT) / WIFI_CLEAR_HOLD_MS);
            delay_ms(BUTTON_POLL_MS);
            held_ms += BUTTON_POLL_MS;
        }

        if (held_ms >= WIFI_CLEAR_HOLD_MS) {
            ESP_LOGI(TAG, "Clearing Wi-Fi credentials and restarting");
            led_progress_set(CONFIG_READER_COUNT);
            settings_set_string(settings_item_ssid, "");
            settings_set_string(settings_item_password, "");
            // Restart on release, otherwise a held button would clear again after the restart
            while (gpio_get_level(GPIO_WIFI_nCLR) == 0) {
                delay_ms(BUTTON_POLL_MS);
            }
            esp_restart();
        }

        ESP_LOGI(TAG, "Wi-Fi clear button released early, ignoring");
        led_progress_stop();
    }
}

void wifi_clear_button_init(void)
{
    gpio_config_t io_conf = {
        .pin_bit_mask = 1ULL << GPIO_WIFI_nCLR,
        .mode = GPIO_MODE_INPUT,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&io_conf));
    xTaskCreate(wifi_clear_button_task, "wifi_clear", 4*1024, NULL, 5, NULL);
}

/*
 * ESP32 Bamboo Tag application
 */
#include <string.h>
#include <inttypes.h>
#include <esp_check.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/event_groups.h"
#include "esp_system.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_http_client.h"
#include "esp_https_ota.h"
#include "esp_sleep.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "protocol_examples_common.h"
#include "driver/gpio.h"

#include "mdns.h"

#include "rc522.h"
#include "rc522_types.h"
#include "driver/rc522_spi.h"
#include "rc522_picc.h"
#include "picc/rc522_nxp.h"

#include "mqtt_client.h"

#include "config.h"
#include "kanota.h"
#include "restapi.h"
#include "leds.h"
#include "tag.h"


#if CONFIG_KANOTA_CONNECT_WIFI
#include "esp_wifi.h"
#endif

static const char *TAG = "main";

//#define TIMER_WAKEUP_TIME_US (2*1000*1000)


// @todo: why does this not work?
//#define GPIO_GREEN_LED_SEL  ((1 << GPIO_GREEN_LED1)) || (1 << GPIO_GREEN_LED2)) // || (1 << GPIO_GREEN_LED3) || (1 << GPIO_GREEN_LED4))

// @todo: move to tags.c
tag_t tags[CONFIG_READER_COUNT];
SemaphoreHandle_t rc522_mutex;


#ifdef ENABLE_SCANNER_1
static rc522_spi_config_t scanner_1_config = {
    .host_id = SPI3_HOST,
    .bus_config = &(spi_bus_config_t){
        .miso_io_num = RC522_SPI_BUS_GPIO_MISO,
        .mosi_io_num = RC522_SPI_BUS_GPIO_MOSI,
        .sclk_io_num = RC522_SPI_BUS_GPIO_SCLK,
        .intr_flags = 0,
    },
    .dev_config = {
        .spics_io_num = GPIO_nCS1,  // Controlled by HW
    },
    .rst_io_num = -1, // GPIO_nRESET,
    ///.ncs_io_num = GPIO_nCS2,  // Controlled by SW
};
static rc522_driver_handle_t driver_1;
static rc522_handle_t scanner_1;
#endif // ENABLE_SCANNER_1

#ifdef ENABLE_SCANNER_2
static rc522_spi_config_t scanner_2_config = {
    .host_id = SPI3_HOST,
    .dev_config = {
        .spics_io_num = GPIO_nCS2,
    },
    .rst_io_num = -1, // GPIO_nRESET,
    //.ncs_io_num = GPIO_nCS2,
};
static rc522_driver_handle_t driver_2;
static rc522_handle_t scanner_2;
#endif // ENABLE_SCANNER_2

#ifdef ENABLE_SCANNER_3
static rc522_spi_config_t scanner_3_config = {
    .host_id = SPI3_HOST,
    .dev_config = {
        .spics_io_num = GPIO_nCS3,
    },
    .rst_io_num = -1, // GPIO_nRESET,
//    .ncs_io_num = GPIO_nCS3,
};
static rc522_driver_handle_t driver_3;
static rc522_handle_t scanner_3;
#endif // ENABLE_SCANNER_3

#ifdef ENABLE_SCANNER_4
static rc522_spi_config_t scanner_4_config = {
    .host_id = SPI3_HOST,
    .dev_config = {
        .spics_io_num = -1,
    },
    .rst_io_num = -1, // GPIO_nRESET,
    .ncs_io_num = GPIO_nCS4,
};
static rc522_driver_handle_t driver_4;
static rc522_handle_t scanner_4;
#endif // ENABLE_SCANNER_4

static void on_picc_state_changed(void *arg, esp_event_base_t base, int32_t event_id, void *data)
{
    rc522_handle_t scanner = (rc522_handle_t) arg;
    rc522_picc_state_changed_event_t *event = (rc522_picc_state_changed_event_t*) data;
    rc522_picc_t *picc = event->picc;
    uint8_t scanner_idx = 0;

    if (1 == 2) ESP_LOGE(TAG, "We will never get here");
#ifdef ENABLE_SCANNER_1
    else if (scanner == scanner_1) scanner_idx = 0;
#endif // ENABLE_SCANNER_1

#ifdef ENABLE_SCANNER_2
    else if (scanner == scanner_2) scanner_idx = 1;
#endif // ENABLE_SCANNER_2

#ifdef ENABLE_SCANNER_3
    else if (scanner == scanner_3) scanner_idx = 2;
#endif // ENABLE_SCANNER_3

#ifdef ENABLE_SCANNER_4
    else if (scanner == scanner_4) scanner_idx = 3;
#endif // ENABLE_SCANNER_4
    else {
        ESP_LOGE(TAG, "Unknown scanner");
        return;
    }

    if (picc->state == RC522_PICC_STATE_ACTIVE) {
        ESP_LOGI(TAG, "Card detected from scanner %d", scanner_idx);
        tag_set_picc(&tags[scanner_idx], picc);
        if (picc->type != RC522_PICC_TYPE_MIFARE_UL) {
            ESP_LOGI(TAG, "Wrong tag type");
            led_set(scanner_idx, led_state_unformatted_tag);
            return;
        }

        // Note! rc522_nxp_get_type MUST be called before rc522_nxp_* functions
        // to ensure the PICC has been correctly identified.
        rc522_nxp_get_type(scanner, picc, &picc->type);
        rc522_picc_print(picc);
        rc522_picc_uid_to_str(&picc->uid, tags[scanner_idx].uid_str, sizeof(tags[scanner_idx].uid_str));
        tag_status_t status = tag_read(&tags[scanner_idx]);
        if (status == tag_status_ok) {
            if (restapi_tag_found(scanner_idx + 1, tags[scanner_idx].tag_data, (uint8_t*) tags[scanner_idx].uid_str)) {
                led_set(scanner_idx, led_state_ams_updating);
            } else {
                led_set(scanner_idx, led_state_ams_error);
            }
        } else {
            if (restapi_unformatted_tag_found(scanner_idx + 1, (uint8_t*) tags[scanner_idx].uid_str)) {
                led_set(scanner_idx, led_state_unformatted_tag);
            } else {
                led_set(scanner_idx, led_state_ams_error);
            }

        }
        ESP_LOGI(TAG, "Tag read status %d", status);
    } else if (picc->state == RC522_PICC_STATE_IDLE && event->old_state >= RC522_PICC_STATE_ACTIVE) {
        ESP_LOGI(TAG, "Card has been removed from scanner %d", scanner_idx);
        tag_clear_picc(&tags[scanner_idx]);
        if (restapi_tag_removed(scanner_idx + 1)) {
            led_set(scanner_idx, led_state_off);
        } else {
            led_set(scanner_idx, led_state_ams_error);
        }
    }
}

static void initialise_mdns(void)
{
    char *hostname = "bambootags";
    ESP_ERROR_CHECK(mdns_init());
    //set mDNS hostname (required if you want to advertise services)
    ESP_ERROR_CHECK(mdns_hostname_set(hostname));
    ESP_LOGI(TAG, "mdns hostname set to %s", hostname);
    //set default mDNS instance name
    ESP_ERROR_CHECK(mdns_instance_name_set("The open Bambulab Tag reader"));

#if 0
    //structure with TXT records
    mdns_txt_item_t serviceTxtData[3] = {
        {"board", "esp32"},
        {"u", "user"},
        {"p", "password"}
    };

    //initialize service
    ESP_ERROR_CHECK(mdns_service_add("BambooTags", "_http", "_tcp", 80, serviceTxtData, 3));
    ESP_ERROR_CHECK(mdns_service_subtype_add_for_host("BambooTags", "_http", "_tcp", NULL, "_server"));
#endif

#if 0
    //add another TXT item
    ESP_ERROR_CHECK(mdns_service_txt_item_set("_http", "_tcp", "path", "/foobar"));
    //change TXT item value
    ESP_ERROR_CHECK(mdns_service_txt_item_set_with_explicit_value_len("_http", "_tcp", "u", "admin", strlen("admin")));
    free(hostname);
#endif
}

void gpio_init(void)
{
    gpio_config_t io_conf = {};
    io_conf.intr_type = GPIO_INTR_DISABLE;

    // Config GPIO inputs
    io_conf.mode = GPIO_MODE_INPUT_OUTPUT_OD;
    io_conf.pull_up_en = 0;

    io_conf.pin_bit_mask = 1 << GPIO_GREEN_LED1;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_GREEN_LED1, 1);

    io_conf.pin_bit_mask = 1 << GPIO_GREEN_LED2;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_GREEN_LED2, 1);

    io_conf.pin_bit_mask = 1 << GPIO_GREEN_LED3;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_GREEN_LED3, 1);

    io_conf.pin_bit_mask = 1 << GPIO_GREEN_LED4;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_GREEN_LED4, 1);

    // Config GPIO outputs
    io_conf.mode = GPIO_MODE_OUTPUT;

    io_conf.pin_bit_mask = 1 << GPIO_nRESET;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_nRESET, 1);

    io_conf.pin_bit_mask = 1 << GPIO_nCS1;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_nCS1, 1);

    io_conf.pin_bit_mask = 1 << GPIO_nCS2;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_nCS2, 1);

    io_conf.pin_bit_mask = 1 << GPIO_nCS3;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_nCS3, 1);

    io_conf.pin_bit_mask = 1 << GPIO_nCS4;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_nCS4, 1);
}


void app_main(void)
{
    // Initialize NVS.
    gpio_init();

    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        // 1.OTA app partition table has a smaller NVS partition size than the non-OTA
        // partition table. This size mismatch may cause NVS initialization to fail.
        // 2.NVS partition contains data in new format and cannot be recognized by this version of code.
        // If this happens, we erase NVS partition and initialize NVS again.
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());

    initialise_mdns();

    led_init();
    led_global_set(led_global_state_wifi_conncting);

    /* This helper function configures Wi-Fi or Ethernet, as selected in menuconfig.
     * Read "Establishing Wi-Fi or Ethernet Connection" section in
     * examples/protocols/README.md for more information about this function.
    */
    ESP_ERROR_CHECK(example_connect());
    ESP_LOGI(TAG, "Connected");
    led_global_set(led_global_state_none);

#if CONFIG_KANOTA_CONNECT_WIFI
    /* Ensure to disable any WiFi power save mode, this allows best throughput
     * and hence timings for overall OTA operation.
     */
    esp_wifi_set_ps(WIFI_PS_NONE);
#endif // CONFIG_KANOTA_CONNECT_WIFI
    kanota_init("esp32_tags", "mqtt://192.0.2.100");

    esp_netif_t *netif = esp_netif_get_default_netif();
    esp_netif_set_hostname(netif, "bambootags");

    //kanota_start();
    //gpio_set_direction(GPIO_GREEN_LED1, GPIO_MODE_INPUT_OUTPUT_OD);

    restapi_init();

    rc522_mutex = xSemaphoreCreateBinary();
    xSemaphoreGive(rc522_mutex);

#ifdef ENABLE_SCANNER_1
    ESP_LOGI(TAG, "*** INIT SCANNER 1");
    rc522_spi_create(&scanner_1_config, &driver_1);
    rc522_driver_install(driver_1);
    rc522_create(
        &(rc522_config_t) {
            .driver = driver_1,
            .task_mutex = rc522_mutex,
        },
        &scanner_1);
    rc522_register_events(scanner_1, RC522_EVENT_PICC_STATE_CHANGED, on_picc_state_changed, scanner_1);
    rc522_start(scanner_1);
    tag_init_slot(&tags[0], 0, scanner_1, rc522_mutex);
    ESP_LOGI(TAG, "*** INIT SCANNER 1 DONE");
#endif // ENABLE_SCANNER_1

#ifdef ENABLE_SCANNER_2
    ESP_LOGI(TAG, "*** INIT SCANNER 2");
    rc522_spi_create(&scanner_2_config, &driver_2);
    rc522_driver_install(driver_2);
    rc522_create(
        &(rc522_config_t) {
            .driver = driver_2,
            .task_mutex = rc522_mutex,
        },
        &scanner_2);
    rc522_register_events(scanner_2, RC522_EVENT_PICC_STATE_CHANGED, on_picc_state_changed, scanner_2);
    rc522_start(scanner_2);
    tag_init_slot(&tags[1], 1, scanner_2, rc522_mutex);
    ESP_LOGI(TAG, "*** INIT SCANNER 2 DONE");
#endif // ENABLE_SCANNER_2

#ifdef ENABLE_SCANNER_3
    ESP_LOGI(TAG, "*** INIT SCANNER 3");
    rc522_spi_create(&scanner_3_config, &driver_3);
    rc522_driver_install(driver_3);
    rc522_create(
        &(rc522_config_t) {
            .driver = driver_3,
            .task_mutex = rc522_mutex,
        },
        &scanner_3);
    rc522_register_events(scanner_3, RC522_EVENT_PICC_STATE_CHANGED, on_picc_state_changed, scanner_3);
    rc522_start(scanner_3);
    tag_init_slot(&tags[2], 2, scanner_3, rc522_mutex);
    ESP_LOGI(TAG, "*** INIT SCANNER 3 DONE");
#endif // ENABLE_SCANNER_3

#ifdef ENABLE_SCANNER_4
    ESP_LOGI(TAG, "*** INIT SCANNER 4");
    rc522_spi_create(&scanner_4_config, &driver_4);
    rc522_driver_install(driver_4);
    rc522_create(
        &(rc522_config_t) {
            .driver = driver_4,
            .task_mutex = rc522_mutex,
        },
        &scanner_4);
    rc522_register_events(scanner_4, RC522_EVENT_PICC_STATE_CHANGED, on_picc_state_changed, scanner_4);
    rc522_start(scanner_4);
    tag_init_slot(&tags[3], 3, scanner_4, rc522_mutex);
    ESP_LOGI(TAG, "*** INIT SCANNER 4 DONE");
#endif // ENABLE_SCANNER_4
}

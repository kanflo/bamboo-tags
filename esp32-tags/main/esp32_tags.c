/*
 * Kanota, my OTA for the ESP32
 */
#include <string.h>
#include <inttypes.h>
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

#include "mqtt_client.h"

#include "kanota.h"

#include "rc522.h"
#include "driver/rc522_spi.h"
#include "rc522_picc.h"


#if CONFIG_KANOTA_CONNECT_WIFI
#include "esp_wifi.h"
#endif

static const char *TAG = "main";

//#define TIMER_WAKEUP_TIME_US (2*1000*1000)


#define GPIO_GREEN_LED1     (1)
#define GPIO_GREEN_LED2     (2)
#define GPIO_GREEN_LED3     (3)
#define GPIO_GREEN_LED4     (4)
#define GPIO_nRESET         (5)
#define GPIO_nCS1           (6)
#define GPIO_nCS2           (7)
#define GPIO_nCS3           (8)
#define GPIO_nCS4           (9)

#define RC522_SPI_BUS_GPIO_SCLK (10)
#define RC522_SPI_BUS_GPIO_MOSI (11)
#define RC522_SPI_BUS_GPIO_MISO (12)

// @todo: why does this not work?
//#define GPIO_GREEN_LED_SEL  ((1 << GPIO_GREEN_LED1)) || (1 << GPIO_GREEN_LED2)) // || (1 << GPIO_GREEN_LED3) || (1 << GPIO_GREEN_LED4))

static rc522_spi_config_t driver_config = {
    .host_id = SPI3_HOST,
    .bus_config = &(spi_bus_config_t){
        .miso_io_num = RC522_SPI_BUS_GPIO_MISO,
        .mosi_io_num = RC522_SPI_BUS_GPIO_MOSI,
        .sclk_io_num = RC522_SPI_BUS_GPIO_SCLK,
    },
    .dev_config = {
        .spics_io_num = GPIO_nCS4,
    },
    .rst_io_num = -1, // GPIO_nRESET,
};

static rc522_driver_handle_t driver;
static rc522_handle_t scanner;


static void delay_ms(uint32_t delay)
{
    vTaskDelay(delay / portTICK_PERIOD_MS);
}


//    ESP_RETURN_ON_ERROR(rc522_mifare_read(scanner, picc, block_address, read_buffer), TAG, "read fail");
//    ESP_LOGI(TAG, "Current data:");
//    dump_block(read_buffer);


#define RC522_MIFARE_BLOCK_SIZE 32

static void on_picc_state_changed(void *arg, esp_event_base_t base, int32_t event_id, void *data)
{
    ESP_LOGI(TAG, "State changed:%" PRId32, event_id);
    rc522_picc_state_changed_event_t *event = (rc522_picc_state_changed_event_t *)data;
    uint8_t read_buffer[RC522_MIFARE_BLOCK_SIZE];
    rc522_picc_t *picc = event->picc;

    const uint8_t block_address = 4;
    ESP_RETURN_ON_ERROR(rc522_mifare_read(scanner, picc, block_address, read_buffer), TAG, "read fail");
    ESP_LOGI(TAG, "Current data:");
    dump_block(read_buffer);

    if (picc->state == RC522_PICC_STATE_ACTIVE) {
        rc522_picc_print(picc);
    }
    else if (picc->state == RC522_PICC_STATE_IDLE && event->old_state >= RC522_PICC_STATE_ACTIVE) {
        ESP_LOGI(TAG, "Card has been removed");
    }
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

    /* This helper function configures Wi-Fi or Ethernet, as selected in menuconfig.
     * Read "Establishing Wi-Fi or Ethernet Connection" section in
     * examples/protocols/README.md for more information about this function.
    */
    ESP_ERROR_CHECK(example_connect());
    ESP_LOGI(TAG, "Connected");

#if CONFIG_KANOTA_CONNECT_WIFI
    /* Ensure to disable any WiFi power save mode, this allows best throughput
     * and hence timings for overall OTA operation.
     */
    esp_wifi_set_ps(WIFI_PS_NONE);
#endif // CONFIG_KANOTA_CONNECT_WIFI
    kanota_init("esp32_tags", "mqtt://192.0.2.100");
    //kanota_start();
    //gpio_set_direction(GPIO_GREEN_LED1, GPIO_MODE_INPUT_OUTPUT_OD);

    rc522_spi_create(&driver_config, &driver);
    rc522_driver_install(driver);

    rc522_config_t scanner_config = {
        .driver = driver,
    };

    ESP_LOGI(TAG, "Creating scanner");
    rc522_create(&scanner_config, &scanner);
    ESP_LOGI(TAG, "Registering events");
    rc522_register_events(scanner, RC522_EVENT_PICC_STATE_CHANGED, on_picc_state_changed, NULL);
    ESP_LOGI(TAG, "Starting scanner");
    rc522_start(scanner);
    ESP_LOGI(TAG, "Scanner running");

    while (1) {
        ESP_LOGI(TAG, "on");
        gpio_set_level(GPIO_GREEN_LED1, 0);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED2, 0);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED3, 0);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED4, 0);
        delay_ms(1000);
        ESP_LOGI(TAG, "off");
        gpio_set_level(GPIO_GREEN_LED1, 1);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED2, 1);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED3, 1);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED4, 1);
        delay_ms(1000);
    }
}


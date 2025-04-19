/*
 * Kanota, my OTA for the ESP32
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

#include "rc522.h"
#include "rc522_types.h"
#include "driver/rc522_spi.h"
#include "rc522_picc.h"
#include "picc/rc522_nxp.h"

#include "mqtt_client.h"

#include "kanota.h"
#include "restapi.h"


#if CONFIG_KANOTA_CONNECT_WIFI
#include "esp_wifi.h"
#endif

static const char *TAG = "main";

//#define TIMER_WAKEUP_TIME_US (2*1000*1000)

#define ENABLE_SCANNER_1
#define ENABLE_SCANNER_2
#define ENABLE_SCANNER_3
#define ENABLE_SCANNER_4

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

static char str_buf[128];

bool card_present[4] = {false, false, false, false};
rc522_picc_t *present_picc[4] = {0, 0, 0, 0};
SemaphoreHandle_t spi_bus_mutex;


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
        .spics_io_num = GPIO_nCS1,
    },
    .rst_io_num = -1, // GPIO_nRESET,
    ///.ncs_io_num = GPIO_nCS2,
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


static void delay_ms(uint32_t delay)
{
    vTaskDelay(delay / portTICK_PERIOD_MS);
}

#define RC522_MIFARE_BLOCK_SIZE 32

static void buf_to_hex(const uint8_t *buffer, uint8_t buflen, char *strbuf, uint8_t strbuflen)
{
    const char *format = "%02X ";

    uint16_t len = 0;
    for(uint16_t i = 0; i < buflen; i++) {
        len += sprintf(strbuf + len, format, buffer[i]);
    }

    strbuf[len - 1] = 0x00;
}

static void on_picc_state_changed(void *arg, esp_event_base_t base, int32_t event_id, void *data)
{
    rc522_handle_t scanner = (rc522_handle_t)arg;
    rc522_picc_state_changed_event_t *event = (rc522_picc_state_changed_event_t *)data;
    rc522_picc_t *picc = event->picc;
    uint8_t scanner_no = 0;

#ifdef ENABLE_SCANNER_1
    if (scanner == scanner_1) scanner_no = 1;
#endif // ENABLE_SCANNER_1

#ifdef ENABLE_SCANNER_2
    if (scanner == scanner_2) scanner_no = 2;
#endif // ENABLE_SCANNER_2

#ifdef ENABLE_SCANNER_3
    if (scanner == scanner_3) scanner_no = 3;
#endif // ENABLE_SCANNER_3

#ifdef ENABLE_SCANNER_4
    if (scanner == scanner_4) scanner_no = 4;
#endif // ENABLE_SCANNER_4

    if (picc->state == RC522_PICC_STATE_ACTIVE) {
        ESP_LOGI(TAG, "Card detected from scanner %d", scanner_no);
        card_present[scanner_no - 1] = true;
        present_picc[scanner_no - 1] = picc;
        if (picc->type != RC522_PICC_TYPE_MIFARE_UL) {
            ESP_LOGI(TAG, "Wrong tag type");
            return;
        }

        // rc522_nxp_get_type MUST be called before rc522_nxp_* functions to ensure the PICC
        // has been correctly identified
        rc522_nxp_get_type(scanner, picc, &picc->type);
        rc522_picc_print(picc);
        uint8_t page = 5;
        uint8_t read_buf[16] = {0};
        esp_err_t ret = rc522_nxp_read(scanner, picc, page, read_buf);
        ESP_LOGI(TAG, "Reading from address %02X: R=%02X", page, ret);
        ESP_RETURN_VOID_ON_ERROR(ret, TAG, "Error in READ");
        buf_to_hex(read_buf, 16, str_buf, sizeof(str_buf));
        ESP_LOGI(TAG, "Pages %d to %d: %s", page, page+3, str_buf);
    }
    else if (picc->state == RC522_PICC_STATE_IDLE && event->old_state >= RC522_PICC_STATE_ACTIVE) {
        ESP_LOGI(TAG, "Card has been removed from scanner %d", scanner_no);
        card_present[scanner_no - 1] = false;
        present_picc[scanner_no - 1] = 0;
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

void led_task(void *arg)
{
#if 0
        bool written = false;
#endif
    while (1) {
        //ESP_LOGI(TAG, "on");
        gpio_set_level(GPIO_GREEN_LED1, 0);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED2, 0);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED3, 0);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED4, 0);
        delay_ms(1000);
        //ESP_LOGI(TAG, "off");
        gpio_set_level(GPIO_GREEN_LED1, 1);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED2, 1);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED3, 1);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED4, 1);
        delay_ms(1000);

#if 0
        if (card_present[3] && present_picc[3] && !written) {
            ESP_LOGI(TAG, "Writing to card 4");
            uint8_t address = 5;
            uint8_t buffer[RC522_NXP_PAGE_SIZE] = {0xaa, 0xbb, 0xcc, 0xdd};
            xSemaphoreTake(spi_bus_mutex, portMAX_DELAY);
            ESP_LOGI(TAG, "Got mutex");
            esp_err_t err = rc522_nxp_write(scanner_4, present_picc[3], address, buffer);
            ESP_LOGI(TAG, "Write result: %d", err);
            xSemaphoreGive(spi_bus_mutex);
            ESP_LOGI(TAG, "Released mutex");
            written = true;
        }
#endif
    }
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

    restapi_init();

    TaskHandle_t led_handle = NULL;
    xTaskCreate(led_task,
        "led_task",
        512,
        NULL,
        10,
        &led_handle);

    spi_bus_mutex = xSemaphoreCreateBinary();
    xSemaphoreGive(spi_bus_mutex);

#ifdef ENABLE_SCANNER_1
    ESP_LOGI(TAG, "*** INIT SCANNER 1");
    rc522_spi_create(&scanner_1_config, &driver_1);
    rc522_driver_install(driver_1);
    rc522_create(
        &(rc522_config_t) {
            .driver = driver_1,
            .task_mutex = spi_bus_mutex,
        },
        &scanner_1);
    rc522_register_events(scanner_1, RC522_EVENT_PICC_STATE_CHANGED, on_picc_state_changed, scanner_1);
    rc522_start(scanner_1);
    ESP_LOGI(TAG, "*** INIT SCANNER 1 DONE");
#endif // ENABLE_SCANNER_1

#ifdef ENABLE_SCANNER_2
    ESP_LOGI(TAG, "*** INIT SCANNER 2");
    rc522_spi_create(&scanner_2_config, &driver_2);
    rc522_driver_install(driver_2);
    rc522_create(
        &(rc522_config_t) {
            .driver = driver_2,
            .task_mutex = spi_bus_mutex,
        },
        &scanner_2);
    rc522_register_events(scanner_2, RC522_EVENT_PICC_STATE_CHANGED, on_picc_state_changed, scanner_2);
    rc522_start(scanner_2);
    ESP_LOGI(TAG, "*** INIT SCANNER 2 DONE");
#endif // ENABLE_SCANNER_2

#ifdef ENABLE_SCANNER_3
    ESP_LOGI(TAG, "*** INIT SCANNER 3");
    rc522_spi_create(&scanner_3_config, &driver_3);
    rc522_driver_install(driver_3);
    rc522_create(
        &(rc522_config_t) {
            .driver = driver_3,
            .task_mutex = spi_bus_mutex,
        },
        &scanner_3);
    rc522_register_events(scanner_3, RC522_EVENT_PICC_STATE_CHANGED, on_picc_state_changed, scanner_3);
    rc522_start(scanner_3);
    ESP_LOGI(TAG, "*** INIT SCANNER 3 DONE");
#endif // ENABLE_SCANNER_3

    ESP_LOGI(TAG, "********************************");

#ifdef ENABLE_SCANNER_4
    ESP_LOGI(TAG, "*** INIT SCANNER 4");
    rc522_spi_create(&scanner_4_config, &driver_4);
    rc522_driver_install(driver_4);
    rc522_create(
        &(rc522_config_t) {
            .driver = driver_4,
            .task_mutex = spi_bus_mutex,
        },
        &scanner_4);
    rc522_register_events(scanner_4, RC522_EVENT_PICC_STATE_CHANGED, on_picc_state_changed, scanner_4);
    rc522_start(scanner_4);
    ESP_LOGI(TAG, "*** INIT SCANNER 4 DONE");
#endif // ENABLE_SCANNER_4
}

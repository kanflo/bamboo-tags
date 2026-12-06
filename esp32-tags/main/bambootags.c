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
#include "protocol_examples_common.h"
#include "driver/gpio.h"
#include "esp_wifi.h"
#include "esp_timer.h"

#include "mdns.h"

#include "health.h"
#include "reader.h"
#include "rc522.h"
#include "rc522_types.h"
#include "driver/rc522_spi.h"
#include "rc522_picc.h"
#include "picc/rc522_nxp.h"

#include "mqtt_client.h"

#include "config.h"
#include "shelfota.h"
#include "restapi.h"
#include "backend.h"
#include "leds.h"
#include "tag.h"
#include "settings.h"
#include "udplog.h"
#include "wifi.h"


#define MDNS_MAX_SIZE 65
#define HASH_LEN 32

// Times a tag is read before giving up, a tag moved while being read fails
#define TAG_READ_ATTEMPTS (3)

// A new firmware that is not up and running this long after an upgrade is rolled back, eg. one
// that never gets on the network. Crashing before then rolls it back at once.
#define ROLLBACK_TIMEOUT_S (5 * 60)

static const char *TAG = "main";
SemaphoreHandle_t rc522_mutex;
static uint32_t tag_counter = 0;

// @todo: enable reset signal
static rc522_spi_config_t scanner_1_config = {
    .host_id = SPI3_HOST,
    .bus_config = &(spi_bus_config_t){
        .miso_io_num = RC522_SPI_BUS_GPIO_MISO,
        .mosi_io_num = RC522_SPI_BUS_GPIO_MOSI,
        .sclk_io_num = RC522_SPI_BUS_GPIO_SCLK,
        .intr_flags = 0,
    },
    .dev_config = {
        .spics_io_num = GPIO_RC522_nCS1,  // Controlled by HW
    },
    .rst_io_num = -1, // GPIO_RC522_nRESET,
    ///.ncs_io_num = GPIO_RC522_nCS2,  // Controlled by SW
};
static rc522_driver_handle_t driver_1;
static rc522_handle_t scanner_1;

static rc522_spi_config_t scanner_2_config = {
    .host_id = SPI3_HOST,
    .dev_config = {
        .spics_io_num = GPIO_RC522_nCS2,
    },
    .rst_io_num = -1, // GPIO_RC522_nRESET,
    //.ncs_io_num = GPIO_nCS2,
};
static rc522_driver_handle_t driver_2;
static rc522_handle_t scanner_2;

static rc522_spi_config_t scanner_3_config = {
    .host_id = SPI3_HOST,
    .dev_config = {
        .spics_io_num = GPIO_RC522_nCS3,
    },
    .rst_io_num = -1, // GPIO_RC522_nRESET,
//    .ncs_io_num = GPIO_RC522_nCS3,
};
static rc522_driver_handle_t driver_3;
static rc522_handle_t scanner_3;

static rc522_spi_config_t scanner_4_config = {
    .host_id = SPI3_HOST,
    .dev_config = {
        .spics_io_num = -1,
    },
    .rst_io_num = -1, // GPIO_RC522_nRESET,
    .ncs_io_num = GPIO_RC522_nCS4,
};
static rc522_driver_handle_t driver_4;
static rc522_handle_t scanner_4;

static void on_picc_state_changed(void *arg, esp_event_base_t base, int32_t event_id, void *data)
{
    rc522_handle_t scanner = (rc522_handle_t) arg;
    rc522_picc_state_changed_event_t *event = (rc522_picc_state_changed_event_t*) data;
    rc522_picc_t *picc = event->picc;
    uint8_t scanner_idx = 0;

    if (scanner == scanner_1) scanner_idx = 0;
    else if (scanner == scanner_2) scanner_idx = 1;
    else if (scanner == scanner_3) scanner_idx = 2;
    else if (scanner == scanner_4) scanner_idx = 3;
    else {
        ESP_LOGE(TAG, "Unknown scanner");
        return;
    }

    // Called by the scanner tasks, which have small stacks
    health_note_stack("rc522");
    if (picc->state == RC522_PICC_STATE_ACTIVE) {
        ESP_LOGI(TAG, "Tag #%lu detected by scanner %d (%lu bytes free)", ++tag_counter, scanner_idx, esp_get_free_heap_size());

        if (picc->type != RC522_PICC_TYPE_MIFARE_UL) {
            // Not an NTAG, it cannot hold filament data. The slot is reported as empty, as the
            // backend has no way to show other tags.
            ESP_LOGW(TAG, "Wrong tag type in slot %d, ignoring it", scanner_idx);
            tag_clear_picc(scanner_idx);
            led_set(scanner_idx, led_state_scanner_error);
            return;
        }
        tag_set_picc(scanner_idx, picc);

        // Note! rc522_nxp_get_type MUST be called before rc522_nxp_* functions
        // to ensure the PICC has been correctly identified.
        rc522_nxp_get_type(scanner, picc, &picc->type);
        rc522_picc_print(picc);
        tag_set_uid(scanner_idx, &picc->uid);
        // The scanner task calls this holding the RC522 mutex, so the tag data cannot change
        // while it is copied. The backend is called by another task, see backend_post_*.
        tag_status_t status = tag_error;
        for (int attempt = 1; attempt <= TAG_READ_ATTEMPTS; attempt++) {
            status = tag_read_internal(scanner_idx);
            if (status != tag_error) {
                // Read, formatted or not
                break;
            }
            ESP_LOGW(TAG, "Failed to read the tag in slot %d, attempt %d of %d", scanner_idx, attempt, TAG_READ_ATTEMPTS);
        }
        if (status != tag_error) {
            health_count_tag_read(scanner_idx);
        }
        reader_note_read(scanner_idx, status != tag_error);
        if (status == tag_status_ok) {
            led_set(scanner_idx, led_state_ams_updating);
            backend_post_tag_found(scanner_idx + 1, (char*) tag_get(scanner_idx)->tag_data, (char*) tag_get_uid(scanner_idx));
        } else if (status == tag_error) {
            // Not reported as unformatted, the tag may well hold filament data. The driver
            // considers the tag present until it is removed, so take it out and put it back.
            ESP_LOGE(TAG, "Could not read the tag in slot %d, reporting the slot as empty", scanner_idx);
            health_count_read_error(scanner_idx);
            tag_clear_picc(scanner_idx);
            led_set(scanner_idx, led_state_scanner_error);
        } else {
            led_set(scanner_idx, led_state_unformatted_tag);
            backend_post_unformatted_tag_found(scanner_idx + 1, (char*) tag_get_uid(scanner_idx));
        }
        ESP_LOGI(TAG, "Tag read status %d", status);
    } else if (picc->state == RC522_PICC_STATE_IDLE && event->old_state >= RC522_PICC_STATE_ACTIVE) {
        ESP_LOGI(TAG, "Tag removed from scanner %d", scanner_idx);
        tag_clear_picc(scanner_idx);
        led_set(scanner_idx, led_state_off);
        backend_post_tag_removed(scanner_idx + 1);
    }
}

/* Get the device hostname from settings, used for both mDNS and DHCP */
static void get_hostname(char *hostname, size_t max_len)
{
    if (!settings_get_string(settings_item_mdns_hostname, hostname, max_len) || strlen(hostname) == 0) {
        ESP_LOGI(TAG, "Failed to get mDNS hostname from settings, using default");
        settings_default_hostname(hostname, max_len);
    }
}

static void initialise_mdns(const char *mdns_hostname)
{
    ESP_ERROR_CHECK(mdns_init());
    // Set mDNS hostname (required if you want to advertise services)
    ESP_ERROR_CHECK(mdns_hostname_set(mdns_hostname));
    ESP_LOGI(TAG, "mDNS hostname set to %s", mdns_hostname);
    // The instance name is shown when browsing, the hostname tells shelves apart
    ESP_ERROR_CHECK(mdns_instance_name_set(mdns_hostname));
    // Advertise the REST API. A backend without a shelf address looks for this service, and uses
    // the shelf if it finds only one.
    mdns_txt_item_t txt[] = {
        {"version", BUILD_FULL_REV},
    };
    ESP_ERROR_CHECK(mdns_service_add(NULL, "_bambootags", "_tcp", REST_API_PORT, txt, sizeof(txt) / sizeof(txt[0])));
}

void gpio_init(void)
{
    gpio_config_t io_conf = {};
    io_conf.intr_type = GPIO_INTR_DISABLE;
    // Config GPIO outputs
    io_conf.mode = GPIO_MODE_OUTPUT;

    io_conf.pin_bit_mask = 1ULL << GPIO_RC522_nRESET;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_RC522_nRESET, 1);

    io_conf.pin_bit_mask = 1ULL << GPIO_RC522_nCS1;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_RC522_nCS1, 1);

    io_conf.pin_bit_mask = 1ULL << GPIO_RC522_nCS2;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_RC522_nCS2, 1);

    io_conf.pin_bit_mask = 1ULL << GPIO_RC522_nCS3;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_RC522_nCS3, 1);

    io_conf.pin_bit_mask = 1ULL << GPIO_RC522_nCS4;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_RC522_nCS4, 1);
}

/**
 * Set up and start the scanner of a slot. A scanner that fails is logged and its slot shows the
 * scanner error LED, the other slots keep working.
 */
static bool init_scanner(uint32_t index, rc522_spi_config_t *config, rc522_driver_handle_t *driver, rc522_handle_t *scanner)
{
    ESP_LOGI(TAG, "Init scanner %" PRIu32, index + 1);
    esp_err_t err = rc522_spi_create(config, driver);
    if (err == ESP_OK) {
        err = rc522_driver_install(*driver);
    }
    if (err == ESP_OK) {
        err = rc522_create(
            &(rc522_config_t) {
                .driver = *driver,
                .task_mutex = rc522_mutex,
            },
            scanner);
    }
    if (err == ESP_OK) {
        err = rc522_register_events(*scanner, RC522_EVENT_PICC_STATE_CHANGED, on_picc_state_changed, *scanner);
    }
    if (err == ESP_OK) {
        // Before the scanner starts, its events use the slot
        tag_init_slot(index, *scanner, rc522_mutex);
        err = rc522_start(*scanner);
    }
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Failed to start scanner %" PRIu32 ": %s", index + 1, esp_err_to_name(err));
        // No scanner, the slot never has a tag. It gets the mutex, which /status takes.
        tag_init_slot(index, NULL, rc522_mutex);
        reader_init(index, NULL);
        led_set(index, led_state_scanner_error);
        return false;
    }
    reader_init(index, *scanner);
    return true;
}

static void rollback_timeout(void *arg)
{
    ESP_LOGE(TAG, "The new firmware did not start within %d s, rolling back to the previous firmware", ROLLBACK_TIMEOUT_S);
    (void) esp_ota_mark_app_invalid_rollback_and_reboot();
    // Only returns if there is no firmware to go back to
    ESP_LOGE(TAG, "No previous firmware to roll back to");
}

// Set when this firmware runs on trial after an upgrade
static bool firmware_on_trial = false;
static esp_timer_handle_t rollback_timer = NULL;

/**
 * After an upgrade the bootloader starts the new firmware on trial, it goes back to the previous
 * firmware if the new one restarts before it is marked as working. Starts a timer that rolls
 * back a firmware that hangs.
 */
static void start_rollback_timer(void)
{
    esp_ota_img_states_t state;
    if (esp_ota_get_state_partition(esp_ota_get_running_partition(), &state) != ESP_OK ||
        state != ESP_OTA_IMG_PENDING_VERIFY) {
        return;
    }
    firmware_on_trial = true;
    ESP_LOGW(TAG, "First start of new firmware, it is rolled back unless it starts within %d s", ROLLBACK_TIMEOUT_S);
    const esp_timer_create_args_t args = {
        .callback = rollback_timeout,
        .name = "rollback",
    };
    if (esp_timer_create(&args, &rollback_timer) != ESP_OK ||
        esp_timer_start_once(rollback_timer, (uint64_t) ROLLBACK_TIMEOUT_S * 1000000) != ESP_OK) {
        // A crash still rolls back
        ESP_LOGE(TAG, "Failed to start the rollback timer");
    }
}

/* The firmware is up and running, keep it */
static void mark_firmware_valid(void)
{
    if (!firmware_on_trial) {
        return;
    }
    if (rollback_timer != NULL) {
        (void) esp_timer_stop(rollback_timer);
    }
    if (esp_ota_mark_app_valid_cancel_rollback() == ESP_OK) {
        ESP_LOGI(TAG, "New firmware marked as working");
    } else {
        ESP_LOGE(TAG, "Failed to mark the new firmware as working");
    }
}

/* Log why the shelf started, to tell a crash from a planned restart */
static void log_reset_reason(void)
{
    esp_reset_reason_t reason = esp_reset_reason();
    switch (reason) {
        case ESP_RST_POWERON:
            // The RST button resets the chip like power on
            ESP_LOGI(TAG, "Started after power on or the reset button");
            break;
        case ESP_RST_SW:
            ESP_LOGI(TAG, "Started after a planned restart, see the end of the previous log");
            break;
        case ESP_RST_EXT:
            ESP_LOGI(TAG, "Started after an external reset");
            break;
        case ESP_RST_USB:
            ESP_LOGI(TAG, "Started after a reset over USB");
            break;
        case ESP_RST_PANIC:
            ESP_LOGE(TAG, "Started after a crash (panic)");
            break;
        case ESP_RST_INT_WDT:
        case ESP_RST_TASK_WDT:
        case ESP_RST_WDT:
            ESP_LOGE(TAG, "Started after a crash (watchdog, reason %d)", reason);
            break;
        case ESP_RST_BROWNOUT:
            ESP_LOGE(TAG, "Started after a brownout, check the power supply");
            break;
        default:
            ESP_LOGI(TAG, "Started, reset reason %d", reason);
            break;
    }
}

void app_main(void)
{
    // First, so that the boot log is kept until it can be sent
    udplog_init();
    log_reset_reason();
    health_init();
    settings_init();
    start_rollback_timer();
    gpio_init();
    led_init();

#if 0
    // This will cause a crash
    char mdns_hostname[MDNS_MAX_SIZE];
    (void) settings_get_string(settings_item_mdns_hostname, (char*)mdns_hostname, sizeof(mdns_hostname));
    get_sha256_of_partitions();
#endif
    wifi_clear_button_init();

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    char hostname[MDNS_MAX_SIZE];
    get_hostname(hostname, sizeof(hostname));
    initialise_mdns(hostname);
    // Connects using stored credentials, or starts the provisioning hotspot if none are stored
    (void) wifi_connect(hostname);
    ESP_LOGI(TAG, "Connected");

    uint8_t mac[6];
    esp_wifi_get_mac(ESP_IF_WIFI_STA, mac);
    ESP_LOGI(TAG, "MAC Address: %02x:%02x:%02x:%02x:%02x:%02x\n", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    // Again, the boot log buffer drops its oldest lines, the first one is often gone when the
    // log is sent
    log_reset_reason();

    led_global_set(led_global_state_none);

    char backend_address[MAX_BACKEND_ADDRESS];
    uint32_t backend_port;
    if (!settings_get_string(settings_item_backend_address, backend_address, sizeof(backend_address))) {
        backend_address[0] = 0;
    }
    if (!settings_get_uint32(settings_item_backend_port, &backend_port)) {
        backend_port = DEFAULT_BACKEND_PORT;
    }

    restapi_init((char*) &backend_address, backend_port);
    backend_init((char*) &backend_address, backend_port);
    if (backend_address_known()) {
        (void) backend_reboot();
    } else {
        ESP_LOGI(TAG, "Backend address not set, waiting for backend to call /init");
        // Not an error, the first heartbeat after /init shows the slots
        led_global_set(led_global_state_waiting_for_backend);
    }

    rc522_mutex = xSemaphoreCreateBinary();
    xSemaphoreGive(rc522_mutex);

    init_scanner(0, &scanner_1_config, &driver_1, &scanner_1);
    init_scanner(1, &scanner_2_config, &driver_2, &scanner_2);
    init_scanner(2, &scanner_3_config, &driver_3, &scanner_3);
    init_scanner(3, &scanner_4_config, &driver_4, &scanner_4);
    reader_start_monitor();

    // On the network with the REST API running, so the shelf can be upgraded again. A scanner
    // that failed is not reason to roll back, it may be the hardware.
    mark_firmware_valid();
}

/** Stop scanner tasks */
void app_stop_scanners(void)
{
    // The monitor would otherwise use the destroyed handles, and see the stopped readers as failing
    reader_stop();
    (void) rc522_destroy(scanner_1);
    (void) rc522_destroy(scanner_2);
    (void) rc522_destroy(scanner_3);
    (void) rc522_destroy(scanner_4);
}

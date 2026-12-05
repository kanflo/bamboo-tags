/*
 * The shelf's health, see health.h
 */
#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdarg.h>
#include <inttypes.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "esp_attr.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_heap_caps.h"
#include "esp_idf_version.h"
#include "esp_wifi.h"

#include "health.h"
#include "config.h"

static const char *TAG = "health";

// Kept over restarts other than power on, the RST button and a reset over USB: counts the
// restarts and crashes since power on
#define RESTARTS_MAGIC  (0x4865616cUL)  // "Heal"
typedef struct {
    uint32_t magic;
    uint32_t starts;
    uint32_t panics;
    uint32_t watchdogs;
    uint32_t brownouts;
} restarts_t;
static RTC_NOINIT_ATTR restarts_t restarts;

typedef struct {
    uint32_t tags_read;
    uint32_t read_errors;
} slot_health_t;

// The least stack headroom noted with health_note_stack, by task name
#define NOTED_STACKS_MAX  (4)
typedef struct {
    const char *name;
    uint32_t free_min;
} noted_stack_t;

static portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
static slot_health_t slots[CONFIG_READER_COUNT];
static uint32_t mutex_timeouts;
static uint32_t wifi_disconnects;
static uint8_t wifi_last_disconnect_reason;
static noted_stack_t noted_stacks[NOTED_STACKS_MAX];

// Tasks whose stack headroom is reported if they run, besides those noted with health_note_stack
static const char *const TASK_NAMES[] = {
    "main", "heartbeat", "backend_events", "led_task", "httpd", "wifi_clear", "shelfota_task",
};

static const char *reset_reason_name(esp_reset_reason_t reason)
{
    switch (reason) {
        case ESP_RST_POWERON:   return "power on";
        case ESP_RST_EXT:       return "external";
        case ESP_RST_SW:        return "restart";
        case ESP_RST_PANIC:     return "panic";
        case ESP_RST_INT_WDT:   return "interrupt watchdog";
        case ESP_RST_TASK_WDT:  return "task watchdog";
        case ESP_RST_WDT:       return "watchdog";
        case ESP_RST_DEEPSLEEP: return "deep sleep";
        case ESP_RST_BROWNOUT:  return "brownout";
        case ESP_RST_SDIO:      return "sdio";
        case ESP_RST_USB:       return "usb";
        case ESP_RST_JTAG:      return "jtag";
        default:                return "unknown";
    }
}

void health_init(void)
{
    esp_reset_reason_t reason = esp_reset_reason();
    if (restarts.magic != RESTARTS_MAGIC || reason == ESP_RST_POWERON || reason == ESP_RST_USB) {
        memset(&restarts, 0, sizeof(restarts));
        restarts.magic = RESTARTS_MAGIC;
    }
    restarts.starts++;
    switch (reason) {
        case ESP_RST_PANIC:
            restarts.panics++;
            break;
        case ESP_RST_INT_WDT:
        case ESP_RST_TASK_WDT:
        case ESP_RST_WDT:
            restarts.watchdogs++;
            break;
        case ESP_RST_BROWNOUT:
            restarts.brownouts++;
            break;
        default:
            break;
    }
    ESP_LOGI(TAG, "Start %" PRIu32 " since power on: %" PRIu32 " panics, %" PRIu32 " watchdog resets, %" PRIu32 " brownouts",
             restarts.starts, restarts.panics, restarts.watchdogs, restarts.brownouts);
}

void health_count_tag_read(uint32_t slot_index)
{
    if (slot_index < CONFIG_READER_COUNT) {
        taskENTER_CRITICAL(&lock);
        slots[slot_index].tags_read++;
        taskEXIT_CRITICAL(&lock);
    }
}

void health_count_read_error(uint32_t slot_index)
{
    if (slot_index < CONFIG_READER_COUNT) {
        taskENTER_CRITICAL(&lock);
        slots[slot_index].read_errors++;
        taskEXIT_CRITICAL(&lock);
    }
}

void health_count_mutex_timeout(void)
{
    taskENTER_CRITICAL(&lock);
    mutex_timeouts++;
    taskEXIT_CRITICAL(&lock);
}

void health_count_wifi_disconnect(uint8_t reason)
{
    taskENTER_CRITICAL(&lock);
    wifi_disconnects++;
    wifi_last_disconnect_reason = reason;
    taskEXIT_CRITICAL(&lock);
}

void health_note_stack(const char *name)
{
    // In bytes on ESP-IDF
    uint32_t free_now = uxTaskGetStackHighWaterMark(NULL);
    taskENTER_CRITICAL(&lock);
    noted_stack_t *slot = NULL;
    for (int i = 0; i < NOTED_STACKS_MAX; i++) {
        if (noted_stacks[i].name == name || noted_stacks[i].name == NULL) {
            slot = &noted_stacks[i];
            break;
        }
    }
    if (slot != NULL) {
        if (slot->name == NULL || free_now < slot->free_min) {
            slot->free_min = free_now;
        }
        slot->name = name;
    }
    taskEXIT_CRITICAL(&lock);
}

// Appends to the buffer, keeps track of the length and of running out of room
typedef struct {
    char *buffer;
    size_t size;
    size_t length;
    bool overflow;
} writer_t;

__attribute__((format(printf, 2, 3)))
static void put(writer_t *w, const char *format, ...)
{
    if (w->overflow) {
        return;
    }
    va_list args;
    va_start(args, format);
    int n = vsnprintf(w->buffer + w->length, w->size - w->length, format, args);
    va_end(args);
    if (n < 0 || (size_t) n >= w->size - w->length) {
        w->overflow = true;
        return;
    }
    w->length += n;
}

int health_to_json(char *buffer, size_t size)
{
    if (buffer == NULL || size == 0) {
        return -1;
    }
    writer_t w = { .buffer = buffer, .size = size };

    // Copied under the lock, written without it
    taskENTER_CRITICAL(&lock);
    slot_health_t slots_copy[CONFIG_READER_COUNT];
    memcpy(slots_copy, slots, sizeof(slots_copy));
    uint32_t mutex_timeouts_copy = mutex_timeouts;
    uint32_t disconnects = wifi_disconnects;
    uint8_t last_reason = wifi_last_disconnect_reason;
    noted_stack_t noted_copy[NOTED_STACKS_MAX];
    memcpy(noted_copy, noted_stacks, sizeof(noted_copy));
    taskEXIT_CRITICAL(&lock);

    put(&w, "{");
    put(&w, "\"version\":\"%s\",", BUILD_FULL_REV);
    put(&w, "\"idf_version\":\"%s\",", esp_get_idf_version());
    put(&w, "\"uptime_s\":%" PRIu64 ",", (uint64_t) (esp_timer_get_time() / 1000000));
    put(&w, "\"reset_reason\":\"%s\",", reset_reason_name(esp_reset_reason()));
    put(&w, "\"starts\":%" PRIu32 ",\"panics\":%" PRIu32 ",\"watchdogs\":%" PRIu32 ",\"brownouts\":%" PRIu32 ",",
        restarts.starts, restarts.panics, restarts.watchdogs, restarts.brownouts);
    put(&w, "\"heap_free\":%" PRIu32 ",", (uint32_t) esp_get_free_heap_size());
    put(&w, "\"heap_min_free\":%" PRIu32 ",", (uint32_t) esp_get_minimum_free_heap_size());
    put(&w, "\"heap_largest_block\":%" PRIu32 ",", (uint32_t) heap_caps_get_largest_free_block(MALLOC_CAP_8BIT));

    // Least free stack in bytes since each task started
    put(&w, "\"stack_free_min\":{");
    bool first = true;
    for (size_t i = 0; i < sizeof(TASK_NAMES) / sizeof(TASK_NAMES[0]); i++) {
        TaskHandle_t handle = xTaskGetHandle(TASK_NAMES[i]);
        if (handle != NULL) {
            put(&w, "%s\"%s\":%" PRIu32, first ? "" : ",", TASK_NAMES[i], (uint32_t) uxTaskGetStackHighWaterMark(handle));
            first = false;
        }
    }
    for (int i = 0; i < NOTED_STACKS_MAX; i++) {
        if (noted_copy[i].name != NULL) {
            put(&w, "%s\"%s\":%" PRIu32, first ? "" : ",", noted_copy[i].name, noted_copy[i].free_min);
            first = false;
        }
    }
    put(&w, "},");

    wifi_ap_record_t ap;
    if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) {
        put(&w, "\"wifi_rssi\":%d,", ap.rssi);
    } else {
        put(&w, "\"wifi_rssi\":null,");
    }
    put(&w, "\"wifi_disconnects\":%" PRIu32 ",", disconnects);
    put(&w, "\"wifi_last_disconnect_reason\":%u,", last_reason);
    put(&w, "\"mutex_timeouts\":%" PRIu32 ",", mutex_timeouts_copy);

    put(&w, "\"slots\":[");
    for (int i = 0; i < CONFIG_READER_COUNT; i++) {
        put(&w, "%s{\"tags_read\":%" PRIu32 ",\"read_errors\":%" PRIu32 "}", i == 0 ? "" : ",",
            slots_copy[i].tags_read, slots_copy[i].read_errors);
    }
    put(&w, "]}");

    if (w.overflow) {
        ESP_LOGE(TAG, "The health report does not fit in %u bytes", (unsigned) size);
        return -1;
    }
    return (int) w.length;
}

/*
 * The shelf's health, see health.h
 */
#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdarg.h>
#include <inttypes.h>
#include <stdlib.h>
#include <ctype.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "esp_attr.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_heap_caps.h"
#include "esp_idf_version.h"
#include "esp_wifi.h"
#include "esp_core_dump.h"

#include "health.h"
#include "config.h"
#include "reader.h"

static const char *TAG = "health";

// Kept over restarts other than power on, the RST button and a reset over USB: counts the
// restarts and crashes since power on
// A new magic when the struct changes, the counters then start over once after the upgrade
#define RESTARTS_MAGIC  (0x4865616dUL)
typedef struct {
    uint32_t magic;
    uint32_t starts;
    uint32_t panics;
    uint32_t watchdogs;
    uint32_t brownouts;
    // Restarts because the backend did not answer, see health_network_restart()
    uint32_t network_restarts;
    // The wait before the next such restart, 0 for the first wait
    uint32_t network_wait_s;
} restarts_t;

// The backend has not answered for this long: restart. Doubled for each restart in a row without
// an answer, up to the longest, so that a backend that is down for hours does not restart the
// shelf every 15 minutes.
#define NETWORK_RESTART_FIRST_S  (15 * 60)
#define NETWORK_RESTART_MAX_S  (2 * 60 * 60)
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

// The crash in the core dump partition, read at start. The dump is kept over restarts and power
// cycles until the backend has had a health report with it, see health_crash_reported().
#define CRASH_BACKTRACE_MAX  (16)
typedef struct {
    bool present;
    char task[16];
    uint32_t pc;
    uint32_t backtrace[CRASH_BACKTRACE_MAX];
    uint32_t depth;
    bool corrupted;
    uint32_t exc_cause;
    uint32_t exc_vaddr;
    // The first characters of the crashed firmware's ELF SHA256, to find its ELF file
    char elf_sha256[16];
} crash_t;
static crash_t crash;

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

/**
 * @brief Read the crash summary of the core dump in flash, if there is one
 */
static void read_crash(void)
{
#if CONFIG_ESP_COREDUMP_ENABLE_TO_FLASH && CONFIG_ESP_COREDUMP_DATA_FORMAT_ELF
    if (esp_core_dump_image_check() != ESP_OK) {
        // No dump, or no core dump partition: a shelf updated over the air keeps its old
        // partition table until it is flashed over USB
        return;
    }
    esp_core_dump_summary_t *summary = malloc(sizeof(esp_core_dump_summary_t));
    if (summary == NULL) {
        ESP_LOGE(TAG, "Failed to allocate memory for the core dump summary");
        return;
    }
    esp_err_t err = esp_core_dump_get_summary(summary);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Failed to read the core dump summary: %s", esp_err_to_name(err));
        // Unreadable, it would be read and fail again at every start
        (void) esp_core_dump_image_erase();
    } else {
        crash.present = true;
        strlcpy(crash.task, summary->exc_task, sizeof(crash.task));
        crash.pc = summary->exc_pc;
        crash.depth = summary->exc_bt_info.depth;
        if (crash.depth > CRASH_BACKTRACE_MAX) {
            crash.depth = CRASH_BACKTRACE_MAX;
        }
        memcpy(crash.backtrace, summary->exc_bt_info.bt, crash.depth * sizeof(uint32_t));
        crash.corrupted = summary->exc_bt_info.corrupted;
#if CONFIG_IDF_TARGET_ARCH_XTENSA
        crash.exc_cause = summary->ex_info.exc_cause;
        crash.exc_vaddr = summary->ex_info.exc_vaddr;
#endif
        // A string, but memcpy'd by ESP-IDF into a buffer that may lack its terminating NUL.
        // Keep the hex digits only, it goes into JSON.
        size_t i = 0;
        while (i < sizeof(summary->app_elf_sha256) && i < sizeof(crash.elf_sha256) - 1 &&
               isxdigit((unsigned char) summary->app_elf_sha256[i])) {
            crash.elf_sha256[i] = (char) summary->app_elf_sha256[i];
            i++;
        }
        crash.elf_sha256[i] = 0;
        ESP_LOGE(TAG, "Core dump of a crash in task %s at PC 0x%08" PRIx32 ", firmware ELF SHA256 %s...",
                 crash.task, crash.pc, crash.elf_sha256);
    }
    free(summary);
#endif
}

void health_crash_reported(void)
{
    if (crash.present) {
        ESP_LOGI(TAG, "The backend has the crash, erasing the core dump");
        esp_err_t err = esp_core_dump_image_erase();
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "Failed to erase the core dump: %s", esp_err_to_name(err));
        }
        crash.present = false;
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
    ESP_LOGI(TAG, "Start %" PRIu32 " since power on: %" PRIu32 " panics, %" PRIu32 " watchdog resets, %" PRIu32 " brownouts, "
             "%" PRIu32 " network restarts",
             restarts.starts, restarts.panics, restarts.watchdogs, restarts.brownouts, restarts.network_restarts);
    read_crash();
}

uint32_t health_network_restart_after_s(void)
{
    return restarts.network_wait_s == 0 ? NETWORK_RESTART_FIRST_S : restarts.network_wait_s;
}

void health_network_restart(void)
{
    restarts.network_restarts++;
    uint32_t wait_s = health_network_restart_after_s() * 2;
    restarts.network_wait_s = wait_s > NETWORK_RESTART_MAX_S ? NETWORK_RESTART_MAX_S : wait_s;
}

void health_network_answered(void)
{
    restarts.network_wait_s = 0;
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
    put(&w, "\"starts\":%" PRIu32 ",\"panics\":%" PRIu32 ",\"watchdogs\":%" PRIu32 ",\"brownouts\":%" PRIu32 ","
        "\"network_restarts\":%" PRIu32 ",",
        restarts.starts, restarts.panics, restarts.watchdogs, restarts.brownouts, restarts.network_restarts);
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

    if (crash.present) {
        put(&w, "\"crash\":{\"task\":\"%s\",\"pc\":\"0x%08" PRIx32 "\",\"backtrace\":[", crash.task, crash.pc);
        for (uint32_t i = 0; i < crash.depth; i++) {
            put(&w, "%s\"0x%08" PRIx32 "\"", i == 0 ? "" : ",", crash.backtrace[i]);
        }
        put(&w, "],\"backtrace_corrupted\":%s,\"exc_cause\":%" PRIu32 ",\"exc_vaddr\":\"0x%08" PRIx32 "\",\"elf_sha256\":\"%s\"},",
            crash.corrupted ? "true" : "false", crash.exc_cause, crash.exc_vaddr, crash.elf_sha256);
    } else {
        put(&w, "\"crash\":null,");
    }

    put(&w, "\"slots\":[");
    for (int i = 0; i < CONFIG_READER_COUNT; i++) {
        reader_info_t reader;
        reader_get_info(i, &reader);
        put(&w, "%s{\"tags_read\":%" PRIu32 ",\"read_errors\":%" PRIu32 ",\"reader\":\"%s\","
            "\"reader_errors\":%" PRIu32 ",\"disabled_count\":%" PRIu32 ",\"disabled_by_hand\":%s}",
            i == 0 ? "" : ",", slots_copy[i].tags_read, slots_copy[i].read_errors, reader_state_name(reader.state),
            reader.errors, reader.disabled_count, reader.disabled_by_hand ? "true" : "false");
    }
    put(&w, "]}");

    if (w.overflow) {
        ESP_LOGE(TAG, "The health report does not fit in %u bytes", (unsigned) size);
        return -1;
    }
    return (int) w.length;
}

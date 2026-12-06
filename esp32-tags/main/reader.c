/*
 * Keeps an eye on the tag readers, see reader.h
 */
#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <inttypes.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"

#include "esp_err.h"
#include "esp_log.h"
#include "esp_timer.h"

#include "reader.h"
#include "config.h"
#include "backend.h"
#include "health.h"

static const char *TAG = "reader";

// How often the readers are checked
#define MONITOR_INTERVAL_MS  (1000)
// A reader with this many errors in a row is disabled
#define ERRORS_TO_DISABLE  (5)
// Holding the RC522 mutex longer than this counts as an error for each check it does. The other
// readers give up waiting after 4 s. A long hold is not disabled at once, reading a bad tag 3
// times may take over a second.
#define MUTEX_HOLD_MAX_MS  (1000)
// A disabled reader is tried again after this long, doubled each time up to the longest
#define RETRY_FIRST_S  (10 * 60)
#define RETRY_MAX_S  (60 * 60)
// A reader that has worked this long without being disabled starts over with the first wait
#define RETRY_RESET_S  (60 * 60)

typedef struct {
    rc522_handle_t scanner;
    reader_state_t state;
    uint32_t errors;
    uint32_t disabled_count;
    // Tags in a row that could not be read
    uint32_t read_errors_in_a_row;
    // Checks in a row in which the reader held the mutex too long
    uint32_t slow_in_a_row;
    // When a disabled reader is tried again (esp_timer_get_time()), 0 if disabled by the user
    int64_t retry_at_us;
    uint32_t retry_wait_s;
    // When the reader was last enabled, for resetting the wait
    int64_t enabled_at_us;
    bool disabled_by_user;
    // The LED state to show when the reader is enabled again
    led_state_t held_led;
} reader_t;

static portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
static reader_t readers[CONFIG_READER_COUNT];
// Taken while a reader is checked, enabled or disabled: by the monitor task and the REST API
static SemaphoreHandle_t change_mutex;
// The readers are destroyed for an upgrade, their handles must not be used any more
static bool stopped;

const char *reader_state_name(reader_state_t state)
{
    switch (state) {
        case reader_state_ok:       return "ok";
        case reader_state_failing:  return "failing";
        case reader_state_disabled: return "disabled";
        case reader_state_absent:   return "absent";
        default:                    return "unknown";
    }
}

void reader_init(uint32_t index, rc522_handle_t scanner)
{
    if (index >= CONFIG_READER_COUNT) {
        return;
    }
    if (change_mutex == NULL) {
        change_mutex = xSemaphoreCreateMutex();
        assert(change_mutex != NULL);
    }
    reader_t *r = &readers[index];
    r->scanner = scanner;
    r->state = scanner != NULL ? reader_state_ok : reader_state_absent;
    r->retry_wait_s = RETRY_FIRST_S;
    r->enabled_at_us = esp_timer_get_time();
}

reader_state_t reader_get_state(uint32_t index)
{
    if (index >= CONFIG_READER_COUNT) {
        return reader_state_absent;
    }
    taskENTER_CRITICAL(&lock);
    reader_state_t state = readers[index].state;
    taskEXIT_CRITICAL(&lock);
    return state;
}

void reader_get_info(uint32_t index, reader_info_t *info)
{
    if (index >= CONFIG_READER_COUNT || info == NULL) {
        return;
    }
    taskENTER_CRITICAL(&lock);
    info->state = readers[index].state;
    info->errors = readers[index].errors;
    info->disabled_count = readers[index].disabled_count;
    info->disabled_by_user = readers[index].disabled_by_user;
    taskEXIT_CRITICAL(&lock);
}

void reader_note_read(uint32_t index, bool success)
{
    if (index >= CONFIG_READER_COUNT) {
        return;
    }
    taskENTER_CRITICAL(&lock);
    readers[index].read_errors_in_a_row = success ? 0 : readers[index].read_errors_in_a_row + 1;
    taskEXIT_CRITICAL(&lock);
}

bool reader_hold_led(uint32_t index, led_state_t state)
{
    if (index >= CONFIG_READER_COUNT) {
        return false;
    }
    bool held = false;
    taskENTER_CRITICAL(&lock);
    if (readers[index].state == reader_state_disabled) {
        readers[index].held_led = state;
        held = true;
    }
    taskEXIT_CRITICAL(&lock);
    return held;
}

/* Called with change_mutex taken */
static void set_state(uint32_t index, reader_state_t state)
{
    taskENTER_CRITICAL(&lock);
    reader_state_t previous = readers[index].state;
    readers[index].state = state;
    taskEXIT_CRITICAL(&lock);
    if (state != previous) {
        ESP_LOGI(TAG, "Reader %" PRIu32 " is now %s", index + 1, reader_state_name(state));
        backend_post_reader_state(index + 1, reader_state_name(state),
                                  state == reader_state_disabled && readers[index].disabled_by_user);
    }
}

static void disable(uint32_t index, bool by_user, const char *why)
{
    reader_t *r = &readers[index];
    if (r->state == reader_state_disabled || r->state == reader_state_absent) {
        if (by_user) {
            // No retry for a reader disabled by the user
            r->disabled_by_user = true;
            r->retry_at_us = 0;
        }
        return;
    }
    (void) rc522_pause(r->scanner);
    taskENTER_CRITICAL(&lock);
    r->disabled_count++;
    r->disabled_by_user = by_user;
    r->retry_at_us = by_user ? 0 : esp_timer_get_time() + (int64_t) r->retry_wait_s * 1000000;
    r->held_led = led_get(index);
    taskEXIT_CRITICAL(&lock);
    if (by_user) {
        ESP_LOGW(TAG, "Disabling reader %" PRIu32 " by the user", index + 1);
    } else {
        ESP_LOGE(TAG, "Disabling reader %" PRIu32 ": %s. Trying it again in %" PRIu32 " min",
                 index + 1, why, r->retry_wait_s / 60);
        r->retry_wait_s = r->retry_wait_s * 2 > RETRY_MAX_S ? RETRY_MAX_S : r->retry_wait_s * 2;
    }
    set_state(index, reader_state_disabled);
    led_set(index, led_state_reader_disabled);
}

static void enable(uint32_t index, bool by_user)
{
    reader_t *r = &readers[index];
    if (r->state != reader_state_disabled) {
        return;
    }
    taskENTER_CRITICAL(&lock);
    r->read_errors_in_a_row = 0;
    r->slow_in_a_row = 0;
    r->retry_at_us = 0;
    r->disabled_by_user = false;
    r->enabled_at_us = esp_timer_get_time();
    if (by_user) {
        r->retry_wait_s = RETRY_FIRST_S;
    }
    led_state_t held_led = r->held_led;
    taskEXIT_CRITICAL(&lock);
    ESP_LOGI(TAG, "Enabling reader %" PRIu32 "%s", index + 1, by_user ? " by the user" : ", trying it again");
    // Resumes polling, the driver forgets the errors before it
    esp_err_t err = rc522_start(r->scanner);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Failed to start reader %" PRIu32 " again: %s", index + 1, esp_err_to_name(err));
    }
    set_state(index, reader_state_ok);
    led_set(index, held_led);
}

bool reader_set_enabled(uint32_t index, bool enabled)
{
    if (index >= CONFIG_READER_COUNT || change_mutex == NULL || reader_get_state(index) == reader_state_absent) {
        return false;
    }
    xSemaphoreTake(change_mutex, portMAX_DELAY);
    if (stopped) {
        xSemaphoreGive(change_mutex);
        return false;
    }
    if (enabled) {
        enable(index, true);
    } else {
        disable(index, true, "by the user");
    }
    xSemaphoreGive(change_mutex);
    return true;
}

static void check_reader(uint32_t index)
{
    reader_t *r = &readers[index];
    if (stopped || r->scanner == NULL || r->state == reader_state_absent) {
        return;
    }
    int64_t now = esp_timer_get_time();
    if (r->state == reader_state_disabled) {
        if (r->retry_at_us != 0 && now >= r->retry_at_us) {
            enable(index, false);
        }
        return;
    }

    rc522_stats_t stats;
    if (rc522_get_stats(r->scanner, &stats) != ESP_OK) {
        return;
    }
    uint32_t hold_ms = stats.mutex_hold_max_ms > stats.mutex_held_ms ? stats.mutex_hold_max_ms : stats.mutex_held_ms;
    taskENTER_CRITICAL(&lock);
    r->errors = stats.errors;
    r->slow_in_a_row = hold_ms > MUTEX_HOLD_MAX_MS ? r->slow_in_a_row + 1 : 0;
    uint32_t in_a_row = stats.consecutive_errors;
    if (r->read_errors_in_a_row > in_a_row) {
        in_a_row = r->read_errors_in_a_row;
    }
    if (r->slow_in_a_row > in_a_row) {
        in_a_row = r->slow_in_a_row;
    }
    if (now - r->enabled_at_us > (int64_t) RETRY_RESET_S * 1000000) {
        r->retry_wait_s = RETRY_FIRST_S;
    }
    uint32_t slow = r->slow_in_a_row;
    taskEXIT_CRITICAL(&lock);

    if (hold_ms > MUTEX_HOLD_MAX_MS) {
        ESP_LOGW(TAG, "Reader %" PRIu32 " held the RC522 mutex for %" PRIu32 " ms", index + 1, hold_ms);
    }
    if (in_a_row >= ERRORS_TO_DISABLE) {
        disable(index, false, slow >= ERRORS_TO_DISABLE ? "it holds the RC522 mutex too long" : "too many errors in a row");
    } else {
        set_state(index, in_a_row > 0 ? reader_state_failing : reader_state_ok);
    }
}

static void monitor_task(void *arg)
{
    while (true) {
        vTaskDelay(pdMS_TO_TICKS(MONITOR_INTERVAL_MS));
        for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
            xSemaphoreTake(change_mutex, portMAX_DELAY);
            check_reader(i);
            xSemaphoreGive(change_mutex);
        }
        health_note_stack("reader_monitor");
    }
}

void reader_stop(void)
{
    if (change_mutex == NULL) {
        return;
    }
    // Waits for a check that is running, none starts after this
    xSemaphoreTake(change_mutex, portMAX_DELAY);
    stopped = true;
    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        readers[i].scanner = NULL;
    }
    xSemaphoreGive(change_mutex);
    ESP_LOGI(TAG, "Stopped watching the readers");
}

void reader_start_monitor(void)
{
    xTaskCreate(monitor_task, "reader_monitor", 3 * 1024, NULL, 5, NULL);
}

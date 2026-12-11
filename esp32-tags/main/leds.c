#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "driver/gpio.h"

#include <esp_check.h>
#include "esp_log.h"
static const char *TAG = "led";

#include "config.h"
#include "leds.h"
#include "delay.h"


static led_state_t led_states[CONFIG_READER_COUNT];
static led_global_state_t led_global_state = led_global_state_none;
// The state to go back to when identifying is done
static led_global_state_t led_global_state_after_identify = led_global_state_none;
static TaskHandle_t led_handle;
static bool progress_active = false;

static uint8_t green_led_pins[CONFIG_READER_COUNT] = {GPIO_GREEN_LED1, GPIO_GREEN_LED2, GPIO_GREEN_LED3, GPIO_GREEN_LED4};
static uint8_t red_led_pins[CONFIG_READER_COUNT] = {GPIO_RED_LED1, GPIO_RED_LED2, GPIO_RED_LED3, GPIO_RED_LED4};

/* Wait ms in a global pattern. True if led_global_set() changed the state meanwhile, the pattern
 * then returns at once so that the new one, eg. identify, starts without waiting for its end. */
static bool led_wait(uint32_t ms)
{
    return ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(ms)) > 0;
}

static void leds_all_off(void)
{
    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        gpio_set_level(green_led_pins[i], LED_OFF);
        gpio_set_level(red_led_pins[i], LED_OFF);
    }
}

static void led_wifi_connect_flash()
{
    #define CONNECT_SHORT_DELAY  (100)
    #define CONNECT_LONG_DELAY  (1000)
    gpio_set_level(GPIO_GREEN_LED1, LED_ON);
    gpio_set_level(GPIO_RED_LED1, LED_ON);
    delay_ms(CONNECT_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED2, LED_ON);
    gpio_set_level(GPIO_RED_LED2, LED_ON);
    delay_ms(CONNECT_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED3, LED_ON);
    gpio_set_level(GPIO_RED_LED3, LED_ON);
    delay_ms(CONNECT_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED4, LED_ON);
    gpio_set_level(GPIO_RED_LED4, LED_ON);
    if (led_wait(CONNECT_LONG_DELAY)) return;

    gpio_set_level(GPIO_GREEN_LED1, LED_OFF);
    gpio_set_level(GPIO_RED_LED1, LED_OFF);
    delay_ms(CONNECT_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED2, LED_OFF);
    gpio_set_level(GPIO_RED_LED2, LED_OFF);
    delay_ms(CONNECT_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED3, LED_OFF);
    gpio_set_level(GPIO_RED_LED3, LED_OFF);
    delay_ms(CONNECT_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED4, LED_OFF);
    gpio_set_level(GPIO_RED_LED4, LED_OFF);
    if (led_wait(CONNECT_LONG_DELAY)) return;
}

static void led_wifi_provisioning_flash()
{
    #define PROV_SHORT_DELAY  (50)
    #define PROV_LONG_DELAY  (500)
    gpio_set_level(GPIO_GREEN_LED1, LED_ON);
    delay_ms(PROV_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED2, LED_ON);
    delay_ms(PROV_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED3, LED_ON);
    delay_ms(PROV_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED4, LED_ON);
    if (led_wait(PROV_LONG_DELAY)) return;

    gpio_set_level(GPIO_GREEN_LED1, LED_OFF);
    delay_ms(PROV_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED2, LED_OFF);
    delay_ms(PROV_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED3, LED_OFF);
    delay_ms(PROV_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED4, LED_OFF);
    if (led_wait(PROV_LONG_DELAY)) return;
}

static void led_critical_error()
{
    #define CRITICAL_SHORT_DELAY  (50)
    #define CRITICAL_LONG_DELAY  (1000)
    gpio_set_level(GPIO_RED_LED1, LED_ON);
    gpio_set_level(GPIO_RED_LED2, LED_ON);
    gpio_set_level(GPIO_RED_LED3, LED_ON);
    gpio_set_level(GPIO_RED_LED4, LED_ON);
    delay_ms(CRITICAL_SHORT_DELAY);

    gpio_set_level(GPIO_RED_LED1, LED_OFF);
    gpio_set_level(GPIO_RED_LED2, LED_OFF);
    gpio_set_level(GPIO_RED_LED3, LED_OFF);
    gpio_set_level(GPIO_RED_LED4, LED_OFF);
    if (led_wait(CRITICAL_LONG_DELAY)) return;
}

/* On the network and fine, but no backend has called /init yet: a short green blink */
static void led_waiting_for_backend(void)
{
    #define WAITING_SHORT_DELAY  (100)
    #define WAITING_LONG_DELAY  (1900)
    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        gpio_set_level(red_led_pins[i], LED_OFF);
        gpio_set_level(green_led_pins[i], LED_ON);
    }
    delay_ms(WAITING_SHORT_DELAY);
    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        gpio_set_level(green_led_pins[i], LED_OFF);
    }
    if (led_wait(WAITING_LONG_DELAY)) return;
}

/* Identify: green and red together sweep back and forth over the slots, like a scanner. Not
 * like any other pattern, a shelf waiting for a backend already blinks green. */
static void led_identify_flash(void)
{
    #define IDENT_STEP_DELAY  (120)
    #define IDENT_SWEEPS      (3)
    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        gpio_set_level(green_led_pins[i], LED_OFF);
        gpio_set_level(red_led_pins[i], LED_OFF);
    }
    // 0, 1, 2, 3, 2, 1 for each sweep, then back at 0
    uint32_t steps = IDENT_SWEEPS * 2 * (CONFIG_READER_COUNT - 1) + 1;
    for (uint32_t step = 0; step < steps; step++) {
        uint32_t pos = step % (2 * (CONFIG_READER_COUNT - 1));
        uint32_t slot = pos < CONFIG_READER_COUNT ? pos : 2 * (CONFIG_READER_COUNT - 1) - pos;
        gpio_set_level(green_led_pins[slot], LED_ON);
        gpio_set_level(red_led_pins[slot], LED_ON);
        delay_ms(IDENT_STEP_DELAY);
        gpio_set_level(green_led_pins[slot], LED_OFF);
        gpio_set_level(red_led_pins[slot], LED_OFF);
    }
}

static void led_ota_updating(void)
{
    #define OTA_DELAY  (500)
    gpio_set_level(GPIO_RED_LED1, LED_OFF);
    gpio_set_level(GPIO_RED_LED2, LED_OFF);
    gpio_set_level(GPIO_RED_LED3, LED_OFF);
    gpio_set_level(GPIO_RED_LED4, LED_OFF);

    gpio_set_level(GPIO_GREEN_LED1, LED_ON);
    gpio_set_level(GPIO_GREEN_LED2, LED_ON);
    gpio_set_level(GPIO_GREEN_LED3, LED_ON);
    gpio_set_level(GPIO_GREEN_LED4, LED_ON);
    if (led_wait(OTA_DELAY)) return;
    gpio_set_level(GPIO_GREEN_LED1, LED_OFF);
    gpio_set_level(GPIO_GREEN_LED2, LED_OFF);
    gpio_set_level(GPIO_GREEN_LED3, LED_OFF);
    gpio_set_level(GPIO_GREEN_LED4, LED_OFF);
    if (led_wait(OTA_DELAY)) return;
}

// States for the LED engine to determine which LEDs to light up, and in which pattern.
// The actual pattern is determined in the led_task, and can be easily changed without
// changing logic.
#define PATTERN_LENGTH 12
#define LED_DELAY  (83) // 1000ms / 12 steps in the longest pattern = 83ms per step

// led_state_ams_synced
#define OK_GREEN               "------------"
#define OK_RED                 "____________"

// led_state_off
#define OFF_GREEN              "____________"
#define OFF_RED                "____________"

// led_state_unformatted_tag
#define UNFORMATTED_GREEN      "--__--______"
#define UNFORMATTED_RED        "____________"

// led_state_ams_updating
#define AMS_UPDATING_GREEN     "-----_______"
#define AMS_UPDATING_RED       "____________"

// led_state_ams_error
#define AMS_ERROR_GREEN        "--__--__--__"
#define AMS_ERROR_RED          "--__--__--__"

// led_state_scanner_error
#define CRITICAL_ERROR_GREEN   "____________"
#define CRITICAL_ERROR_RED     "--__--__--__"

// led_state_reader_disabled, slower than a reader error
#define READER_DISABLED_GREEN  "____________"
#define READER_DISABLED_RED    "------______"

#define FLASH_ALTERNATE_Green  "--__--__--__"
#define FLASH_ALTERNATE_RED    "__--__--__--"


static char* get_green_state(led_state_t state)
{
    switch(state) {
        case led_state_off:
            return OFF_GREEN;
        case led_state_unformatted_tag:
            return UNFORMATTED_GREEN;
        case led_state_ams_updating:
            return AMS_UPDATING_GREEN;
        case led_state_ams_synced:
            return OK_GREEN;
        case led_state_ams_error:
            return AMS_ERROR_GREEN;
        case led_state_scanner_error:
            return CRITICAL_ERROR_GREEN;
        case led_state_reader_disabled:
            return READER_DISABLED_GREEN;
        default:
            ESP_LOGE(TAG, "Unknown state %d", state);
            return OFF_GREEN;
    }
}

static char* get_red_state(led_state_t state)
{
    switch(state) {
        case led_state_off:
            return OFF_RED;
        case led_state_unformatted_tag:
            return UNFORMATTED_RED;
        case led_state_ams_updating:
            return AMS_UPDATING_RED;
        case led_state_ams_synced:
            return OK_RED;
        case led_state_ams_error:
            return AMS_ERROR_RED;
        case led_state_scanner_error:
            return CRITICAL_ERROR_RED;
        case led_state_reader_disabled:
            return READER_DISABLED_RED;
        default:
            ESP_LOGE(TAG, "Unknown state %d", state);
            return OFF_RED;
    }
}

static void led_task(void *arg)
{
    led_global_state_t shown = led_global_state;
    while (1) {
        // Cleared before the state is read, a change after this ends the next wait early
        (void) ulTaskNotifyTake(pdTRUE, 0);
        if (led_global_state != shown) {
            // A pattern may have been cut short with LEDs on
            shown = led_global_state;
            leds_all_off();
        }
        if (led_global_state == led_global_state_none) {
            for (uint32_t pattern_index = 0; pattern_index < PATTERN_LENGTH; pattern_index++) {
                for (uint32_t slot_index = 0; slot_index < CONFIG_READER_COUNT; slot_index++) {
                    char *green_state = get_green_state(led_states[slot_index]);
                    char *red_state = get_red_state(led_states[slot_index]);
                    assert(strlen(green_state) == PATTERN_LENGTH);
                    assert(strlen(red_state) == PATTERN_LENGTH);
                    bool green_on = (green_state[pattern_index] == '-');
                    bool red_on = (red_state[pattern_index] == '-');
                    gpio_set_level(green_led_pins[slot_index], green_on ? LED_ON : LED_OFF);
                    gpio_set_level(red_led_pins[slot_index], red_on ? LED_ON : LED_OFF);
                }
                delay_ms(LED_DELAY);
            }
        } else {
            switch(led_global_state) {
                case led_global_state_wifi_connecting:
                    led_wifi_connect_flash();
                    break;
                case led_global_state_wifi_provisioning:
                    led_wifi_provisioning_flash();
                    break;
                case led_global_state_ota_updating:
                    led_ota_updating();
                    break;
                case led_global_state_critical_error:
                    led_critical_error();
                    break;
                case led_global_state_waiting_for_backend:
                    led_waiting_for_backend();
                    break;
                case led_global_state_identifying:
                    led_identify_flash();
                    led_global_set(led_global_state_after_identify);
                    break;
                default:
                    break;
            }
        }
    }
}

void led_set(uint32_t slot_index, led_state_t state)
{
    if (slot_index >= CONFIG_READER_COUNT) {
        ESP_LOGE(TAG, "slot index %" PRIu32 " is out of range", slot_index);
        return;
    }
    led_states[slot_index] = state;
}

led_state_t led_get(uint32_t slot_index)
{
    if (slot_index >= CONFIG_READER_COUNT) {
        return led_state_off;
    }
    return led_states[slot_index];
}

void led_global_set(led_global_state_t state)
{
    if (state == led_global_state_identifying && led_global_state != led_global_state_identifying) {
        led_global_state_after_identify = led_global_state;
    } else if (state != led_global_state_identifying && led_global_state == led_global_state_identifying) {
        // Let the identify flash finish, then show the new state
        led_global_state_after_identify = state;
        if (xTaskGetCurrentTaskHandle() != led_handle) {
            return;
        }
    }
    if (led_global_state != state) {
        ESP_LOGI(TAG, "Global LED state change: %d", state);
        led_global_state = state;
        if (led_handle != NULL && xTaskGetCurrentTaskHandle() != led_handle) {
            xTaskNotifyGive(led_handle);
        }
    }
}

/* Show a progress bar on the red LEDs, lighting the first leds_lit of them. Overrides all
 * other patterns until led_progress_stop is called. Not thread safe, call from one task only. */
void led_progress_set(uint32_t leds_lit)
{
    if (!progress_active) {
        // The LED task patterns block for seconds, suspend it to get an immediate response
        vTaskSuspend(led_handle);
        progress_active = true;
    }
    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        gpio_set_level(green_led_pins[i], LED_OFF);
        gpio_set_level(red_led_pins[i], i < leds_lit ? LED_ON : LED_OFF);
    }
}

/* Stop showing the progress bar and resume normal LED patterns */
void led_progress_stop(void)
{
    if (!progress_active) {
        return;
    }
    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        gpio_set_level(green_led_pins[i], LED_OFF);
        gpio_set_level(red_led_pins[i], LED_OFF);
    }
    progress_active = false;
    vTaskResume(led_handle);
}

void led_init()
{
    ESP_LOGI(TAG, "LED init");

    gpio_config_t io_conf = {};
    io_conf.intr_type = GPIO_INTR_DISABLE;

#ifdef CONFIG_LED_GPIO_SINKS_CURRENT
    io_conf.mode = GPIO_MODE_INPUT_OUTPUT_OD;
    io_conf.pull_up_en = 0;
#else // CONFIG_LED_GPIO_SINKS_CURRENT
    io_conf.mode = GPIO_MODE_OUTPUT;
#endif // CONFIG_LED_GPIO_SINKS_CURRENT

    io_conf.pin_bit_mask = 1ULL << GPIO_GREEN_LED1;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_GREEN_LED1, LED_OFF);

    io_conf.pin_bit_mask = 1ULL << GPIO_GREEN_LED2;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_GREEN_LED2, LED_OFF);

    io_conf.pin_bit_mask = 1ULL << GPIO_GREEN_LED3;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_GREEN_LED3, LED_OFF);

    io_conf.pin_bit_mask = 1ULL << GPIO_GREEN_LED4;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_GREEN_LED4, LED_OFF);

    io_conf.pin_bit_mask = 1ULL << GPIO_RED_LED1;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_RED_LED1, LED_OFF);

    io_conf.pin_bit_mask = 1ULL << GPIO_RED_LED2;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_RED_LED2, LED_OFF);

    io_conf.pin_bit_mask = 1ULL << GPIO_RED_LED3;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_RED_LED3, LED_OFF);

    io_conf.pin_bit_mask = 1ULL << GPIO_RED_LED4;
    gpio_config(&io_conf);
    gpio_set_level(GPIO_RED_LED4, LED_OFF);

    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        led_states[i] = led_state_off;
    }
    // 2.5 kB left only 476 bytes of headroom
    xTaskCreate(led_task, "led_task", 4*1024, NULL, 21, &led_handle);
}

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
static TaskHandle_t led_handle;

static uint8_t green_led_pins[CONFIG_READER_COUNT] = {GPIO_GREEN_LED1, GPIO_GREEN_LED2, GPIO_GREEN_LED3, GPIO_GREEN_LED4};
static uint8_t red_led_pins[CONFIG_READER_COUNT] = {GPIO_RED_LED1, GPIO_RED_LED2, GPIO_RED_LED3, GPIO_RED_LED4};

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
    delay_ms(CONNECT_LONG_DELAY);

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
    delay_ms(CONNECT_LONG_DELAY);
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
    delay_ms(PROV_LONG_DELAY);

    gpio_set_level(GPIO_GREEN_LED1, LED_OFF);
    delay_ms(PROV_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED2, LED_OFF);
    delay_ms(PROV_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED3, LED_OFF);
    delay_ms(PROV_SHORT_DELAY);
    gpio_set_level(GPIO_GREEN_LED4, LED_OFF);
    delay_ms(PROV_LONG_DELAY);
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
    delay_ms(CRITICAL_LONG_DELAY);
}

/*
    @todo: replace with the "LED engine" from PicoW-Tags:

    def led_thread():
        print("[led ] LED thread running")
        led_patterns: dict[str] = {
            LEDState.OK :              "------------",
            LEDState.OFF :             "____________",
            LEDState.UNFORMATTED :     "--___--_____",
            LEDState.AMS_UPDATING :    "-----_______",
            LEDState.AMS_ERROR :       "--__--__--__",
            LEDState.CRITICAL_ERROR :  "-_-_-_-_-_-_",
            LEDState.FLASH_ALTERNATE : "____________",  # TODO: Need that red LED
        }
        pattern_duration: float = 1.0
        pattern_length: int = len(led_patterns[LEDState.OK])
        sleep_duration: float = pattern_duration / pattern_length

        while True:
            for i in range(pattern_length):
                for slot in slots:
                    state: LEDState = slot.getLedState()
                    pattern = led_patterns[state]
                    slot.setGreenLed(pattern[i] == "-")
                time.sleep(sleep_duration)

*/
static void led_task(void *arg)
{
    #define LED_DELAY  (150)
    while (1) {
        if (led_global_state == led_global_state_none) {
            for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
                switch(led_states[i]) {
                    case led_state_ams_updating:
                    case led_state_unformatted_tag:
                    case led_state_ams_synced:
                    case led_state_ams_error:
                    case led_state_scanner_error:
                        gpio_set_level(green_led_pins[i], LED_ON);
                        gpio_set_level(red_led_pins[i], LED_ON);
                        break;
                    default:
                        gpio_set_level(green_led_pins[i], LED_OFF);
                        gpio_set_level(red_led_pins[i], LED_OFF);
                }
            }
            delay_ms(LED_DELAY);
            for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
                switch(led_states[i]) {
                    case led_state_ams_updating:
                    case led_state_ams_synced:
                        gpio_set_level(green_led_pins[i], LED_ON);
                        break;
                    default:
                        gpio_set_level(green_led_pins[i], LED_OFF);
                }
            }
            delay_ms(LED_DELAY);
            for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
                switch(led_states[i]) {
                    case led_state_unformatted_tag:
                    case led_state_ams_synced:
                    case led_state_ams_error:
                    case led_state_scanner_error:
                        gpio_set_level(green_led_pins[i], LED_ON);
                        break;
                    default:
                        gpio_set_level(green_led_pins[i], LED_OFF);
                }
            }
            delay_ms(LED_DELAY);
            for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
                switch(led_states[i]) {
                    case led_state_ams_synced:
                        gpio_set_level(green_led_pins[i], LED_ON);
                        break;
                    default:
                        gpio_set_level(green_led_pins[i], LED_OFF);
                }
            }
            delay_ms(LED_DELAY);
        } else {
            switch(led_global_state) {
                case led_global_state_wifi_connecting:
                    led_wifi_connect_flash();
                    break;
                case led_global_state_wifi_provisioning:
                    led_wifi_provisioning_flash();
                    break;
                case led_global_state_critical_error:
                    led_critical_error();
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
    }
    led_states[slot_index] = state;
}

void led_global_set(led_global_state_t state)
{
    led_global_state = state;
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
    xTaskCreate(led_task, "led_task", 5*512, NULL, 21, &led_handle);
}

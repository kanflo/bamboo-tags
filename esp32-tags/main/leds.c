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

static void led_task(void *arg)
{
    while (1) {
        gpio_set_level(GPIO_GREEN_LED1, 0);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED2, 0);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED3, 0);
        delay_ms(150);
        gpio_set_level(GPIO_GREEN_LED4, 0);
        delay_ms(1000);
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

void led_set(uint32_t slot_index, led_state_t state)
{
    (void) slot_index;
    (void) state;
}

void led_global_set(led_global_state_t state)
{
    (void) state;
}

void led_init()
{
    ESP_LOGI(TAG, "LED init");
    for (uint32_t i = 0; i < CONFIG_READER_COUNT; i++) {
        led_states[i] = led_state_off;
    }
    xTaskCreate(led_task, "led_task", 5*512, NULL, 10, &led_handle);
}
